"""Tests for mx11.imaging — Pillow-only image/text -> printable rows.

No BLE involved. Every row produced must be exactly 48 bytes wide (384 px),
matching mx11.protocol.encode_row's contract.
"""
import pytest
from PIL import Image

from mx11 import imaging
from mx11.protocol import ROW_WIDTH_BYTES, ROW_WIDTH_PX


def _save_image(tmp_path, mode, size, color, name="test.png"):
    path = tmp_path / name
    Image.new(mode, size, color=color).save(path)
    return path


class TestLoadAndPrepare:
    def test_resizes_to_printer_width(self, tmp_path):
        path = _save_image(tmp_path, "RGB", (100, 50), (255, 255, 255))
        img = imaging.load_and_prepare(str(path))
        assert img.width == ROW_WIDTH_PX

    def test_preserves_aspect_ratio(self, tmp_path):
        path = _save_image(tmp_path, "RGB", (100, 50), (255, 255, 255))
        img = imaging.load_and_prepare(str(path))
        expected_height = round(50 * (ROW_WIDTH_PX / 100))
        assert img.height == pytest.approx(expected_height, abs=1)

    def test_produces_1bit_image(self, tmp_path):
        path = _save_image(tmp_path, "RGB", (ROW_WIDTH_PX, 10), (128, 128, 128))
        img = imaging.load_and_prepare(str(path))
        assert img.mode == "1"

    def test_already_correct_width_is_not_rescaled_in_height(self, tmp_path):
        path = _save_image(tmp_path, "L", (ROW_WIDTH_PX, 7), 255)
        img = imaging.load_and_prepare(str(path))
        assert img.width == ROW_WIDTH_PX
        assert img.height == 7


class TestBinarization:
    """Per-call control over how greyscale becomes 1-bit: Floyd-Steinberg
    dithering (default, best for photos) vs a fixed threshold (best for game
    UI/text captures, where diffusion just smears sharp edges)."""

    def test_threshold_darker_than_grey_prints_all_black(self, tmp_path):
        path = _save_image(tmp_path, "L", (ROW_WIDTH_PX, 4), 128)
        rows = imaging.image_rows_from_file(str(path), dither=False, threshold=200)
        assert all(row == bytes([0xFF] * ROW_WIDTH_BYTES) for row in rows)

    def test_threshold_lighter_than_grey_prints_all_white(self, tmp_path):
        path = _save_image(tmp_path, "L", (ROW_WIDTH_PX, 4), 128)
        rows = imaging.image_rows_from_file(str(path), dither=False, threshold=50)
        assert all(row == bytes(ROW_WIDTH_BYTES) for row in rows)

    def test_dither_is_the_default_and_mixes_a_flat_grey(self, tmp_path):
        path = _save_image(tmp_path, "L", (ROW_WIDTH_PX, 8), 128)
        rows = imaging.image_rows_from_file(str(path))  # dither defaults True
        blank = bytes(ROW_WIDTH_BYTES)
        full = bytes([0xFF] * ROW_WIDTH_BYTES)
        assert any(row != blank for row in rows)  # produces ink
        assert any(row != full for row in rows)   # but not solid black


class TestRotation:
    """Per-call rotation so a game capture taken in another orientation still
    fits the strip. Degrees are clockwise, restricted to right angles."""

    def test_rotate_90_swaps_orientation(self, tmp_path):
        path = _save_image(tmp_path, "L", (100, 50), 255)
        straight = imaging.load_and_prepare(str(path))
        rotated = imaging.load_and_prepare(str(path), rotate=90)
        assert rotated.height != straight.height

    def test_rotate_180_keeps_dimensions(self, tmp_path):
        path = _save_image(tmp_path, "L", (ROW_WIDTH_PX, 4), 255)
        straight = imaging.load_and_prepare(str(path))
        rotated = imaging.load_and_prepare(str(path), rotate=180)
        assert (rotated.width, rotated.height) == (straight.width, straight.height)

    def test_rotate_180_flips_top_and_bottom(self, tmp_path):
        img = Image.new("L", (ROW_WIDTH_PX, 2), 255)
        for x in range(ROW_WIDTH_PX):
            img.putpixel((x, 0), 0)  # top row black, bottom row white
        path = tmp_path / "halfblack.png"
        img.save(path)

        rows = imaging.image_rows_from_file(
            str(path), dither=False, threshold=128, rotate=180
        )
        assert rows[0] == bytes(ROW_WIDTH_BYTES)             # top now white
        assert rows[-1] == bytes([0xFF] * ROW_WIDTH_BYTES)   # bottom now black

    def test_invalid_rotation_raises(self, tmp_path):
        path = _save_image(tmp_path, "L", (ROW_WIDTH_PX, 4), 255)
        with pytest.raises(ValueError):
            imaging.load_and_prepare(str(path), rotate=45)


class TestImageRows:
    def test_row_count_matches_image_height(self, tmp_path):
        path = _save_image(tmp_path, "L", (ROW_WIDTH_PX, 5), 255)
        rows = imaging.image_rows_from_file(str(path))
        assert len(rows) == 5

    def test_each_row_is_48_bytes(self, tmp_path):
        path = _save_image(tmp_path, "L", (ROW_WIDTH_PX, 3), 255)
        rows = imaging.image_rows_from_file(str(path))
        assert all(len(row) == ROW_WIDTH_BYTES for row in rows)

    def test_white_image_yields_all_zero_rows(self, tmp_path):
        path = _save_image(tmp_path, "L", (ROW_WIDTH_PX, 2), 255)
        rows = imaging.image_rows_from_file(str(path))
        assert all(row == bytes(ROW_WIDTH_BYTES) for row in rows)

    def test_black_image_yields_all_0xff_rows(self, tmp_path):
        path = _save_image(tmp_path, "L", (ROW_WIDTH_PX, 2), 0)
        rows = imaging.image_rows_from_file(str(path))
        assert all(row == bytes([0xFF] * ROW_WIDTH_BYTES) for row in rows)

    def test_dithered_greyscale_image_does_not_crash_and_has_valid_shape(
        self, tmp_path
    ):
        path = _save_image(tmp_path, "L", (ROW_WIDTH_PX, 20), 128)
        rows = imaging.image_rows_from_file(str(path))
        assert len(rows) == 20
        assert all(len(row) == ROW_WIDTH_BYTES for row in rows)


class TestQr:
    def test_qr_image_is_full_printer_width(self):
        img = imaging.qr_to_image("https://example.com")
        assert img.width == ROW_WIDTH_PX

    def test_qr_image_is_1bit(self):
        assert imaging.qr_to_image("x").mode == "1"

    def test_qr_has_both_ink_and_blank(self):
        img = imaging.qr_to_image("https://example.com/some/path")
        values = {value for _count, value in img.getcolors()}
        assert 0 in values and 255 in values

    def test_qr_rows_are_48_bytes(self):
        rows = imaging.qr_rows("hello")
        assert rows and all(len(r) == ROW_WIDTH_BYTES for r in rows)

    def test_qr_rows_count_matches_image_height(self):
        img = imaging.qr_to_image("hello")
        rows = imaging.qr_rows("hello")
        assert len(rows) == img.height

    def test_qr_preserves_top_quiet_zone(self):
        """A scannable QR needs a white margin; the top rows must be blank,
        or a scanner cannot lock onto the finder pattern."""
        rows = imaging.qr_rows("https://example.com")
        assert rows[0] == bytes(ROW_WIDTH_BYTES)

    def test_different_data_yields_different_output(self):
        assert imaging.qr_rows("AAAA") != imaging.qr_rows("BBBB")


class TestFontSize:
    def test_rendered_text_is_tall_enough_to_read_on_paper(self):
        """Pillow's bitmap font printed ~8px tall, an unreadable speck.

        A single line must be tall enough to be legible on a 384px strip.
        """
        img = imaging.text_to_image("Hola")

        assert img.height >= 24

    def test_font_size_is_configurable(self):
        small = imaging.text_to_image("Hola", font_size=20)
        large = imaging.text_to_image("Hola", font_size=48)

        assert large.height > small.height

    def test_text_covers_a_visible_share_of_the_strip(self):
        """Guards against silently regressing to a near-blank render."""
        rows = imaging.text_rows("Hola")
        ink = sum(bin(byte).count("1") for row in rows for byte in row)

        assert ink > 300


class TestTextRows:
    def test_produces_at_least_one_row(self):
        rows = imaging.text_rows("Hola")
        assert len(rows) >= 1

    def test_every_row_is_48_bytes(self):
        rows = imaging.text_rows("Hola mundo, esto es una prueba de impresion")
        assert all(len(row) == ROW_WIDTH_BYTES for row in rows)

    def test_non_empty_text_prints_at_least_one_dark_pixel(self):
        rows = imaging.text_rows("A")
        assert any(row != bytes(ROW_WIDTH_BYTES) for row in rows)

    def test_empty_text_does_not_crash_and_yields_blank_row(self):
        rows = imaging.text_rows("")
        assert len(rows) >= 1
        assert all(len(row) == ROW_WIDTH_BYTES for row in rows)

    def test_long_text_wraps_into_multiple_rows_than_short_text(self):
        short_rows = imaging.text_rows("Hi")
        long_text = "word " * 200
        long_rows = imaging.text_rows(long_text)
        assert len(long_rows) > len(short_rows)

"""Tests for mx11.preview — the pure preview/stats logic behind the GUI.

The Tkinter shell (mx11.preview_gui) is intentionally NOT imported here: it
needs a display and tkinter, neither of which exists under headless CI. All
the logic worth testing lives in mx11.preview, which touches no GUI at all.
"""
import pytest
from PIL import Image

from mx11 import imaging, preview
from mx11.preview import PrintStats


def _blank_1bit(rows: int) -> Image.Image:
    return Image.new("1", (imaging.PRINTER_WIDTH_PX, rows), color=1)


class TestBuildPreview:
    def test_image_kind_renders_full_width_1bit(self, tmp_path):
        path = tmp_path / "src.png"
        Image.new("L", (imaging.PRINTER_WIDTH_PX, 10), color=0).save(path)

        out = preview.build_preview("image", str(path))
        assert out.mode == "1"
        assert out.width == imaging.PRINTER_WIDTH_PX

    def test_text_kind_renders_full_width_1bit(self):
        out = preview.build_preview("text", "Hola", font_size=24)
        assert out.mode == "1"
        assert out.width == imaging.PRINTER_WIDTH_PX

    def test_qr_kind_renders_full_width_1bit(self):
        out = preview.build_preview("qr", "https://example.com")
        assert out.mode == "1"
        assert out.width == imaging.PRINTER_WIDTH_PX

    def test_unknown_kind_raises(self):
        with pytest.raises(ValueError):
            preview.build_preview("hologram", "x")


class TestComputeStats:
    def test_rows_and_length_math(self):
        stats = preview.compute_stats(_blank_1bit(400), feed_lines=60, energy=0x8000)
        assert stats.content_rows == 400
        assert stats.feed_lines == 60
        assert stats.total_rows == 460
        # ~200 DPI => ~7.874 rows/mm.
        assert stats.content_mm == pytest.approx(400 / (200 / 25.4))
        assert stats.total_mm == pytest.approx(460 / (200 / 25.4))

    def test_exceeds_guard_when_over_threshold(self):
        stats = preview.compute_stats(_blank_1bit(1500), max_rows_warn=1000)
        assert stats.exceeds_long_guard is True

    def test_within_guard_is_false(self):
        stats = preview.compute_stats(_blank_1bit(200), max_rows_warn=1000)
        assert stats.exceeds_long_guard is False

    def test_none_guard_never_exceeds(self):
        stats = preview.compute_stats(_blank_1bit(999999), max_rows_warn=None)
        assert stats.exceeds_long_guard is False


class TestAnnotate:
    def test_appends_feed_strip_below_content(self):
        out = preview.annotate(_blank_1bit(100), feed_lines=40)
        assert out.mode == "RGB"
        assert out.size == (imaging.PRINTER_WIDTH_PX, 140)

    def test_zero_feed_leaves_height_unchanged(self):
        out = preview.annotate(_blank_1bit(100), feed_lines=0)
        assert out.size == (imaging.PRINTER_WIDTH_PX, 100)

    def test_feed_strip_is_grey_and_boundary_is_marked(self):
        content_rows = 20
        out = preview.annotate(_blank_1bit(content_rows), feed_lines=30)
        # A pixel well inside the feed strip is the grey paper colour.
        assert out.getpixel((10, content_rows + 15)) == preview.FEED_REGION_COLOR
        # The boundary row contains the red marker somewhere.
        boundary = [out.getpixel((x, content_rows)) for x in range(out.width)]
        assert preview.BOUNDARY_COLOR in boundary

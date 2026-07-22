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


class TestVisibleSourceFields:
    def test_image_kind_shows_browse_only(self):
        assert preview.visible_source_fields("image") == {"browse"}

    def test_text_kind_shows_content_only(self):
        assert preview.visible_source_fields("text") == {"content"}

    def test_qr_kind_shows_content_only(self):
        assert preview.visible_source_fields("qr") == {"content"}

    def test_unknown_kind_raises(self):
        with pytest.raises(ValueError):
            preview.visible_source_fields("hologram")


class TestSnapScaleValue:
    def test_below_lo_clamps_to_lo(self):
        assert preview.snap_scale_value(-10, 0, 255, 1) == 0

    def test_above_hi_clamps_to_hi(self):
        assert preview.snap_scale_value(300, 0, 255, 1) == 255

    def test_resolution_one_is_passthrough(self):
        assert preview.snap_scale_value(123, 0, 255, 1) == 123

    def test_resolution_one_rounds_fractional_input(self):
        assert preview.snap_scale_value(123.6, 0, 255, 1) == 124

    def test_snaps_down_to_nearer_multiple(self):
        # 100 is closer to 0 than to 256 (the energy slider's resolution).
        assert preview.snap_scale_value(100, 0, 0xFFFF, 256) == 0

    def test_snaps_up_to_nearer_multiple(self):
        # 200 is closer to 256 than to 0.
        assert preview.snap_scale_value(200, 0, 0xFFFF, 256) == 256

    def test_snaps_exact_multiple_unchanged(self):
        assert preview.snap_scale_value(300, 0, 0xFFFF, 256) == 256

    def test_snapped_result_still_clamped_to_hi(self):
        # 65500 rounds up to the next 256-multiple (65536), which overshoots
        # the real hi bound (0xFFFF == 65535) and must be clamped back down.
        assert preview.snap_scale_value(65500, 0, 0xFFFF, 256) == 0xFFFF

    def test_anchors_multiples_at_lo_not_zero(self):
        # lo=100, resolution=50 => valid multiples are 100, 150, 200, ...
        assert preview.snap_scale_value(105, 100, 355, 50) == 100

    def test_exact_bounds_are_stable(self):
        assert preview.snap_scale_value(0, 0, 255, 1) == 0
        assert preview.snap_scale_value(255, 0, 255, 1) == 255

    def test_return_type_is_int(self):
        assert isinstance(preview.snap_scale_value(123.6, 0, 255, 1), int)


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

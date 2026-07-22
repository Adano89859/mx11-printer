"""Pure, GUI-agnostic preview and statistics for an MX11 print.

Given a print source (image path, text, or QR data) and its per-call
parameters, this builds the EXACT 1-bit image the printer would render, plus:

- an annotated display image showing the paper edges and the blank feed strip
  that comes after the content, so margins are visible at a glance;
- human-facing statistics — printed rows, estimated paper length in mm, and
  whether the job trips the long-print guard.

All of this is deliberately kept out of the Tkinter layer (``preview_gui``) so
it stays unit-tested even though a GUI window cannot run under headless CI.
"""
from __future__ import annotations

from dataclasses import dataclass

from PIL import Image, ImageDraw

from mx11 import imaging
from mx11.printer import DEFAULT_ENERGY, DEFAULT_FEED_LINES, DEFAULT_MAX_ROWS_WARN

#: The MX11 prints at ~200 DPI (docs/PROTOCOL.md section 3), so this many dots
#: — and therefore printed rows — fit in one millimetre of paper.
DOTS_PER_MM = 200 / 25.4  # ~7.874

#: Preview sources the GUI can switch between.
PREVIEW_KINDS = ("image", "text", "qr")

#: Light grey for the blank feed strip and a red boundary line, so the tear
#: point between printed content and blank paper is obvious in the preview.
FEED_REGION_COLOR = (230, 230, 230)
BOUNDARY_COLOR = (220, 40, 40)


@dataclass(frozen=True)
class PrintStats:
    """Numbers a user needs to judge a print before spending paper on it."""

    width_px: int
    content_rows: int
    feed_lines: int
    energy: int
    exceeds_long_guard: bool

    @property
    def total_rows(self) -> int:
        return self.content_rows + self.feed_lines

    @property
    def content_mm(self) -> float:
        return self.content_rows / DOTS_PER_MM

    @property
    def total_mm(self) -> float:
        return self.total_rows / DOTS_PER_MM


def build_preview(
    kind: str,
    value: str,
    *,
    dither: bool = True,
    threshold: int = imaging.DEFAULT_THRESHOLD,
    rotate: int = 0,
    font_size: int = imaging.DEFAULT_FONT_SIZE,
) -> Image.Image:
    """Render the exact 1-bit image the printer would produce for ``value``.

    ``kind`` is one of :data:`PREVIEW_KINDS`. Parameters that do not apply to a
    kind (e.g. ``font_size`` for an image) are simply ignored, matching the
    real print API.
    """
    if kind == "image":
        return imaging.load_and_prepare(
            value, dither=dither, threshold=threshold, rotate=rotate
        )
    if kind == "text":
        return imaging.text_to_image(value, font_size=font_size)
    if kind == "qr":
        return imaging.qr_to_image(value)
    raise ValueError(f"unknown preview kind: {kind!r} (expected one of {PREVIEW_KINDS})")


#: Source-card fields that make sense to show for each preview kind: the
#: image "Browse…" picker only applies to ``"image"``, while the free-text
#: "Content" entry drives both ``"text"`` and ``"qr"``.
_SOURCE_FIELDS_BY_KIND = {
    "image": frozenset({"browse"}),
    "text": frozenset({"content"}),
    "qr": frozenset({"content"}),
}


def visible_source_fields(kind: str) -> set[str]:
    """Which Source-card fields apply to ``kind``.

    Used by the GUI to hide fields that do not apply to the selected source
    kind instead of always showing every field regardless of relevance.
    """
    try:
        return set(_SOURCE_FIELDS_BY_KIND[kind])
    except KeyError:
        raise ValueError(
            f"unknown preview kind: {kind!r} (expected one of {PREVIEW_KINDS})"
        ) from None


def snap_scale_value(value: float, lo: int, hi: int, resolution: int = 1) -> int:
    """Clamp ``value`` to ``[lo, hi]`` and round it to the nearest multiple of
    ``resolution`` anchored at ``lo``.

    Reproduces the increment behaviour that ``tk.Scale``'s ``resolution``
    kwarg used to give us for free (energy steps of 256, etc.), now that the
    GUI uses a themed ``ttk.Scale``/``ttkbootstrap.Scale`` instead — neither
    of which supports ``resolution``, so the snapping has to happen in the
    ``command=`` callback.
    """
    clamped = min(max(value, lo), hi)
    if resolution <= 0:
        return round(clamped)
    steps = round((clamped - lo) / resolution)
    snapped = lo + steps * resolution
    return int(min(max(snapped, lo), hi))


def compute_stats(
    image: Image.Image,
    *,
    feed_lines: int = DEFAULT_FEED_LINES,
    energy: int = DEFAULT_ENERGY,
    max_rows_warn: int | None = DEFAULT_MAX_ROWS_WARN,
) -> PrintStats:
    """Derive print statistics from a rendered 1-bit image.

    ``exceeds_long_guard`` mirrors the printer's own guard, which counts the
    printed content rows only (not the blank feed).
    """
    rows = image.height
    exceeds = max_rows_warn is not None and rows > max_rows_warn
    return PrintStats(
        width_px=image.width,
        content_rows=rows,
        feed_lines=feed_lines,
        energy=energy,
        exceeds_long_guard=exceeds,
    )


def annotate(image: Image.Image, *, feed_lines: int = DEFAULT_FEED_LINES) -> Image.Image:
    """Compose an RGB display image: printed content on white, then the blank
    feed strip in light grey, with a red line marking the tear point.

    The full printer width is printable, so there is no side margin to draw;
    the meaningful margin is the blank paper fed AFTER the content, which is
    what the grey strip visualises.
    """
    content = image.convert("RGB")
    feed = max(0, feed_lines)
    canvas = Image.new("RGB", (content.width, content.height + feed), (255, 255, 255))
    canvas.paste(content, (0, 0))
    if feed > 0:
        strip = Image.new("RGB", (content.width, feed), FEED_REGION_COLOR)
        canvas.paste(strip, (0, content.height))
        draw = ImageDraw.Draw(canvas)
        draw.line(
            [(0, content.height), (content.width - 1, content.height)],
            fill=BOUNDARY_COLOR,
            width=1,
        )
    return canvas

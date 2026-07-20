"""Image and text -> printable row conversion.

Pillow only, zero BLE. Every row yielded here is a 48-byte packed line
ready to be sent as the payload of mx11.protocol.CMD_DRAW_BITMAP_LINE.
"""
from typing import Iterable, List

from PIL import Image, ImageDraw, ImageFont

from mx11.protocol import ROW_WIDTH_PX, encode_row

#: Fixed print width shared by every registered cat-printer model (MX11
#: included). See docs/PROTOCOL.md section 4.
PRINTER_WIDTH_PX = ROW_WIDTH_PX

#: Vertical padding (pixels) added between wrapped text lines.
_TEXT_LINE_PADDING = 6

#: Grey level (0-255) at or above which a pixel becomes white when a fixed
#: threshold is used instead of dithering. Only consulted when dither=False.
DEFAULT_THRESHOLD = 128

#: Default text height in pixels. Pillow's built-in bitmap font renders at
#: roughly 8px, which on a 384px-wide thermal strip comes out as an
#: unreadable speck, so a scalable font is loaded instead.
DEFAULT_FONT_SIZE = 28

#: Scalable fonts tried in order. The first that loads wins; if none are
#: available we fall back to Pillow's bitmap font, which still prints, just
#: very small.
_FONT_CANDIDATES = (
    r"C:\Windows\Fonts\arialbd.ttf",
    r"C:\Windows\Fonts\arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
)


def load_font(size: int = DEFAULT_FONT_SIZE):
    """Return a scalable font at ``size`` px, or Pillow's bitmap fallback."""
    for path in _FONT_CANDIDATES:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


#: Clockwise right-angle rotations mapped to Pillow's (counter-clockwise)
#: transpose constants. Transpose is exact and lossless for 90/180/270.
_ROTATIONS = {
    90: Image.Transpose.ROTATE_270,
    180: Image.Transpose.ROTATE_180,
    270: Image.Transpose.ROTATE_90,
}


def _rotate(img: Image.Image, degrees: int) -> Image.Image:
    """Rotate ``img`` clockwise by 0/90/180/270 degrees."""
    if degrees == 0:
        return img
    try:
        return img.transpose(_ROTATIONS[degrees])
    except KeyError:
        raise ValueError(
            f"rotate must be one of 0/90/180/270, got {degrees!r}"
        ) from None


def _binarize(img: Image.Image, *, dither: bool, threshold: int) -> Image.Image:
    """Reduce a greyscale image to 1-bit.

    dither=True applies Pillow's Floyd-Steinberg diffusion (best for photos).
    dither=False applies a hard cut at ``threshold`` (best for game UI/text,
    where diffusion smears sharp edges); pixels >= threshold become white.
    """
    if dither:
        return img.convert("1")
    binary = img.point(lambda p: 255 if p >= threshold else 0)
    return binary.convert("1", dither=Image.Dither.NONE)


def load_and_prepare(
    path: str,
    *,
    dither: bool = True,
    threshold: int = DEFAULT_THRESHOLD,
    rotate: int = 0,
) -> Image.Image:
    """Load an image, optionally rotate, resize to the printer width and
    reduce to 1-bit.

    Rotation (clockwise, right angles only) is applied first so a portrait
    capture can be turned landscape before it is fitted to the strip width.
    Resizing preserves aspect ratio; the result is always exactly
    PRINTER_WIDTH_PX wide. See ``_binarize`` for dither vs threshold.
    """
    img = Image.open(path).convert("L")
    img = _rotate(img, rotate)
    if img.width != PRINTER_WIDTH_PX:
        ratio = PRINTER_WIDTH_PX / img.width
        height = max(1, round(img.height * ratio))
        img = img.resize((PRINTER_WIDTH_PX, height))
    return _binarize(img, dither=dither, threshold=threshold)


def rows_from_image(img: Image.Image) -> Iterable[bytes]:
    """Yield one packed 48-byte row per pixel row of a 1-bit image.

    In Pillow's mode "1", 0 means black. We want to print black dots, so a
    pixel is "set" (bit=1, printed) when its value is 0.
    """
    for y in range(img.height):
        bits = [1 if img.getpixel((x, y)) == 0 else 0 for x in range(img.width)]
        yield encode_row(bits)


def image_rows_from_file(
    path: str,
    *,
    dither: bool = True,
    threshold: int = DEFAULT_THRESHOLD,
    rotate: int = 0,
) -> List[bytes]:
    """Load, prepare and pack an image file into printable rows."""
    return list(
        rows_from_image(
            load_and_prepare(
                path, dither=dither, threshold=threshold, rotate=rotate
            )
        )
    )


def _wrap_text(text: str, font: ImageFont.ImageFont, draw: ImageDraw.ImageDraw,
                max_width: int) -> List[str]:
    """Word-wrap ``text`` so every line fits within ``max_width`` pixels."""
    words = text.split()
    if not words:
        return [""]

    lines: List[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if not current or draw.textlength(candidate, font=font) <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def text_to_image(text: str, font_size: int = DEFAULT_FONT_SIZE) -> Image.Image:
    """Render ``text`` (wrapped to the printer width) onto a 1-bit image."""
    font = load_font(font_size)
    measuring_canvas = Image.new("L", (PRINTER_WIDTH_PX, 1), color=255)
    draw = ImageDraw.Draw(measuring_canvas)

    lines = _wrap_text(text, font, draw, PRINTER_WIDTH_PX)
    line_height = font.getbbox("Agy")[3] + _TEXT_LINE_PADDING
    height = max(1, len(lines) * line_height)

    img = Image.new("L", (PRINTER_WIDTH_PX, height), color=255)
    draw = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        draw.text((0, i * line_height), line, font=font, fill=0)
    return img.convert("1")


def text_rows(text: str, font_size: int = DEFAULT_FONT_SIZE) -> List[bytes]:
    """Render ``text`` and pack it into printable rows."""
    return list(rows_from_image(text_to_image(text, font_size)))


#: Quiet-zone width in modules. Four is the QR spec minimum; without it a
#: scanner cannot separate the code from surrounding ink.
DEFAULT_QR_BORDER = 4


def qr_to_image(data: str) -> Image.Image:
    """Render ``data`` as a QR code on a full-width 1-bit strip image.

    QR codes must NOT go through ``load_and_prepare``: its Floyd-Steinberg
    dithering would scatter the crisp black/white modules into grey noise and
    destroy scannability. Instead the code is generated at one pixel per
    module, scaled up by the largest whole factor that still fits the strip
    (so every module stays a clean rectangle, no fractional-pixel blur), and
    centred on a white canvas — the extra side margin only widens the quiet
    zone, which scanners welcome.
    """
    import qrcode

    qr_image = qrcode.make(
        data, box_size=1, border=DEFAULT_QR_BORDER
    ).get_image().convert("1")

    scale = max(1, PRINTER_WIDTH_PX // qr_image.width)
    scaled = qr_image.resize(
        (qr_image.width * scale, qr_image.height * scale), Image.NEAREST
    )

    # Mode "1": 1 is white, 0 is black.
    canvas = Image.new("1", (PRINTER_WIDTH_PX, scaled.height), color=1)
    x_offset = (PRINTER_WIDTH_PX - scaled.width) // 2
    canvas.paste(scaled, (x_offset, 0))
    return canvas


def qr_rows(data: str) -> List[bytes]:
    """Render ``data`` as a QR code and pack it into printable rows."""
    return list(rows_from_image(qr_to_image(data)))

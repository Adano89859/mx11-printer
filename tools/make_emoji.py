"""Build a realistic print job: a large smiley plus a caption.

Drawn with vector shapes rather than an emoji font on purpose. Colour emoji
fonts render as flat blobs once reduced to 1-bit, whereas solid shapes give
clean, high-contrast edges that a thermal head reproduces well.
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw

# Make the package importable when this script is run directly from tools/.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mx11.imaging import load_font  # noqa: E402

WIDTH = 384
HEIGHT = 300

image = Image.new("L", (WIDTH, HEIGHT), color=255)
draw = ImageDraw.Draw(image)

cx, cy, r = WIDTH // 2, 130, 105
draw.ellipse([(cx - r, cy - r), (cx + r, cy + r)], outline=0, width=8)

eye_dx, eye_dy, eye_r = 40, 35, 13
for sign in (-1, 1):
    draw.ellipse(
        [
            (cx + sign * eye_dx - eye_r, cy - eye_dy - eye_r),
            (cx + sign * eye_dx + eye_r, cy - eye_dy + eye_r),
        ],
        fill=0,
    )

draw.arc([(cx - 60, cy - 30), (cx + 60, cy + 70)], start=20, end=160, fill=0, width=10)

caption = "MX11 OK"
font = load_font(34)
text_width = draw.textlength(caption, font=font)
draw.text(((WIDTH - text_width) / 2, HEIGHT - 60), caption, font=font, fill=0)

image.save("emoji.png")
print(f"wrote emoji.png ({WIDTH}x{HEIGHT})")

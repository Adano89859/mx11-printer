"""Margin check: a full-width bar at the very first and very last row.

The bars sit on row 0 and the final row with no padding, so they are the
strictest possible probe. If either bar is clipped, content is being lost at
that edge; if both survive intact, nothing is being truncated and the only
remaining question is the size of the white gap after the closing bar.
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw

# Make the package importable when this script is run directly from tools/.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mx11.imaging import load_font  # noqa: E402

WIDTH = 384
HEIGHT = 260
BAR_HEIGHT = 16

image = Image.new("L", (WIDTH, HEIGHT), color=255)
draw = ImageDraw.Draw(image)

# Opening bar: occupies row 0 exactly.
draw.rectangle([(0, 0), (WIDTH - 1, BAR_HEIGHT - 1)], fill=0)
# Closing bar: occupies the final row exactly.
draw.rectangle([(0, HEIGHT - BAR_HEIGHT), (WIDTH - 1, HEIGHT - 1)], fill=0)

font = load_font(30)
small = load_font(22)


def centered(text, y, chosen_font):
    width = draw.textlength(text, font=chosen_font)
    draw.text(((WIDTH - width) / 2, y), text, font=chosen_font, fill=0)


centered("INICIO", BAR_HEIGHT + 14, font)
centered("Prueba de margenes", 100, small)
centered(f"{WIDTH} x {HEIGHT} px", 132, small)
centered("FIN", HEIGHT - BAR_HEIGHT - 48, font)

image.save("margins.png")
print(f"wrote margins.png ({WIDTH}x{HEIGHT}, bars {BAR_HEIGHT}px on first and last row)")

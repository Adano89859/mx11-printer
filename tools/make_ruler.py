"""Build a calibration ruler that measures the head-to-tear-bar offset.

The printer emits row 0 first and the last row stays under the thermal head,
so every tick is labelled with its distance IN PRINTED LINES from the end of
the strip. Printing this with zero extra feed and tearing at the exit slot
makes the printer reveal its own offset: whatever number sits at the tear
edge is exactly how many lines a job must feed to clear the slot.
"""
from PIL import Image, ImageDraw, ImageFont

WIDTH = 384
HEIGHT = 420
TICK_EVERY = 20
FONT = ImageFont.truetype(r"C:\Windows\Fonts\arialbd.ttf", 28)

image = Image.new("L", (WIDTH, HEIGHT), color=255)
draw = ImageDraw.Draw(image)

for y in range(0, HEIGHT, TICK_EVERY):
    lines_from_end = HEIGHT - y
    draw.line([(0, y), (110, y)], fill=0, width=3)
    draw.text((122, y - 15), str(lines_from_end), font=FONT, fill=0)

# Solid bar on the very last rows: this is the reference edge, the part that
# stays under the head when the job ends.
draw.rectangle([(0, HEIGHT - 8), (WIDTH - 1, HEIGHT - 1)], fill=0)

image.save("ruler.png")
print(f"wrote ruler.png ({WIDTH}x{HEIGHT}, tick every {TICK_EVERY} lines)")

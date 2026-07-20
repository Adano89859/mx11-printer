"""Print a live sample of every flexible per-call print parameter, so a human
can confirm on paper what the unit tests only assert in bytes.

Prints, in order:
  1. small vs large text          -> font_size
  2. a grey gradient, dithered    -> dither=True  (soft, noisy)
  3. the same gradient, threshold -> dither=False (hard black/white cut)
  4. the same gradient, rotated   -> rotate=90

Usage:  flex_probe.py
"""
import sys
import tempfile
import time
from pathlib import Path

# Make the package importable when run directly from tools/.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image  # noqa: E402

from mx11.imaging import PRINTER_WIDTH_PX  # noqa: E402
from mx11.printer import MX11Printer  # noqa: E402


def make_h_gradient(path: str, width: int, height: int) -> None:
    """Left-to-right black->white gradient: makes dither vs threshold obvious."""
    img = Image.new("L", (width, height))
    for x in range(width):
        level = round(255 * x / (width - 1))
        for y in range(height):
            img.putpixel((x, y), level)
    img.save(path)


def make_v_gradient(path: str, width: int, height: int) -> None:
    """Top-to-bottom gradient. Kept TALL and narrow so that rotating it 90 deg
    and fitting to the 384px strip width stays short (a wide source would
    balloon to ~1800 rows after the width fit)."""
    img = Image.new("L", (width, height))
    for y in range(height):
        level = round(255 * y / (height - 1))
        for x in range(width):
            img.putpixel((x, y), level)
    img.save(path)


tmp = Path(tempfile.gettempdir())
# Full-width, short: dither/threshold demos stay a few dozen rows.
gradient = str(tmp / "mx11_flex_h.png")
make_h_gradient(gradient, PRINTER_WIDTH_PX, 48)
# Tall, narrow: after rotate+width-fit this lands ~100 rows, not ~1800.
rot_source = str(tmp / "mx11_flex_v.png")
make_v_gradient(rot_source, 80, 300)

# A short settle between jobs: the WinRT BLE stack can raise
# E_ILLEGAL_METHOD_CALL when writes are issued back-to-back too fast.
SETTLE_S = 0.4

printer = MX11Printer()
print("connecting...", flush=True)
printer.connect()
try:
    print("1/4  text font_size 18 vs 44", flush=True)
    printer.print_text("texto pequeno (font 18)", font_size=18)
    time.sleep(SETTLE_S)
    printer.print_text("TEXTO GRANDE (font 44)", font_size=44)
    time.sleep(SETTLE_S)

    print("2/4  gradient dither=True", flush=True)
    printer.print_text("== imagen: dither ==", font_size=20)
    time.sleep(SETTLE_S)
    printer.print_image(gradient, dither=True)
    time.sleep(SETTLE_S)

    print("3/4  gradient dither=False threshold=128", flush=True)
    printer.print_text("== imagen: umbral 128 ==", font_size=20)
    time.sleep(SETTLE_S)
    printer.print_image(gradient, dither=False, threshold=128)
    time.sleep(SETTLE_S)

    print("4/4  gradient rotate=90", flush=True)
    printer.print_text("== imagen: rotada 90 ==", font_size=20)
    time.sleep(SETTLE_S)
    printer.print_image(rot_source, rotate=90)
    print("done. Compare the strips against the labels above each one.", flush=True)
finally:
    # Always release the link, even on error, so the printer keeps
    # advertising instead of getting stuck in a half-connected state.
    printer.disconnect()
    printer.close()

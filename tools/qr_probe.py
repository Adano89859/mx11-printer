"""Print one QR code on the real MX11 to confirm it scans on paper.

Unit tests can prove the QR image has the right shape, but only a phone
scanning the printed strip proves the modules survived the thermal head and
the quiet zone is wide enough. Run this, then scan the strip.

Usage:  qr_probe.py [data="https://example.com/mx11"]
"""
import sys
from pathlib import Path

# Make the package importable when run directly from tools/.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mx11.printer import MX11Printer  # noqa: E402

data = sys.argv[1] if len(sys.argv) > 1 else "https://example.com/mx11"

printer = MX11Printer()
print(f"connecting... will encode: {data}", flush=True)
printer.connect()
printer.print_qr(data)
printer.disconnect()
printer.close()
print("printed. Scan the strip and confirm it decodes to the URL above.", flush=True)

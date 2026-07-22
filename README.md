# mx11-printer

**English** · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · [Português](README.pt.md) · [Italiano](README.it.md)

A calibrated, hardware-verified Python library to drive an **ALE-HOP MX11**
mini thermal Bluetooth Low Energy printer directly from code — `print_text`,
`print_image`, and `print_qr` — without the official "Fun Print" app.

The MX11 belongs to the **"cat printer"** family (GB01/GB02/GT01/YT01/MX01/
MX05–MX13 clones) that shares a documented, reverse-engineered BLE protocol.
This library ships a **measured MX11 calibration** and fixes three silent
protocol bugs; see [`docs/PROTOCOL.md`](docs/PROTOCOL.md) for the wire details.

## Requirements

- Python **3.10+**
- A Bluetooth Low Energy adapter on the host
- An ALE-HOP MX11 (or a compatible cat-printer clone)

## Install

Not on PyPI yet. Install from source:

```bash
pip install -e .
```

This pulls the runtime dependencies (`bleak`, `Pillow`, `qrcode`) and exposes
both the `mx11` library and the `mx11` command-line tool.

## Quickstart

```python
from mx11 import MX11Printer

# Connects on enter, always disconnects on exit — even if a print raises.
with MX11Printer() as printer:
    printer.print_text("Hola")
    printer.print_image("captura.png")
    printer.print_qr("https://example.com")
```

By default the printer is found by scanning for a device advertising as
`MX11`. Pass an explicit address to skip the scan:

```python
with MX11Printer(address="AA:BB:CC:DD:EE:FF") as printer:
    printer.print_text("Hola")
```

### Keeping the link alive

For a long-lived session (for example, a game that prints on demand), connect
once and let the background heartbeat hold the BLE link open during idle time
so the printer does not fall asleep between jobs:

```python
with MX11Printer(heartbeat_interval=30) as printer:  # ping every 30s
    ...
```

See [`examples/game_integration.py`](examples/game_integration.py) for the full
pattern, including a hardware-free demo you can run without a printer.

### Per-call tuning

Every print accepts per-call overrides, so a single job can be adjusted without
rebuilding the printer:

```python
printer.print_image("captura.png", rotate=90, dither=False, threshold=128)
printer.print_text("Grande", font_size=44)
printer.print_image("captura.png", feed_lines=60, energy=20000)  # darker, more feed
```

## Command line

```bash
mx11 captura.png                 # print an image
mx11 --text "Hola"               # print text
mx11 --qr "https://example.com"  # print a QR code

# per-call flags
mx11 captura.png --rotate 90 --no-dither --threshold 128
mx11 --text "Grande" --font-size 44
mx11 captura.png --feed 60 --energy 20000
```

Run `mx11 --help` for the full flag list.

## Preview & tuning GUI (optional)

Prefer to tune a print by eye? Launch the optional desktop window:

```bash
mx11-preview
```

Pick an image, text, or QR; adjust threshold, dithering, rotation, font size,
feed and energy with live feedback; see the exact 1-bit result with its blank
feed strip and statistics (rows, approximate paper length, a long-print
warning); export the printable PNG; and print straight to the device. The
interface is available in **English, Spanish, French, German, Portuguese and
Italian**.

Needs `tkinter` (Python standard library; on some Linux distros install the OS
package `python3-tk`). `pip install mx11-printer[gui]` enables a modern
light/dark theme; the GUI works fully without it too.

## Development

```bash
pip install -e ".[dev]"
pytest
```

The test suite runs fully headless against an in-memory fake transport — no
printer or Bluetooth adapter required. Continuous integration runs it across
Python 3.10–3.12.

## License

[MIT](LICENSE).

## Disclaimer

Not affiliated with or endorsed by ALE-HOP. "ALE-HOP" and "MX11" are used only
to identify the hardware this library targets.

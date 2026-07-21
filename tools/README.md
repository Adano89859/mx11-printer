# Calibration and diagnostic tools

Scripts used to calibrate the real MX11 and to isolate protocol bugs. They
are not part of the library and are not covered by the test suite — they
exist so the calibration in `docs/PROTOCOL.md` can be reproduced or redone
on another unit rather than trusted on faith.

Run them from the repository root. They bootstrap their own import path, so
no `PYTHONPATH` setup is needed:

```powershell
& .\.venv\Scripts\python.exe tools\make_ruler.py
& .\.venv\Scripts\python.exe print.py ruler.png
```

Generators write their PNG into the current directory.

## Diagnostics

| Script | What it answers |
| --- | --- |
| `scan_adv.py` | Is the printer advertising, and under which name, address, service UUID and signal strength? Dumps every BLE advertisement in range. |
| `feed_probe.py <lines> <payload_width>` | Does the feed command work at all? Connects, draws NOTHING, sends only a feed. Any paper movement can then only come from the feed itself — this is what proved a one-byte payload is silently ignored. |

## Behavioral proofs (no hardware)

| Script | What it answers |
| --- | --- |
| `context_manager_demo.py` | Does `with MX11Printer(...) as p:` really release the device on exit, even when the body raises? Drives the facade against `FakeTransport` and narrates the connection state at each step, exiting non-zero if any guarantee is violated. No printer needed. |

## Test patterns

| Script | Generates | Used to judge |
| --- | --- | --- |
| `make_ruler.py` | `ruler.png` | Head-to-tear-bar offset. Print with `feed_lines=0`; the number left at the exit slot is the offset. See the warning in `docs/PROTOCOL.md` — a number you can READ has already cleared the slot, so it overestimates. |
| `make_margins.py` | `margins.png` | Margins. Full-width bars on the exact first and last rows, so any clipping at either edge is immediately visible. |
| `make_band.py` | `band.png` | Burn intensity. A solid black block: the least ambiguous darkness probe there is. |
| `make_emoji.py` | `emoji.png` | A realistic job — large shapes plus a caption. |

## Why the shapes are drawn, not typed

`make_emoji.py` draws with vector primitives instead of an emoji font on
purpose. Colour emoji fonts collapse into a featureless blob once reduced to
1-bit, while solid shapes with thick outlines give the high-contrast edges a
thermal head reproduces well. The same rule applies to game screenshots:
subtle gradients disappear, contrast survives.

# Changelog

All notable changes to this project are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - Unreleased

First working release: a calibrated, hardware-verified Python driver for the
ALE-HOP MX11 thermal BLE printer (cat-printer family).

### Added

- Core printer API with an async core (`AsyncMX11Printer`) and a synchronous
  facade (`MX11Printer`): `print_text`, `print_image`, and `print_qr`.
- Idle keep-alive: a background heartbeat holds the BLE link open during idle
  play so the printer does not fall asleep between jobs (`heartbeat_interval`).
- `connect()` retry on transient failures (device not found / connection
  timeout), with a configurable attempt count and delay.
- Per-call print parameters, so a single job can be tuned without a rebuild:
  - `dither` / `threshold` for `print_image`;
  - clockwise `rotate` (0/90/180/270) for `print_image`;
  - `feed_lines` and `energy` overrides on every print method;
  - `font_size` for `print_text`.
- Context manager on `MX11Printer` (`with MX11Printer() as p:`): connects on
  enter and always disconnects on exit, even when the body raises.
- Packaging: the project is pip-installable (`pyproject.toml`), exports its
  public API from the package root (`from mx11 import MX11Printer`), and ships
  type hints (`py.typed`).
- `mx11` console command exposing per-call flags: `--text`, `--qr`, `--rotate`,
  `--font-size`, `--threshold`, `--no-dither`, `--feed`, `--energy`. The
  repo-root `print.py` remains as a backward-compatible shim.
- `examples/game_integration.py`: the core use case (connect once, keep-alive
  on, print each screenshot) with a hardware-free demo runnable without a
  printer.
- Continuous integration: GitHub Actions runs the test suite on push and pull
  request across Python 3.10-3.12 (plus Windows on 3.12).

### Documentation

- `docs/PROTOCOL.md`: the reverse-engineered MX11 wire protocol, the three
  silent-protocol bugs it fixes (2-byte feed payload, the `0xbe` energy latch,
  and the speed byte sent twice), and the measured print calibration.

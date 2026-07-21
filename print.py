#!/usr/bin/env python
"""Backward-compatible shim for the MX11 CLI.

The real implementation now lives in ``mx11.cli`` so it can ship as the ``mx11``
console script. This shim keeps ``python print.py ...`` working.

Usage:
    python print.py imagen.png
    python print.py --text "Hola"
"""
from mx11.cli import main

if __name__ == "__main__":
    raise SystemExit(main())

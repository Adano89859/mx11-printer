"""MX11 thermal BLE printer library.

Ports and adapters layout:
- ``protocol``  — pure wire-format encoding, zero I/O.
- ``imaging``   — image/text -> printable rows, Pillow only.
- ``transport`` — BLE transport port + Bleak and Fake adapters.
- ``printer``   — orchestration (async core + sync facade).
- ``errors``    — exception hierarchy.
"""

from .errors import (
    AlreadyConnectedError,
    CharacteristicNotFoundError,
    ConnectionTimeoutError,
    LongPrintWarning,
    MX11Error,
    NotConnectedError,
    PrinterNotFoundError,
)
from .printer import AsyncMX11Printer, MX11Printer

__version__ = "0.1.0"

__all__ = [
    "MX11Printer",
    "AsyncMX11Printer",
    "MX11Error",
    "PrinterNotFoundError",
    "ConnectionTimeoutError",
    "CharacteristicNotFoundError",
    "AlreadyConnectedError",
    "NotConnectedError",
    "LongPrintWarning",
    "__version__",
]

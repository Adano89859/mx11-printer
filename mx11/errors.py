"""Exception hierarchy for the MX11 printer library.

These map to the real failure modes documented in the project brief:
device not found during a scan, a connection that never completes, a
missing GATT characteristic, and a duplicate connect() call.
"""


class MX11Error(Exception):
    """Base class for every exception raised by this library."""


class PrinterNotFoundError(MX11Error):
    """No matching BLE device was found while scanning."""


class ConnectionTimeoutError(MX11Error):
    """The BLE connection attempt did not complete within the timeout."""


class CharacteristicNotFoundError(MX11Error):
    """A required GATT characteristic is missing on the connected device."""


class AlreadyConnectedError(MX11Error):
    """connect() was called while the printer was already connected."""


class NotConnectedError(MX11Error):
    """An operation requiring an active connection was attempted while closed."""


class LongPrintWarning(UserWarning):
    """A print job is unusually long (likely a wide image rotated 90 degrees).

    Not an error: the print still proceeds. It exists so a runaway job — the
    classic case being a wide, short image rotated to portrait, which balloons
    to thousands of rows — does not silently unspool a strip of paper.
    """

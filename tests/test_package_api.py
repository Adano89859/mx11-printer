"""Guards the public import surface of the ``mx11`` package.

Consumers (the game, any third party) must be able to do
``from mx11 import MX11Printer`` after a plain ``pip install``. These tests
pin that contract so a future refactor cannot silently break it.
"""
import mx11


def test_version_is_exposed():
    assert isinstance(mx11.__version__, str)
    assert mx11.__version__.count(".") >= 2  # semver-ish: major.minor.patch


def test_printer_classes_are_importable_from_root():
    from mx11 import AsyncMX11Printer, MX11Printer

    assert MX11Printer is mx11.MX11Printer
    assert AsyncMX11Printer is mx11.AsyncMX11Printer


def test_full_error_hierarchy_is_importable_from_root():
    from mx11 import (
        AlreadyConnectedError,
        CharacteristicNotFoundError,
        ConnectionTimeoutError,
        MX11Error,
        NotConnectedError,
        PrinterNotFoundError,
    )

    for exc in (
        PrinterNotFoundError,
        ConnectionTimeoutError,
        CharacteristicNotFoundError,
        AlreadyConnectedError,
        NotConnectedError,
    ):
        assert issubclass(exc, MX11Error)


def test_all_names_resolve():
    for name in mx11.__all__:
        assert hasattr(mx11, name), f"__all__ lists {name!r} but it is not exported"

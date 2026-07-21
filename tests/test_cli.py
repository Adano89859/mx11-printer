"""Tests for the mx11.cli entry point (also reachable via the print.py shim).

MX11Printer is monkeypatched with a recording fake so these tests never
touch BLE or asyncio event loops.
"""
import pytest

import mx11.cli as cli
from mx11 import errors


class FakePrinter:
    """Records calls made by the CLI; used in place of MX11Printer."""

    instances = []

    def __init__(self, address=None):
        self.address = address
        self.calls = []
        FakePrinter.instances.append(self)

    def connect(self):
        self.calls.append(("connect",))

    def print_text(self, text):
        self.calls.append(("print_text", text))

    def print_image(self, path):
        self.calls.append(("print_image", path))

    def disconnect(self):
        self.calls.append(("disconnect",))

    def close(self):
        self.calls.append(("close",))


class FailingPrinter(FakePrinter):
    def connect(self):
        super().connect()
        raise errors.PrinterNotFoundError("no device found")


@pytest.fixture(autouse=True)
def _reset_fake_printer_instances():
    FakePrinter.instances = []
    yield
    FakePrinter.instances = []


class TestArgumentValidation:
    def test_requires_image_or_text(self, monkeypatch, capsys):
        monkeypatch.setattr(cli, "MX11Printer", FakePrinter)
        with pytest.raises(SystemExit):
            cli.main([])

    def test_image_positional_triggers_print_image(self, monkeypatch, tmp_path):
        monkeypatch.setattr(cli, "MX11Printer", FakePrinter)
        image_path = tmp_path / "foo.png"
        exit_code = cli.main([str(image_path)])

        assert exit_code == 0
        printer = FakePrinter.instances[0]
        assert ("connect",) in printer.calls
        assert ("print_image", str(image_path)) in printer.calls
        assert ("disconnect",) in printer.calls
        assert ("close",) in printer.calls

    def test_text_flag_triggers_print_text(self, monkeypatch):
        monkeypatch.setattr(cli, "MX11Printer", FakePrinter)
        exit_code = cli.main(["--text", "Hola"])

        assert exit_code == 0
        printer = FakePrinter.instances[0]
        assert ("print_text", "Hola") in printer.calls


class TestErrorHandling:
    def test_printer_error_returns_nonzero_and_prints_spanish_message(
        self, monkeypatch, capsys
    ):
        monkeypatch.setattr(cli, "MX11Printer", FailingPrinter)
        exit_code = cli.main(["--text", "Hola"])

        assert exit_code == 1
        captured = capsys.readouterr()
        assert "Error" in captured.err

    def test_disconnect_and_close_still_called_after_error(self, monkeypatch):
        monkeypatch.setattr(cli, "MX11Printer", FailingPrinter)
        cli.main(["--text", "Hola"])

        printer = FakePrinter.instances[0]
        assert ("disconnect",) in printer.calls
        assert ("close",) in printer.calls


class TestBackwardCompatShim:
    def test_print_shim_reexports_cli_main(self):
        import print as shim

        assert shim.main is cli.main

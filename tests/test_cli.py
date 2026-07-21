"""Tests for the mx11.cli entry point (also reachable via the print.py shim).

MX11Printer is monkeypatched with a recording fake so these tests never
touch BLE or asyncio event loops.
"""
import pytest

import mx11.cli as cli
from mx11 import errors


class FakePrinter:
    """Records calls made by the CLI; used in place of MX11Printer.

    Print calls are recorded as ``(name, arg, kwargs)`` so tests can assert
    the per-call parameters the CLI forwards, not just that a print happened.
    """

    instances = []

    def __init__(self, address=None):
        self.address = address
        self.calls = []
        FakePrinter.instances.append(self)

    def connect(self):
        self.calls.append(("connect",))

    def print_text(self, text, **kwargs):
        self.calls.append(("print_text", text, kwargs))

    def print_image(self, path, **kwargs):
        self.calls.append(("print_image", path, kwargs))

    def print_qr(self, data, **kwargs):
        self.calls.append(("print_qr", data, kwargs))

    def disconnect(self):
        self.calls.append(("disconnect",))

    def close(self):
        self.calls.append(("close",))

    def call_named(self, name):
        """Return the first recorded call with this name, or None."""
        for recorded in self.calls:
            if recorded[0] == name:
                return recorded
        return None


class FailingPrinter(FakePrinter):
    def connect(self):
        super().connect()
        raise errors.PrinterNotFoundError("no device found")


@pytest.fixture(autouse=True)
def _reset_fake_printer_instances():
    FakePrinter.instances = []
    yield
    FakePrinter.instances = []


@pytest.fixture
def fake_printer(monkeypatch):
    monkeypatch.setattr(cli, "MX11Printer", FakePrinter)
    return FakePrinter


class TestArgumentValidation:
    def test_requires_a_source(self, fake_printer):
        with pytest.raises(SystemExit):
            cli.main([])

    def test_rejects_more_than_one_source(self, fake_printer, tmp_path):
        image_path = tmp_path / "foo.png"
        with pytest.raises(SystemExit):
            cli.main([str(image_path), "--text", "Hola"])

    def test_image_positional_triggers_print_image(self, fake_printer, tmp_path):
        image_path = tmp_path / "foo.png"
        exit_code = cli.main([str(image_path)])

        assert exit_code == 0
        printer = FakePrinter.instances[0]
        assert ("connect",) in printer.calls
        assert printer.call_named("print_image")[1] == str(image_path)
        assert ("disconnect",) in printer.calls
        assert ("close",) in printer.calls

    def test_text_flag_triggers_print_text(self, fake_printer):
        exit_code = cli.main(["--text", "Hola"])

        assert exit_code == 0
        printer = FakePrinter.instances[0]
        assert printer.call_named("print_text")[1] == "Hola"

    def test_qr_flag_triggers_print_qr(self, fake_printer):
        exit_code = cli.main(["--qr", "https://example.com"])

        assert exit_code == 0
        printer = FakePrinter.instances[0]
        assert printer.call_named("print_qr")[1] == "https://example.com"


class TestPerCallFlags:
    """The CLI forwards per-call print parameters to the library so a user can
    tune a single job without editing code."""

    def test_font_size_flows_to_print_text(self, fake_printer):
        cli.main(["--text", "Hola", "--font-size", "18"])
        kwargs = FakePrinter.instances[0].call_named("print_text")[2]
        assert kwargs["font_size"] == 18

    def test_image_dithers_by_default(self, fake_printer, tmp_path):
        cli.main([str(tmp_path / "foo.png")])
        kwargs = FakePrinter.instances[0].call_named("print_image")[2]
        assert kwargs["dither"] is True

    def test_no_dither_disables_dithering(self, fake_printer, tmp_path):
        cli.main([str(tmp_path / "foo.png"), "--no-dither", "--threshold", "100"])
        kwargs = FakePrinter.instances[0].call_named("print_image")[2]
        assert kwargs["dither"] is False
        assert kwargs["threshold"] == 100

    def test_rotate_flows_to_print_image(self, fake_printer, tmp_path):
        cli.main([str(tmp_path / "foo.png"), "--rotate", "90"])
        kwargs = FakePrinter.instances[0].call_named("print_image")[2]
        assert kwargs["rotate"] == 90

    def test_rotate_rejects_invalid_angle(self, fake_printer, tmp_path):
        with pytest.raises(SystemExit):
            cli.main([str(tmp_path / "foo.png"), "--rotate", "45"])

    def test_feed_and_energy_flow_to_any_mode(self, fake_printer):
        cli.main(["--text", "Hola", "--feed", "60", "--energy", "20000"])
        kwargs = FakePrinter.instances[0].call_named("print_text")[2]
        assert kwargs["feed_lines"] == 60
        assert kwargs["energy"] == 20000

    def test_defaults_do_not_force_optional_overrides(self, fake_printer):
        """With no override flags, feed/energy must NOT be forced, so the
        library's own defaults stay in effect."""
        cli.main(["--text", "Hola"])
        kwargs = FakePrinter.instances[0].call_named("print_text")[2]
        assert "feed_lines" not in kwargs
        assert "energy" not in kwargs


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

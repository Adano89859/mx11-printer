"""Tests for the mx11.cli entry point (also reachable via the print.py shim).

MX11Printer is monkeypatched with a recording fake so these tests never
touch BLE or asyncio event loops.
"""
import pytest

import mx11.cli as cli
from mx11 import errors, i18n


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


@pytest.fixture(autouse=True)
def _clear_mx11_lang_env(monkeypatch):
    """Keep MX11_LANG out of the environment unless a test sets it explicitly."""
    monkeypatch.delenv("MX11_LANG", raising=False)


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
    def test_printer_error_returns_nonzero_and_prints_error_message(
        self, monkeypatch, capsys
    ):
        monkeypatch.setattr(cli, "MX11Printer", FailingPrinter)
        exit_code = cli.main(["--text", "Hola"])

        assert exit_code == 1
        captured = capsys.readouterr()
        assert "error" in captured.err.lower()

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


class TestLanguageResolution:
    """Language precedence: explicit --lang flag > MX11_LANG env var > default."""

    def test_default_language_is_english(self, fake_printer, monkeypatch, capsys):
        monkeypatch.delenv("MX11_LANG", raising=False)
        cli.main(["--text", "Hola"])
        captured = capsys.readouterr()
        assert i18n.translate("cli_done", "en") in captured.out
        assert cli._resolve_language([]) == i18n.DEFAULT_LANGUAGE

    def test_env_var_selects_language(self, fake_printer, monkeypatch):
        monkeypatch.setenv("MX11_LANG", "es")
        assert cli._resolve_language([]) == "es"

    def test_explicit_flag_beats_env_var(self, fake_printer, monkeypatch):
        monkeypatch.setenv("MX11_LANG", "es")
        assert cli._resolve_language(["--lang", "fr"]) == "fr"

    def test_explicit_flag_equals_form_beats_env_var(self, fake_printer, monkeypatch):
        monkeypatch.setenv("MX11_LANG", "es")
        assert cli._resolve_language(["--lang=de"]) == "de"

    def test_unknown_explicit_flag_falls_back_to_default(self, fake_printer):
        assert cli._resolve_language(["--lang", "xx"]) == i18n.DEFAULT_LANGUAGE

    def test_unknown_env_var_falls_back_to_default(self, fake_printer, monkeypatch):
        monkeypatch.setenv("MX11_LANG", "xx")
        assert cli._resolve_language([]) == i18n.DEFAULT_LANGUAGE

    def test_repeated_lang_flag_resolves_to_the_last_occurrence(self, fake_printer):
        """argparse's store action keeps the LAST --lang; the pre-scan used for
        building the localized parser/help must agree with that, not the first."""
        assert cli._resolve_language(["--lang", "es", "--lang", "de"]) == "de"

    def test_repeated_lang_flag_renders_messages_in_the_last_language(
        self, fake_printer, capsys
    ):
        cli.main(["--text", "x", "--lang", "es", "--lang", "de"])
        captured = capsys.readouterr()
        assert i18n.translate("cli_done", "de") in captured.out

    def test_lang_argument_is_registered_on_the_parser(self, fake_printer):
        cli.main(["--text", "Hola", "--lang", "es"])
        # Must not raise SystemExit for an unrecognized argument.

    def test_help_text_is_rendered_in_the_requested_language(self, fake_printer):
        parser = cli._build_parser("es")
        help_text = parser.format_help()
        assert i18n.translate("cli_arg_text", "es") in help_text

    def test_success_message_is_localized(self, fake_printer, capsys):
        cli.main(["--text", "Hola", "--lang", "fr"])
        captured = capsys.readouterr()
        assert i18n.translate("cli_done", "fr") in captured.out

    def test_error_message_is_localized(self, monkeypatch, capsys):
        monkeypatch.setattr(cli, "MX11Printer", FailingPrinter)
        cli.main(["--text", "Hola", "--lang", "de", "--"])
        captured = capsys.readouterr()
        prefix = i18n.translate("cli_error", "de").split("{error}")[0]
        assert prefix in captured.err

    def test_multi_source_error_is_localized(self, fake_printer, tmp_path, capsys):
        image_path = tmp_path / "foo.png"
        with pytest.raises(SystemExit):
            cli.main([str(image_path), "--text", "Hola", "--lang", "it"])
        captured = capsys.readouterr()
        assert i18n.translate("cli_error_one_source", "it") in captured.err

    def test_abbreviated_lang_flag_is_rejected(self, fake_printer):
        """allow_abbrev=True would let argparse accept --lan/--la, but the
        manual _resolve_language pre-scan does not recognize abbreviations, so
        the parser must reject them too instead of silently falling back to
        English messages while argparse accepts the abbreviated flag."""
        with pytest.raises(SystemExit) as exc_info:
            cli.main(["--text", "Hola", "--lan", "es"])
        assert exc_info.value.code == 2


class TestCliKeyParity:
    def test_all_cli_keys_defined_in_every_language(self):
        english_keys = {
            key for key in i18n.TRANSLATIONS["en"] if key.startswith("cli_")
        }
        assert english_keys, "expected at least one cli_ key in the catalog"
        for lang in i18n.LANGUAGES:
            lang_cli_keys = {
                key for key in i18n.TRANSLATIONS[lang] if key.startswith("cli_")
            }
            assert lang_cli_keys == english_keys, f"{lang} cli_ keys differ from English"


class TestCliTemplateFormatting:
    """cli_error and cli_done are the only cli_* templates with a placeholder
    ({error}); every language must format them cleanly with the named args
    the CLI actually passes, not just en/de."""

    @pytest.mark.parametrize("lang", sorted(i18n.LANGUAGES))
    def test_cli_templates_format_cleanly_in_every_language(self, lang):
        catalog = i18n.TRANSLATIONS[lang]
        placeholder_keys = [
            key
            for key in catalog
            if key.startswith("cli_") and "{" in catalog[key]
        ]
        assert placeholder_keys, "expected at least one cli_ template with a placeholder"
        for key in placeholder_keys:
            formatted = i18n.translate(key, lang).format(error="boom")
            assert "boom" in formatted

    def test_error_path_end_to_end_in_a_non_de_en_locale(self, monkeypatch, capsys):
        monkeypatch.setattr(cli, "MX11Printer", FailingPrinter)
        exit_code = cli.main(["--text", "Hola", "--lang", "fr"])

        assert exit_code == 1
        captured = capsys.readouterr()
        prefix = i18n.translate("cli_error", "fr").split("{error}")[0]
        assert prefix in captured.err

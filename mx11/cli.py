"""Command-line entry point for the MX11 thermal BLE printer library.

Installed as the ``mx11`` console script (see pyproject) and also runnable via
the thin ``print.py`` shim at the repo root:

    mx11 imagen.png
    mx11 --text "Hola"
    python print.py imagen.png

The CLI language can be set with ``--lang``, the ``MX11_LANG`` environment
variable, or falls back to English (see :func:`_resolve_language`).
"""
import argparse
import os
import sys

from . import errors, i18n
from .printer import MX11Printer


def _resolve_language(argv) -> str:
    """Resolve the CLI language before the parser is built.

    Precedence: an explicit ``--lang``/``--lang=XX`` in ``argv`` beats the
    ``MX11_LANG`` environment variable, which beats :data:`i18n.DEFAULT_LANGUAGE`.
    Unknown or unsupported codes fall back to the default silently. This is a
    manual pre-scan (not argparse) because argparse's own help text must
    already be built in the resolved language.

    If ``--lang`` is repeated, argparse's ``store`` action keeps the LAST
    occurrence, so this pre-scan must agree: it keeps scanning to the end of
    ``argv`` and returns the candidate from the last match, not the first.
    """
    argv = list(sys.argv[1:] if argv is None else argv)
    candidate = None
    for index, token in enumerate(argv):
        if token == "--lang" and index + 1 < len(argv):
            candidate = argv[index + 1]
        elif token.startswith("--lang="):
            candidate = token.split("=", 1)[1]

    if candidate is not None:
        return candidate if candidate in i18n.LANGUAGES else i18n.DEFAULT_LANGUAGE

    env_lang = os.environ.get("MX11_LANG")
    if env_lang:
        return env_lang if env_lang in i18n.LANGUAGES else i18n.DEFAULT_LANGUAGE

    return i18n.DEFAULT_LANGUAGE


def _build_parser(lang: str) -> argparse.ArgumentParser:
    def _(key: str) -> str:
        return i18n.translate(key, lang)

    # allow_abbrev=False: an abbreviated flag like --lan would still reach
    # argparse but escape the manual _resolve_language pre-scan above, so
    # messages/help would silently fall back to English while argparse
    # accepted the abbreviation. Rejecting abbreviations keeps both paths
    # consistent.
    parser = argparse.ArgumentParser(
        description=_("cli_description"), allow_abbrev=False
    )
    parser.add_argument("image", nargs="?", help=_("cli_arg_image"))
    parser.add_argument("--text", help=_("cli_arg_text"))
    parser.add_argument("--qr", help=_("cli_arg_qr"))
    parser.add_argument("--address", help=_("cli_arg_address"))

    parser.add_argument("--font-size", type=int, help=_("cli_arg_font_size"))
    parser.add_argument(
        "--rotate",
        type=int,
        choices=[0, 90, 180, 270],
        help=_("cli_arg_rotate"),
    )
    parser.add_argument("--threshold", type=int, help=_("cli_arg_threshold"))
    parser.add_argument(
        "--no-dither",
        action="store_true",
        help=_("cli_arg_no_dither"),
    )
    parser.add_argument(
        "--feed",
        type=int,
        dest="feed_lines",
        help=_("cli_arg_feed"),
    )
    parser.add_argument("--energy", type=int, help=_("cli_arg_energy"))
    parser.add_argument(
        "--lang",
        choices=sorted(i18n.LANGUAGES),
        help=_("cli_arg_lang"),
    )
    return parser


def main(argv=None) -> int:
    lang = _resolve_language(argv)
    parser = _build_parser(lang)
    args = parser.parse_args(argv)

    sources = [bool(args.image), bool(args.text), bool(args.qr)]
    if sum(sources) != 1:
        parser.error(i18n.translate("cli_error_one_source", lang))

    # Only forward overrides the user actually set, so the library's own
    # defaults stay in effect otherwise.
    common = {}
    if args.feed_lines is not None:
        common["feed_lines"] = args.feed_lines
    if args.energy is not None:
        common["energy"] = args.energy

    printer = MX11Printer(address=args.address)
    try:
        printer.connect()
        if args.text:
            text_kwargs = dict(common)
            if args.font_size is not None:
                text_kwargs["font_size"] = args.font_size
            printer.print_text(args.text, **text_kwargs)
        elif args.qr:
            printer.print_qr(args.qr, **common)
        else:
            image_kwargs = dict(common)
            image_kwargs["dither"] = not args.no_dither
            if args.threshold is not None:
                image_kwargs["threshold"] = args.threshold
            if args.rotate is not None:
                image_kwargs["rotate"] = args.rotate
            printer.print_image(args.image, **image_kwargs)
        print(i18n.translate("cli_done", lang))
        return 0
    except errors.MX11Error as exc:
        print(i18n.translate("cli_error", lang).format(error=exc), file=sys.stderr)
        return 1
    finally:
        printer.disconnect()
        printer.close()


if __name__ == "__main__":
    raise SystemExit(main())

"""Command-line entry point for the MX11 thermal BLE printer library.

Installed as the ``mx11`` console script (see pyproject) and also runnable via
the thin ``print.py`` shim at the repo root:

    mx11 imagen.png
    mx11 --text "Hola"
    python print.py imagen.png
"""
import argparse
import sys

from . import errors
from .printer import MX11Printer


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Imprime una imagen, un texto o un codigo QR en la impresora MX11."
    )
    parser.add_argument("image", nargs="?", help="Ruta de la imagen a imprimir.")
    parser.add_argument("--text", help="Texto a imprimir en lugar de una imagen.")
    parser.add_argument("--qr", help="Datos para imprimir como codigo QR.")
    parser.add_argument(
        "--address", help="Direccion BLE de la impresora (opcional)."
    )

    parser.add_argument(
        "--font-size", type=int, help="Tamano de fuente para --text (px)."
    )
    parser.add_argument(
        "--rotate",
        type=int,
        choices=[0, 90, 180, 270],
        help="Rotacion horaria de la imagen en grados.",
    )
    parser.add_argument(
        "--threshold",
        type=int,
        help="Umbral 0-255 al imprimir sin tramado (--no-dither).",
    )
    parser.add_argument(
        "--no-dither",
        action="store_true",
        help="Desactiva el tramado (corte duro blanco/negro) en la imagen.",
    )
    parser.add_argument(
        "--feed",
        type=int,
        dest="feed_lines",
        help="Lineas de avance de papel al final del trabajo.",
    )
    parser.add_argument(
        "--energy", type=int, help="Energia de quemado (mas alto = mas oscuro)."
    )
    return parser


def main(argv=None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    sources = [bool(args.image), bool(args.text), bool(args.qr)]
    if sum(sources) != 1:
        parser.error("Debes indicar exactamente una fuente: una imagen, --text o --qr.")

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
        print("Impresion completada.")
        return 0
    except errors.MX11Error as exc:
        print(f"Error de impresion: {exc}", file=sys.stderr)
        return 1
    finally:
        printer.disconnect()
        printer.close()


if __name__ == "__main__":
    raise SystemExit(main())

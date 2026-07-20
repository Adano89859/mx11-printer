#!/usr/bin/env python
"""Command-line entry point for the MX11 thermal BLE printer library.

Usage:
    python print.py imagen.png
    python print.py --text "Hola"
"""
import argparse
import sys

from mx11 import errors
from mx11.printer import MX11Printer


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Imprime una imagen o un texto en la impresora MX11."
    )
    parser.add_argument("image", nargs="?", help="Ruta de la imagen a imprimir.")
    parser.add_argument("--text", help="Texto a imprimir en lugar de una imagen.")
    parser.add_argument(
        "--address", help="Direccion BLE de la impresora (opcional)."
    )
    args = parser.parse_args(argv)

    if not args.image and not args.text:
        parser.error("Debes indicar una imagen o --text.")

    printer = MX11Printer(address=args.address)
    try:
        printer.connect()
        if args.text:
            printer.print_text(args.text)
        else:
            printer.print_image(args.image)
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

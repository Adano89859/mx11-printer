"""Print an in-game screenshot on the ALE-HOP MX11 — the project's core use case.

The pattern that matters for a game:

  1. Connect ONCE at game start. Opening a BLE link takes seconds; you never
     want that on the hot path of a capture.
  2. Keep the link alive while the player is idle. ``heartbeat_interval=30``
     sends a harmless status ping every 30s so the printer does not fall
     asleep between captures. Without it, the first print after a long idle
     stretch would have to reconnect.
  3. Use the printer as a context manager so a crash mid-session still
     disconnects cleanly (no half-connected device left behind).

Real usage is the ``play_session`` function below. Running this file directly
executes a HARDWARE-FREE demo against the in-memory FakeTransport, so you can
see the flow without a printer:

    python examples/game_integration.py
"""
from __future__ import annotations

from typing import Iterable

from mx11 import MX11Printer


def print_screenshot(printer: MX11Printer, image_path: str) -> None:
    """Print one capture. Called from the game's screenshot event handler.

    ``rotate``/``dither`` are per-call, so a landscape capture can be rotated
    for the narrow 384px paper without touching the shared connection.
    """
    printer.print_image(image_path, dither=True, rotate=0, feed_lines=40)


def play_session(capture_events: Iterable[str], *, address: str | None = None) -> None:
    """Connect once, then print each capture as the game emits it.

    ``capture_events`` is whatever your game yields when the player takes a
    screenshot — here, a sequence of image paths.
    """
    # heartbeat_interval keeps the BLE link warm during idle play.
    with MX11Printer(address=address, heartbeat_interval=30) as printer:
        for image_path in capture_events:
            print_screenshot(printer, image_path)
    # Exiting the `with` block disconnects, even if a print raised.


# --------------------------------------------------------------------------- #
# Hardware-free demo. This is NOT how the game wires it up (the game uses the
# real BleakTransport via `MX11Printer(address=...)` above); it exists so this
# file runs and proves the flow end to end without a physical printer.
# --------------------------------------------------------------------------- #
def _demo() -> int:
    import tempfile
    from pathlib import Path

    from PIL import Image

    from mx11.imaging import PRINTER_WIDTH_PX
    from mx11.transport import FakeTransport

    # A couple of throwaway "screenshots" the fake game will emit.
    tmp = Path(tempfile.mkdtemp(prefix="mx11_demo_"))
    captures = []
    for index, shade in enumerate((0, 128)):
        path = tmp / f"capture_{index}.png"
        Image.new("L", (PRINTER_WIDTH_PX, 24), color=shade).save(path)
        captures.append(str(path))

    transport = FakeTransport()
    print("Game starts -> connecting once (keep-alive on)...")
    with MX11Printer(transport=transport, heartbeat_interval=30, chunk_delay=0) as printer:
        print(f"  connected: transport.connected = {transport.connected}")
        for image_path in captures:
            print(f"  player captured {Path(image_path).name} -> printing")
            print_screenshot(printer, image_path)

    frames = len(transport.written)
    print(f"Session ended -> disconnected: transport.connected = {transport.connected}")
    print(f"Total BLE frames sent across the session: {frames}")

    ok = transport.connected is False and frames > 0
    print("\nDEMO RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(_demo())

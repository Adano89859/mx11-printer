"""Live keep-alive verification against the real MX11.

Prints a marker, holds the connection idle for longer than the printer's
sleep window, then prints a second marker. If both strips come out and the
second one prints without a wake stall, the idle heartbeat kept the printer
awake. Beats observed during the idle window are logged and counted.

Usage:  keepalive_probe.py [idle_seconds=240] [heartbeat_interval=30]
"""
import sys
import time
from pathlib import Path

# Make the package importable when run directly from tools/.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mx11 import protocol  # noqa: E402
from mx11.printer import MX11Printer  # noqa: E402
from mx11.transport import BleakTransport  # noqa: E402

HEARTBEAT_FRAME = protocol.make_command(protocol.CMD_GET_DEVICE_STATE, bytes([0x00]))


class LoggingBleakTransport(BleakTransport):
    """Real transport that counts heartbeat frames sent while idle."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.idle = False
        self.idle_beats = 0

    async def write(self, data: bytes) -> None:
        if self.idle and bytes(data) == HEARTBEAT_FRAME:
            self.idle_beats += 1
            print(
                f"  [{time.strftime('%H:%M:%S')}] beat #{self.idle_beats}",
                flush=True,
            )
        await super().write(data)


idle_seconds = int(sys.argv[1]) if len(sys.argv) > 1 else 240
interval = float(sys.argv[2]) if len(sys.argv) > 2 else 30.0

transport = LoggingBleakTransport()
printer = MX11Printer(transport=transport, heartbeat_interval=interval)

print(f"[{time.strftime('%H:%M:%S')}] connecting...", flush=True)
printer.connect()

print(f"[{time.strftime('%H:%M:%S')}] printing marker t0", flush=True)
printer.print_text("keepalive t0")

transport.idle = True
print(
    f"[{time.strftime('%H:%M:%S')}] idling {idle_seconds}s "
    f"(heartbeat every {interval:g}s)...",
    flush=True,
)
time.sleep(idle_seconds)
transport.idle = False

t_before = time.monotonic()
print(f"[{time.strftime('%H:%M:%S')}] printing marker after idle", flush=True)
printer.print_text("keepalive OK tras idle")
elapsed = time.monotonic() - t_before

printer.disconnect()
printer.close()

print(
    f"[{time.strftime('%H:%M:%S')}] done. beats during idle: "
    f"{transport.idle_beats}; second print took {elapsed:.2f}s",
    flush=True,
)

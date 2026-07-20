"""Isolate the feed command: print nothing, feed only.

Nothing is drawn, so ANY paper movement can only come from the feed command
itself. This distinguishes "feed value too small" from "feed ignored".

Usage:  feed_probe.py <lines> <payload_width>
"""
import asyncio
import sys
from pathlib import Path

# Make the package importable when this script is run directly from tools/.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mx11 import protocol  # noqa: E402
from mx11.transport import BleakTransport  # noqa: E402

lines = int(sys.argv[1])
payload_width = int(sys.argv[2])


async def main():
    transport = BleakTransport()
    await transport.connect()
    try:
        for frame in (
            protocol.make_command(protocol.CMD_GET_DEVICE_STATE, bytes([0x00])),
            protocol.make_command(protocol.CMD_SPEED, bytes([8])),
            protocol.make_command(
                protocol.CMD_FEED_PAPER, lines.to_bytes(payload_width, "little")
            ),
        ):
            await transport.write(frame)
            await asyncio.sleep(0.05)
        await asyncio.sleep(2.0)
    finally:
        await transport.disconnect()

    print(f"sent feed={lines} as a {payload_width}-byte payload")


asyncio.run(main())

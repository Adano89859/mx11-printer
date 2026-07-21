"""Print-job orchestration.

``AsyncMX11Printer`` drives the command sequence (device state, quality,
energy, lattice start, rows, lattice end, feed) against a ``Transport``,
honoring XOff/XOn flow control and chunking large frames. ``MX11Printer``
is a thin synchronous facade that owns its own event loop so game code can
call it exactly as in CLAUDE.md's target API.
"""
import asyncio
import threading
import warnings
from typing import List, Optional

from mx11 import errors, imaging, protocol
from mx11.transport import BleakTransport, Transport

#: Cat-Printer's "safest baseline" pacing (docs/PROTOCOL.md section 5):
#: fixed 200-byte chunks, ~0.02s between writes.
DEFAULT_CHUNK_SIZE = 200
DEFAULT_CHUNK_DELAY_S = 0.02

#: 0x32 (50) = "200 DPI" quality, per docs/PROTOCOL.md section 3.
DEFAULT_QUALITY = 0x32

#: Thermal energy, 2-byte little-endian, hard max 0xFFFF.
#:
#: Large solid areas always come out lighter than thin strokes: a full-width
#: black bar fires hundreds of heating elements at once and the supply
#: cannot hold them all at temperature, while a letter stroke fires only a
#: few. Raising this compensates, but overshooting spreads each thermal dot
#: into its neighbours, which thickens fine strokes and destroys detail in
#: dithered photos. Raise in steps and judge on real paper.
DEFAULT_ENERGY = 0x8000

#: Motor speed while printing. Lower = faster; slower dwell burns darker.
DEFAULT_PRINT_SPEED = 32

#: Motor speed while feeding blank paper, re-sent before the feed command.
DEFAULT_FEED_SPEED = 8

#: Physical gap between the thermal head and the exit slot, in printed
#: lines. The head sits behind the slot, so a job must feed at least this
#: much or the printed area never becomes visible.
#:
#: Measured on the real MX11, not copied from another model — upstream
#: defaults of 128-256 are wildly off for this hardware. The first reading
#: of the calibration ruler said 60, but that was the last number the user
#: could READ, which by definition had already cleared the slot entirely;
#: the slot itself sat lower. Corrected against how much blank paper the
#: printer actually produced.
HEAD_TO_TEAR_OFFSET_LINES = 20

#: Blank margin left between the printed content and the tear edge, so the
#: user can rip the strip without cutting into the image. Preference, not
#: physics — tune freely.
DEFAULT_TEAR_MARGIN_LINES = 40

#: Total feed after a job. Kept <= 255 so it stays valid whether the
#: firmware reads this payload as one byte or two.
DEFAULT_FEED_LINES = HEAD_TO_TEAR_OFFSET_LINES + DEFAULT_TEAR_MARGIN_LINES

#: Seconds between idle keep-alive beats. The MX11 sleeps after a few idle
#: minutes even with the BLE link held open, so an in-game screenshot would
#: otherwise wake a sleeping printer and stall. A harmless state query well
#: under that window keeps it awake. Set to 0 to disable the heartbeat.
DEFAULT_HEARTBEAT_INTERVAL_S = 30.0

#: Total connect() attempts before giving up. BLE connection is flaky right
#: after the printer has been idle — observed live timing out on the first
#: attempt and succeeding on the second — so the first in-game screenshot is
#: not lost to a single transient failure.
DEFAULT_CONNECT_ATTEMPTS = 3

#: Seconds to wait between connect() attempts.
DEFAULT_CONNECT_RETRY_DELAY_S = 0.5

#: Row count above which a print emits a LongPrintWarning. At the MX11's
#: ~200 DPI this is roughly 125 mm of paper — long enough that hitting it by
#: accident (typically a wide image rotated 90 degrees into a tall strip)
#: is worth flagging. Set max_rows_warn=None to silence the guard entirely.
DEFAULT_MAX_ROWS_WARN = 1000

#: Only transient failures are retried. A missing characteristic means the
#: wrong device answered, which no amount of retrying will fix.
RETRYABLE_CONNECT_ERRORS = (
    errors.PrinterNotFoundError,
    errors.ConnectionTimeoutError,
)


class AsyncMX11Printer:
    """Orchestrates a full print job against a Transport."""

    def __init__(
        self,
        transport: Transport,
        *,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
        chunk_delay: float = DEFAULT_CHUNK_DELAY_S,
        quality: int = DEFAULT_QUALITY,
        energy: int = DEFAULT_ENERGY,
        print_speed: int = DEFAULT_PRINT_SPEED,
        feed_speed: int = DEFAULT_FEED_SPEED,
        feed_lines: int = DEFAULT_FEED_LINES,
        heartbeat_interval: float = DEFAULT_HEARTBEAT_INTERVAL_S,
        connect_attempts: int = DEFAULT_CONNECT_ATTEMPTS,
        connect_retry_delay: float = DEFAULT_CONNECT_RETRY_DELAY_S,
        max_rows_warn: Optional[int] = DEFAULT_MAX_ROWS_WARN,
    ) -> None:
        self._transport = transport
        self._max_rows_warn = max_rows_warn
        self._chunk_size = chunk_size
        self._chunk_delay = chunk_delay
        self._quality = quality
        self._energy = energy
        self._print_speed = print_speed
        self._feed_speed = feed_speed
        self._feed_lines = feed_lines
        self._heartbeat_interval = heartbeat_interval
        self._connect_attempts = connect_attempts
        self._connect_retry_delay = connect_retry_delay
        self._heartbeat_task: Optional["asyncio.Task"] = None
        self._connected = False

        # Flow control: set means "clear to send", cleared means "paused".
        # An asyncio.Event avoids poll-and-sleep, so pausing is exact and
        # deterministic instead of timing-dependent.
        self._resume_event = asyncio.Event()
        self._resume_event.set()

        # Serializes transport writes so an idle keep-alive beat can never
        # land between the frames of a print job and corrupt the byte stream
        # on this write-without-response link.
        self._io_lock = asyncio.Lock()

    async def connect(self) -> None:
        if self._connected:
            raise errors.AlreadyConnectedError("Printer is already connected")
        await self._connect_with_retry()
        await self._transport.start_notifications(self._on_notification)
        self._connected = True
        if self._heartbeat_interval > 0:
            self._heartbeat_task = asyncio.ensure_future(self._heartbeat_loop())

    async def _connect_with_retry(self) -> None:
        attempts = max(1, self._connect_attempts)
        for attempt in range(1, attempts + 1):
            try:
                await self._transport.connect()
                return
            except RETRYABLE_CONNECT_ERRORS:
                # Last attempt: let the transient failure propagate.
                if attempt >= attempts:
                    raise
                await asyncio.sleep(self._connect_retry_delay)

    async def disconnect(self) -> None:
        if self._connected:
            await self._stop_heartbeat()
            await self._transport.stop_notifications()
            await self._transport.disconnect()
            self._connected = False

    async def _stop_heartbeat(self) -> None:
        if self._heartbeat_task is not None:
            self._heartbeat_task.cancel()
            try:
                await self._heartbeat_task
            except asyncio.CancelledError:
                pass
            self._heartbeat_task = None

    async def _heartbeat_loop(self) -> None:
        """Beat forever until cancelled, keeping the idle printer awake."""
        while True:
            await asyncio.sleep(self._heartbeat_interval)
            await self._heartbeat_once()

    async def _heartbeat_once(self) -> None:
        # A device-state query is a harmless no-op the printer already
        # receives at the start and end of every job. Held behind the IO
        # lock so it never interleaves with a print in progress.
        async with self._io_lock:
            await self._send_command(protocol.CMD_GET_DEVICE_STATE, bytes([0x00]))

    def _on_notification(self, data: bytes) -> None:
        data = bytes(data)
        if data == protocol.XOFF_NOTIFICATION:
            self._resume_event.clear()
        elif data == protocol.XON_NOTIFICATION:
            self._resume_event.set()

    async def _send_frame(self, frame: bytes) -> None:
        for chunk in protocol.chunk_bytes(frame, self._chunk_size):
            await self._resume_event.wait()
            await self._transport.write(chunk)
            if self._chunk_delay:
                await asyncio.sleep(self._chunk_delay)

    async def _send_command(self, cmd_id: int, payload: bytes = b"") -> None:
        await self._send_frame(protocol.make_command(cmd_id, payload))

    async def _print_rows(
        self,
        rows: List[bytes],
        *,
        feed_lines: Optional[int] = None,
        energy: Optional[int] = None,
    ) -> None:
        # Per-call overrides fall back to the instance defaults when omitted.
        energy = self._energy if energy is None else energy
        feed_lines = self._feed_lines if feed_lines is None else feed_lines
        # Flag (do not block) a runaway job before feeding a metre of paper.
        if self._max_rows_warn is not None and len(rows) > self._max_rows_warn:
            warnings.warn(
                f"Print job is {len(rows)} rows, above the "
                f"{self._max_rows_warn}-row guard (~{len(rows) // 8} mm of "
                f"paper). A wide image rotated 90 degrees can balloon like "
                f"this. Pass max_rows_warn to raise the limit or None to "
                f"silence it.",
                errors.LongPrintWarning,
                stacklevel=2,
            )
        # Held for the whole job so an idle keep-alive beat waits its turn
        # instead of splicing a frame into the middle of the sequence.
        async with self._io_lock:
            await self._send_command(protocol.CMD_GET_DEVICE_STATE, bytes([0x00]))
            await self._send_command(
                protocol.CMD_SET_QUALITY, bytes([self._quality])
            )
            await self._send_command(
                protocol.CMD_SPEED, bytes([self._print_speed])
            )
            await self._send_command(
                protocol.CMD_SET_ENERGY, energy.to_bytes(2, "little")
            )
            # Without this latch the energy value is accepted but never
            # applied, so even a fully black image prints grey.
            await self._send_command(protocol.CMD_APPLY_ENERGY, bytes([0x01]))
            await self._send_command(protocol.CMD_LATTICE, protocol.LATTICE_START)
            for row in rows:
                await self._send_command(protocol.CMD_DRAW_BITMAP_LINE, row)
            await self._send_command(protocol.CMD_LATTICE, protocol.LATTICE_END)
            # Feeding uses its own, slower motor speed.
            await self._send_command(protocol.CMD_SPEED, bytes([self._feed_speed]))
            # The payload MUST be two bytes little-endian. A one-byte payload
            # is silently ignored by this firmware — the paper then only
            # advances by the height of the drawn content, which looks exactly
            # like a feed value that is too small. Verified on the real MX11.
            await self._send_command(
                protocol.CMD_FEED_PAPER, feed_lines.to_bytes(2, "little")
            )
            await self._send_command(protocol.CMD_GET_DEVICE_STATE, bytes([0x00]))

    async def print_image(
        self,
        path: str,
        *,
        dither: bool = True,
        threshold: int = imaging.DEFAULT_THRESHOLD,
        rotate: int = 0,
        feed_lines: Optional[int] = None,
        energy: Optional[int] = None,
    ) -> None:
        await self._print_rows(
            imaging.image_rows_from_file(
                path, dither=dither, threshold=threshold, rotate=rotate
            ),
            feed_lines=feed_lines,
            energy=energy,
        )

    async def print_text(
        self,
        text: str,
        *,
        font_size: int = imaging.DEFAULT_FONT_SIZE,
        feed_lines: Optional[int] = None,
        energy: Optional[int] = None,
    ) -> None:
        await self._print_rows(
            imaging.text_rows(text, font_size),
            feed_lines=feed_lines,
            energy=energy,
        )

    async def print_qr(
        self,
        data: str,
        *,
        feed_lines: Optional[int] = None,
        energy: Optional[int] = None,
    ) -> None:
        # A QR is just an image with its own dither-free rendering; it reuses
        # the exact same print pipeline as print_image (see imaging.qr_rows).
        await self._print_rows(
            imaging.qr_rows(data), feed_lines=feed_lines, energy=energy
        )


class MX11Printer:
    """Synchronous facade owning its own event loop.

    Lets game code call connect()/print_text()/print_image() without
    dealing with asyncio, as required by CLAUDE.md's target API.

    The loop runs on a dedicated background thread rather than only during
    each call. That is what lets the idle keep-alive heartbeat actually beat
    between prints: a task scheduled on a stopped loop never advances, so a
    run-until-complete-per-call facade would connect, sit idle, and let the
    printer fall asleep — defeating the whole feature.
    """

    def __init__(
        self,
        address: Optional[str] = None,
        *,
        transport: Optional[Transport] = None,
        **printer_kwargs,
    ) -> None:
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(
            target=self._run_loop, name="mx11-loop", daemon=True
        )
        self._thread.start()
        transport = transport if transport is not None else BleakTransport(address)
        self._async_printer = AsyncMX11Printer(transport, **printer_kwargs)

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()

    def _run(self, coro) -> None:
        # Block the caller until the coroutine finishes on the loop thread,
        # preserving the synchronous contract while the loop stays alive for
        # the heartbeat between calls.
        asyncio.run_coroutine_threadsafe(coro, self._loop).result()

    def connect(self) -> None:
        self._run(self._async_printer.connect())

    def disconnect(self) -> None:
        self._run(self._async_printer.disconnect())

    def print_image(
        self,
        path: str,
        *,
        dither: bool = True,
        threshold: int = imaging.DEFAULT_THRESHOLD,
        rotate: int = 0,
        feed_lines: Optional[int] = None,
        energy: Optional[int] = None,
    ) -> None:
        self._run(
            self._async_printer.print_image(
                path,
                dither=dither,
                threshold=threshold,
                rotate=rotate,
                feed_lines=feed_lines,
                energy=energy,
            )
        )

    def print_text(
        self,
        text: str,
        *,
        font_size: int = imaging.DEFAULT_FONT_SIZE,
        feed_lines: Optional[int] = None,
        energy: Optional[int] = None,
    ) -> None:
        self._run(
            self._async_printer.print_text(
                text, font_size=font_size, feed_lines=feed_lines, energy=energy
            )
        )

    def print_qr(
        self,
        data: str,
        *,
        feed_lines: Optional[int] = None,
        energy: Optional[int] = None,
    ) -> None:
        self._run(
            self._async_printer.print_qr(
                data, feed_lines=feed_lines, energy=energy
            )
        )

    def close(self) -> None:
        """Stop the background loop thread and release the event loop."""
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(timeout=5)
        self._loop.close()

    def __enter__(self) -> "MX11Printer":
        # Connect on entry so `with MX11Printer() as p:` is ready to print.
        # If connect() fails, __exit__ is NOT called by Python, so release the
        # background loop here to avoid leaking the daemon thread.
        try:
            self.connect()
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        # Always release the device and the loop, even if the body raised.
        # A disconnect failure must never mask an exception already unwinding,
        # and close() must run no matter what.
        try:
            self.disconnect()
        except Exception:
            if exc_type is None:
                raise
        finally:
            self.close()
        return False  # never suppress the body's exception

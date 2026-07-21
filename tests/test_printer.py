"""Tests for mx11.printer — AsyncMX11Printer orchestration and the
synchronous MX11Printer facade.

Every test drives the printer against FakeTransport; no BLE, no hardware.
"""
import asyncio
import time
import warnings

import pytest
from PIL import Image

from mx11 import errors, protocol
from mx11 import printer as printer_module
from mx11.printer import AsyncMX11Printer, MX11Printer
from mx11.transport import FakeTransport


def run(coro):
    return asyncio.run(coro)


def _frame_ids(written_chunks):
    """Interpret each recorded write as a full frame (true when chunk_size
    is larger than every frame in the sequence, as in these tests) and
    return the list of command ids in order.
    """
    return [chunk[2] for chunk in written_chunks]


class TestConnectionLifecycle:
    def test_connect_calls_transport_connect(self):
        async def scenario():
            transport = FakeTransport()
            printer = AsyncMX11Printer(transport)
            await printer.connect()
            return transport

        transport = run(scenario())
        assert transport.connected is True

    def test_connect_registers_notification_handler(self):
        async def scenario():
            transport = FakeTransport()
            printer = AsyncMX11Printer(transport)
            await printer.connect()
            return transport

        transport = run(scenario())
        assert transport._notification_callback is not None

    def test_connect_twice_raises_already_connected(self):
        async def scenario():
            transport = FakeTransport()
            printer = AsyncMX11Printer(transport)
            await printer.connect()
            await printer.connect()

        with pytest.raises(errors.AlreadyConnectedError):
            run(scenario())

    def test_disconnect_calls_transport_disconnect(self):
        async def scenario():
            transport = FakeTransport()
            printer = AsyncMX11Printer(transport)
            await printer.connect()
            await printer.disconnect()
            return transport

        transport = run(scenario())
        assert transport.connected is False


class TestConnectRetry:
    """BLE connect is flaky after idle: it timed out on the first attempt and
    succeeded on the second during live QR testing. connect() retries the
    transient failures so the game does not lose the first screenshot."""

    class _FlakyTransport(FakeTransport):
        def __init__(self, fail_times, error):
            super().__init__()
            self._fail_times = fail_times
            self._error = error
            self.connect_calls = 0

        async def connect(self):
            self.connect_calls += 1
            if self.connect_calls <= self._fail_times:
                raise self._error
            await super().connect()

    def test_connect_retries_past_transient_failures(self):
        async def scenario():
            transport = self._FlakyTransport(
                2, errors.ConnectionTimeoutError("boom")
            )
            printer = AsyncMX11Printer(transport, connect_retry_delay=0)
            await printer.connect()
            return transport

        transport = run(scenario())
        assert transport.connected is True
        assert transport.connect_calls == 3

    def test_connect_gives_up_and_reraises_after_the_budget(self):
        async def scenario():
            transport = self._FlakyTransport(
                99, errors.ConnectionTimeoutError("boom")
            )
            printer = AsyncMX11Printer(
                transport, connect_attempts=3, connect_retry_delay=0
            )
            await printer.connect()

        with pytest.raises(errors.ConnectionTimeoutError):
            run(scenario())

    def test_connect_attempts_are_capped_by_the_budget(self):
        async def scenario():
            transport = self._FlakyTransport(
                99, errors.PrinterNotFoundError("gone")
            )
            printer = AsyncMX11Printer(
                transport, connect_attempts=2, connect_retry_delay=0
            )
            with pytest.raises(errors.PrinterNotFoundError):
                await printer.connect()
            return transport

        transport = run(scenario())
        assert transport.connect_calls == 2

    def test_non_transient_error_is_not_retried(self):
        async def scenario():
            transport = self._FlakyTransport(
                99, errors.CharacteristicNotFoundError("wrong device")
            )
            printer = AsyncMX11Printer(
                transport, connect_attempts=5, connect_retry_delay=0
            )
            with pytest.raises(errors.CharacteristicNotFoundError):
                await printer.connect()
            return transport

        transport = run(scenario())
        assert transport.connect_calls == 1


class TestPrintSequence:
    def test_print_image_emits_full_command_sequence(self, tmp_path):
        path = tmp_path / "tiny.png"
        Image.new("L", (protocol.ROW_WIDTH_PX, 4), color=0).save(path)

        async def scenario():
            transport = FakeTransport()
            printer = AsyncMX11Printer(transport, chunk_delay=0)
            await printer.connect()
            await printer.print_image(str(path))
            await printer.disconnect()
            return transport

        transport = run(scenario())
        ids = _frame_ids(transport.written)

        assert ids[0] == protocol.CMD_GET_DEVICE_STATE
        assert ids[1] == protocol.CMD_SET_QUALITY
        assert ids[2] == protocol.CMD_SPEED  # print speed
        assert ids[3] == protocol.CMD_SET_ENERGY
        assert ids[4] == protocol.CMD_APPLY_ENERGY
        assert ids[5] == protocol.CMD_LATTICE  # start
        assert ids[-4] == protocol.CMD_LATTICE  # end
        assert ids[-3] == protocol.CMD_SPEED  # feed speed
        assert ids[-2] == protocol.CMD_FEED_PAPER
        assert ids[-1] == protocol.CMD_GET_DEVICE_STATE

        row_ids = ids[6:-4]
        assert row_ids == [protocol.CMD_DRAW_BITMAP_LINE] * 4

    def test_apply_energy_follows_set_energy_with_payload_one(self, tmp_path):
        """The energy value only takes effect once 0xbe latches it.

        Omitting this command is what made a 100%-black band print grey on
        the real MX11 — the energy was sent but never applied.
        """
        path = tmp_path / "tiny.png"
        Image.new("L", (protocol.ROW_WIDTH_PX, 1), color=0).save(path)

        async def scenario():
            transport = FakeTransport()
            printer = AsyncMX11Printer(transport, chunk_delay=0)
            await printer.connect()
            await printer.print_image(str(path))
            return transport

        transport = run(scenario())
        ids = _frame_ids(transport.written)
        apply_index = ids.index(protocol.CMD_APPLY_ENERGY)

        assert ids[apply_index - 1] == protocol.CMD_SET_ENERGY
        assert transport.written[apply_index][6:7] == bytes([0x01])

    def test_energy_payload_is_two_bytes_little_endian(self, tmp_path):
        path = tmp_path / "tiny.png"
        Image.new("L", (protocol.ROW_WIDTH_PX, 1), color=0).save(path)

        async def scenario():
            transport = FakeTransport()
            printer = AsyncMX11Printer(transport, chunk_delay=0, energy=0x44B4)
            await printer.connect()
            await printer.print_image(str(path))
            return transport

        transport = run(scenario())
        ids = _frame_ids(transport.written)
        frame = transport.written[ids.index(protocol.CMD_SET_ENERGY)]

        assert frame[4] == 2  # declared payload length
        assert frame[6:8] == (0x44B4).to_bytes(2, "little")

    def test_feed_payload_clears_the_tear_bar(self, tmp_path):
        """Feed must cover the measured head-to-slot gap plus a tear margin.

        Measured on the real MX11 with a zero-feed calibration ruler: the
        head sits 60 lines behind the exit slot. Anything at or below that
        leaves the print inside the printer.
        """
        path = tmp_path / "tiny.png"
        Image.new("L", (protocol.ROW_WIDTH_PX, 1), color=0).save(path)

        async def scenario():
            transport = FakeTransport()
            printer = AsyncMX11Printer(transport, chunk_delay=0)
            await printer.connect()
            await printer.print_image(str(path))
            return transport

        transport = run(scenario())
        ids = _frame_ids(transport.written)
        frame = transport.written[ids.index(protocol.CMD_FEED_PAPER)]

        # Two bytes little-endian: a one-byte payload is silently ignored by
        # the real firmware, which made every job look like it never fed.
        assert frame[4] == 2  # declared payload length
        fed_lines = int.from_bytes(frame[6:8], "little")
        # At minimum the feed must cover the head-to-slot gap, otherwise the
        # printed area never leaves the printer. A zero tear margin is a
        # legitimate choice, so equality is allowed.
        assert fed_lines >= printer_module.HEAD_TO_TEAR_OFFSET_LINES

    def test_lattice_start_and_end_carry_correct_payloads(self, tmp_path):
        path = tmp_path / "tiny.png"
        Image.new("L", (protocol.ROW_WIDTH_PX, 1), color=255).save(path)

        async def scenario():
            transport = FakeTransport()
            printer = AsyncMX11Printer(transport, chunk_delay=0)
            await printer.connect()
            await printer.print_image(str(path))
            return transport

        transport = run(scenario())
        frames = transport.written
        lattice_frames = [f for f in frames if f[2] == protocol.CMD_LATTICE]

        assert len(lattice_frames) == 2
        start_payload_len = lattice_frames[0][4]
        end_payload_len = lattice_frames[1][4]
        assert (
            lattice_frames[0][6:6 + start_payload_len] == protocol.LATTICE_START
        )
        assert lattice_frames[1][6:6 + end_payload_len] == protocol.LATTICE_END

    def test_draw_bitmap_rows_carry_48_byte_payloads(self, tmp_path):
        path = tmp_path / "tiny.png"
        Image.new("L", (protocol.ROW_WIDTH_PX, 2), color=0).save(path)

        async def scenario():
            transport = FakeTransport()
            printer = AsyncMX11Printer(transport, chunk_delay=0)
            await printer.connect()
            await printer.print_image(str(path))
            return transport

        transport = run(scenario())
        row_frames = [
            f for f in transport.written if f[2] == protocol.CMD_DRAW_BITMAP_LINE
        ]
        assert len(row_frames) == 2
        for frame in row_frames:
            payload_len = frame[4]
            assert payload_len == protocol.ROW_WIDTH_BYTES

    def test_print_text_emits_full_command_sequence(self):
        async def scenario():
            transport = FakeTransport()
            printer = AsyncMX11Printer(transport, chunk_delay=0)
            await printer.connect()
            await printer.print_text("Hola")
            return transport

        transport = run(scenario())
        ids = _frame_ids(transport.written)

        assert ids[0] == protocol.CMD_GET_DEVICE_STATE
        assert ids[1] == protocol.CMD_SET_QUALITY
        assert ids[2] == protocol.CMD_SPEED
        assert ids[3] == protocol.CMD_SET_ENERGY
        assert ids[4] == protocol.CMD_APPLY_ENERGY
        assert ids[5] == protocol.CMD_LATTICE
        assert ids[-4] == protocol.CMD_LATTICE
        assert ids[-3] == protocol.CMD_SPEED
        assert ids[-2] == protocol.CMD_FEED_PAPER
        assert ids[-1] == protocol.CMD_GET_DEVICE_STATE
        assert all(i == protocol.CMD_DRAW_BITMAP_LINE for i in ids[6:-4])
        assert len(ids[6:-4]) >= 1


class TestPrintQr:
    def test_print_qr_emits_full_command_sequence(self):
        async def scenario():
            transport = FakeTransport()
            printer = AsyncMX11Printer(transport, chunk_delay=0)
            await printer.connect()
            await printer.print_qr("https://example.com")
            return transport

        transport = run(scenario())
        ids = _frame_ids(transport.written)

        assert ids[0] == protocol.CMD_GET_DEVICE_STATE
        assert ids[1] == protocol.CMD_SET_QUALITY
        assert ids[-2] == protocol.CMD_FEED_PAPER
        assert ids[-1] == protocol.CMD_GET_DEVICE_STATE
        assert protocol.CMD_DRAW_BITMAP_LINE in ids

    def test_facade_print_qr_uses_injected_transport(self):
        transport = FakeTransport()
        facade = MX11Printer(transport=transport, chunk_delay=0)
        facade.connect()
        facade.print_qr("https://example.com")
        facade.disconnect()
        facade.close()

        ids = _frame_ids(transport.written)
        assert protocol.CMD_DRAW_BITMAP_LINE in ids
        assert ids[-2] == protocol.CMD_FEED_PAPER


class TestPerCallOverrides:
    """A print can override the instance's feed_lines/energy for that one job
    (e.g. the game darkens a photo or feeds extra) without a rebuild."""

    def test_energy_override_changes_set_energy_payload(self):
        async def scenario():
            transport = FakeTransport()
            printer = AsyncMX11Printer(transport, chunk_delay=0, energy=0x8000)
            await printer.connect()
            await printer.print_text("Hi", energy=0x44B4)
            return transport

        transport = run(scenario())
        ids = _frame_ids(transport.written)
        frame = transport.written[ids.index(protocol.CMD_SET_ENERGY)]
        assert frame[6:8] == (0x44B4).to_bytes(2, "little")

    def test_feed_override_changes_feed_payload(self):
        async def scenario():
            transport = FakeTransport()
            printer = AsyncMX11Printer(transport, chunk_delay=0, feed_lines=60)
            await printer.connect()
            await printer.print_text("Hi", feed_lines=123)
            return transport

        transport = run(scenario())
        ids = _frame_ids(transport.written)
        frame = transport.written[ids.index(protocol.CMD_FEED_PAPER)]
        assert int.from_bytes(frame[6:8], "little") == 123

    def test_instance_defaults_used_when_no_override(self):
        async def scenario():
            transport = FakeTransport()
            printer = AsyncMX11Printer(
                transport, chunk_delay=0, energy=0x8000, feed_lines=60
            )
            await printer.connect()
            await printer.print_text("Hi")
            return transport

        transport = run(scenario())
        ids = _frame_ids(transport.written)
        energy_frame = transport.written[ids.index(protocol.CMD_SET_ENERGY)]
        feed_frame = transport.written[ids.index(protocol.CMD_FEED_PAPER)]
        assert energy_frame[6:8] == (0x8000).to_bytes(2, "little")
        assert int.from_bytes(feed_frame[6:8], "little") == 60

    def test_overrides_available_on_print_image_and_qr(self, tmp_path):
        path = tmp_path / "t.png"
        Image.new("L", (protocol.ROW_WIDTH_PX, 1), color=0).save(path)

        async def scenario():
            transport = FakeTransport()
            printer = AsyncMX11Printer(transport, chunk_delay=0)
            await printer.connect()
            await printer.print_image(str(path), feed_lines=99)
            await printer.print_qr("x", feed_lines=77)
            return transport

        transport = run(scenario())
        feeds = [
            int.from_bytes(f[6:8], "little")
            for f in transport.written
            if f[2] == protocol.CMD_FEED_PAPER
        ]
        assert feeds == [99, 77]


class TestTextOptions:
    """Per-call text size so the game can scale a caption without rebuilding
    the printer."""

    def test_font_size_override_changes_row_count(self):
        async def scenario():
            small_transport = FakeTransport()
            small = AsyncMX11Printer(small_transport, chunk_delay=0)
            await small.connect()
            await small.print_text("Hola", font_size=20)

            large_transport = FakeTransport()
            large = AsyncMX11Printer(large_transport, chunk_delay=0)
            await large.connect()
            await large.print_text("Hola", font_size=48)
            return small_transport, large_transport

        small_transport, large_transport = run(scenario())
        small_rows = sum(
            1 for f in small_transport.written
            if f[2] == protocol.CMD_DRAW_BITMAP_LINE
        )
        large_rows = sum(
            1 for f in large_transport.written
            if f[2] == protocol.CMD_DRAW_BITMAP_LINE
        )
        assert large_rows > small_rows

    def test_facade_print_text_accepts_font_size(self):
        transport = FakeTransport()
        facade = MX11Printer(transport=transport, chunk_delay=0)
        facade.connect()
        facade.print_text("Hola", font_size=40)
        facade.disconnect()
        facade.close()

        assert any(
            f[2] == protocol.CMD_DRAW_BITMAP_LINE for f in transport.written
        )


class TestFlowControl:
    def test_xoff_pauses_writes_until_xon(self):
        async def scenario():
            transport = FakeTransport()
            printer = AsyncMX11Printer(transport, chunk_delay=0)
            await printer.connect()

            transport.inject_notification(protocol.XOFF_NOTIFICATION)
            task = asyncio.ensure_future(
                printer._send_command(protocol.CMD_FEED_PAPER, b"\x01")
            )
            await asyncio.sleep(0)
            assert transport.written == []

            transport.inject_notification(protocol.XON_NOTIFICATION)
            await task
            return transport

        transport = run(scenario())
        assert len(transport.written) == 1

    def test_no_pause_when_no_xoff_received(self):
        async def scenario():
            transport = FakeTransport()
            printer = AsyncMX11Printer(transport, chunk_delay=0)
            await printer.connect()
            await printer._send_command(protocol.CMD_FEED_PAPER, b"\x01")
            return transport

        transport = run(scenario())
        assert len(transport.written) == 1


class TestChunking:
    def test_large_frame_is_split_across_multiple_writes(self):
        async def scenario():
            transport = FakeTransport()
            printer = AsyncMX11Printer(
                transport, chunk_size=200, chunk_delay=0
            )
            await printer.connect()
            # 255-byte payload -> 263-byte frame -> split at the 200 boundary
            await printer._send_command(protocol.CMD_DRAW_BITMAP_LINE, bytes(255))
            return transport

        transport = run(scenario())
        assert [len(c) for c in transport.written] == [200, 63]


class TestKeepAlive:
    """The printer sleeps after a few idle minutes even with the BLE link
    held open. A periodic, harmless state query keeps it awake so a mid-game
    screenshot prints instantly (see mx11-next-steps)."""

    def test_heartbeat_queries_device_state_while_idle(self):
        async def scenario():
            transport = FakeTransport()
            printer = AsyncMX11Printer(
                transport, chunk_delay=0, heartbeat_interval=0.01
            )
            await printer.connect()
            await asyncio.sleep(0.035)  # room for a few beats
            await printer.disconnect()
            return transport

        transport = run(scenario())
        ids = _frame_ids(transport.written)
        assert ids, "expected at least one heartbeat while idle"
        assert all(i == protocol.CMD_GET_DEVICE_STATE for i in ids)
        # The harmless state query carries the 0x00 payload, never a print op.
        assert transport.written[0][6:7] == bytes([0x00])

    def test_heartbeat_disabled_when_interval_not_positive(self):
        async def scenario():
            transport = FakeTransport()
            printer = AsyncMX11Printer(
                transport, chunk_delay=0, heartbeat_interval=0
            )
            await printer.connect()
            await asyncio.sleep(0.03)
            await printer.disconnect()
            return transport

        transport = run(scenario())
        assert transport.written == []

    def test_disconnect_stops_the_heartbeat(self):
        async def scenario():
            transport = FakeTransport()
            printer = AsyncMX11Printer(
                transport, chunk_delay=0, heartbeat_interval=0.01
            )
            await printer.connect()
            await asyncio.sleep(0.03)
            await printer.disconnect()
            count_at_disconnect = len(transport.written)
            await asyncio.sleep(0.03)  # no beats must land after disconnect
            return count_at_disconnect, len(transport.written)

        count_at_disconnect, count_later = run(scenario())
        assert count_later == count_at_disconnect

    def test_heartbeat_waits_for_the_io_lock_during_a_print(self):
        """A beat must never slip between the frames of a print job, or it
        would corrupt the byte stream on a write-without-response link."""
        gate = asyncio.Event()

        class GatedTransport(FakeTransport):
            async def write(self, data):
                await super().write(data)
                # Park the job after its first frame, still holding the lock.
                if len(self.written) == 1:
                    await gate.wait()

        async def scenario():
            transport = GatedTransport()
            printer = AsyncMX11Printer(
                transport, chunk_delay=0, heartbeat_interval=1000
            )
            await printer.connect()
            job = asyncio.ensure_future(printer.print_text("Hi"))
            await asyncio.sleep(0.01)  # job grabs the lock, parks on the gate
            beat = asyncio.ensure_future(printer._heartbeat_once())
            await asyncio.sleep(0.01)
            beat_blocked = not beat.done()
            frames_while_blocked = len(transport.written)
            gate.set()
            await job
            await beat
            await printer.disconnect()
            return beat_blocked, frames_while_blocked

        beat_blocked, frames_while_blocked = run(scenario())
        assert beat_blocked is True
        assert frames_while_blocked == 1


class TestSyncFacade:
    def test_connect_and_print_text_use_injected_transport(self):
        transport = FakeTransport()
        facade = MX11Printer(transport=transport, chunk_delay=0)
        facade.connect()
        facade.print_text("Hola")
        facade.disconnect()
        facade.close()

        ids = _frame_ids(transport.written)
        assert ids[0] == protocol.CMD_GET_DEVICE_STATE
        assert ids[-2] == protocol.CMD_FEED_PAPER
        assert transport.connected is False

    def test_facade_beats_while_idle_between_calls(self):
        """The whole point of the heartbeat: the game connects once and sits
        idle, yet the printer must stay awake. This only holds if the
        facade's event loop keeps running between calls."""
        transport = FakeTransport()
        facade = MX11Printer(
            transport=transport, chunk_delay=0, heartbeat_interval=0.01
        )
        facade.connect()
        time.sleep(0.05)  # game is idle; beats must still land
        beats = len(transport.written)
        facade.disconnect()
        facade.close()

        assert beats >= 1
        ids = _frame_ids(transport.written[:beats])
        assert all(i == protocol.CMD_GET_DEVICE_STATE for i in ids)

    def test_print_image_uses_injected_transport(self, tmp_path):
        path = tmp_path / "tiny.png"
        Image.new("L", (protocol.ROW_WIDTH_PX, 2), color=0).save(path)

        transport = FakeTransport()
        facade = MX11Printer(transport=transport, chunk_delay=0)
        facade.connect()
        facade.print_image(str(path))
        facade.disconnect()
        facade.close()

        row_frames = [f for f in transport.written if f[2] == protocol.CMD_DRAW_BITMAP_LINE]
        assert len(row_frames) == 2


class TestLongPrintGuard:
    """A runaway job (classically a wide image rotated 90 degrees into a tall
    strip) must WARN, not silently unspool paper — and never block the print."""

    @staticmethod
    def _image_of_rows(tmp_path, rows: int) -> str:
        # Width already matches the printer, so no resize happens and the row
        # count is exactly `rows`.
        path = tmp_path / f"rows_{rows}.png"
        Image.new("L", (protocol.ROW_WIDTH_PX, rows), color=0).save(path)
        return str(path)

    def test_warns_when_rows_exceed_the_guard(self, tmp_path):
        image = self._image_of_rows(tmp_path, 3)

        async def scenario():
            transport = FakeTransport()
            printer = AsyncMX11Printer(transport, chunk_delay=0, max_rows_warn=2)
            await printer.connect()
            await printer.print_image(image)
            return transport

        with pytest.warns(errors.LongPrintWarning):
            run(scenario())

    def test_no_warning_when_under_the_guard(self, tmp_path):
        image = self._image_of_rows(tmp_path, 2)

        async def scenario():
            transport = FakeTransport()
            printer = AsyncMX11Printer(transport, chunk_delay=0, max_rows_warn=1000)
            await printer.connect()
            await printer.print_image(image)

        with warnings.catch_warnings():
            warnings.simplefilter("error", errors.LongPrintWarning)
            run(scenario())  # would raise if the guard fired

    def test_none_disables_the_guard(self, tmp_path):
        image = self._image_of_rows(tmp_path, 3)  # would warn at max_rows_warn=2

        async def scenario():
            transport = FakeTransport()
            printer = AsyncMX11Printer(transport, chunk_delay=0, max_rows_warn=None)
            await printer.connect()
            await printer.print_image(image)

        with warnings.catch_warnings():
            warnings.simplefilter("error", errors.LongPrintWarning)
            run(scenario())

    def test_warning_does_not_stop_the_print(self, tmp_path):
        image = self._image_of_rows(tmp_path, 3)

        async def scenario():
            transport = FakeTransport()
            printer = AsyncMX11Printer(transport, chunk_delay=0, max_rows_warn=2)
            await printer.connect()
            await printer.print_image(image)
            return transport

        with pytest.warns(errors.LongPrintWarning):
            transport = run(scenario())

        row_frames = [
            f for f in transport.written if f[2] == protocol.CMD_DRAW_BITMAP_LINE
        ]
        assert len(row_frames) == 3  # all rows still sent despite the warning


class TestContextManager:
    """`with MX11Printer(...) as p:` connects on enter and ALWAYS releases the
    device on exit — including when the body raises. This closes the
    half-connected gotcha the game would otherwise hit on a mid-print error."""

    def test_enter_connects_and_returns_the_facade(self):
        transport = FakeTransport()
        with MX11Printer(transport=transport, chunk_delay=0) as facade:
            assert isinstance(facade, MX11Printer)
            assert transport.connected is True

    def test_normal_exit_disconnects_and_releases_the_loop(self):
        transport = FakeTransport()
        facade = MX11Printer(transport=transport, chunk_delay=0)
        with facade:
            pass
        assert transport.connected is False
        assert facade._loop.is_closed()

    def test_exit_disconnects_even_when_the_body_raises(self):
        transport = FakeTransport()
        facade = MX11Printer(transport=transport, chunk_delay=0)
        with pytest.raises(ValueError, match="boom"):
            with facade:
                assert transport.connected is True
                raise ValueError("boom")
        # The whole point: the error propagates, but the printer is NOT left
        # half-connected.
        assert transport.connected is False
        assert facade._loop.is_closed()

    def test_enter_releases_the_loop_if_connect_fails(self):
        class _FailingConnectTransport(FakeTransport):
            async def connect(self):
                raise errors.PrinterNotFoundError("no device")

        facade = MX11Printer(
            transport=_FailingConnectTransport(), chunk_delay=0, connect_attempts=1
        )
        with pytest.raises(errors.PrinterNotFoundError):
            with facade:
                pass
        # A failed __enter__ must not leak the background loop thread.
        assert facade._loop.is_closed()

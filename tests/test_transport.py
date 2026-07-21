"""Tests for mx11.transport.

FakeTransport is the seam that makes the whole protocol testable without
hardware: it records every byte written and lets tests inject RX
notifications (XOff/XOn) as the real device would send them.

BleakTransport is exercised by replacing the ``bleak`` module's BleakClient
and BleakScanner with in-memory doubles. These tests do NOT prove BLE works
(that is physical) — they pin down OUR logic: the device-name filter, the
characteristic resolution, and that each failure maps to the right error.
"""
import asyncio
import types

import pytest

from mx11 import errors
from mx11.transport import (
    BleakTransport,
    FakeTransport,
    RX_CHARACTERISTIC_UUID,
    TX_CHARACTERISTIC_UUID,
    WINRT_TRANSIENT_WRITE_ERROR,
)


def _transient_winrt_error(*, via="winerror"):
    """Build the transient WinRT write error, tagged the way bleak might
    surface it: as an OSError carrying a ``winerror`` HRESULT, or wrapped so
    the HRESULT only survives in the message text."""
    if via == "winerror":
        exc = OSError("BLE stack busy")
        exc.winerror = WINRT_TRANSIENT_WRITE_ERROR
        return exc
    return OSError(f"WinError {WINRT_TRANSIENT_WRITE_ERROR}: called at an unexpected time")


def run(coro):
    return asyncio.run(coro)


class _FakeServices:
    def __init__(self, has_tx: bool) -> None:
        self._has_tx = has_tx

    def get_characteristic(self, uuid):
        if uuid == TX_CHARACTERISTIC_UUID and self._has_tx:
            return object()
        return None


class _FakeClient:
    def __init__(
        self,
        address,
        timeout=None,
        *,
        connect_error=None,
        has_tx=True,
        write_fail_times=0,
        write_error=None,
    ):
        self.address = address
        self.timeout = timeout
        self._connect_error = connect_error
        self._write_fail_times = write_fail_times
        self._write_error = write_error
        self.services = _FakeServices(has_tx)
        self.connected = False
        self.disconnect_calls = 0
        self.writes = []
        self.started_notify = []
        self.stopped_notify = []

    async def connect(self):
        if self._connect_error is not None:
            raise self._connect_error
        self.connected = True

    async def disconnect(self):
        self.disconnect_calls += 1
        self.connected = False

    async def write_gatt_char(self, uuid, data, response=False):
        if self._write_fail_times > 0:
            self._write_fail_times -= 1
            raise self._write_error
        self.writes.append((uuid, bytes(data), response))

    async def start_notify(self, uuid, handler):
        self.started_notify.append((uuid, handler))

    async def stop_notify(self, uuid):
        self.stopped_notify.append(uuid)


def _patch_bleak(monkeypatch, *, connect_error=None, has_tx=True,
                 found_address="AA:BB:CC:DD:EE:FF", found_name="MX11",
                 write_fail_times=0, write_error=None):
    """Replace bleak.BleakClient/BleakScanner with doubles and expose the
    created client and the captured scan filter for assertions."""
    captured = {}

    def client_factory(address, timeout=None):
        client = _FakeClient(
            address,
            timeout,
            connect_error=connect_error,
            has_tx=has_tx,
            write_fail_times=write_fail_times,
            write_error=write_error,
        )
        captured["client"] = client
        return client

    class FakeScanner:
        @staticmethod
        async def find_device_by_filter(matches, timeout=None):
            captured["filter"] = matches
            if found_address is None:
                return None
            return types.SimpleNamespace(address=found_address, name=found_name)

    monkeypatch.setattr("bleak.BleakClient", client_factory)
    monkeypatch.setattr("bleak.BleakScanner", FakeScanner)
    return captured


class TestBleakTransportConnect:
    def test_explicit_address_connects_without_scanning(self, monkeypatch):
        captured = _patch_bleak(monkeypatch)
        transport = BleakTransport(address="11:22:33:44:55:66")
        run(transport.connect())

        assert captured["client"].address == "11:22:33:44:55:66"
        assert captured["client"].connected is True
        assert "filter" not in captured  # scanner never used

    def test_no_address_scans_and_connects_to_found_device(self, monkeypatch):
        captured = _patch_bleak(monkeypatch, found_address="CC:CC:CC:CC:CC:CC")
        transport = BleakTransport()
        run(transport.connect())

        assert captured["client"].address == "CC:CC:CC:CC:CC:CC"

    def test_scan_finding_nothing_raises_printer_not_found(self, monkeypatch):
        _patch_bleak(monkeypatch, found_address=None)
        transport = BleakTransport()

        with pytest.raises(errors.PrinterNotFoundError):
            run(transport.connect())

    def test_connect_failure_maps_to_connection_timeout(self, monkeypatch):
        _patch_bleak(monkeypatch, connect_error=RuntimeError("winrt boom"))
        transport = BleakTransport(address="11:22:33:44:55:66")

        with pytest.raises(errors.ConnectionTimeoutError):
            run(transport.connect())

    def test_missing_tx_characteristic_disconnects_and_raises(self, monkeypatch):
        captured = _patch_bleak(monkeypatch, has_tx=False)
        transport = BleakTransport(address="11:22:33:44:55:66")

        with pytest.raises(errors.CharacteristicNotFoundError):
            run(transport.connect())
        assert captured["client"].disconnect_calls == 1


class TestBleakTransportNameFilter:
    def _filter(self, monkeypatch):
        captured = _patch_bleak(monkeypatch)
        run(BleakTransport().connect())
        return captured["filter"]

    def test_matches_name_with_mac_suffix(self, monkeypatch):
        matches = self._filter(monkeypatch)
        device = types.SimpleNamespace(name="MX11-1A2B")
        adv = types.SimpleNamespace(local_name=None)
        assert matches(device, adv) is True

    def test_matches_case_insensitively_from_advertisement(self, monkeypatch):
        matches = self._filter(monkeypatch)
        device = types.SimpleNamespace(name=None)
        adv = types.SimpleNamespace(local_name="mx11")
        assert matches(device, adv) is True

    def test_rejects_unrelated_device(self, monkeypatch):
        matches = self._filter(monkeypatch)
        device = types.SimpleNamespace(name="Other Printer")
        adv = types.SimpleNamespace(local_name=None)
        assert matches(device, adv) is False


class TestBleakTransportIo:
    def _connected(self, monkeypatch):
        captured = _patch_bleak(monkeypatch)
        transport = BleakTransport(address="11:22:33:44:55:66")
        run(transport.connect())
        return transport, captured["client"]

    def test_write_before_connect_raises_not_connected(self):
        transport = BleakTransport(address="11:22:33:44:55:66")
        with pytest.raises(errors.NotConnectedError):
            run(transport.write(b"\x01"))

    def test_write_uses_write_without_response_on_tx(self, monkeypatch):
        transport, client = self._connected(monkeypatch)
        run(transport.write(b"\x51\x78"))
        assert client.writes == [(TX_CHARACTERISTIC_UUID, b"\x51\x78", False)]

    def test_disconnect_calls_client_and_clears_it(self, monkeypatch):
        transport, client = self._connected(monkeypatch)
        run(transport.disconnect())
        assert client.disconnect_calls == 1
        assert transport._client is None

    def test_disconnect_when_never_connected_is_a_noop(self):
        transport = BleakTransport(address="11:22:33:44:55:66")
        run(transport.disconnect())  # must not raise

    def test_start_notifications_before_connect_raises(self):
        transport = BleakTransport(address="11:22:33:44:55:66")
        with pytest.raises(errors.NotConnectedError):
            run(transport.start_notifications(lambda data: None))

    def test_start_notifications_registers_rx_and_forwards_bytes(self, monkeypatch):
        transport, client = self._connected(monkeypatch)
        received = []
        run(transport.start_notifications(received.append))

        uuid, handler = client.started_notify[0]
        assert uuid == RX_CHARACTERISTIC_UUID
        run(handler(object(), bytearray(b"\x0a\x0b")))
        assert received == [b"\x0a\x0b"]

    def test_stop_notifications_calls_stop_notify_with_rx(self, monkeypatch):
        transport, client = self._connected(monkeypatch)
        run(transport.stop_notifications())
        assert client.stopped_notify == [RX_CHARACTERISTIC_UUID]


class TestBleakTransportWriteRetry:
    """The Windows/WinRT stack occasionally rejects a write while busy. That
    rejection sends no bytes, so a bounded retry recovers it without ever
    duplicating a frame on this write-without-response link."""

    def _connected(self, monkeypatch, *, write_fail_times, write_error,
                   write_attempts=3):
        captured = _patch_bleak(
            monkeypatch, write_fail_times=write_fail_times, write_error=write_error
        )
        transport = BleakTransport(
            address="11:22:33:44:55:66",
            write_attempts=write_attempts,
            write_retry_delay=0,
        )
        run(transport.connect())
        return transport, captured["client"]

    def test_transient_error_is_retried_then_succeeds(self, monkeypatch):
        transport, client = self._connected(
            monkeypatch, write_fail_times=2, write_error=_transient_winrt_error()
        )
        run(transport.write(b"\x51\x78"))
        # Only the final, successful write is recorded — the frame is sent once.
        assert client.writes == [(TX_CHARACTERISTIC_UUID, b"\x51\x78", False)]

    def test_transient_error_detected_from_message(self, monkeypatch):
        transport, client = self._connected(
            monkeypatch,
            write_fail_times=1,
            write_error=_transient_winrt_error(via="message"),
        )
        run(transport.write(b"\x01"))
        assert client.writes == [(TX_CHARACTERISTIC_UUID, b"\x01", False)]

    def test_non_transient_error_is_not_retried(self, monkeypatch):
        transport, client = self._connected(
            monkeypatch, write_fail_times=1, write_error=ValueError("nope")
        )
        with pytest.raises(ValueError):
            run(transport.write(b"\x01"))
        assert client.writes == []  # never reached a successful write

    def test_exhausting_attempts_propagates_the_transient_error(self, monkeypatch):
        transport, client = self._connected(
            monkeypatch,
            write_fail_times=5,  # more failures than attempts
            write_error=_transient_winrt_error(),
            write_attempts=3,
        )
        with pytest.raises(OSError):
            run(transport.write(b"\x01"))
        assert client.writes == []


class TestFakeTransportConnection:
    def test_starts_disconnected(self):
        transport = FakeTransport()
        assert transport.connected is False

    def test_connect_marks_connected(self):
        async def scenario():
            transport = FakeTransport()
            await transport.connect()
            return transport

        transport = asyncio.run(scenario())
        assert transport.connected is True

    def test_disconnect_marks_disconnected(self):
        async def scenario():
            transport = FakeTransport()
            await transport.connect()
            await transport.disconnect()
            return transport

        transport = asyncio.run(scenario())
        assert transport.connected is False


class TestFakeTransportWrite:
    def test_records_written_bytes_in_order(self):
        async def scenario():
            transport = FakeTransport()
            await transport.connect()
            await transport.write(b"\x01\x02")
            await transport.write(b"\x03")
            return transport

        transport = asyncio.run(scenario())
        assert transport.written == [b"\x01\x02", b"\x03"]

    def test_all_written_bytes_concatenates_everything(self):
        async def scenario():
            transport = FakeTransport()
            await transport.write(b"\xaa")
            await transport.write(b"\xbb")
            return transport

        transport = asyncio.run(scenario())
        assert transport.all_written_bytes == b"\xaa\xbb"


class TestFakeTransportNotifications:
    def test_injected_notification_invokes_registered_callback(self):
        received = []

        async def scenario():
            transport = FakeTransport()
            await transport.start_notifications(received.append)
            transport.inject_notification(b"\x01\x02")

        asyncio.run(scenario())
        assert received == [b"\x01\x02"]

    def test_no_callback_registered_is_a_silent_noop(self):
        transport = FakeTransport()
        transport.inject_notification(b"\x00")  # must not raise

    def test_stop_notifications_detaches_callback(self):
        received = []

        async def scenario():
            transport = FakeTransport()
            await transport.start_notifications(received.append)
            await transport.stop_notifications()
            transport.inject_notification(b"\x01")

        asyncio.run(scenario())
        assert received == []

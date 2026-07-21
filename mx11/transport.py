"""BLE transport port and its adapters.

``Transport`` is a structural (Protocol) port. ``BleakTransport`` implements
it over real hardware via bleak; ``FakeTransport`` is an in-memory adapter
that records every byte written and can inject RX notifications, which is
what makes the rest of the library testable without any hardware.
"""
import asyncio
from typing import Callable, List, Optional, Protocol

from mx11 import errors

NotificationCallback = Callable[[bytes], None]

DEFAULT_DEVICE_NAME = "MX11"

#: HRESULT the Windows/WinRT BLE stack raises when a write is issued while the
#: stack is momentarily busy ("a method was called at an unexpected time").
#: The write is REJECTED before it reaches the controller, so no bytes are
#: sent — which is exactly why retrying it is safe on a write-without-response
#: link, where a duplicated frame would otherwise corrupt the byte stream.
WINRT_TRANSIENT_WRITE_ERROR = -2147483634

#: Total write attempts (1 = no retry) and the pause between them.
DEFAULT_WRITE_ATTEMPTS = 3
DEFAULT_WRITE_RETRY_DELAY_S = 0.05


def _is_transient_write_error(exc: BaseException) -> bool:
    """True if ``exc`` is the known transient WinRT write glitch.

    bleak may surface it as an OSError with a ``winerror`` attribute or wrap
    it so the HRESULT only survives in the message, so both are checked.
    """
    if getattr(exc, "winerror", None) == WINRT_TRANSIENT_WRITE_ERROR:
        return True
    return str(WINRT_TRANSIENT_WRITE_ERROR) in str(exc)

# Discovered from the connected GATT tree of the real MX11 (see
# docs/PROTOCOL.md section 1). The device advertises af30 but serves ae30 —
# never assume they match, always resolve from the connected tree.
SERVICE_UUID_CANDIDATES = (
    "0000ae30-0000-1000-8000-00805f9b34fb",
    "0000af30-0000-1000-8000-00805f9b34fb",
)
TX_CHARACTERISTIC_UUID = "0000ae01-0000-1000-8000-00805f9b34fb"
RX_CHARACTERISTIC_UUID = "0000ae02-0000-1000-8000-00805f9b34fb"

DEFAULT_CONNECT_TIMEOUT_S = 10.0


class Transport(Protocol):
    """Structural port every printer transport must satisfy."""

    async def connect(self) -> None: ...

    async def disconnect(self) -> None: ...

    async def write(self, data: bytes) -> None: ...

    async def start_notifications(self, callback: NotificationCallback) -> None: ...

    async def stop_notifications(self) -> None: ...


class FakeTransport:
    """In-memory Transport used by tests and by users without hardware."""

    def __init__(self) -> None:
        self.connected = False
        self.written: List[bytes] = []
        self._notification_callback: Optional[NotificationCallback] = None

    async def connect(self) -> None:
        self.connected = True

    async def disconnect(self) -> None:
        self.connected = False

    async def write(self, data: bytes) -> None:
        self.written.append(bytes(data))

    async def start_notifications(self, callback: NotificationCallback) -> None:
        self._notification_callback = callback

    async def stop_notifications(self) -> None:
        self._notification_callback = None

    def inject_notification(self, data: bytes) -> None:
        """Simulate an RX notification from the device (e.g. XOff/XOn)."""
        if self._notification_callback is not None:
            self._notification_callback(bytes(data))

    @property
    def all_written_bytes(self) -> bytes:
        return b"".join(self.written)


class BleakTransport:
    """Transport implementation over real hardware via bleak.

    Not exercised by the test suite (no hardware calls in tests). The
    device is matched by advertised name; characteristics are always
    resolved from the connected GATT tree, never assumed from the
    advertised service UUID (see docs/PROTOCOL.md section 1).
    """

    def __init__(
        self,
        address: Optional[str] = None,
        device_name: str = DEFAULT_DEVICE_NAME,
        timeout: float = DEFAULT_CONNECT_TIMEOUT_S,
        *,
        write_attempts: int = DEFAULT_WRITE_ATTEMPTS,
        write_retry_delay: float = DEFAULT_WRITE_RETRY_DELAY_S,
    ) -> None:
        self._address = address
        self._device_name = device_name
        self._timeout = timeout
        self._write_attempts = write_attempts
        self._write_retry_delay = write_retry_delay
        self._client = None

    async def connect(self) -> None:
        from bleak import BleakClient, BleakScanner

        address = self._address
        if address is None:
            wanted = self._device_name.lower()

            def matches(device, advertisement) -> bool:
                # Clones in this family often append a MAC suffix to the
                # advertised name (e.g. "MX11-1A2B"), and some report the
                # name only in the advertisement, not on the device object.
                for candidate in (device.name, advertisement.local_name):
                    if candidate and wanted in candidate.lower():
                        return True
                return False

            device = await BleakScanner.find_device_by_filter(
                matches, timeout=self._timeout
            )
            if device is None:
                raise errors.PrinterNotFoundError(
                    f"No BLE device advertising as {self._device_name!r} was found"
                )
            address = device.address

        client = BleakClient(address, timeout=self._timeout)
        try:
            await client.connect()
        except Exception as exc:  # bleak raises varied exception types
            raise errors.ConnectionTimeoutError(
                f"Could not connect to {address}: {exc}"
            ) from exc

        if client.services.get_characteristic(TX_CHARACTERISTIC_UUID) is None:
            await client.disconnect()
            raise errors.CharacteristicNotFoundError(
                f"Characteristic {TX_CHARACTERISTIC_UUID} not found on {address}"
            )

        self._client = client

    async def disconnect(self) -> None:
        if self._client is not None:
            await self._client.disconnect()
            self._client = None

    async def write(self, data: bytes) -> None:
        if self._client is None:
            raise errors.NotConnectedError("write() called before connect()")
        attempts = max(1, self._write_attempts)
        for attempt in range(1, attempts + 1):
            try:
                await self._client.write_gatt_char(
                    TX_CHARACTERISTIC_UUID, data, response=False
                )
                return
            except Exception as exc:
                # Retry ONLY the transient WinRT glitch, which rejects the
                # write before any byte is sent. Every other failure — and the
                # final attempt — propagates untouched, so a genuine write
                # error is never masked and no frame is ever duplicated.
                if attempt >= attempts or not _is_transient_write_error(exc):
                    raise
                await asyncio.sleep(self._write_retry_delay)

    async def start_notifications(self, callback: NotificationCallback) -> None:
        if self._client is None:
            raise errors.NotConnectedError(
                "start_notifications() called before connect()"
            )

        async def _handler(_characteristic, data) -> None:
            callback(bytes(data))

        await self._client.start_notify(RX_CHARACTERISTIC_UUID, _handler)

    async def stop_notifications(self) -> None:
        if self._client is not None:
            await self._client.stop_notify(RX_CHARACTERISTIC_UUID)

"""Pure wire-format encoding for the cat-printer family BLE protocol.

Zero I/O, zero third-party imports. Every value here is cross-checked
against docs/PROTOCOL.md (three reference implementations plus the real
MX11 hardware). This module is fully deterministic and is the primary
target of the test suite.
"""

# --- Frame layout -----------------------------------------------------
#
#   51 78 <cmd> 00 <len> 00 <payload...> <crc8(payload)> ff
#
# magic(2) + cmd(1) + reserved(1) + len(1) + reserved(1) + payload(len)
# + crc8(1) + trailer(1)

MAGIC = b"\x51\x78"
TRAILER = 0xFF
MAX_PAYLOAD_LENGTH = 0xFF

# --- CRC-8/SMBUS (poly 0x07, init 0x00, no reflection, xorout 0x00) ---

_CRC8_POLY = 0x07


def crc8(payload: bytes) -> int:
    """Compute CRC-8/SMBUS over ``payload`` (header bytes are never included)."""
    crc = 0
    for byte in payload:
        crc ^= byte
        for _ in range(8):
            if crc & 0x80:
                crc = ((crc << 1) ^ _CRC8_POLY) & 0xFF
            else:
                crc = (crc << 1) & 0xFF
    return crc


def make_command(cmd_id: int, payload: bytes = b"") -> bytes:
    """Build a full command frame for ``cmd_id`` carrying ``payload``."""
    if not 0 <= cmd_id <= 0xFF:
        raise ValueError(f"cmd_id must fit in one byte, got {cmd_id!r}")
    if len(payload) > MAX_PAYLOAD_LENGTH:
        raise ValueError(
            f"payload too long: {len(payload)} bytes, max {MAX_PAYLOAD_LENGTH}"
        )

    frame = bytearray()
    frame += MAGIC
    frame.append(cmd_id)
    frame.append(0x00)
    frame.append(len(payload))
    frame.append(0x00)
    frame += payload
    frame.append(crc8(payload))
    frame.append(TRAILER)
    return bytes(frame)


# --- Command IDs --------------------------------------------------------

CMD_RETRACT_PAPER = 0xA0
CMD_FEED_PAPER = 0xA1
CMD_DRAW_BITMAP_LINE = 0xA2
CMD_GET_DEVICE_STATE = 0xA3
CMD_START_PRINT = 0xA3  # same wire id as CMD_GET_DEVICE_STATE, different payload
CMD_SET_QUALITY = 0xA4
CMD_LATTICE = 0xA6  # start/end distinguished by payload (see below)
CMD_GET_DEVICE_INFO = 0xA8
CMD_UPDATE_DEVICE = 0xA9
CMD_SET_ENERGY = 0xAF
CMD_SPEED = 0xBD  # lower value = faster motor; must be re-sent before feeding
#: 0xBE latches the previously set energy ("apply energy", payload 0x01).
#: rbaron reads the same opcode as an image/text mode selector; both mature
#: clients send payload 0x01 right after set energy, so that is what we do.
CMD_APPLY_ENERGY = 0xBE
CMD_DRAWING_MODE = CMD_APPLY_ENERGY  # same opcode, disputed interpretation
CMD_RLE_ROW = 0xBF

# --- Lattice start/end payloads (identical across all three references) ---

LATTICE_START = bytes.fromhex("AA 55 17 38 44 5F 5F 5F 44 38 2C")
LATTICE_END = bytes.fromhex("AA 55 17 00 00 00 00 00 00 00 17")

# --- Flow-control notifications received on RX (not commands) ---

XOFF_NOTIFICATION = bytes.fromhex("51 78 ae 01 01 00 10 70 ff")
XON_NOTIFICATION = bytes.fromhex("51 78 ae 01 01 00 00 00 ff")

# --- Image row packing --------------------------------------------------

ROW_WIDTH_PX = 384
ROW_WIDTH_BYTES = ROW_WIDTH_PX // 8  # 48


def encode_row(bits) -> bytes:
    """Pack 384 pixel bits into 48 bytes, first pixel of each group as LSB."""
    bits = list(bits)
    if len(bits) != ROW_WIDTH_PX:
        raise ValueError(f"expected {ROW_WIDTH_PX} bits, got {len(bits)}")

    row = bytearray(ROW_WIDTH_BYTES)
    for index, bit in enumerate(bits):
        if bit:
            byte_index, bit_index = divmod(index, 8)
            row[byte_index] |= 1 << bit_index
    return bytes(row)


# --- Chunking -------------------------------------------------------------


def chunk_bytes(data: bytes, size: int) -> list:
    """Split ``data`` into a list of chunks of at most ``size`` bytes each."""
    if size <= 0:
        raise ValueError(f"chunk size must be positive, got {size!r}")
    return [data[i:i + size] for i in range(0, len(data), size)]

"""Tests for mx11.protocol — pure wire-format encoding, zero I/O.

Vectors are taken from docs/PROTOCOL.md, cross-checked against three
reference implementations and the real MX11 hardware.
"""
import pytest

from mx11 import protocol


def _reference_crc8(payload: bytes) -> int:
    """Independent bit-by-bit CRC-8/SMBUS implementation (poly 0x07, init 0x00,
    no reflection, xorout 0x00) used only to cross-check protocol.crc8.
    """
    crc = 0
    for byte in payload:
        crc ^= byte
        for _ in range(8):
            msb_set = crc & 0x80
            crc = (crc << 1) & 0xFF
            if msb_set:
                crc ^= 0x07
    return crc


class TestCrc8:
    def test_zero_payload_byte_yields_zero_crc(self):
        # Derived from the literal start-print frame in PROTOCOL.md section 3:
        # `51 78 a3 00 01 00 00 00 ff` has payload [0x00] and crc byte 0x00.
        assert protocol.crc8(b"\x00") == 0x00

    def test_standard_crc8_smbus_check_vector(self):
        # Catalog check value for CRC-8/SMBUS (poly 0x07, init 0x00, no
        # reflection, xorout 0x00) over the ASCII string "123456789".
        assert protocol.crc8(b"123456789") == 0xF4

    @pytest.mark.parametrize(
        "payload",
        [
            b"",
            b"\x01",
            b"\xff",
            b"\xaa\x55\x17\x38\x44\x5f\x5f\x5f\x44\x38\x2c",  # lattice start
            b"\xaa\x55\x17\x00\x00\x00\x00\x00\x00\x00\x17",  # lattice end
            bytes(range(256)),
            bytes([0x32]),
        ],
    )
    def test_matches_independent_reference_implementation(self, payload):
        assert protocol.crc8(payload) == _reference_crc8(payload)


class TestMakeCommand:
    def test_start_print_matches_literal_frame_from_protocol_doc(self):
        frame = protocol.make_command(protocol.CMD_START_PRINT, b"\x00")
        assert frame == bytes.fromhex("51 78 a3 00 01 00 00 00 ff")

    def test_frame_layout_fields(self):
        payload = b"\x11\x22\x33"
        frame = protocol.make_command(0xA4, payload)

        assert frame[0:2] == protocol.MAGIC
        assert frame[2] == 0xA4  # cmd id
        assert frame[3] == 0x00  # reserved
        assert frame[4] == len(payload)  # payload length
        assert frame[5] == 0x00  # reserved
        assert frame[6:6 + len(payload)] == payload
        assert frame[6 + len(payload)] == protocol.crc8(payload)
        assert frame[-1] == 0xFF  # trailer
        assert len(frame) == 8 + len(payload)

    def test_empty_payload(self):
        frame = protocol.make_command(0xA3, b"")
        assert frame == bytes.fromhex("51 78 a3 00 00 00 00 ff")

    def test_rejects_payload_longer_than_255_bytes(self):
        with pytest.raises(ValueError):
            protocol.make_command(0xA2, bytes(256))

    def test_accepts_payload_of_exactly_255_bytes(self):
        frame = protocol.make_command(0xA2, bytes(255))
        assert frame[4] == 255
        assert len(frame) == 8 + 255

    @pytest.mark.parametrize("cmd_id", [-1, 256])
    def test_rejects_cmd_id_outside_one_byte_range(self, cmd_id):
        with pytest.raises(ValueError):
            protocol.make_command(cmd_id, b"")


class TestCommandConstants:
    @pytest.mark.parametrize(
        "name, expected",
        [
            ("CMD_RETRACT_PAPER", 0xA0),
            ("CMD_FEED_PAPER", 0xA1),
            ("CMD_DRAW_BITMAP_LINE", 0xA2),
            ("CMD_GET_DEVICE_STATE", 0xA3),
            ("CMD_START_PRINT", 0xA3),
            ("CMD_SET_QUALITY", 0xA4),
            ("CMD_LATTICE", 0xA6),
            ("CMD_GET_DEVICE_INFO", 0xA8),
            ("CMD_UPDATE_DEVICE", 0xA9),
            ("CMD_SET_ENERGY", 0xAF),
            ("CMD_SPEED", 0xBD),
            ("CMD_DRAWING_MODE", 0xBE),
            ("CMD_RLE_ROW", 0xBF),
        ],
    )
    def test_command_id_value(self, name, expected):
        assert getattr(protocol, name) == expected

    def test_lattice_start_payload(self):
        assert protocol.LATTICE_START == bytes.fromhex(
            "AA 55 17 38 44 5F 5F 5F 44 38 2C"
        )

    def test_lattice_end_payload(self):
        assert protocol.LATTICE_END == bytes.fromhex(
            "AA 55 17 00 00 00 00 00 00 00 17"
        )

    def test_xoff_notification(self):
        assert protocol.XOFF_NOTIFICATION == bytes.fromhex(
            "51 78 ae 01 01 00 10 70 ff"
        )

    def test_xon_notification(self):
        assert protocol.XON_NOTIFICATION == bytes.fromhex(
            "51 78 ae 01 01 00 00 00 ff"
        )


class TestEncodeRow:
    def test_rejects_wrong_bit_count(self):
        with pytest.raises(ValueError):
            protocol.encode_row([0] * 383)

    def test_all_zero_bits_yields_48_zero_bytes(self):
        row = protocol.encode_row([0] * 384)
        assert row == bytes(48)

    def test_all_set_bits_yields_48_0xff_bytes(self):
        row = protocol.encode_row([1] * 384)
        assert row == bytes([0xFF] * 48)

    def test_first_pixel_of_group_is_lsb(self):
        bits = [0] * 384
        bits[0] = 1
        row = protocol.encode_row(bits)
        assert row[0] == 0b00000001
        assert row[1:] == bytes(47)

    def test_eighth_pixel_of_group_is_msb(self):
        bits = [0] * 384
        bits[7] = 1
        row = protocol.encode_row(bits)
        assert row[0] == 0b10000000
        assert row[1:] == bytes(47)

    def test_second_byte_covers_pixels_eight_to_fifteen(self):
        bits = [0] * 384
        bits[8] = 1  # first pixel of the second group -> LSB of second byte
        row = protocol.encode_row(bits)
        assert row[1] == 0b00000001
        assert row[0] == 0
        assert row[2:] == bytes(46)

    def test_row_length_is_always_48_bytes(self):
        row = protocol.encode_row([1, 0] * 192)
        assert len(row) == 48


class TestChunkBytes:
    def test_splits_at_configured_boundary(self):
        data = bytes(263)
        chunks = protocol.chunk_bytes(data, 200)
        assert [len(c) for c in chunks] == [200, 63]
        assert b"".join(chunks) == data

    def test_exact_multiple_of_chunk_size(self):
        chunks = protocol.chunk_bytes(bytes(400), 200)
        assert [len(c) for c in chunks] == [200, 200]

    def test_data_shorter_than_chunk_size_is_a_single_chunk(self):
        chunks = protocol.chunk_bytes(bytes(10), 200)
        assert chunks == [bytes(10)]

    def test_rejects_non_positive_chunk_size(self):
        with pytest.raises(ValueError):
            protocol.chunk_bytes(bytes(10), 0)

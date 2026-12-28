"""Tests for the platform-tolerant db0_vfs loader and LZO fallback."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import db0_vfs


class LzoFallbackTests(unittest.TestCase):
    # Vectors produced with liblzo2 lzo1x_1_compress.
    VECTORS = [
        (b"hello world hello world hello",
         "2e68656c6c6f20776f726c642068656c6c6f20776f726c642068656c6c6f110000"),
        (b"A" * 1000,
         "02414141414120000000b610000c414141414141414141414141414141110000"),
    ]

    def test_known_vectors(self):
        for plain, comp_hex in self.VECTORS:
            self.assertEqual(
                db0_vfs.lzo1x_decompress_py(bytes.fromhex(comp_hex), len(plain)),
                plain,
            )

    def test_truncated_stream_rejected(self):
        with self.assertRaises(ValueError):
            db0_vfs.lzo1x_decompress_py(b"\x2ehello", 29)

    def test_implausible_size_rejected(self):
        with self.assertRaises(ValueError):
            db0_vfs.lzo1x_decompress_py(b"\x11\x00\x00", db0_vfs.MAX_ENTRY_SIZE + 1)

    def test_module_imports_without_native_libs(self):
        # Importing must never crash just because a native helper is
        # missing; warnings are collected instead.
        self.assertIsInstance(db0_vfs.NATIVE_WARNINGS, list)


def _lzo_m3_match(length: int, offset: int) -> bytes:
    """Encode an LZO1X M3 match (state 32..63) with a long length/offset."""
    assert length >= 3 and offset >= 1
    body = length - 2
    if body < 31:
        out = bytes([32 + body])
    else:
        zeros, rem = divmod(body - 31, 255)
        if rem == 0:
            zeros -= 1
            rem += 255
        out = bytes([32]) + b"\x00" * zeros + bytes([rem])
    le16 = (offset - 1) << 2
    out += bytes([le16 & 0xFF, (le16 >> 8) & 0xFF])
    return out


def _lzo_m4_match(length: int, offset: int, high_bit: bool = False) -> bytes:
    """Encode an LZO1X M4 match (state 16..31, offset >= 0x4000)."""
    assert 3 <= length <= 9 and offset >= 0x4000
    t = 16 | (length - 2) | (8 if high_bit else 0)
    field = offset - 0x4000 - (0x4000 if high_bit else 0)
    second = (field >> 6) & 0xFF
    first = (field & 0x3F) << 2  # low two bits become the next state (0)
    return bytes([t, first, second])


def _lzo_lit_run(data: bytes) -> bytes:
    """Encode 4..18 literals using a post-match literal state."""
    assert 4 <= len(data) <= 18
    return bytes([len(data) - 3]) + data


class LzoM4OffsetRegressionTests(unittest.TestCase):
    """M4 matches must use the 0x4000 offset base.

    The pure-Python fallback used the bare 16-bit field as the match
    offset, so any match at distance >= 0x4000 copied from the wrong
    position and silently returned corrupted bytes (no exception).
    """

    def _m4_stream(self, offset: int, high_bit: bool = False) -> bytes:
        # 0x1000 'A', then 0x4000 'B', then enough 'B' to reach `offset`,
        # then one M4 match at `offset` copying position 0 ('A').
        stream = bytes([4 + 17]) + b"A" * 4
        stream += _lzo_m3_match(0x0FFC, 1)              # 0x1000 A
        stream += _lzo_lit_run(b"B" * 4)                # 4 B
        stream += _lzo_m3_match(0x3FFC, 1)              # 0x5000 total
        if offset > 0x5000:
            stream += _lzo_m3_match(offset - 0x5000, 1)  # extend with B
        stream += _lzo_m4_match(9, offset, high_bit=high_bit)
        stream += bytes([17, 0x00, 0x00])               # EOF marker
        return stream

    def test_m4_match_large_offset_uses_0x4000_base(self):
        # Correct offset 0x5000 reads position 0 ('A'); the old bare-field
        # offset 0x1000 read position 0x4000 ('B') and corrupted the tail.
        stream = self._m4_stream(0x5000)
        expected = b"A" * 0x1000 + b"B" * 0x4000 + b"A" * 9
        self.assertEqual(
            db0_vfs.lzo1x_decompress_py(stream, len(expected)), expected
        )

    def test_m4_match_high_bit_offset_uses_0x4000_base(self):
        # Offset 0x8000 (base 0x4000 + high-bit term 0x4000, field 0):
        # correct reads position 0 ('A'); old code used the bare
        # 0x4000 high-bit term and read position 0x4000 ('B').
        stream = self._m4_stream(0x8000, high_bit=True)
        expected = b"A" * 0x1000 + b"B" * 0x7000 + b"A" * 9
        self.assertEqual(
            db0_vfs.lzo1x_decompress_py(stream, len(expected)), expected
        )


if __name__ == "__main__":
    unittest.main()

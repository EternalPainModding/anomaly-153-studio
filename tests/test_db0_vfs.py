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


if __name__ == "__main__":
    unittest.main()

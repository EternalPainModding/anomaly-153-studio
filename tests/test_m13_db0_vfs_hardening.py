"""M1.3 hardening tests for ``backend/db0_vfs.py`` (CODE_REVIEW.md M-4).

Covers the two db0_vfs behaviours that previously lacked targeted tests:

* CRC32 verification on extract: a payload whose stored TOC CRC does not
  match the decompressed bytes must raise ``RuntimeError`` (no silent
  delivery of corrupted data), while a matching CRC returns the data.
* Tight archive-name globbing: the old ``*.db*`` glob indexed
  ``x.db0.tmp``, ``x.dbx`` and backups; ``is_db0_archive_path`` now only
  accepts real archives with a numeric suffix (``configs.db0``).

All fixtures are synthetic -- no game files needed.
"""
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import db0_vfs


def _chunk(cid: int, payload: bytes) -> bytes:
    """Build one .db0 chunk (chunk_id, size, payload), uncompressed."""
    return struct.pack("<II", cid, len(payload)) + payload


def _toc_entry(name: bytes, size_real: int, size_compr: int, crc: int,
               offset: int) -> bytes:
    """Build one TOC record block (uint16 block_size + fixed fields + name + offset)."""
    body = struct.pack("<III", size_real, size_compr, crc) + name
    body += struct.pack("<I", offset)
    return struct.pack("<H", len(body)) + body


def _make_stored_archive(td: str, payload: bytes, crc: int, name: str = "test.db0") -> Path:
    """Write a minimal valid .db0: chunk 666 header, chunk 0 stored payload,
    chunk 1 uncompressed TOC with a single entry pointing at the payload.

    Returns the archive path. ``crc`` is the TOC-recorded CRC (may be wrong
    on purpose to exercise the mismatch path)."""
    archive = Path(td) / name
    header = b"[header]\nprefix =\n"
    # Entry offset = start of the chunk-0 payload body.
    offset = 8 + len(header) + 8
    toc = _toc_entry(b"configs\\test.ltx", len(payload), len(payload), crc, offset)
    data = (_chunk(666, header) + _chunk(0, payload) + _chunk(1, toc))
    archive.write_bytes(data)
    return archive


class Db0ArchiveNameGlobTests(unittest.TestCase):
    def test_accepts_real_numeric_suffix_archives(self):
        with tempfile.TemporaryDirectory() as td:
            for name in ("configs.db0", "configs.db1", "gamedata.db99"):
                p = Path(td) / name
                p.write_bytes(b"")
                self.assertTrue(db0_vfs.is_db0_archive_path(p), name)

    def test_rejects_non_archive_db_star_names(self):
        # The old *.db* glob would have indexed these; the tight glob must not.
        with tempfile.TemporaryDirectory() as td:
            for name in ("x.db0.tmp", "x.dbx", "foo.db", "archive.db.bak",
                         "db.configs.tmp", ".hidden.db0", "db0", "README.db0.md"):
                p = Path(td) / name
                p.write_bytes(b"")
                self.assertFalse(db0_vfs.is_db0_archive_path(p), name)

    def test_rejects_missing_and_directory_paths(self):
        self.assertFalse(db0_vfs.is_db0_archive_path("/nonexistent/archive.db0"))
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "notadem.db0"
            d.mkdir()
            self.assertFalse(db0_vfs.is_db0_archive_path(d))


class Db0ExtractCrcTests(unittest.TestCase):
    def test_crc_match_returns_data(self):
        with tempfile.TemporaryDirectory() as td:
            payload = b"[test]\nenabled = true\n"
            crc = db0_vfs.zlib.crc32(payload) & 0xFFFFFFFF
            archive = _make_stored_archive(td, payload, crc)
            entries = db0_vfs.read_db0_toc(str(archive))
            self.assertEqual(len(entries), 1)
            out = db0_vfs.extract_db0_entry(entries[0])
            self.assertEqual(out, payload)

    def test_crc_mismatch_raises_runtime_error(self):
        with tempfile.TemporaryDirectory() as td:
            payload = b"[test]\nenabled = true\n"
            crc = db0_vfs.zlib.crc32(payload) & 0xFFFFFFFF
            wrong_crc = crc ^ 0xFFFFFFFF  # guaranteed different
            self.assertNotEqual(wrong_crc, 0)  # crc==0 means "not recorded"
            archive = _make_stored_archive(td, payload, wrong_crc)
            entries = db0_vfs.read_db0_toc(str(archive))
            with self.assertRaises(RuntimeError) as ctx:
                db0_vfs.extract_db0_entry(entries[0])
            self.assertIn("CRC32 mismatch", str(ctx.exception))

    def test_empty_entry_with_nonzero_crc_raises(self):
        with tempfile.TemporaryDirectory() as td:
            archive = Path(td) / "empty.db0"
            header = b"[header]\nprefix =\n"
            toc = _toc_entry(b"configs\\empty.ltx", 0, 0, 0x12345678, 0)
            archive.write_bytes(_chunk(666, header) + _chunk(0, b"") + _chunk(1, toc))
            entries = db0_vfs.read_db0_toc(str(archive))
            self.assertEqual(len(entries), 1)
            with self.assertRaises(RuntimeError) as ctx:
                db0_vfs.extract_db0_entry(entries[0])
            self.assertIn("CRC32 mismatch", str(ctx.exception))

    def test_pack_and_extract_crc_round_trip(self):
        # pack_directory_to_db0 writes a real CRC per file; extract must
        # verify it and return the exact bytes.
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "src" / "configs" / "items"
            src.mkdir(parents=True)
            # write_bytes keeps LF intact on Windows (write_text would
            # translate "\n" to "\r\n", breaking the exact-bytes assertion).
            (src / "item.ltx").write_bytes(b"[itm]\n")
            out = Path(td) / "out.db0"
            result = db0_vfs.pack_directory_to_db0(src, out, header_prefix="items")
            self.assertTrue(result["ok"], result)
            entries = db0_vfs.read_db0_toc(str(out))
            self.assertTrue(entries)
            entry = entries[0]
            self.assertNotEqual(entry.crc, 0)
            data = db0_vfs.extract_db0_entry(entry)
            self.assertEqual(data, b"[itm]\n")


if __name__ == "__main__":
    unittest.main()

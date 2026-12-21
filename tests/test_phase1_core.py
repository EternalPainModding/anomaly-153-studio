"""Phase-1 core tests: malformed DB0 TOCs and quest-graph validation.

These use only synthetic fixtures -- no game files needed.  The DB0
parser must treat archives as untrusted input: truncated or manipulated
tables of contents must never crash the process or trigger implausible
allocations, and the quest validator must flag dangling edges, orphans,
softlock cycles and broken condlists.
"""
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import db0_vfs
import v010_core_service as v010


def make_toc_entry(name: bytes, size_real=4, size_compr=4, crc=0, offset=64):
    body = struct.pack("<III", size_real, size_compr, crc) + name
    body += struct.pack("<I", offset)
    return struct.pack("<H", len(body)) + body


class TocParserTests(unittest.TestCase):
    def test_valid_entry_parsed(self):
        toc = make_toc_entry(b"configs\\system.ltx")
        entries = db0_vfs.parse_toc_bytes(toc, "a.db0", "")
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].vfs_path, "configs/system.ltx")
        self.assertEqual(entries[0].offset, 64)

    def test_empty_and_tiny_toc(self):
        self.assertEqual(db0_vfs.parse_toc_bytes(b"", "a.db0", ""), [])
        self.assertEqual(db0_vfs.parse_toc_bytes(b"\x01", "a.db0", ""), [])

    def test_truncated_entry_stops_cleanly(self):
        toc = make_toc_entry(b"a.txt")[:6]  # cut inside the entry
        self.assertEqual(db0_vfs.parse_toc_bytes(toc, "a.db0", ""), [])

    def test_implausible_block_size_stops_cleanly(self):
        # bsz smaller than the fixed 16-byte record, and bsz beyond data.
        self.assertEqual(
            db0_vfs.parse_toc_bytes(struct.pack("<H", 4) + b"xxxx", "a.db0", ""),
            [],
        )
        self.assertEqual(
            db0_vfs.parse_toc_bytes(struct.pack("<H", 60000) + b"xxxx", "a.db0", ""),
            [],
        )

    def test_garbage_toc_does_not_crash(self):
        toc = bytes(range(256)) * 4
        entries = db0_vfs.parse_toc_bytes(toc, "a.db0", "")
        self.assertIsInstance(entries, list)

    def test_oversized_toc_chunk_rejected(self):
        # Chunk 1 header claims a TOC larger than MAX_TOC_SIZE: the reader
        # must refuse instead of trying to read/allocate it.
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "evil.db0"
            archive.write_bytes(
                struct.pack("<II", 1, db0_vfs.MAX_TOC_SIZE + 1) + b"junk"
            )
            self.assertEqual(db0_vfs.read_db0_toc(str(archive)), [])

    def test_truncated_archive_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "tiny.db0"
            archive.write_bytes(b"\x01\x00\x00")
            self.assertEqual(db0_vfs.read_db0_toc(str(archive)), [])

    def test_oversized_entry_extraction_refused(self):
        entry = db0_vfs.Db0Entry(
            vfs_path="evil.bin",
            archive_path="does-not-matter.db0",
            offset=64,
            size_real=db0_vfs.MAX_ENTRY_SIZE + 1,
            size_compr=16,
            crc=0,
            prefix="",
        )
        with self.assertRaises(RuntimeError):
            db0_vfs.extract_db0_entry(entry)


def codes(result):
    return {issue["code"] for issue in result["issues"]}


class QuestGraphValidatorTests(unittest.TestCase):
    def test_valid_dialog_graph(self):
        result = v010.validate_quest_or_dialog_graph({
            "id": "dlg",
            "nodes": [{"id": "phr_0"}, {"id": "phr_1"}, {"id": "phr_2"}],
            "edges": [
                {"from": "phr_0", "to": "phr_1"},
                {"from": "phr_1", "to": "phr_2"},
            ],
        })
        self.assertTrue(result["ok"], result["issues"])
        self.assertEqual(result["error_count"], 0)

    def test_dangling_edge_flagged(self):
        result = v010.validate_quest_or_dialog_graph({
            "nodes": [{"id": "phr_0"}],
            "edges": [{"from": "phr_0", "to": "missing"}],
        })
        self.assertIn("DANGLING_EDGE", codes(result))
        self.assertFalse(result["ok"])

    def test_orphan_phrase_flagged(self):
        result = v010.validate_quest_or_dialog_graph({
            "nodes": [{"id": "phr_0"}, {"id": "phr_1"}, {"id": "phr_orphan"}],
            "edges": [{"from": "phr_0", "to": "phr_1"}],
        })
        self.assertIn("ORPHAN_UNREACHABLE_NODE", codes(result))

    def test_cycle_without_exit_is_softlock(self):
        result = v010.validate_quest_or_dialog_graph({
            "nodes": [{"id": "a"}, {"id": "b"}],
            "edges": [
                {"from": "a", "to": "b"},
                {"from": "b", "to": "a"},
            ],
        })
        self.assertIn("SOFTLOCK_INFINITE_LOOP", codes(result))
        self.assertFalse(result["ok"])

    def test_cycle_with_exit_is_not_softlock(self):
        result = v010.validate_quest_or_dialog_graph({
            "nodes": [{"id": "phr_0"}, {"id": "loop"}, {"id": "end"}],
            "edges": [
                {"from": "phr_0", "to": "loop"},
                {"from": "loop", "to": "loop"},
                {"from": "loop", "to": "end"},
            ],
        })
        self.assertNotIn("SOFTLOCK_INFINITE_LOOP", codes(result))

    def test_broken_condlist_flagged(self):
        result = v010.validate_quest_or_dialog_graph({
            "nodes": [
                {"id": "phr_0", "precondition": "{+info"},
                {"id": "phr_1"},
            ],
            "edges": [{"from": "phr_0", "to": "phr_1"}],
        })
        self.assertIn("INVALID_CONDLIST_SYNTAX", codes(result))

    def test_empty_graph_is_ok(self):
        result = v010.validate_quest_or_dialog_graph({"nodes": [], "edges": []})
        self.assertTrue(result["ok"])
        self.assertEqual(result["node_count"], 0)


if __name__ == "__main__":
    unittest.main()

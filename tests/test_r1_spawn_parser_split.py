#!/usr/bin/env python3
"""R1 refactor guard: spawn_parser.py is a thin re-export shell.

The 849-line monolith was split into reader/cse/graph/patrols/document
modules.  This test locks the public surface (historical names importable
from the facade), proves the facade owns no implementation, and proves
facade outputs equal their owning modules.
"""
from __future__ import annotations

import math
import re
import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
TESTS = ROOT / "tests"
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(TESTS))

import spawn_parser as facade  # noqa: E402
import spawn_parser_cse as cse  # noqa: E402
import spawn_parser_document as document  # noqa: E402
import spawn_parser_graph as graph  # noqa: E402
import spawn_parser_patrols as patrols  # noqa: E402
import spawn_parser_reader as reader  # noqa: E402
import test_spawn_parser as fixtures  # noqa: E402


class TestSpawnParserSplitFacade(unittest.TestCase):
    def test_historical_names_are_owned_by_focused_modules(self):
        pairs = [
            (facade.MAX_SPAWN_FILE_BYTES, reader.MAX_SPAWN_FILE_BYTES),
            (facade.MAX_ENTITIES, reader.MAX_ENTITIES),
            (facade.MAX_PATROLS, reader.MAX_PATROLS),
            (facade.MAX_PATROL_POINTS, reader.MAX_PATROL_POINTS),
            (facade.MAX_GRAPH_VERTICES, reader.MAX_GRAPH_VERTICES),
            (facade.MAX_GRAPH_LEVELS, reader.MAX_GRAPH_LEVELS),
            (facade.MAX_STRING_BYTES, reader.MAX_STRING_BYTES),
            (facade.MAX_CUSTOM_DATA_BYTES, reader.MAX_CUSTOM_DATA_BYTES),
            (facade.MAX_CHUNKS, reader.MAX_CHUNKS),
            (facade._COMPRESSED_FLAG, reader._COMPRESSED_FLAG),
            (facade._U16_NONE, reader._U16_NONE),
            (facade._U32_NONE, reader._U32_NONE),
            (facade.SpawnParseError, reader.SpawnParseError),
            (facade._Reader, reader._Reader),
            (facade._iter_chunks, reader._iter_chunks),
            (facade._guid_hex, reader._guid_hex),
            (facade._check_finite, reader._check_finite),
            (facade._parse_cse, cse._parse_cse),
            (facade._parse_level_changer_tail,
             cse._parse_level_changer_tail),
            (facade._try_changer_dest, cse._try_changer_dest),
            (facade._parse_game_graph, graph._parse_game_graph),
            (facade._parse_patrols, patrols._parse_patrols),
            (facade._parse_patrol_point, patrols._parse_patrol_point),
            (facade._parse_alife_entities,
             document._parse_alife_entities),
            (facade._parse_position_records,
             document._parse_position_records),
            (facade.parse_all_spawn, document.parse_all_spawn),
            (facade.parse_level_spawn, document.parse_level_spawn),
            (facade.math, math),
            (facade.struct, struct),
        ]
        for got, expected in pairs:
            self.assertIs(got, expected)

    def test_facade_is_a_pure_re_export_shell(self):
        src = (BACKEND / "spawn_parser.py").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"^def ", src, re.M),
                        "facade must not define functions")
        self.assertIsNone(re.search(r"^class ", src, re.M),
                        "facade must not define classes")
        self.assertLess(len(src.splitlines()), 250)
        # The implementation and data tables must live in the owners.
        self.assertNotIn("def parse_all_spawn", src)
        self.assertNotIn("def parse_level_spawn", src)
        self.assertNotIn("class SpawnParseError", src)
        self.assertNotIn("MAX_SPAWN_FILE_BYTES = ", src)
        # New modules stay within the ~450-line new-file cap.
        for name in (
            "spawn_parser_reader.py",
            "spawn_parser_cse.py",
            "spawn_parser_graph.py",
            "spawn_parser_patrols.py",
            "spawn_parser_document.py",
        ):
            self.assertLessEqual(
                len((BACKEND / name).read_text(encoding="utf-8").splitlines()),
                450, name)

    def test_facade_delegates_parse_equivalently(self):
        data = fixtures.all_spawn()
        via_facade = facade.parse_all_spawn(data)
        via_owner = document.parse_all_spawn(data)
        self.assertEqual(via_facade, via_owner)
        self.assertEqual(via_facade["header"]["entity_count"], 2)
        self.assertEqual(via_facade["entities"][1]["level"], "l01_escape")
        self.assertEqual(
            via_facade["entities"][1]["level_changer"]["dest_level"],
            "l02_garbage")
        self.assertEqual(len(via_facade["patrols"]), 1)

        graph_point = fixtures.cse(
            section="graph_point", name="esc_graph_point",
            gvid=0xFFFF, lvid=0xFFFFFFFF, object_id=0xFFFF)
        cut = graph_point.index(struct.pack("<I", 12)) + 4
        graph_point = graph_point[:cut] + b"\x00" * 12
        level_data = fixtures.chunk(0, fixtures.cse()) \
            + fixtures.chunk(1, graph_point)
        self.assertEqual(facade.parse_level_spawn(level_data, "l01_escape"),
                         document.parse_level_spawn(level_data, "l01_escape"))

        bad = b"\x01\x02\x03"
        with self.assertRaises(facade.SpawnParseError) as facade_ctx:
            facade.parse_all_spawn(bad)
        with self.assertRaises(document.SpawnParseError) as owner_ctx:
            document.parse_all_spawn(bad)
        self.assertEqual(facade_ctx.exception.code, owner_ctx.exception.code)
        self.assertEqual(facade_ctx.exception.offset, owner_ctx.exception.offset)


if __name__ == "__main__":
    unittest.main()
"""Paket B: all.spawn/level.spawn read parser + spawn data service.

Synthetic fixtures are built byte-by-byte from the documented format
(backend/spawn_parser.py module docstring); corrupt-input cases must
raise SpawnParseError with a stable code, never crash or fake-succeed.
The real-data test is env-gated (ANOMALY_STUDIO_SPAWN_TESTDATA pointing
at an installation root with gamedata/spawns/all.spawn) and read-only.
"""
import json
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import spawn_data_service
import spawn_parser
from spawn_parser import SpawnParseError


def chunk(cid, body):
    return struct.pack("<II", cid, len(body)) + body


def z(text):
    return text.encode("cp1251") + b"\x00"


def cse(section="campfire", name="test_campfire", pos=(1.0, 2.0, 3.0),
        gvid=1, lvid=42, object_id=0, spawn_id=200, custom="",
        tail=b"\x01\x02\x03"):
    body = struct.pack("<H", 1) + z(section) + z(name)
    body += bytes([0, 254])
    body += struct.pack("<3f", *pos) + struct.pack("<3f", 0.0, 1.5, 0.0)
    body += struct.pack("<7H", 0, 0xFFFF, 0xFFFF, 0xFFFF, 0x21, 128, 0xFFFF)
    body += struct.pack("<I", 12)
    body += struct.pack("<3H", object_id, spawn_id, gvid)
    body += struct.pack("<f", 5.6)
    body += struct.pack("<II", 1, lvid)
    body += struct.pack("<I", 0xFFFFFF3E)
    body += z(custom)
    body += struct.pack("<II", 0xFFFFFFFF, 0xFFFFFFFF)
    body += tail
    return body


def changer_tail(dest_level="l02_garbage", dest_gvid=2, dest_lvid=777):
    # restrictor_type=1, shape_kind=1 (box), 48-byte matrix, raw byte,
    # then destination block (see spawn_parser._parse_level_changer_tail)
    body = bytes([1, 1]) + b"\x00" * 48 + b"\x00"
    body += struct.pack("<HI", dest_gvid, dest_lvid)
    body += struct.pack("<3f", 10.0, 0.0, -5.0)
    body += struct.pack("<3f", 0.0, 3.14, 0.0)
    body += z(dest_level) + z("gar_actor_spawn")
    body += bytes([1, 1]) + z("level_changer_invitation")
    body += struct.pack("<H", 26)
    return body


def game_graph():
    levels = [("l01_escape", 1, "level01"), ("l02_garbage", 2, "level02")]
    body = struct.pack("<BHI", 10, 3, 4) + struct.pack("<I", 100)
    body += bytes(range(16)) + bytes([len(levels)])
    for name, level_id, section in levels:
        body += z(name) + struct.pack("<3f", 0.0, 1000.0, 0.0)
        body += bytes([level_id]) + z(section) + bytes(range(16, 32))
    # vertices: gvid0/1 -> l01_escape, gvid2 -> l02_garbage
    for gvid, level_id, lvid in ((0, 1, 100), (1, 1, 42), (2, 2, 777)):
        body += struct.pack("<3f", float(gvid), 0.0, 0.0)
        body += struct.pack("<3f", float(gvid), 1000.0, 0.0)
        body += bytes([level_id]) + struct.pack("<I", lvid) + b"\x00" * 13
    body += b"\x00" * 64  # edges/death points: measured, not decoded
    return body


def patrol_record(index=0, name="esc_way"):
    point_body = chunk(0, struct.pack("<I", 0)) + chunk(
        1, z("wp00") + struct.pack("<3f", 1.0, 2.0, 3.0)
        + struct.pack("<II", 0, 4242) + struct.pack("<H", 0x5500))
    points = chunk(0, point_body)
    inner = chunk(0, struct.pack("<I", 1)) + chunk(1, points) \
        + chunk(2, b"\x00" * 8)
    body = struct.pack("<II", 0, len(name) + 1) + z(name) + chunk(1, inner)
    return chunk(index, body)


def all_spawn(entities=None, patrols=None, graph=True):
    if entities is None:
        entities = [
            cse(),
            cse(section="level_changer", name="esc_to_garbage",
                gvid=1, lvid=42, object_id=1,
                custom="[pt_move_if_reject]\npath = esc_way\n",
                tail=changer_tail()),
        ]
    records = b""
    for i, ent in enumerate(entities):
        wrapper = struct.pack("<IIHHHHH", 0, 2, i, 1, 0, 200 + i, 0)
        spawn_chunk = chunk(0, struct.pack("<H", len(ent)) + ent)
        update_chunk = chunk(1, struct.pack("<I", 2))
        records += chunk(i, wrapper + spawn_chunk + update_chunk)
    alife = chunk(0, struct.pack("<I", len(entities))) + chunk(1, records)
    if patrols is None:
        patrols = [patrol_record()]
    patrol_body = chunk(0, struct.pack("<I", len(patrols))) \
        + chunk(1, b"".join(patrols))
    header = struct.pack("<I", 10) + bytes(range(16)) \
        + bytes(range(16)) + struct.pack("<II", len(entities), 2)
    position_records = struct.pack("<I", 1) \
        + struct.pack("<3fIf", 1.0, 2.0, 3.0, 99, 17.5)
    parts = [chunk(0, header), chunk(1, alife),
             chunk(2, position_records), chunk(3, patrol_body)]
    if graph:
        parts.append(chunk(4, game_graph()))
    return b"".join(parts)


class AllSpawnParseTests(unittest.TestCase):
    def test_full_parse(self):
        result = spawn_parser.parse_all_spawn(all_spawn())
        self.assertEqual(result["header"]["entity_count"], 2)
        self.assertEqual(result["header"]["level_count"], 2)
        self.assertEqual(result["warnings"], [])
        camp, changer = result["entities"]
        self.assertEqual(camp["section"], "campfire")
        self.assertEqual(camp["position"], [1.0, 2.0, 3.0])
        self.assertEqual(camp["game_vertex_id"], 1)
        self.assertEqual(camp["level_vertex_id"], 42)
        self.assertEqual(camp["level"], "l01_escape")
        self.assertEqual(camp["level_id"], 1)
        self.assertIsNone(camp["story_id"])
        dest = changer["level_changer"]
        self.assertEqual(dest["dest_level"], "l02_garbage")
        self.assertEqual(dest["dest_graph_point"], "gar_actor_spawn")
        self.assertEqual(dest["dest_game_vertex_id"], 2)
        self.assertEqual(dest["dest_level_vertex_id"], 777)
        self.assertEqual(result["graph"]["vertex_count"], 3)
        self.assertEqual(result["graph"]["levels"][0]["vertex_count"], 2)
        self.assertEqual(result["position_records"]["count"], 1)
        self.assertEqual(len(result["patrols"]), 1)
        point = result["patrols"][0]["points"][0]
        self.assertEqual(point["name"], "wp00")
        self.assertEqual(point["level_vertex_id"], 4242)

    def test_missing_graph_warns_but_parses(self):
        result = spawn_parser.parse_all_spawn(all_spawn(graph=False))
        self.assertIsNone(result["graph"])
        self.assertIsNone(result["entities"][0]["level"])
        self.assertTrue(any("game graph" in w for w in result["warnings"]))

    def test_gvid_out_of_graph_flagged(self):
        result = spawn_parser.parse_all_spawn(
            all_spawn(entities=[cse(gvid=60000)]))
        self.assertTrue(result["entities"][0]["gvid_out_of_graph"])
        self.assertIsNone(result["entities"][0]["level"])


class LevelSpawnParseTests(unittest.TestCase):
    def test_level_spawn_with_graph_point(self):
        graph_point = cse(section="graph_point", name="esc_graph_point",
                          gvid=0xFFFF, lvid=0xFFFFFFFF, object_id=0xFFFF)
        # graph_point CSE ends after the const field + small tail
        cut = graph_point.index(struct.pack("<I", 12)) + 4
        graph_point = graph_point[:cut] + b"\x00" * 12
        data = chunk(0, cse()) + chunk(1, graph_point)
        result = spawn_parser.parse_level_spawn(data, "l01_escape")
        self.assertEqual(len(result["entities"]), 2)
        gp = result["entities"][1]
        self.assertFalse(gp["alife_head_present"])
        self.assertIsNone(gp["game_vertex_id"])
        self.assertEqual(gp["level"], "l01_escape")


class CorruptInputTests(unittest.TestCase):
    def assert_code(self, code, fn, data):
        with self.assertRaises(SpawnParseError) as ctx:
            fn(data)
        self.assertEqual(ctx.exception.code, code)

    def test_empty_and_garbage(self):
        self.assert_code("EMPTY_FILE",
                         lambda d: spawn_parser.parse_level_spawn(d), b"")
        self.assert_code("TRAILING_GARBAGE",
                         spawn_parser.parse_all_spawn, b"\x01\x02\x03")
        self.assert_code("MISSING_CHUNK",
                         spawn_parser.parse_all_spawn, chunk(9, b"1234"))

    def test_chunk_overrun_and_compressed(self):
        self.assert_code("CHUNK_OVERRUN", spawn_parser.parse_all_spawn,
                         struct.pack("<II", 0, 9999) + b"short")
        self.assert_code(
            "COMPRESSED_CHUNK", spawn_parser.parse_all_spawn,
            chunk(0x80000000, b"1234"))

    def test_truncated_entity(self):
        data = all_spawn()
        self.assertRaises(SpawnParseError,
                          spawn_parser.parse_all_spawn, data[:-10])

    def test_count_mismatch(self):
        # header says 2 entities, alife chunk contains 1 record
        data = all_spawn(entities=[cse()])
        header = struct.pack("<I", 10) + bytes(range(16)) \
            + bytes(range(16)) + struct.pack("<II", 2, 2)
        data = chunk(0, header) + data[len(chunk(0, header)):]
        self.assert_code("COUNT_MISMATCH",
                         spawn_parser.parse_all_spawn, data)

    def test_unterminated_string(self):
        bad = cse()
        bad = bad[:10] + b"A" * 200  # section/name never terminate sanely
        self.assertRaises(SpawnParseError,
                          spawn_parser.parse_level_spawn, chunk(0, bad))

    def test_non_finite_position(self):
        bad = cse(pos=(float("inf"), 0.0, 0.0))
        self.assert_code(
            "NON_FINITE_FLOAT",
            lambda d: spawn_parser.parse_level_spawn(d), chunk(0, bad))

    def test_record_id_mismatch(self):
        data = chunk(7, cse())
        self.assert_code(
            "RECORD_ID_MISMATCH",
            lambda d: spawn_parser.parse_level_spawn(d), data)

    def test_mutation_fuzz_never_crashes(self):
        # Deterministic single-byte mutations: parser must either
        # parse or raise SpawnParseError -- no other exception, no hang.
        import random
        rng = random.Random(20261220)
        base = all_spawn()
        for _ in range(300):
            mutated = bytearray(base)
            for _ in range(rng.randint(1, 8)):
                mutated[rng.randrange(len(mutated))] = rng.randrange(256)
            try:
                spawn_parser.parse_all_spawn(bytes(mutated))
            except SpawnParseError:
                pass


class SpawnDataServiceTests(unittest.TestCase):
    def _install(self, td, with_all_spawn=True, with_level_spawn=True):
        root = Path(td)
        if with_all_spawn:
            spawns = root / "gamedata" / "spawns"
            spawns.mkdir(parents=True)
            (spawns / "all.spawn").write_bytes(all_spawn())
        if with_level_spawn:
            lvl = root / "gamedata" / "levels" / "l01_escape"
            lvl.mkdir(parents=True)
            gp = cse(section="graph_point", name="esc_graph_point")
            cut = gp.index(struct.pack("<I", 12)) + 4
            (lvl / "level.spawn").write_bytes(
                chunk(0, cse()) + chunk(1, gp[:cut] + b"\x00" * 12))
        return root

    def _with_vfs(self, root):
        fake = mock.Mock()
        fake.anomaly_path = str(root)
        fake.entries = {}
        fake._lock = __import__("threading").RLock()
        spawn_data_service.clear_cache()
        return mock.patch.object(spawn_data_service.db0_vfs,
                                 "get_global_vfs", return_value=fake)

    def test_inspect_and_level_spawns(self):
        with tempfile.TemporaryDirectory() as td:
            root = self._install(td)
            with self._with_vfs(root):
                info = spawn_data_service.inspect_all_spawn()
                self.assertTrue(info["ok"], info)
                self.assertEqual(info["entity_count"], 2)
                self.assertEqual(info["entities_per_level"],
                                 {"l01_escape": 2})
                self.assertEqual(info["level_changers_with_destination"], 1)
                payload = spawn_data_service.level_spawns("l01_escape")
                self.assertTrue(payload["ok"], payload)
                # 2 from all.spawn + graph_point only in level.spawn
                self.assertEqual(payload["spawn_count"], 3)
                self.assertEqual(len(payload["level_changers"]), 1)
                self.assertEqual(
                    payload["level_changers"][0]["dest_level"],
                    "l02_garbage")
                # patrol referenced via custom_data path =
                self.assertEqual([p["name"] for p in payload["patrols"]],
                                 ["esc_way"])
                trans = spawn_data_service.level_transitions("l01_escape")
                self.assertEqual(len(trans["outgoing"]), 1)
                self.assertEqual(len(trans["incoming"]), 0)
                trans2 = spawn_data_service.level_transitions("l02_garbage")
                self.assertEqual(len(trans2["incoming"]), 1)

    def test_missing_files_honest_error(self):
        with tempfile.TemporaryDirectory() as td:
            root = self._install(td, with_all_spawn=False,
                                 with_level_spawn=False)
            with self._with_vfs(root):
                info = spawn_data_service.inspect_all_spawn()
                self.assertFalse(info["ok"])
                self.assertEqual(info["code"], "ALL_SPAWN_NOT_FOUND")
                payload = spawn_data_service.level_spawns("l01_escape")
                self.assertFalse(payload["ok"])

    def test_level_spawn_only_fallback(self):
        with tempfile.TemporaryDirectory() as td:
            root = self._install(td, with_all_spawn=False)
            with self._with_vfs(root):
                payload = spawn_data_service.level_spawns("l01_escape")
                self.assertTrue(payload["ok"], payload)
                self.assertEqual(payload["spawn_count"], 2)
                self.assertTrue(any("all.spawn unavailable" in w
                                    for w in payload["warnings"]))

    def test_corrupt_all_spawn_honest_error(self):
        with tempfile.TemporaryDirectory() as td:
            root = self._install(td)
            (root / "gamedata" / "spawns" / "all.spawn").write_bytes(
                b"\x00" * 100)
            with self._with_vfs(root):
                info = spawn_data_service.inspect_all_spawn()
                self.assertFalse(info["ok"])
                self.assertIn("code", info)

    def test_invalid_level_name(self):
        payload = spawn_data_service.level_spawns("../etc/passwd")
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["code"], "INVALID_LEVEL")


class ServerRouteTests(unittest.TestCase):
    """level_spawns cache vs parsed fallback (?source=parsed)."""

    def test_source_parsed_bypasses_spawn_cache(self):
        import server
        with tempfile.TemporaryDirectory() as td:
            cache = Path(td) / "cache"
            parsed_dir = Path(td) / "parsed"
            cache.mkdir()
            parsed_dir.mkdir()
            (cache / "promzona_spawns.json").write_text("[]", encoding="utf-8")
            fake = {"ok": True, "level": "promzona",
                    "spawns": [{"name": "x"}], "patrols": [],
                    "sources": {}, "level_changers": [],
                    "section_counts": {}, "warnings": []}
            with mock.patch.multiple(server, SPAWNS_CACHE_DIR=cache,
                                     SPAWNS_PARSED_DIR=parsed_dir), \
                    mock.patch.object(
                        server.spawn_data_service, "level_spawns",
                        return_value=fake):
                server._SPAWN_RESPONSE_CACHE.clear()
                status, _ct, body = server.dispatch_inprocess_request(
                    "GET", "/api/level_spawns/promzona")
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(body)["spawns"], [])
                status, _ct, body = server.dispatch_inprocess_request(
                    "GET", "/api/level_spawns/promzona?source=parsed")
                self.assertEqual(status, 200)
                data = json.loads(body)
                self.assertEqual(data["spawns_source"],
                                 "parsed_spawn_files")
                self.assertEqual(len(data["spawns"]), 1)
                server._SPAWN_RESPONSE_CACHE.clear()


@unittest.skipUnless(os.environ.get("ANOMALY_STUDIO_SPAWN_TESTDATA"),
                     "real spawn testdata not configured")
class RealDataTests(unittest.TestCase):
    """Read-only parse of a real installation (New Levels 0.53)."""

    def test_real_all_spawn(self):
        root = Path(os.environ["ANOMALY_STUDIO_SPAWN_TESTDATA"])
        data = (root / "gamedata" / "spawns" / "all.spawn").read_bytes()
        result = spawn_parser.parse_all_spawn(data)
        self.assertGreater(len(result["entities"]), 1000)
        self.assertIsNotNone(result["graph"])
        levels = {lvl["name"] for lvl in result["graph"]["levels"]}
        self.assertIn("promzona", levels)
        changers = [e for e in result["entities"]
                    if e["section"] == "level_changer"]
        self.assertTrue(changers)
        for changer in changers:
            self.assertTrue(
                (changer.get("level_changer") or {}).get("dest_level"),
                changer["name"])


if __name__ == "__main__":
    unittest.main()

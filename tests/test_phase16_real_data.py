"""Phase 1.6 real-data regressions (synthetic fixtures only).

Found by mounting the New Levels 0.53 addon (Promzone) for real:
directory TOC entries broke level materialization, addon levels were
invisible in the level list, loose gamedata levels were ignored,
SHORT2 UVs at offset 28 were dropped, AI sampling exceeded max_nodes,
and several endpoints answered fake-ok for missing data.
"""
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import ai_graph
import db0_mount  # noqa: E402
import db0_mount_io  # noqa: E402
import db0_vfs
import level_details_grass_service as grass
import level_geometry


def toc_entry(name: bytes, size=0, offset=8):
    body = struct.pack("<III", size, size, 0) + name + struct.pack("<I", offset)
    return struct.pack("<H", len(body)) + body


def chunk(cid, body):
    return struct.pack("<II", cid, len(body)) + body


class DirectoryTocEntryTests(unittest.TestCase):
    def test_directory_entries_skipped_zero_byte_files_kept(self):
        toc = (
            toc_entry(b"levels\\promzona\\")
            + toc_entry(b"levels\\promzona\\meshes\\")
            + toc_entry(b"levels\\promzona\\empty.txt", 0)
            + toc_entry(b"levels\\promzona\\level.ai", 10)
        )
        entries = db0_vfs.parse_toc_bytes(toc, "a.db0", "")
        self.assertEqual(
            [e.vfs_path for e in entries],
            ["levels/promzona/empty.txt", "levels/promzona/level.ai"],
        )

    def test_broken_mount_file_repaired_and_level_materializes(self):
        with tempfile.TemporaryDirectory() as td:
            mount = Path(td) / "mount"
            (mount / "levels").mkdir(parents=True)
            # Broken state left by the old code: level dir is a file.
            (mount / "levels" / "promzona").write_bytes(b"")
            arc = Path(td) / "a.db0"
            arc.write_bytes(b"\x00" * 64)
            vfs = db0_vfs.AnomalyDb0VFS("")
            vfs.entries["levels/promzona/level.ai"] = db0_vfs.Db0Entry(
                "levels/promzona/level.ai", str(arc), 8, 4, 4, 0, "")
            with mock.patch.object(db0_mount_io, "get_vfs_mount_dir",
                                   return_value=mount):
                lvl = db0_vfs.ensure_vfs_level("promzona", vfs)
            self.assertTrue(lvl.is_dir())
            self.assertEqual((lvl / "level.ai").stat().st_size, 4)


class LooseGamedataTests(unittest.TestCase):
    def _install(self, td):
        root = Path(td) / "install"
        lvl = root / "gamedata" / "levels" / "bunker_a1"
        lvl.mkdir(parents=True)
        (lvl / "level.cform").write_bytes(b"cform-bytes")
        (lvl / "level.ai").write_bytes(b"ai-bytes")
        tex = root / "gamedata" / "textures" / "map"
        tex.mkdir(parents=True)
        (tex / "map_bunker.dds").write_bytes(b"DDS ")
        return root

    def test_discover_levels_loose_and_db0(self):
        with tempfile.TemporaryDirectory() as td:
            root = self._install(td)
            vfs = db0_vfs.AnomalyDb0VFS(str(root))
            vfs.entries["levels/promzona/level.cform"] = db0_vfs.Db0Entry(
                "levels/promzona/level.cform", "a.db0", 8, 1, 1, 0, "")
            found = {d["level"]: d["sources"]
                     for d in db0_vfs.discover_levels(vfs)}
            self.assertEqual(found["bunker_a1"], ["loose"])
            self.assertEqual(found["promzona"], ["db0"])

    def test_loose_level_and_texture_materialize(self):
        with tempfile.TemporaryDirectory() as td:
            root = self._install(td)
            mount = Path(td) / "mount"
            mount.mkdir()
            vfs = db0_vfs.AnomalyDb0VFS(str(root))
            with mock.patch.object(db0_mount_io, "get_vfs_mount_dir",
                                   return_value=mount):
                lvl = db0_vfs.ensure_vfs_level("bunker_a1", vfs)
                tex = db0_vfs.ensure_vfs_file(
                    "textures/map/map_bunker.dds", vfs)
            self.assertEqual((lvl / "level.cform").read_bytes(),
                             b"cform-bytes")
            self.assertEqual(tex.read_bytes(), b"DDS ")

    def test_loose_symlink_escape_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = self._install(td)
            outside = Path(td) / "outside.dds"
            outside.write_bytes(b"secret")
            link = root / "gamedata" / "textures" / "evil.dds"
            link.symlink_to(outside)
            vfs = db0_vfs.AnomalyDb0VFS(str(root))
            self.assertIsNone(
                db0_vfs._loose_gamedata_file(vfs, "textures/evil.dds"))


class DerivedIndexTests(unittest.TestCase):
    def test_texture_lookup_prefers_full_path_over_basename(self):
        vfs = db0_vfs.AnomalyDb0VFS("")
        for path in ("textures/other/wood.dds", "textures/wood/wood.dds"):
            vfs.entries[path] = db0_vfs.Db0Entry(path, "a.db0", 8, 1, 1, 0, "")
        self.assertEqual(vfs.find_texture_entry("wood/wood"),
                         "textures/wood/wood.dds")
        self.assertEqual(vfs.find_texture_entry("anywhere/wood"),
                         "textures/other/wood.dds")
        self.assertIsNone(vfs.find_texture_entry("act/missing"))

    def test_level_entries_index(self):
        vfs = db0_vfs.AnomalyDb0VFS("")
        for path in ("levels/promzona/level.ai", "levels/other/level.ai",
                     "textures/x.dds"):
            vfs.entries[path] = db0_vfs.Db0Entry(path, "a.db0", 8, 1, 1, 0, "")
        self.assertEqual(
            [k for k, _ in vfs.level_entries("promzona")],
            ["levels/promzona/level.ai"])


class _FakeGeomLib:
    def __init__(self):
        self.draws = []
        self.uv_offs = []

    def extract_level_geom_draws(self, vb, uv, ib, draws, n, *rest):
        self.draws = [draws[i] for i in range(n)]
        self.uv_offs = list(uv)
        rest[-2]._obj.value = sum(d.vb_cnt for d in self.draws)
        rest[-1]._obj.value = sum(d.ib_cnt for d in self.draws)
        return 0


class Short2UvTests(unittest.TestCase):
    def test_short2_uv_at_offset_28_kept(self):
        # Promzone decl: pos12 + color4 + tangent4 + binormal4 +
        # usage10/4 + SHORT2 uv @28 = stride 32.
        elems = b"".join([
            struct.pack("<HHBBBB", 0, 0, 2, 0, 0, 0),
            struct.pack("<HHBBBB", 0, 12, 4, 0, 3, 0),
            struct.pack("<HHBBBB", 0, 16, 4, 0, 6, 0),
            struct.pack("<HHBBBB", 0, 20, 4, 0, 7, 0),
            struct.pack("<HHBBBB", 0, 24, 4, 0, 10, 0),
            struct.pack("<HHBBBB", 0, 28, 6, 0, 5, 0),  # SHORT2 uv
            struct.pack("<HHBBBB", 0xFF, 0, 0, 0, 0, 0),
        ])
        vb = struct.pack("<I", 1) + elems + struct.pack("<I", 3) + b"\x00" * 96
        ib = struct.pack("<I", 1) + struct.pack("<I", 3) + struct.pack("<3H", 0, 1, 2)
        geom = chunk(9, vb) + chunk(10, ib)
        subs = chunk(1, struct.pack("<BBH", 4, 0, 0)
                     + struct.pack("<6f", 0, 0, 0, 1, 1, 1))
        subs += chunk(21, struct.pack("<6I", 0, 0, 3, 0, 0, 3))
        level = (chunk(2, struct.pack("<I", 1) + b"shader/tex\x00")
                 + chunk(3, chunk(0, subs)))
        fake = _FakeGeomLib()
        with tempfile.TemporaryDirectory() as td:
            lvl = Path(td)
            (lvl / "level").write_bytes(level)
            (lvl / "level.geom").write_bytes(geom)
            with mock.patch.object(level_geometry, "resolve_level_dir",
                                   return_value=lvl), \
                 mock.patch.object(level_geometry, "FAST_CFORM_LIB", fake), \
                 mock.patch.dict(level_geometry.MEM_LEVEL_GEOM_CACHE, {},
                                 clear=True), \
                 mock.patch.dict(level_geometry.MEM_LEVEL_GEOM_TEX_LIST, {},
                                 clear=True):
                payload = level_geometry.load_level_geom_binary_payload("x")
        self.assertIsNotNone(payload)
        self.assertEqual(len(fake.draws), 1)
        self.assertEqual(fake.uv_offs, [28])


class AiSamplingTests(unittest.TestCase):
    def test_sampled_nodes_never_exceed_max(self):
        # Header layout per ai_graph._parse_ai_header; rec_size 25.
        vertex_count = 893_360
        hdr = struct.pack(
            "<IIffffffff", 10, vertex_count, 0.7, 100.0,
            -600.0, -50.0, -600.0, 600.0, 40.0, 600.0,
        )
        hdr = hdr + b"\x00" * (56 - len(hdr))
        data = hdr + b"\x00" * (vertex_count * 25)
        with mock.patch.object(ai_graph, "_get_level_ai_raw",
                               return_value=data):
            res = ai_graph.load_ai_point_cloud("promzona", max_nodes=25000)
        self.assertLessEqual(res["sampled_nodes"], 25000)
        self.assertEqual(res["total_nodes"], vertex_count)


class HonestMissingDataTests(unittest.TestCase):
    def test_missing_details_not_fake_underground_ok(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            with mock.patch.object(grass, "ROOT", root), \
                 mock.patch.object(grass, "EXPORTS", root / "exports"), \
                 mock.patch.object(grass, "UNPACKED", root / "mount"), \
                 mock.patch.object(db0_vfs, "ensure_vfs_level",
                                   return_value=root):
                res = grass.load_level_details_grass("promzona")
        self.assertFalse(res["ok"])
        self.assertFalse(res["underground_no_details"])


if __name__ == "__main__":
    unittest.main()


class TestLevelsIndexShape(unittest.TestCase):
    """Shipped levels_index_*.json are lists; boot loader must accept
    them (regression: tolerant loader rejected lists, base levels
    vanished until first cache refresh)."""

    def test_list_index_loads(self):
        import studio_context
        levels = studio_context._load_levels_index()
        self.assertIsInstance(levels, list)
        self.assertGreaterEqual(len(levels), 30)
        self.assertTrue(all(isinstance(e, dict) and e.get("level") for e in levels))

    def test_dict_shapes_normalized(self):
        import studio_context
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "levels_index_anomaly153.json").write_text(
                json.dumps({"levels": [{"level": "l01_escape"}, "junk"]}), encoding="utf-8")
            self.assertEqual(
                studio_context._load_levels_index(d),
                [{"level": "l01_escape"}])
            (d / "levels_index_anomaly153.json").write_text('{"nope": 1}', encoding="utf-8")
            (d / "levels_index.json").write_text('[{"level": "promzona"}]', encoding="utf-8")
            self.assertEqual(
                studio_context._load_levels_index(d),
                [{"level": "promzona"}])

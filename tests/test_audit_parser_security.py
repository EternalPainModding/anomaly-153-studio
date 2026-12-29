"""Audit regression tests: parser/native-boundary hardening (Fix-Team B).

Synthetic malformed fixtures only -- no game files.  Every fixture is
small; the point is that implausible counts are rejected *before*
allocating/looping, so these tests must stay fast.
"""
import argparse
import ast
import importlib.util
import math
import struct
import sys
import tempfile
import unittest
import urllib
import urllib.parse
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import ai_graph
import cform_service
import db0_mount
import db0_mount_io  # noqa: E402
import db0_toc
import db0_vfs
import level_details_grass_service as grass
import level_geometry
import ogf_geometry
import smart_terrain_resolution as smart
import texture_pipeline as tp


def load_cli():
    spec = importlib.util.spec_from_file_location(
        "anomaly_db_tool", ROOT / "cli" / "anomaly_db_tool.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def chunk(cid, payload):
    return struct.pack("<II", cid, len(payload)) + payload


class CliExtractTests(unittest.TestCase):
    def _entry(self, path, size=3):
        return db0_vfs.Db0Entry(path, "a.db0", 8, size, size, 0, "")

    def test_zip_slip_and_prefix_sibling_skipped(self):
        cli = load_cli()
        entries = [
            self._entry("../evil.txt"),
            self._entry("../../evil2.txt"),
            self._entry("/abs.txt"),
            self._entry("..\\win_evil.txt"),
            self._entry("../out_evil/sibling.txt"),
            self._entry("good/ok.txt"),
        ]
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out"
            with mock.patch.object(cli, "read_db0_toc", return_value=entries), \
                 mock.patch.object(cli, "extract_db0_entry", return_value=b"abc"):
                rc = cli.cmd_extract(argparse.Namespace(
                    archive="a.db0", output=str(out), filter=""))
            self.assertEqual(rc, 0)
            self.assertEqual((out / "good" / "ok.txt").read_bytes(), b"abc")
            self.assertFalse((Path(td) / "evil.txt").exists())
            self.assertFalse((Path(td) / "out_evil").exists())

    def test_extract_byte_budget(self):
        cli = load_cli()
        entries = [self._entry("a.txt", 100), self._entry("b.txt", 100)]
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out"
            with mock.patch.object(cli, "read_db0_toc", return_value=entries), \
                 mock.patch.object(cli, "extract_db0_entry", return_value=b"x" * 100), \
                 mock.patch.object(cli, "MAX_EXTRACT_TOTAL_BYTES", 150):
                cli.cmd_extract(argparse.Namespace(
                    archive="a.db0", output=str(out), filter=""))
            self.assertTrue((out / "a.txt").is_file())
            self.assertFalse((out / "b.txt").exists())


class OgfTests(unittest.TestCase):
    def test_huge_vcnt_rejected_without_loop(self):
        ss = struct.pack("<II", 0x112, 0xFFFFFFFF) + b"\x00" * 32
        self.assertEqual(ogf_geometry.parse_Vertex_buffer(ss, 0x112, 0xFFFFFFFF),
                         ([], [], []))

    def test_vcnt_beyond_chunk_rejected(self):
        ss = struct.pack("<II", 0x112, 100) + b"\x00" * 32  # room for 1 vertex
        self.assertEqual(ogf_geometry.parse_Vertex_buffer(ss, 0x112, 100),
                         ([], [], []))

    def _mesh(self, indices):
        verts = b"".join(struct.pack("<fff", float(i), 0, 0) + b"\x00" * 20
                         for i in range(3))
        vchunk = chunk(3, struct.pack("<II", 0x112, 3) + verts)
        ichunk = chunk(4, struct.pack("<I", len(indices))
                       + struct.pack("<%dH" % len(indices), *indices))
        tchunk = chunk(2, b"tex\x00shader\x00")
        return tchunk + vchunk + ichunk

    def test_oob_indices_dropped(self):
        mesh = ogf_geometry.parse_single_mesh_chunks(self._mesh([0, 1, 2, 0, 1, 99]))
        self.assertIsNotNone(mesh)
        self.assertEqual(mesh["indices"], [0, 1, 2])

    def test_all_oob_indices_rejected(self):
        self.assertIsNone(
            ogf_geometry.parse_single_mesh_chunks(self._mesh([7, 8, 9])))

    def test_truncated_subchunk(self):
        bad = struct.pack("<II", 3, 10_000) + b"\x00" * 16
        self.assertIsNone(ogf_geometry.parse_single_mesh_chunks(bad))


def ai_data(vertex_count=1, cell_size=0.7, factor_y=10.0,
            aabb=(-10.0, 0.0, -10.0, 10.0, 10.0, 10.0), recs=1, version=10):
    hdr = struct.pack("<IIffffffff", version, vertex_count, cell_size,
                      factor_y, *aabb)
    return hdr + b"\x00" * (56 - len(hdr)) + b"\x00" * (23 * recs)


class AiGraphTests(unittest.TestCase):
    def test_valid_header(self):
        hdr, err = ai_graph._parse_ai_header(ai_data())
        self.assertIsNone(err)
        self.assertEqual(hdr["row_length"], int(20 / 0.7 + 1.5001))

    def test_vertex_count_beyond_data(self):
        _hdr, err = ai_graph._parse_ai_header(ai_data(vertex_count=1000))
        self.assertIn("truncated", err)

    def test_cell_size_zero_and_nan(self):
        self.assertIsNotNone(ai_graph._parse_ai_header(ai_data(cell_size=0.0))[1])
        self.assertIsNotNone(
            ai_graph._parse_ai_header(ai_data(cell_size=float("nan")))[1])

    def test_inverted_aabb(self):
        _h, err = ai_graph._parse_ai_header(
            ai_data(aabb=(10.0, 0.0, 10.0, -10.0, 10.0, -10.0)))
        self.assertIsNotNone(err)

    def test_native_not_called_on_bad_header(self):
        fake = mock.Mock()
        fake.find_nearest_ai_node.side_effect = AssertionError("native called")
        with mock.patch.object(ai_graph, "_get_level_ai_raw",
                               return_value=ai_data(vertex_count=99999)), \
             mock.patch.object(ai_graph, "FAST_CFORM_LIB", fake):
            res = ai_graph.find_nearest_ai_node("l01_escape", 0, 0, 0)
        self.assertIn("error", res)

    def test_smart_terrain_duplicate_validates(self):
        fake = mock.Mock()
        fake.find_nearest_ai_node.side_effect = AssertionError("native called")
        with mock.patch.object(smart, "_load_level_ai_bytes",
                               return_value=ai_data(cell_size=0.0)), \
             mock.patch.object(smart, "_FAST_CFORM_LIB", fake), \
             mock.patch.object(smart, "_load_gvid_table", return_value={}):
            res = smart.resolve_lvid_and_gvid("l01_escape", [0.0, 0.0, 0.0])
        self.assertEqual(res["level_vertex_id"], 0)

    def test_smart_terrain_py310_fstrings_and_platform_lib(self):
        src = "".join(
            (ROOT / "backend" / name).read_text(encoding="utf-8")
            for name in (
                "smart_terrain_build.py",
                "smart_terrain_render.py",
                "smart_terrain_resolution.py",
            )
        )
        self.assertNotIn("f'p{p['id']}'", src)
        self.assertNotIn('",\\n".join(lua_waypoints_entries)}\n}}', src)
        self.assertIn("fast_cform.dll", src)
        self.assertIn("_FAST_CFORM_NAME", src)


class _FakeGeomLib:
    def __init__(self):
        self.draws = []
        self.uv_offs = []

    def extract_level_geom_draws(self, vb, uv, ib, draws, n,
                                 pos, norm, out_uv, tile, idx, v_tot, i_tot):
        self.draws = [draws[i] for i in range(n)]
        self.uv_offs = list(uv)
        v_tot._obj.value = sum(d.vb_cnt for d in self.draws)
        i_tot._obj.value = sum(d.ib_cnt for d in self.draws)
        return 0


def geom_files(uv_off=24):
    elems = b"".join([
        struct.pack("<HHBBBB", 0, 0, 2, 0, 0, 0),    # pos 12
        struct.pack("<HHBBBB", 0, 12, 2, 0, 3, 0),   # normal 12
        struct.pack("<HHBBBB", 0, uv_off, 1, 0, 5, 0),  # uv 8
        struct.pack("<HHBBBB", 0xFF, 0, 0, 0, 0, 0),
    ])
    vb = struct.pack("<I", 1) + elems + struct.pack("<I", 3) + b"\x00" * 96
    ib = struct.pack("<I", 1) + struct.pack("<I", 3) + struct.pack("<3H", 0, 1, 2)
    geom = chunk(9, vb) + chunk(10, ib)

    def visual(mtype, with_xform=False):
        subs = chunk(1, struct.pack("<BBH", 4, mtype, 0)
                     + struct.pack("<6f", 0, 0, 0, 1, 1, 1))
        if with_xform:
            xf = [0.0] * 16
            xf[0] = xf[5] = xf[10] = 1.0
            xf[12], xf[13], xf[14] = -200.0, 0.0, -100.0  # key area
            subs += chunk(12, struct.pack("<16f", *xf))
        subs += chunk(21, struct.pack("<6I", 0, 0, 3, 0, 0, 3))
        return chunk(0, subs)

    shaders = b"shader/tex\x00"
    level = (chunk(2, struct.pack("<I", 1) + shaders)
             + chunk(3, visual(0) + visual(7, with_xform=True)))
    return level, geom


class LevelGeometryTests(unittest.TestCase):
    def _run(self, uv_off=24, cap=None):
        level, geom = geom_files(uv_off)
        fake = _FakeGeomLib()
        with tempfile.TemporaryDirectory() as td:
            lvl = Path(td)
            (lvl / "level").write_bytes(level)
            (lvl / "level.geom").write_bytes(geom)
            patches = [
                mock.patch.object(level_geometry, "resolve_level_dir",
                                  return_value=lvl),
                mock.patch.object(level_geometry, "FAST_CFORM_LIB", fake),
                mock.patch.dict(level_geometry.MEM_LEVEL_GEOM_CACHE, {}, clear=True),
                mock.patch.dict(level_geometry.MEM_LEVEL_GEOM_TEX_LIST, {}, clear=True),
            ]
            if cap is not None:
                patches.append(mock.patch.object(
                    level_geometry, "MAX_GEOM_TOTAL_VERTICES", cap))
            for p in patches:
                p.start()
            try:
                payload = level_geometry.load_level_geom_binary_payload("l01_escape")
            finally:
                for p in reversed(patches):
                    p.stop()
        return payload, fake

    def test_geom_draw_spec_defined_and_tree_mtype_reachable(self):
        self.assertIs(level_geometry._GeomDrawSpec, cform_service._GeomDrawSpec)
        payload, fake = self._run()
        self.assertIsNotNone(payload)
        # mtype 0 + mtype 7 (tree) both produce draws now.
        self.assertEqual(len(fake.draws), 2)
        self.assertEqual(sorted(d.has_xform for d in fake.draws), [0, 1])

    def test_uv_off_outside_stride_drops_buffer(self):
        payload, fake = self._run(uv_off=28)  # 28+8 > stride 32
        self.assertEqual(len(fake.draws), 0)

    def test_total_vertex_amplification_cap(self):
        _payload, fake = self._run(cap=3)  # two draws of 3 verts each
        self.assertEqual(len(fake.draws), 1)


class Db0Tests(unittest.TestCase):
    def test_lzo_match_length_rejected_before_copy(self):
        # 4 literals, then M2 match whose length extension runs away.
        stream = b"\x15AAAA" + bytes([32]) + b"\x00" * 20 + b"\x01\x00\x00"
        with self.assertRaises(ValueError):
            db0_vfs.lzo1x_decompress_py(stream, 16)

    def test_lzo_literal_overrun_rejected(self):
        with self.assertRaises(ValueError):
            db0_vfs.lzo1x_decompress_py(b"\x2e" + b"A" * 29, 10)

    def test_extract_truncated_entry_honest_error(self):
        with tempfile.TemporaryDirectory() as td:
            arc = Path(td) / "a.db0"
            arc.write_bytes(b"\x00" * 16)
            entry = db0_vfs.Db0Entry("x.txt", str(arc), 8, 100, 100, 0, "")
            with self.assertRaises(RuntimeError):
                db0_vfs.extract_db0_entry(entry)

    def test_extract_zero_byte_and_inconsistent(self):
        zero = db0_vfs.Db0Entry("empty.txt", "a.db0", 8, 0, 0, 0, "")
        self.assertEqual(db0_vfs.extract_db0_entry(zero), b"")
        bad = db0_vfs.Db0Entry("bad.txt", "a.db0", 0, 10, 10, 0, "")
        with self.assertRaises(RuntimeError):
            db0_vfs.extract_db0_entry(bad)

    def test_zero_byte_entry_exists_and_materializes(self):
        vfs = db0_vfs.AnomalyDb0VFS("")
        vfs.entries["empty.txt"] = db0_vfs.Db0Entry(
            "empty.txt", "a.db0", 8, 0, 0, 0, "")
        self.assertTrue(vfs.exists("empty.txt"))
        self.assertEqual(vfs.read_bytes("empty.txt"), b"")
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(db0_mount_io, "get_vfs_mount_dir",
                                   return_value=Path(td)):
                dest = db0_vfs.ensure_vfs_file("empty.txt", vfs)
            self.assertTrue(dest.is_file())
            self.assertEqual(dest.stat().st_size, 0)

    def test_toc_entry_cap(self):
        body = struct.pack("<III", 1, 1, 0) + b"a.txt" + struct.pack("<I", 8)
        toc = (struct.pack("<H", len(body)) + body) * 10
        with mock.patch.object(db0_toc, "MAX_TOC_ENTRIES", 3):
            self.assertEqual(len(db0_vfs.parse_toc_bytes(toc, "a.db0", "")), 3)


class NativeDesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = (ROOT / "backend" / "native_desktop_app.py").read_text(encoding="utf-8")

    def test_no_cors_registration(self):
        self.assertNotIn("register_uri_scheme_as_cors_enabled", self.src)

    def test_host_policy_and_dev_extras_env(self):
        self.assertIn("_is_allowed_uri", self.src)
        self.assertIn("decide-policy", self.src)
        self.assertIn("ANOMALY_STUDIO_DEVTOOLS", self.src)
        self.assertIn("finish_error", self.src)

    def test_allowed_uri_helper(self):
        tree = ast.parse(self.src)
        fn = next(n for n in tree.body
                  if isinstance(n, ast.FunctionDef) and n.name == "_is_allowed_uri")
        ns = {"urllib": urllib}
        exec(compile(ast.Module(body=[fn], type_ignores=[]), "<helper>", "exec"), ns)
        allowed = ns["_is_allowed_uri"]
        self.assertTrue(allowed("anomaly://studio/index.html"))
        self.assertFalse(allowed("anomaly://evil/index.html"))
        self.assertFalse(allowed("https://studio/index.html"))
        self.assertFalse(allowed(""))


def dds_header(w, h, pitch=0, fourcc=b"DXT1", bitcnt=0):
    pf = struct.pack("<II4sIIIII", 32, 0x4, fourcc, bitcnt, 0, 0, 0, 0)
    return (b"DDS " + struct.pack("<IIIIIII", 124, 0x1007, h, w, pitch, 0, 1)
            + b"\x00" * 44 + pf + struct.pack("<IIIII", 0x1000, 0, 0, 0, 0))


class TextureTests(unittest.TestCase):
    def test_dds_bomb_dimensions_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "bomb.dds"
            p.write_bytes(dds_header(16384, 16384) + b"\x00" * 64)
            with self.assertRaises(ValueError):
                tp.open_dds_fast(p)

    def test_dds_pitch_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "pitch.dds"
            p.write_bytes(dds_header(64, 64, pitch=0xFFFFFFFF,
                                     fourcc=b"\x00\x00\x00\x00", bitcnt=32)
                          + b"\x00" * 64)
            with self.assertRaises(ValueError):
                tp.open_dds_fast(p)

    def test_dxt_linear_size_not_treated_as_pitch(self):
        # DXT1 64x64: pitch field = linear size (2048), not row stride.
        if tp.Image is None:
            self.skipTest("Pillow not installed")
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "dxt.dds"
            p.write_bytes(dds_header(64, 64, pitch=2048) + b"\x00" * 2048)
            im = tp.open_dds_fast(p)
            self.assertEqual(im.size, (64, 64))

    def test_max_image_pixels_capped(self):
        if tp.Image is not None:
            self.assertLessEqual(tp.Image.MAX_IMAGE_PIXELS, tp.MAX_DDS_PIXELS)

    def test_dds_header_validation_without_pillow(self):
        # Dimension-bomb and implausible-pitch DDS headers must be
        # rejected from the header alone (ValueError) even when Pillow
        # is not installed; only pixel decode requires Pillow.
        with mock.patch.object(tp, "Image", None):
            with tempfile.TemporaryDirectory() as td:
                p = Path(td) / "bomb.dds"
                p.write_bytes(dds_header(16384, 16384) + b"\x00" * 64)
                with self.assertRaises(ValueError):
                    tp.open_dds_fast(p)
                p2 = Path(td) / "pitch.dds"
                p2.write_bytes(dds_header(64, 64, pitch=0xFFFFFFFF,
                                         fourcc=b"\x00\x00\x00\x00",
                                         bitcnt=32)
                           + b"\x00" * 64)
                with self.assertRaises(ValueError):
                    tp.open_dds_fast(p2)
                # An otherwise-valid header still cannot be decoded
                # without Pillow.
                p3 = Path(td) / "ok.dds"
                p3.write_bytes(dds_header(64, 64, pitch=2048) + b"\x00" * 2048)
                with self.assertRaises(RuntimeError):
                    tp.open_dds_fast(p3)

    def test_atomic_write_unique_temp(self):
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "x.png"
            tp._atomic_write(target, b"one")
            tp._atomic_write(target, b"two")
            self.assertEqual(target.read_bytes(), b"two")
            self.assertEqual([p.name for p in Path(td).iterdir()], ["x.png"])

    def test_no_predictable_tmp_cache(self):
        # _atomic_write lives in texture_dds.py; the facade re-exports it.
        src = (ROOT / "backend" / "texture_dds.py").read_text(encoding="utf-8")
        self.assertNotIn("/tmp/anomaly_studio_dds_cache", src)
        self.assertIn("mkstemp", src)
        shell = (ROOT / "backend" / "texture_pipeline.py").read_text(
            encoding="utf-8")
        self.assertIn("_atomic_write", shell)

    def test_atlas_fallback_contained(self):
        src = (ROOT / "backend" / "level_geom_atlas.py").read_text(
            encoding="utf-8")
        self.assertIn("_contained(\n                UNPACKED_DIR", src)


class CformTests(unittest.TestCase):
    def _cform(self, verts, faces, bbox=(-1, -1, -1, 1, 1, 1)):
        return (struct.pack("<III", 4, verts, faces)
                + struct.pack("<ffffff", *bbox)
                + b"\x00" * (verts * 12 + faces * 16))

    def test_implausible_counts_rejected_before_native(self):
        fake = mock.Mock()
        fake.build_cform_multilayer.side_effect = AssertionError("native called")
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "level.cform").write_bytes(
                struct.pack("<III", 4, 0xFFFFFFFF, 0xFFFFFFFF)
                + struct.pack("<ffffff", -1, -1, -1, 1, 1, 1))
            with mock.patch.object(cform_service, "resolve_level_dir",
                                   return_value=Path(td)), \
                 mock.patch.object(cform_service, "FAST_CFORM_LIB", fake):
                self.assertIsNone(
                    cform_service.load_cform_binary_payload("l01_escape"))

    def test_nan_bbox_rejected(self):
        fake = mock.Mock()
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "level.cform").write_bytes(
                self._cform(1, 1, bbox=(float("nan"), 0, 0, 1, 1, 1)))
            with mock.patch.object(cform_service, "resolve_level_dir",
                                   return_value=Path(td)), \
                 mock.patch.object(cform_service, "FAST_CFORM_LIB", fake):
                self.assertIsNone(
                    cform_service.load_cform_binary_payload("l01_escape"))

    def test_rc_beyond_facecount_rejected(self):
        fake = mock.Mock()
        fake.build_cform_multilayer.return_value = 999
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "level.cform").write_bytes(self._cform(3, 1))
            with mock.patch.object(cform_service, "resolve_level_dir",
                                   return_value=Path(td)), \
                 mock.patch.object(cform_service, "FAST_CFORM_LIB", fake):
                self.assertIsNone(
                    cform_service.load_cform_binary_payload("l01_escape"))


def details_file(size_x=2, size_z=2, mesh_body=None, slots=None, truncate=False):
    header = chunk(0, struct.pack("<IIiiII", 3, 1, 0, 0, size_x, size_z))
    if mesh_body is None:
        verts = b"".join(struct.pack("<fffff", 0, 0, 0, 0, 0) for _ in range(3))
        mesh_body = (b"shader\x00tex\x00"
                     + struct.pack("<IffII", 0, 0.5, 1.0, 3, 3)
                     + verts + struct.pack("<3H", 0, 1, 2))
    objects = chunk(1, chunk(0, mesh_body))
    slot_chunk = chunk(2, slots if slots is not None else b"\x00" * 64)
    data = header + objects + slot_chunk
    if truncate:
        data = header + struct.pack("<II", 1, 99999) + b"\x00" * 8
    return data


class GrassTests(unittest.TestCase):
    def _run(self, data):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            det = (root / ".studio_cache" / "vfs_mount" / "levels"
                   / "l01_escape" / "level.details")
            det.parent.mkdir(parents=True)
            det.write_bytes(data)
            with mock.patch.object(grass, "ROOT", root), \
                 mock.patch.object(grass, "EXPORTS", root / "exports"), \
                 mock.patch.object(grass, "UNPACKED",
                                   root / ".studio_cache" / "vfs_mount"), \
                 mock.patch.object(db0_vfs, "ensure_vfs_level",
                                   return_value=root):
                return grass.load_level_details_grass("l01_escape")

    def test_empty_slots_honest_elevation(self):
        res = self._run(details_file())
        self.assertTrue(res["ok"])
        self.assertEqual(res["elevation_range"], [0.0, 0.0])
        self.assertEqual(res["instance_count"], 0)

    def test_size_x_zero_no_div0(self):
        res = self._run(details_file(size_x=0))
        self.assertFalse(res["ok"])

    def test_missing_nul_rejected(self):
        res = self._run(details_file(mesh_body=b"no-nul-here-at-all....."))
        self.assertFalse(res["ok"])

    def test_huge_vcnt_rejected(self):
        body = (b"s\x00t\x00" + struct.pack("<IffII", 0, 0.5, 1.0,
                                            0xFFFFFFFF, 3) + b"\x00" * 32)
        res = self._run(details_file(mesh_body=body))
        self.assertFalse(res["ok"])

    def test_truncated_chunk_rejected(self):
        res = self._run(details_file(truncate=True))
        self.assertFalse(res["ok"])


if __name__ == "__main__":
    unittest.main()

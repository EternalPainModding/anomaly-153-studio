from frontend_shell_sources import read_shell_js
"""Paket Q: GEO5 geometry payload + parallel batch mounts + checkpoint.

Geom payload was the largest single item left (Promzone 100.6 MB
GEO4).  Measured on all five New-Levels levels before building:
aTile is constant per draw (byte-identical to what groupsMeta
implies on every level), so dropping its 2 B/vertex section and
rebuilding it in the decoder is lossless; indices delta/varint
coded per draw (Paket-P packer, categories = draws) shrink
29.3 MB local uint16 -> ~16.9 MB on Promzone.  GEO5 payload:
100.6 -> 79.3 MB Promzone, 321.3 -> 253.3 MB across all five
levels; Node decode best-of-5 152 ms vs 109 ms GEO4 (the price),
decoded indices/tiles/positions/UVs/normals identical to GEO4.
Rejected: octahedral normals (-4.5 MB but angular error + shader
change), zlib sections (much smaller again, but the decoder is
synchronous; DecompressionStream would make it async -- a bigger
change than a checkpoint package should carry), draw merging
(groups already merge per texture/page; draws carry picking
metadata).  Generations: GEO5 (all packers + verified aTile),
GEO4 (no varint packer / aTile differs / no shrink), GEO3, GEO2;
frontend/payload_decode.js decodes all by magic.

Batch mounts (core configs / whole level) extracted strictly
sequentially under the mount lock.  Paket Q parallelises the
extraction inside the batch under a worker cap + global
semaphore, keeping planning/repair/budget/marker semantics
sequential.  Measured cold (isolated copy, testdata mount):
promzona level mount 4.36 -> 3.08 s, poselok_ug 5.9 -> 4.33 s,
collaider 1.1 -> 1.09 s, mounted trees byte-identical.
"""
import ctypes
import importlib.util
import json
import pathlib
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

from lib.studio_cache_isolation import isolated_db0_cache_dir  # noqa: E402

import cform_service  # noqa: E402
import db0_mount  # noqa: E402
import db0_mount_io  # noqa: E402
import db0_vfs  # noqa: E402
import level_geometry  # noqa: E402


def _load_paket_f():
    spec = importlib.util.spec_from_file_location(
        "test_paket_f_payload", ROOT / "tests" / "test_paket_f_payload.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def f32(values):
    return (ctypes.c_float * len(values))(*values)


def u32(values):
    return (ctypes.c_uint32 * len(values))(*values)


# Two groups/draws: tile 0 -> aTile (0, 15); tile 300 -> page tile
# 44 -> (12, 13).  7 verts, 9 indices, second draw owns verts 4..6.
GROUPS = [
    {"tex": "a", "start": 0, "count": 6, "tile_idx": 0, "page": 0,
     "alpha": False, "draws": [[0, 6, 0, 4, 0, 0, 0, 0, 0, 0]]},
    {"tex": "b", "start": 6, "count": 3, "tile_idx": 300, "page": 1,
     "alpha": True, "draws": [[6, 3, 10, 3, 0, 0, 0, 0, 0, 0]]},
]
VERTS = 7
INDEX = [0, 1, 2, 2, 1, 3, 4, 5, 6]
TILES = [0, 15] * 4 + [12, 13] * 3
POS = [float(i) - 3.0 for i in range(VERTS * 3)]


def encode_geom(varint=True, pos_packer=True, groups=None, tiles=None,
                index=None, verts=VERTS, allow_u16=True):
    with mock.patch.object(cform_service, "POS_PACKER_AVAILABLE",
                           pos_packer), \
            mock.patch.object(cform_service, "VARINT_PACKER_AVAILABLE",
                              varint):
        return level_geometry.encode_geom_payload(
            GROUPS if groups is None else groups, f32(POS[:verts * 3])
            if verts == VERTS else f32([float(i % 40)
                                        for i in range(verts * 3)]),
            f32([0.0, 1.0, 0.0] * verts), f32([0.5, 0.5] * verts),
            f32(TILES if tiles is None else tiles),
            u32(INDEX if index is None else index),
            verts, len(INDEX if index is None else index),
            allow_u16_indices=allow_u16)


def magic_of(payload):
    return struct.unpack_from("<I", payload, 0)[0]


@unittest.skipUnless(cform_service.PACKERS_AVAILABLE
                     and cform_service.POS_PACKER_AVAILABLE
                     and cform_service.VARINT_PACKER_AVAILABLE,
                     "native packers not in this fast_cform build")
class Geo5EncoderTests(unittest.TestCase):
    def test_geo5_header_flags_and_size(self):
        payload = encode_geom()
        magic, verts, indices, _json_len, flags = struct.unpack_from(
            "<IIIII", payload, 0)
        self.assertEqual(magic, cform_service.GEOM_MAGIC_V5)
        self.assertEqual((verts, indices), (VERTS, len(INDEX)))
        self.assertEqual(flags, cform_service.GEOM_FLAG_POS_U16_BLOCKS
                         | cform_service.GEOM_FLAG_VARINT_INDICES)
        geo4 = encode_geom(varint=False)
        self.assertEqual(magic_of(geo4), cform_service.GEOM_MAGIC_V4)
        self.assertLess(len(payload), len(geo4))

    def test_tile_mismatch_falls_back_to_geo4(self):
        # aTile that groupsMeta cannot reproduce must not be dropped.
        tiles = [0, 15] * 4 + [5, 10] * 3
        self.assertEqual(magic_of(encode_geom(tiles=tiles)),
                         cform_service.GEOM_MAGIC_V4)

    def test_missing_tile_idx_falls_back_but_keeps_u16(self):
        groups = [dict(g) for g in GROUPS]
        del groups[1]["tile_idx"]
        payload = encode_geom(groups=groups)
        self.assertEqual(magic_of(payload), cform_service.GEOM_MAGIC_V4)
        flags = struct.unpack_from("<I", payload, 16)[0]
        self.assertTrue(flags & cform_service.GEOM_FLAG_U16_LOCAL_INDICES)

    def test_no_varint_packer_serves_geo4(self):
        # Older fast_cform.dll (Paket F+O only): GEO4, unchanged.
        self.assertEqual(magic_of(encode_geom(varint=False)),
                         cform_service.GEOM_MAGIC_V4)

    def test_no_pos_packer_serves_geo3(self):
        # GEO5 exists only on top of GEO4 positions.
        self.assertEqual(magic_of(encode_geom(pos_packer=False)),
                         cform_service.GEOM_MAGIC_V3)

    def test_inexact_draws_serve_geo4_u32(self):
        payload = encode_geom(allow_u16=False)
        self.assertEqual(magic_of(payload), cform_service.GEOM_MAGIC_V4)
        flags = struct.unpack_from("<I", payload, 16)[0]
        self.assertEqual(flags, cform_service.GEOM_FLAG_POS_U16_BLOCKS)

    def test_cross_draw_index_serves_geo4(self):
        # Index 6 belongs to draw 2; using it in draw 1 must not
        # produce a GEO5 the decoder would reject.
        index = [0, 1, 6, 2, 1, 3, 4, 5, 6]
        self.assertEqual(magic_of(encode_geom(index=index)),
                         cform_service.GEOM_MAGIC_V4)

    def test_no_shrink_serves_geo4(self):
        # Wild index jumps: varint stream bigger than local uint16
        # plus the dropped aTile section -> keep GEO4.
        # One huge draw, many indices per vertex, pseudo-random
        # jumps: ~3 varint bytes/index beats neither uint16 nor
        # the dropped aTile section.
        verts = 60000
        state = 123456789
        index = []
        for _ in range(600000):
            state = (state * 1103515245 + 12345) & 0x7FFFFFFF
            index.append(state % verts)
        groups = [{"tex": "a", "start": 0, "count": len(index),
                   "tile_idx": 0, "page": 0, "alpha": False,
                   "draws": [[0, len(index), 0, verts,
                              0, 0, 0, 0, 0, 0]]}]
        payload = encode_geom(groups=groups, tiles=[0, 15] * verts,
                              index=index, verts=verts)
        self.assertEqual(magic_of(payload), cform_service.GEOM_MAGIC_V4)

    def test_varint_packer_general_categories(self):
        # Categories = draws (not just the 6 CFORM categories).
        data = cform_service.pack_indices_varint(
            u32(INDEX), 3, [2, 1], VERTS)
        self.assertIsNotNone(data)
        out, p = [], 0
        for cat in (2, 1):
            prev_i0 = 0
            for _ in range(cat):
                deltas = []
                for _ in range(3):
                    z, mult = 0, 1
                    while True:
                        b = data[p]
                        p += 1
                        z += (b & 127) * mult
                        mult *= 128
                        if not b & 128:
                            break
                    deltas.append(-((z + 1) // 2) if z % 2 else z // 2)
                i0 = prev_i0 + deltas[0]
                out += [i0, i0 + deltas[1], i0 + deltas[2]]
                prev_i0 = i0
        self.assertEqual(out, INDEX)
        self.assertEqual(p, len(data))
        self.assertIsNone(cform_service.pack_indices_varint(
            u32(INDEX), 3, [2, 2], VERTS))  # sum != faces


@unittest.skipUnless(shutil.which("node"), "node not available")
@unittest.skipUnless(cform_service.PACKERS_AVAILABLE
                     and cform_service.POS_PACKER_AVAILABLE
                     and cform_service.VARINT_PACKER_AVAILABLE,
                     "native packers not in this fast_cform build")
class Geo5NodeRoundtripTests(unittest.TestCase):
    def test_python_encode_node_decode_geo5(self):
        paket_f = _load_paket_f()
        payload = encode_geom()
        # Varint section is the payload tail: uint32 length + stream.
        section_len = None
        for off in range(len(payload) - 4, 0, -1):
            if struct.unpack_from("<I", payload, off)[0] \
                    == len(payload) - off - 4:
                section_len = len(payload) - off - 4
                varint_off = off
                break
        self.assertIsNotNone(section_len)
        expected = {
            "geom": {
                "verts": paket_f.GEOM_VERTS,
                "indices": len(paket_f.GEOM_INDEX),
                "groups": len(paket_f.GEOM_GROUPS),
                "positions": paket_f.GEOM_POS,
                "normals": paket_f.GEOM_NORM, "uvs": paket_f.GEOM_UV,
                "tiles": paket_f.GEOM_TILE, "index": paket_f.GEOM_INDEX,
            },
            "cform": {
                "verts": paket_f.CFORM_VERTS, "faces": paket_f.CFORM_FACES,
                "catCounts": paket_f.CFORM_CATS,
                "colors": paket_f.CFORM_COLORS,
                "indices": paket_f.CFORM_INDEX,
                "triMats": paket_f.CFORM_MATS,
                "triSectors": paket_f.CFORM_SECTORS,
            },
            "geom_q": {
                "verts": VERTS, "indices": len(INDEX), "index": INDEX,
                "tiles": TILES, "varint_off": varint_off,
                "section_len": section_len,
            },
        }
        with tempfile.TemporaryDirectory() as td:
            td = pathlib.Path(td)
            (td / "geom3.bin").write_bytes(paket_f.encode_geom())
            (td / "geom2.bin").write_bytes(paket_f.encode_geom(packed=False))
            (td / "cfr2.bin").write_bytes(paket_f.encode_cform())
            (td / "cfrm.bin").write_bytes(paket_f.encode_cform(packed=False))
            (td / "geom5.bin").write_bytes(payload)
            (td / "expected.json").write_text(json.dumps(expected), encoding="utf-8")
            result = subprocess.run(
                ["node", str(ROOT / "tests" / "payload_decode_node_test.js"),
                 str(td)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        self.assertEqual(result.returncode, 0,
                         result.stdout + result.stderr)
        self.assertIn("GEO5 varint indices + aTile-from-meta roundtrip",
                      result.stdout)
        self.assertIn("corrupt GEO5 payloads rejected", result.stdout)

    def test_frontend_wiring(self):
        level = (ROOT / "frontend" / "modules" / "map_viewport_level_meshes.js"
                 ).read_text(
            encoding="utf-8")
        self.assertIn("geomIndexPacked: _geomEarly.indexPacked", level)
        self.assertIn("geomTileFromMeta: _geomEarly.tileFromMeta", level)
        decoder = (ROOT / "frontend" / "payload_decode.js").read_text(
            encoding="utf-8")
        self.assertIn("GEOM_MAGIC_V5", decoder)
        self.assertIn("decodeGeomVarintIndices", decoder)


class MountBatchTests(unittest.TestCase):
    def test_workers_capped_and_parallel(self):
        self.assertGreaterEqual(db0_vfs.MOUNT_BATCH_WORKERS, 1)
        self.assertLessEqual(db0_vfs.MOUNT_BATCH_WORKERS, 4)
        active = 0
        peak = 0
        lock = threading.Lock()

        def job():
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
            time.sleep(0.05)
            with lock:
                active -= 1
            return 10

        batch = db0_vfs._MountBatch("test", refresh=False)
        with mock.patch.object(db0_mount_io, "MOUNT_BATCH_WORKERS", 2):
            for i in range(8):
                batch.add(pathlib.Path(f"/tmp/dest{i}"), 10, job)
            batch.flush()
        self.assertEqual(batch.written_bytes, 80)
        self.assertGreaterEqual(peak, 2)   # actually parallel
        self.assertLessEqual(peak, 2)      # and capped

    def test_error_is_honest_and_others_still_run(self):
        ran = []
        batch = db0_vfs._MountBatch("test", refresh=False)
        batch.add(pathlib.Path("/tmp/ok1"), 5,
                  lambda: ran.append("ok1") or 5)

        def boom():
            ran.append("boom")
            raise OSError("disk full (simulated)")

        batch.add(pathlib.Path("/tmp/boom"), 5, boom)
        batch.add(pathlib.Path("/tmp/ok2"), 7,
                  lambda: ran.append("ok2") or 7)
        with self.assertRaises(OSError):
            batch.flush()
        self.assertEqual(sorted(ran), ["boom", "ok1", "ok2"])
        self.assertEqual(batch.written_bytes, 12)

    def test_dedupe_first_wins_without_refresh_last_with(self):
        for refresh, winner in ((False, "first"), (True, "last")):
            ran = []
            batch = db0_vfs._MountBatch("test", refresh=refresh)
            dest = pathlib.Path("/tmp/same")
            batch.add(dest, 3, lambda: ran.append("first") or 3)
            batch.add(dest, 9, lambda: ran.append("last") or 9)
            batch.flush()
            self.assertEqual(ran, [winner])
            self.assertEqual(batch.written_bytes,
                             3 if winner == "first" else 9)

    def test_budget_counts_written_plus_planned(self):
        batch = db0_vfs._MountBatch("test", refresh=False)
        with mock.patch.object(db0_mount_io, "MAX_MOUNT_TOTAL_BYTES", 100), \
                mock.patch.object(db0_mount_io, "MAX_MOUNT_FILES", 3):
            self.assertFalse(batch.budget_exceeded(0, 100))
            self.assertTrue(batch.budget_exceeded(0, 101))
            self.assertTrue(batch.budget_exceeded(3, 0))
            batch.add(pathlib.Path("/tmp/a"), 60, lambda: 0)
            # Planned bytes count until the chunk result is known...
            self.assertTrue(batch.budget_exceeded(1, 41))
            batch.flush()
            # ...then only actually-written bytes count (historic
            # semantics: already-current files do not eat budget).
            self.assertFalse(batch.budget_exceeded(1, 100))


class BatchMountIntegrationTests(unittest.TestCase):
    def _core_install(self, tmp):
        """Fake installation with db/configs/configs.db0."""
        src = tmp / "src"
        (src / "configs" / "misc").mkdir(parents=True)
        (src / "configs" / "system.ltx").write_bytes(b"[system]\n")
        files = {"configs/system.ltx": b"[system]\n"}
        for i in range(40):
            rel = f"configs/misc/f{i:02d}.ltx"
            data = f"file {i}\n".encode() * 200
            (src / rel).write_bytes(data)
            files[rel] = data
        inst = tmp / "inst"
        (inst / "db" / "configs").mkdir(parents=True)
        db0_vfs.pack_directory_to_db0(
            src, inst / "db" / "configs" / "configs.db0")
        return inst, files

    def test_core_mount_parallel_contents_and_marker(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            inst, files = self._core_install(tmp)
            mount = tmp / "cache" / "vfs_mount"
            vfs = db0_vfs.AnomalyDb0VFS(str(inst))
            with isolated_db0_cache_dir(tmp / "studio_cache"):
                vfs.build_index()
                with mock.patch.object(db0_mount_io, "get_vfs_mount_dir",
                                       return_value=mount):
                    db0_vfs.ensure_core_configs_mounted(vfs)
            for rel, data in files.items():
                self.assertEqual((mount / rel).read_bytes(), data)
            marker = json.loads(
                (mount / db0_vfs._MOUNT_MARKER_NAME).read_text(encoding="utf-8"))
            self.assertEqual(marker["mounted_files"], len(files))
            self.assertTrue(marker["core_archives"])

    def test_core_mount_failure_writes_no_marker(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            inst, _files = self._core_install(tmp)
            mount = tmp / "cache" / "vfs_mount"
            vfs = db0_vfs.AnomalyDb0VFS(str(inst))
            real_extract = db0_vfs.extract_db0_entry

            def flaky(entry):
                if entry.vfs_path.endswith("f07.ltx"):
                    raise OSError("archive read failed (simulated)")
                return real_extract(entry)

            with isolated_db0_cache_dir(tmp / "studio_cache"):
                vfs.build_index()
                with mock.patch.object(db0_mount_io, "get_vfs_mount_dir",
                                       return_value=mount), \
                        mock.patch.object(db0_mount_io, "extract_db0_entry",
                                          flaky):
                    with self.assertRaises(OSError):
                        db0_vfs.ensure_core_configs_mounted(vfs)
            # No fake success: marker absent, other files present.
            self.assertFalse((mount / db0_vfs._MOUNT_MARKER_NAME).exists())
            self.assertTrue((mount / "configs" / "system.ltx").is_file())

    def test_level_mount_loose_parallel_and_packed_wins(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            inst = tmp / "inst"
            loose = inst / "gamedata" / "levels" / "testlvl"
            (loose / "terrain").mkdir(parents=True)
            (loose / "level.cform").write_bytes(b"loose-cform")
            (loose / "level.ai").write_bytes(b"loose-ai")
            for i in range(20):
                (loose / "terrain" / f"t{i:02d}.dds").write_bytes(
                    bytes([i]) * 3000)
            # Packed level.cform must win over the loose copy.
            src = tmp / "src"
            (src / "levels" / "testlvl").mkdir(parents=True)
            (src / "levels" / "testlvl" / "level.cform").write_bytes(
                b"packed-cform")
            archive = tmp / "level_testlvl.db0"
            db0_vfs.pack_directory_to_db0(src, archive)
            entry = next(
                e for e in db0_vfs.read_db0_toc(str(archive))
                if e.vfs_path.endswith("level.cform"))
            fake_vfs = mock.Mock()
            fake_vfs.level_entries.return_value = [
                ("levels/testlvl/level.cform", entry)]
            fake_vfs.anomaly_path = str(inst)
            fake_vfs.mo2_path = ""
            fake_vfs.entries = {}
            fake_vfs._archive_sig = []
            mount = tmp / "cache" / "vfs_mount"
            db0_vfs._ENSURED_LEVELS.clear()
            try:
                with mock.patch.object(db0_mount_io, "get_vfs_mount_dir",
                                       return_value=mount):
                    out = db0_vfs.ensure_vfs_level("testlvl", vfs=fake_vfs)
            finally:
                db0_vfs._ENSURED_LEVELS.clear()
            self.assertEqual((out / "level.cform").read_bytes(),
                             b"packed-cform")
            self.assertEqual((out / "level.ai").read_bytes(), b"loose-ai")
            for i in range(20):
                self.assertEqual(
                    (out / "terrain" / f"t{i:02d}.dds").read_bytes(),
                    bytes([i]) * 3000)

    def test_level_mount_failure_no_ensured_memo(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            inst = tmp / "inst"
            loose = inst / "gamedata" / "levels" / "badlvl"
            loose.mkdir(parents=True)
            (loose / "level.cform").write_bytes(b"x")
            fake_vfs = mock.Mock()
            fake_vfs.level_entries.return_value = []
            fake_vfs.anomaly_path = str(inst)
            fake_vfs.mo2_path = ""
            fake_vfs.entries = {}
            fake_vfs._archive_sig = []
            mount = tmp / "cache" / "vfs_mount"
            db0_vfs._ENSURED_LEVELS.clear()
            real_copy = db0_mount.atomic_copy_file

            def flaky_copy(src, dst, **kw):
                raise OSError("copy failed (simulated)")

            try:
                with mock.patch.object(db0_mount_io, "get_vfs_mount_dir",
                                       return_value=mount), \
                        mock.patch.object(db0_mount, "atomic_copy_file",
                                          flaky_copy):
                    with self.assertRaises(OSError):
                        db0_vfs.ensure_vfs_level("badlvl", vfs=fake_vfs)
                self.assertFalse(any(
                    lvl == "badlvl" for lvl, _v in db0_vfs._ENSURED_LEVELS))
            finally:
                db0_vfs._ENSURED_LEVELS.clear()
                db0_mount.atomic_copy_file = real_copy


class CheckpointDocsTests(unittest.TestCase):
    def test_release_checklist_honest_blockers(self):
        checklist = (ROOT / "docs" / "RELEASE_CHECKLIST.md").read_text(
            encoding="utf-8")
        self.assertIn("No-go", checklist)
        # The Windows DLL has no packers at all (GEO2/CFRM there),
        # not merely an older generation -- the checklist must say so.
        self.assertIn("fast_cform.dll", checklist)
        self.assertIn("GEO2/CFRM", checklist)
        self.assertIn("pack_indices_delta_varint", checklist)
        self.assertIn("Playtest", checklist)
        self.assertIn("v0.2.0-alpha", checklist)

    def test_changelog_and_audit_know_geo5(self):
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("GEO5", changelog)
        self.assertIn("79.3 MB", changelog)
        audit = (ROOT / "docs" / "AUDIT.md").read_text(encoding="utf-8")
        self.assertIn("Package Q", audit)
        self.assertIn("RELEASE_CHECKLIST.md", audit)


if __name__ == "__main__":
    unittest.main()

from frontend_shell_sources import read_shell_js
"""Paket O: block-quantised positions (GEO4/CFR3) + fallbacks.

Positions were the largest remaining payload section (Promzone
geometry 54.1 MB + CFORM 25.8 MB float32).  A whole-level uint16
grid would step ~1.8 cm and move picking/terrain-snap surfaces by
up to ~9 mm per axis, so positions are quantised per 64-vertex
block against the block origin/scale, with raw float32 blocks
where the step would exceed 2 mm or a coordinate is non-finite.
Decode error is therefore <= 1 mm per axis for every vertex
(measured max < 1 mm on all five New-Levels levels; Promzone
geometry 124.6 -> ~100.6 MB, CFORM 92.0 -> ~80.9 MB).

Generations: GEO4/CFR3 (both packer sets), GEO3/CFR2 (Paket-F
packers only, e.g. an older fast_cform.dll), GEO2/CFRM (no
packers).  frontend/payload_decode.js decodes all by magic; the
node test decodes payloads from these very encoders.
"""
import ctypes
import importlib.util
import json
import math
import pathlib
import shutil
import struct
import subprocess
import sys
import tempfile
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

FE = ROOT / "frontend"


def read(name):
    return (FE / name).read_text(encoding="utf-8")


def _load_paket_f():
    spec = importlib.util.spec_from_file_location(
        "test_paket_f_payload", ROOT / "tests" / "test_paket_f_payload.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def f32(values):
    return (ctypes.c_float * len(values))(*values)


# 200 vertices = 4 blocks of 64 (last partial):
#   block 0: local cluster (~20 m spread)      -> quantised
#   block 1: 500 m spread (step > 2 mm)        -> raw float32
#   block 2: local cluster with one NaN        -> raw, NaN exact
#   block 3: partial block, ~100 m spread      -> quantised
def make_positions():
    pos = []
    for i in range(200):
        if i < 64:
            pos += [-140.0 + (i % 8) * 2.5, 10.0 + (i % 5),
                    220.0 + (i % 7) * 3.0]
        elif i < 128:
            pos += [-250.0 + (i - 64) * 8.0, 0.0, 0.0]
        elif i < 192:
            pos += [50.0 + (i % 4), float("nan") if i == 130 else 5.0,
                    -60.0 + (i % 6)]
        else:
            pos += [(i - 192) * 14.0, 1.0, 2.0]
    return pos


POS = make_positions()
VERTS = 200
INDEX = [0, 1, 2, 64, 65, 66, 199, 198, 197]
GROUPS = [{"tex": "a", "start": 0, "count": len(INDEX), "tile_idx": 0,
           "page": 0, "alpha": False,
           "draws": [[0, len(INDEX), 0, VERTS, 0, 0, 0, 0, 0, 0]]}]


def encode_geom(packers=True, pos_packer=True):
    # Pin the Paket-O generation: GEO5 (Paket Q varint indices +
    # aTile from metadata) has its own tests in
    # test_paket_q_geom_batch_checkpoint.py.
    with mock.patch.object(cform_service, "PACKERS_AVAILABLE", packers), \
            mock.patch.object(cform_service, "POS_PACKER_AVAILABLE",
                              pos_packer), \
            mock.patch.object(cform_service, "VARINT_PACKER_AVAILABLE",
                              False):
        return level_geometry.encode_geom_payload(
            GROUPS, f32(POS), f32([0.0, 1.0, 0.0] * VERTS),
            f32([0.5, 0.5] * VERTS), f32([0, 15] * VERTS),
            (ctypes.c_uint32 * len(INDEX))(*INDEX), VERTS, len(INDEX))


def encode_cform(packers=True, pos_packer=True):
    # Pin the Paket-O generation: CFR4 (Paket P varint indices) has
    # its own tests in test_paket_p_cform_varint_coldstart.py.
    with mock.patch.object(cform_service, "PACKERS_AVAILABLE", packers), \
            mock.patch.object(cform_service, "POS_PACKER_AVAILABLE",
                              pos_packer), \
            mock.patch.object(cform_service, "VARINT_PACKER_AVAILABLE",
                              False):
        return cform_service.encode_cform_payload(
            VERTS, 3, (-250.0, 0.0, -60.0, 254.0, 14.0, 238.0),
            [3, 0, 0, 0, 0, 0], f32(POS), f32([0.5] * (VERTS * 3)),
            (ctypes.c_uint32 * len(INDEX))(*INDEX),
            (ctypes.c_uint16 * 3)(1, 2, 3),
            (ctypes.c_uint16 * 3)(0, 0, 0))


@unittest.skipUnless(cform_service.POS_PACKER_AVAILABLE,
                     "native position packer not in this fast_cform build")
class PositionBlockPackerTests(unittest.TestCase):
    def test_blocks_raw_markers_and_error_bound(self):
        params, data, raw = cform_service.pack_positions_blocks(
            f32(POS), VERTS)
        self.assertEqual(raw, 2)  # wide block + NaN block
        blocks = (VERTS + 63) // 64
        self.assertEqual(len(params), blocks * 24)
        # quantised: 64*6 + 8*6; raw: 64*12 * 2
        self.assertEqual(len(data), 72 * 6 + 128 * 12)
        table = struct.unpack(f"<{blocks * 6}f", params)
        for b in range(blocks):
            scale = table[b * 6 + 3:b * 6 + 6]
            if b in (1, 2):
                self.assertEqual(scale, (-1.0, -1.0, -1.0))
            else:
                self.assertTrue(all(0.0 <= s <= 0.002 for s in scale))
        # Decode in Python and check the 1 mm bound + exact raw data.
        off = 0
        for b in range(blocks):
            count = min(64, VERTS - b * 64)
            origin = table[b * 6:b * 6 + 3]
            scale = table[b * 6 + 3:b * 6 + 6]
            for k in range(count):
                src = POS[(b * 64 + k) * 3:(b * 64 + k) * 3 + 3]
                if scale[0] == -1.0:
                    got = struct.unpack_from("<3f", data, off)
                    off += 12
                    for axis in range(3):
                        if math.isnan(src[axis]):
                            self.assertTrue(math.isnan(got[axis]))
                        else:
                            self.assertEqual(got[axis],
                                             struct.unpack("<f", struct.pack(
                                                 "<f", src[axis]))[0])
                else:
                    q = struct.unpack_from("<3H", data, off)
                    off += 6
                    for axis in range(3):
                        got = origin[axis] + q[axis] * scale[axis]
                        self.assertLessEqual(abs(got - src[axis]),
                                             0.001 + 1e-6)
        self.assertEqual(off, len(data))

    def test_flat_block_and_single_vertex(self):
        params, data, raw = cform_service.pack_positions_blocks(
            f32([3.0, 4.0, 5.0]), 1)
        self.assertEqual(raw, 0)
        self.assertEqual(struct.unpack("<6f", params),
                         (3.0, 4.0, 5.0, 0.0, 0.0, 0.0))
        self.assertEqual(data, struct.pack("<3H", 0, 0, 0))

    def test_unavailable_packer_returns_none(self):
        with mock.patch.object(cform_service, "POS_PACKER_AVAILABLE",
                               False):
            self.assertIsNone(cform_service.pack_positions_blocks(
                f32(POS), VERTS))
        self.assertIsNone(cform_service.pack_positions_blocks(
            f32(POS), 0))

    def test_error_budget_constants(self):
        self.assertEqual(cform_service.POS_BLOCK_VERTS, 64)
        self.assertEqual(cform_service.POS_MAX_STEP_M, 0.002)
        # Worst-case decode error per axis is half the step.
        self.assertLessEqual(cform_service.POS_MAX_STEP_M / 2, 0.001)


@unittest.skipUnless(cform_service.PACKERS_AVAILABLE
                     and cform_service.POS_PACKER_AVAILABLE,
                     "native packers not in this fast_cform build")
class Geo4Cfr3EncoderTests(unittest.TestCase):
    def test_geo4_header_flags_and_size(self):
        payload = encode_geom()
        magic, verts, indices, json_len, flags = struct.unpack_from(
            "<IIIII", payload, 0)
        self.assertEqual(magic, cform_service.GEOM_MAGIC_V4)
        self.assertEqual((verts, indices), (VERTS, len(INDEX)))
        self.assertEqual(flags, cform_service.GEOM_FLAG_U16_LOCAL_INDICES
                         | cform_service.GEOM_FLAG_POS_U16_BLOCKS)
        self.assertLess(len(payload), len(encode_geom(pos_packer=False)))

    def test_cfr3_header_and_size(self):
        payload = encode_cform()
        self.assertEqual(struct.unpack_from("<I", payload, 0)[0],
                         cform_service.CFORM_MAGIC_V3)
        self.assertLess(len(payload), len(encode_cform(pos_packer=False)))

    def test_fallback_generations(self):
        # Paket-F packers only (older .dll): GEO3 / CFR2, float32 pos.
        self.assertEqual(
            struct.unpack_from("<I", encode_geom(pos_packer=False), 0)[0],
            cform_service.GEOM_MAGIC_V3)
        self.assertEqual(
            struct.unpack_from("<I", encode_cform(pos_packer=False), 0)[0],
            cform_service.CFORM_MAGIC_V2)
        # No packers at all: GEO2 / CFRM legacy layouts.
        self.assertEqual(
            struct.unpack_from("<I", encode_geom(packers=False,
                                                 pos_packer=False), 0)[0],
            cform_service.GEOM_MAGIC_V2)
        self.assertEqual(
            struct.unpack_from("<I", encode_cform(packers=False,
                                                  pos_packer=False), 0)[0],
            cform_service.CFORM_MAGIC_V1)


@unittest.skipUnless(shutil.which("node"), "node not available")
@unittest.skipUnless(cform_service.PACKERS_AVAILABLE
                     and cform_service.POS_PACKER_AVAILABLE,
                     "native packers not in this fast_cform build")
class FrontendDecoderRoundtripTests(unittest.TestCase):
    def test_python_encode_node_decode_geo4_cfr3(self):
        paket_f = _load_paket_f()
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
            # null marks the NaN coordinate (JSON has no NaN).
            "positions_o": [None if math.isnan(v) else v for v in POS],
        }
        with tempfile.TemporaryDirectory() as td:
            td = pathlib.Path(td)
            (td / "geom3.bin").write_bytes(paket_f.encode_geom())
            (td / "geom2.bin").write_bytes(paket_f.encode_geom(packed=False))
            (td / "cfr2.bin").write_bytes(paket_f.encode_cform())
            (td / "cfrm.bin").write_bytes(paket_f.encode_cform(packed=False))
            (td / "geom4.bin").write_bytes(encode_geom())
            (td / "cfr3.bin").write_bytes(encode_cform())
            (td / "expected.json").write_text(json.dumps(expected), encoding="utf-8")
            result = subprocess.run(
                ["node", str(ROOT / "tests" / "payload_decode_node_test.js"),
                 str(td)],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        self.assertEqual(result.returncode, 0,
                         result.stdout + result.stderr)
        self.assertIn("GEO4 block positions roundtrip", result.stdout)
        self.assertIn("CFR3 block positions roundtrip", result.stdout)
        self.assertIn("all checks passed", result.stdout)


class AddonMountMarkerTests(unittest.TestCase):
    """Paket O load-time fix: addon-only installs (no db/configs)
    never got a mount-version marker, so _mount_is_current() stayed
    False and every ensure_vfs_file re-extracted + byte-compared
    already-materialised files (collaider atlas ~9 s cold)."""

    def test_marker_written_without_core_archives(self):
        import db0_vfs
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            mount = tmp / "cache" / "vfs_mount"
            inst = tmp / "addon"
            gd = tmp / "gamedata_src"
            (gd / "textures").mkdir(parents=True)
            (gd / "textures" / "foo.dds").write_bytes(b"DDS " + b"x" * 100)
            (inst / "db" / "mods").mkdir(parents=True)
            db0_vfs.pack_directory_to_db0(
                gd, inst / "db" / "mods" / "addon.db0")
            self.assertFalse((inst / "db" / "configs").exists())
            with isolated_db0_cache_dir(tmp / "studio_cache"), \
                 mock.patch.object(db0_mount_io, "get_vfs_mount_dir",
                                   return_value=mount):
                vfs = db0_vfs.AnomalyDb0VFS(str(inst))
                vfs.build_index()
                db0_vfs.ensure_core_configs_mounted(vfs)
                marker = json.loads(
                    (mount / db0_vfs._MOUNT_MARKER_NAME).read_text(encoding="utf-8"))
                self.assertIs(marker["core_archives"], False)
                self.assertTrue(db0_vfs._mount_is_current(mount, vfs))
                self.assertFalse(db0_vfs._core_configs_mounted(mount, vfs))
                # Materialise once; the second call must be the fast
                # path, not another extract + compare.
                real_extract = db0_mount_io.extract_db0_entry
                calls = []

                def counting(entry):
                    calls.append(entry)
                    return real_extract(entry)

                with mock.patch.object(db0_mount_io, "extract_db0_entry",
                                       counting):
                    dest = db0_vfs.ensure_vfs_file("textures/foo.dds", vfs)
                    self.assertEqual(len(calls), 1)
                    dest2 = db0_vfs.ensure_vfs_file("textures/foo.dds", vfs)
                    self.assertEqual(len(calls), 1)
                self.assertEqual(dest, dest2)
                self.assertTrue(dest.read_bytes().startswith(b"DDS "))


class FrontendWiringTests(unittest.TestCase):
    def test_pos_packed_stats_and_decoder_constants(self):
        level = read("modules/map_viewport_level_meshes.js")
        # Paket P moved geom decode earlier (_geomEarly); the
        # reported stat is unchanged.
        self.assertIn("geomPosPacked: _geomEarly.posPacked", level)
        self.assertEqual(level.count("let _geomEarly"), 1)
        self.assertIn("cformPosPacked: cform.posPacked", level)
        decoder = (ROOT / "frontend" / "payload_decode.js").read_text(
            encoding="utf-8")
        self.assertIn("var POS_BLOCK_VERTS = 64;", decoder)
        self.assertIn("GEOM_MAGIC_V4", decoder)
        self.assertIn("CFORM_MAGIC_V3", decoder)


if __name__ == "__main__":
    unittest.main()

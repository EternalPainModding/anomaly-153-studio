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

import cform_service  # noqa: E402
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
            (td / "expected.json").write_text(json.dumps(expected))
            result = subprocess.run(
                ["node", str(ROOT / "tests" / "payload_decode_node_test.js"),
                 str(td)], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0,
                         result.stdout + result.stderr)
        self.assertIn("GEO5 varint indices + aTile-from-meta roundtrip",
                      result.stdout)
        self.assertIn("corrupt GEO5 payloads rejected", result.stdout)

    def test_frontend_wiring(self):
        index = (ROOT / "frontend" / "index.html").read_text(
            encoding="utf-8")
        self.assertIn("geomIndexPacked: _geomEarly.indexPacked", index)
        self.assertIn("geomTileFromMeta: _geomEarly.tileFromMeta", index)
        decoder = (ROOT / "frontend" / "payload_decode.js").read_text(
            encoding="utf-8")
        self.assertIn("GEOM_MAGIC_V5", decoder)
        self.assertIn("decodeGeomVarintIndices", decoder)


if __name__ == "__main__":
    unittest.main()

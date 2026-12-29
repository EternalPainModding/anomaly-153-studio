from frontend_shell_sources import read_shell_js
"""Paket F: packed GEO3/CFR2 payload formats + legacy fallback.

The backend encoders (level_geometry.encode_geom_payload,
cform_service.encode_cform_payload) quantise the float attribute
arrays that used to dominate level-load payloads (Promzone geometry
239.5 MB -> 124.6 MB, CFORM 111.3 MB -> 92.0 MB): normals int8,
UVs int16 at scale 512, aTile uint8, per-draw local uint16 indices,
CFORM colours uint8.  Positions stay float32.  An older
fast_cform.dll/.so without the packer symbols keeps serving the
legacy GEO2/CFRM layouts; frontend/payload_decode.js decodes both
generations by magic and rejects corrupt payloads.  The node test
decodes payloads produced by these very encoders, so the Python and
JS layouts cannot drift apart silently.
"""
import ctypes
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

import cform_service  # noqa: E402
import level_geometry  # noqa: E402

FE = ROOT / "frontend"


def read(name):
    return (FE / name).read_text(encoding="utf-8")


def f32(values):
    return (ctypes.c_float * len(values))(*values)


def u32(values):
    return (ctypes.c_uint32 * len(values))(*values)


def u16(values):
    return (ctypes.c_uint16 * len(values))(*values)


# Two draws in two groups: 4 + 3 vertices, 6 + 3 indices.
GEOM_GROUPS = [
    {"tex": "a", "start": 0, "count": 6, "tile_idx": 0, "page": 0,
     "alpha": False, "draws": [[0, 6, 0, 4, 0, 0, 0, 0, 0, 0]]},
    {"tex": "b", "start": 6, "count": 3, "tile_idx": 300, "page": 1,
     "alpha": True, "draws": [[6, 3, 10, 3, 0, 0, 0, 0, 0, 0]]},
]
GEOM_VERTS = 7
GEOM_POS = [float(i) - 10.5 for i in range(GEOM_VERTS * 3)]
GEOM_NORM = [0.0, 1.0, 0.0, 0.577, 0.577, 0.577, -1.0, 0.0, 0.0,
             0.267, 0.535, 0.802, 0.0, 0.0, -1.0, 0.123, -0.987, 0.104,
             1.0, 0.0, 0.0]
GEOM_UV = [0.0, 1.0, 2.5, -3.25, 32.0, 33.0, -32.0, 0.001,
           15.361, -14.088, 0.5, 0.5, 1.0, 0.0]
GEOM_TILE = [0, 15, 0, 15, 0, 15, 0, 15, 5, 10, 5, 10, 5, 10]
GEOM_INDEX = [0, 1, 2, 2, 1, 3, 4, 5, 6]

CFORM_VERTS = 5
CFORM_FACES = 3
CFORM_POS = [float(i) * 1.5 - 3.0 for i in range(CFORM_VERTS * 3)]
CFORM_COLORS = [0.1, 0.5, 0.94, 0.0, 1.0, 0.25, 0.333, 0.666, 0.999,
                0.42, 0.42, 0.42, 0.101, 0.202, 0.303]
CFORM_INDEX = [0, 1, 2, 2, 3, 4, 4, 0, 1]
CFORM_MATS = [7, 300, 65535]
CFORM_SECTORS = [1, 2, 3]
CFORM_CATS = [1, 2, 0, 0, 0, 0]
CFORM_BBOX = (-600.0, -53.0, -600.0, 600.0, 39.0, 600.0)


def encode_geom(packed=True, allow_u16=True, groups=None, verts=None,
                index=None):
    groups = GEOM_GROUPS if groups is None else groups
    verts = GEOM_VERTS if verts is None else verts
    index = GEOM_INDEX if index is None else index
    # Pin the Paket-F generation: GEO4 (Paket O positions) has its
    # own tests in test_paket_o_positions.py.
    with mock.patch.object(cform_service, "PACKERS_AVAILABLE", packed), \
            mock.patch.object(cform_service, "POS_PACKER_AVAILABLE", False):
        return level_geometry.encode_geom_payload(
            groups, f32(GEOM_POS), f32(GEOM_NORM), f32(GEOM_UV),
            f32(GEOM_TILE), u32(index), verts, len(index),
            allow_u16_indices=allow_u16)


def encode_cform(packed=True):
    with mock.patch.object(cform_service, "PACKERS_AVAILABLE", packed), \
            mock.patch.object(cform_service, "POS_PACKER_AVAILABLE", False):
        return cform_service.encode_cform_payload(
            CFORM_VERTS, CFORM_FACES, CFORM_BBOX, CFORM_CATS,
            f32(CFORM_POS), f32(CFORM_COLORS), u32(CFORM_INDEX),
            u16(CFORM_MATS), u16(CFORM_SECTORS))


@unittest.skipUnless(cform_service.PACKERS_AVAILABLE,
                     "native packers not in this fast_cform build")
class PackedEncoderTests(unittest.TestCase):
    def test_geom3_header_flags_and_size(self):
        payload = encode_geom()
        magic, verts, indices, json_len, flags = struct.unpack_from(
            "<IIIII", payload, 0)
        self.assertEqual(magic, cform_service.GEOM_MAGIC_V3)
        self.assertEqual((verts, indices), (GEOM_VERTS, len(GEOM_INDEX)))
        self.assertEqual(flags, cform_service.GEOM_FLAG_U16_LOCAL_INDICES)
        body = 20 + json_len + GEOM_VERTS * 21
        body += (4 - (body & 3)) & 3
        self.assertEqual(len(payload), body + len(GEOM_INDEX) * 2)
        legacy = encode_geom(packed=False)
        self.assertLess(len(payload), len(legacy))

    def test_geom3_local_indices_are_per_draw(self):
        payload = encode_geom()
        json_len = struct.unpack_from("<I", payload, 12)[0]
        off = 20 + json_len + GEOM_VERTS * 21
        off += (4 - (off & 3)) & 3
        local = struct.unpack_from(f"<{len(GEOM_INDEX)}H", payload, off)
        # Second draw owns vertices 4..6, so 4,5,6 become 0,1,2.
        self.assertEqual(local, (0, 1, 2, 2, 1, 3, 0, 1, 2))

    def test_geom3_u32_index_fallbacks(self):
        # Extractor dropped indices -> metadata ranges inexact.
        payload = encode_geom(allow_u16=False)
        flags = struct.unpack_from("<I", payload, 16)[0]
        self.assertEqual(flags, 0)
        self.assertEqual(struct.unpack_from("<I", payload, len(payload) - 4)[0], 6)
        # A draw owning >65536 vertices cannot use local uint16.
        big_groups = [{"tex": "a", "start": 0, "count": 3, "tile_idx": 0,
                       "page": 0, "alpha": False,
                       "draws": [[0, 3, 0, 70000, 0, 0, 0, 0, 0, 0]]}]
        # Paket U: the buffers must really hold 70,000 vertices.
        # Claiming vert_count=70000 over the 7-vertex fixture was a
        # native out-of-bounds read (segfault, heap-layout luck).
        with mock.patch.object(cform_service, "PACKERS_AVAILABLE", True), \
                mock.patch.object(cform_service, "POS_PACKER_AVAILABLE",
                                  False):
            payload = level_geometry.encode_geom_payload(
                big_groups,
                f32([0.0] * (70000 * 3)), f32([0.0] * (70000 * 3)),
                f32([0.0] * (70000 * 2)), f32([0.0] * (70000 * 2)),
                u32([0, 69999, 42]), 70000, 3)
        self.assertEqual(struct.unpack_from("<I", payload, 16)[0], 0)

    def test_cfr2_header_and_size(self):
        payload = encode_cform()
        magic, verts, faces = struct.unpack_from("<III", payload, 0)
        self.assertEqual(magic, cform_service.CFORM_MAGIC_V2)
        self.assertEqual((verts, faces), (CFORM_VERTS, CFORM_FACES))
        pad = (4 - ((60 + CFORM_VERTS * 15) & 3)) & 3
        self.assertEqual(
            len(payload),
            60 + CFORM_VERTS * 15 + pad + CFORM_FACES * 16)
        self.assertLess(len(payload), len(encode_cform(packed=False)))

    def test_packers_clamp_and_sanitise(self):
        packed, clamped = cform_service.pack_floats(
            "s8", f32([2.0, -2.0, float("nan"), 0.5]), 4, 127.0)
        self.assertEqual(clamped, 3)
        self.assertEqual(struct.unpack("<4b", packed), (127, -127, 0, 64))
        packed, clamped = cform_service.pack_floats(
            "u8", f32([-0.1, 1.2, 0.5]), 3, 255.0)
        self.assertEqual(clamped, 2)
        self.assertEqual(struct.unpack("<3B", packed), (0, 255, 128))
        packed, clamped = cform_service.pack_floats(
            "s16", f32([100.0, -100.0, 1.0]), 3, 512.0)
        self.assertEqual(clamped, 2)
        self.assertEqual(struct.unpack("<3h", packed), (32767, -32768, 512))

    def test_index_packer_rejects_out_of_range(self):
        self.assertIsNone(cform_service.pack_indices_local_u16(
            u32([0, 1, 99]), 3, [0], [4]))
        self.assertIsNone(cform_service.pack_indices_local_u16(
            u32([0, 1, 2]), 3, [0], [70000]))
        self.assertEqual(
            cform_service.pack_indices_local_u16(u32([4, 5, 6]), 3, [4], [3]),
            struct.pack("<3H", 0, 1, 2))


class LegacyFallbackTests(unittest.TestCase):
    def test_geom2_layout_without_packers(self):
        payload = encode_geom(packed=False)
        magic, verts, indices, json_len = struct.unpack_from("<IIII", payload, 0)
        self.assertEqual(magic, cform_service.GEOM_MAGIC_V2)
        self.assertEqual(
            len(payload),
            16 + json_len + verts * (12 + 12 + 8 + 8) + indices * 4)

    def test_cfrm_layout_without_packers(self):
        payload = encode_cform(packed=False)
        self.assertEqual(struct.unpack_from("<I", payload, 0)[0],
                         cform_service.CFORM_MAGIC_V1)
        self.assertEqual(
            len(payload),
            60 + CFORM_VERTS * 24 + CFORM_FACES * 16)


@unittest.skipUnless(shutil.which("node"), "node not available")
@unittest.skipUnless(cform_service.PACKERS_AVAILABLE,
                     "native packers not in this fast_cform build")
class FrontendDecoderRoundtripTests(unittest.TestCase):
    def test_python_encode_node_decode_and_corruption(self):
        expected = {
            "geom": {
                "verts": GEOM_VERTS, "indices": len(GEOM_INDEX),
                "groups": len(GEOM_GROUPS), "positions": GEOM_POS,
                "normals": GEOM_NORM, "uvs": GEOM_UV,
                "tiles": GEOM_TILE, "index": GEOM_INDEX,
            },
            "cform": {
                "verts": CFORM_VERTS, "faces": CFORM_FACES,
                "catCounts": CFORM_CATS, "colors": CFORM_COLORS,
                "indices": CFORM_INDEX, "triMats": CFORM_MATS,
                "triSectors": CFORM_SECTORS,
            },
        }
        with tempfile.TemporaryDirectory() as td:
            td = pathlib.Path(td)
            (td / "geom3.bin").write_bytes(encode_geom())
            (td / "geom2.bin").write_bytes(encode_geom(packed=False))
            (td / "cfr2.bin").write_bytes(encode_cform())
            (td / "cfrm.bin").write_bytes(encode_cform(packed=False))
            (td / "expected.json").write_text(json.dumps(expected), encoding="utf-8")
            result = subprocess.run(
                ["node", str(ROOT / "tests" / "payload_decode_node_test.js"),
                 str(td)],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        self.assertEqual(result.returncode, 0,
                         result.stdout + result.stderr)
        self.assertIn("all checks passed", result.stdout)


class FrontendWiringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.level = read("modules/map_viewport_level_meshes.js")

    def test_decoder_loaded_and_used_for_both_payloads(self):
        html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
        self.assertIn('<script src="payload_decode.js"></script>', html)
        self.assertIn("window.StudioPayload.decodeCform(cformBuf)", self.level)
        self.assertIn("window.StudioPayload.decodeGeom(geomBuf)", self.level)
        # The old hand-rolled offset parsing is gone.
        self.assertNotIn("0x324F4547", self.level)
        self.assertNotIn("indicesByteOffset", self.level)

    def test_packed_attributes_and_uv_rescale(self):
        self.assertIn("geom.normalsNormalised", self.level)
        self.assertIn("cform.colorsNormalised", self.level)
        self.assertIn("vUv = uv * 0.001953125", self.level)
        self.assertIn("level-geom-atlas-v2-packed", self.level)

    def test_quantisation_error_budget(self):
        # Documented worst cases: UV 1/1024, normal 1/254, colour 1/510.
        self.assertEqual(cform_service.GEOM_UV_SCALE, 512.0)
        self.assertLess(1 / (2 * cform_service.GEOM_UV_SCALE), 0.001)
        self.assertTrue(math.isfinite(cform_service.GEOM_UV_SCALE))


if __name__ == "__main__":
    unittest.main()

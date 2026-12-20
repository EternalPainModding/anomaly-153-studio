"""Paket P: CFORM index delta/varint (CFR4) + cold-start work.

CFORM indices were the last full-width payload section (Promzone
44.8 MB of uint32 in an 80.9 MB CFR3 payload).  Measured on all
five New-Levels levels before building: per-triangle zigzag
LEB128 deltas (d0 = i0 - prev_i0, d1 = i1 - i0, d2 = i2 - i0,
predictor reset per category) need ~13.5 MB for Promzone
(payload -> ~49.7 MB, all-five CFORM cache 248 -> ~152 MB) and
decode in ~104 ms in Node including per-index range validation
(stream delta: 13.7 MB / ~127 ms; block-local uint16: 23.8 MB).
The encoding is lossless, so the rendered/picked surfaces are
bit-identical; the trade is decode time for transfer + cache RAM.

Generations: CFR4 (all packers), CFR3 (no varint packer, e.g. an
older fast_cform.dll), CFR2, CFRM.  frontend/payload_decode.js
decodes all by magic; the node test decodes payloads from these
very encoders.
"""
import ctypes
import json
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


def f32(values):
    return (ctypes.c_float * len(values))(*values)


def u32(values):
    return (ctypes.c_uint32 * len(values))(*values)


def u16(values):
    return (ctypes.c_uint16 * len(values))(*values)


# 300 verts, 6 categories (one empty), index jumps both ways and
# across the full vertex range so multi-byte varints occur.
VERTS = 300
CATS = [2, 3, 0, 2, 1, 2]
INDEX = [
    0, 1, 2,          # cat 0
    299, 298, 297,
    10, 200, 30,      # cat 1
    11, 12, 13,
    250, 5, 251,
    # cat 2 empty
    100, 101, 102,    # cat 3
    0, 299, 150,
    42, 43, 44,       # cat 4
    7, 8, 9,          # cat 5
    299, 0, 1,
]
FACES = sum(CATS)
MATS = list(range(1, FACES + 1))
SECTORS = [0] * FACES
POS = [float(i % 50) for i in range(VERTS * 3)]
COLORS = [0.5] * (VERTS * 3)
BBOX = (0.0, 0.0, 0.0, 50.0, 50.0, 50.0)


def encode_cform(varint=True, pos_packer=True, packers=True,
                 index=None, cats=None):
    with mock.patch.object(cform_service, "PACKERS_AVAILABLE", packers), \
            mock.patch.object(cform_service, "POS_PACKER_AVAILABLE",
                              pos_packer), \
            mock.patch.object(cform_service, "VARINT_PACKER_AVAILABLE",
                              varint):
        return cform_service.encode_cform_payload(
            VERTS, FACES, BBOX, cats or CATS, f32(POS), f32(COLORS),
            u32(index or INDEX), u16(MATS), u16(SECTORS))


def python_decode_varint(data, cats):
    """Reference decoder mirroring payload_decode.js."""
    out, p = [], 0

    def read_delta():
        nonlocal p
        z, mult = 0, 1
        while True:
            b = data[p]
            p += 1
            z += (b & 127) * mult
            mult *= 128
            if not b & 128:
                return -((z + 1) // 2) if z % 2 else z // 2

    for cat in cats:
        prev_i0 = 0
        for _ in range(cat):
            i0 = prev_i0 + read_delta()
            i1 = i0 + read_delta()
            i2 = i0 + read_delta()
            prev_i0 = i0
            out += [i0, i1, i2]
    assert p == len(data), (p, len(data))
    return out


@unittest.skipUnless(cform_service.VARINT_PACKER_AVAILABLE,
                     "native varint packer not in this fast_cform build")
class VarintPackerTests(unittest.TestCase):
    def test_roundtrip_exact_including_category_reset(self):
        data = cform_service.pack_indices_varint(
            u32(INDEX), FACES, CATS, VERTS)
        self.assertIsNotNone(data)
        self.assertEqual(python_decode_varint(data, CATS), INDEX)
        # Local triangles must beat raw uint32 clearly.
        self.assertLess(len(data), FACES * 12)

    def test_rejects_out_of_range_and_bad_cats(self):
        bad = list(INDEX)
        bad[0] = VERTS  # == vertcount is out of range
        self.assertIsNone(cform_service.pack_indices_varint(
            u32(bad), FACES, CATS, VERTS))
        self.assertIsNone(cform_service.pack_indices_varint(
            u32(INDEX), FACES, [1, 2, 0, 0, 0, 0], VERTS))
        self.assertIsNone(cform_service.pack_indices_varint(
            u32(INDEX), 0, CATS, VERTS))
        self.assertIsNone(cform_service.pack_indices_varint(
            u32(INDEX), FACES, CATS, 0))

    def test_unavailable_packer_returns_none(self):
        with mock.patch.object(cform_service, "VARINT_PACKER_AVAILABLE",
                               False):
            self.assertIsNone(cform_service.pack_indices_varint(
                u32(INDEX), FACES, CATS, VERTS))


@unittest.skipUnless(cform_service.PACKERS_AVAILABLE
                     and cform_service.POS_PACKER_AVAILABLE
                     and cform_service.VARINT_PACKER_AVAILABLE,
                     "native packers not in this fast_cform build")
class Cfr4EncoderTests(unittest.TestCase):
    def test_cfr4_magic_and_smaller_than_cfr3(self):
        payload = encode_cform()
        self.assertEqual(struct.unpack_from("<I", payload, 0)[0],
                         cform_service.CFORM_MAGIC_V4)
        self.assertLess(len(payload), len(encode_cform(varint=False)))

    def test_fallback_generations(self):
        # No varint packer (older .dll): CFR3 raw indices.
        self.assertEqual(
            struct.unpack_from("<I", encode_cform(varint=False), 0)[0],
            cform_service.CFORM_MAGIC_V3)
        # No position packer: CFR2 even if varint exists (one index
        # layout per magic; symbol generations are F -> O -> P).
        self.assertEqual(
            struct.unpack_from("<I", encode_cform(pos_packer=False), 0)[0],
            cform_service.CFORM_MAGIC_V2)
        # No packers at all: CFRM legacy.
        self.assertEqual(
            struct.unpack_from(
                "<I", encode_cform(packers=False, pos_packer=False,
                                   varint=False), 0)[0],
            cform_service.CFORM_MAGIC_V1)

    def test_out_of_range_index_falls_back_to_cfr3(self):
        bad = list(INDEX)
        bad[3] = VERTS + 5
        payload = encode_cform(index=bad)
        self.assertEqual(struct.unpack_from("<I", payload, 0)[0],
                         cform_service.CFORM_MAGIC_V3)


@unittest.skipUnless(shutil.which("node"), "node not available")
@unittest.skipUnless(cform_service.PACKERS_AVAILABLE
                     and cform_service.POS_PACKER_AVAILABLE
                     and cform_service.VARINT_PACKER_AVAILABLE,
                     "native packers not in this fast_cform build")
class FrontendDecoderRoundtripTests(unittest.TestCase):
    def test_python_encode_node_decode_cfr4(self):
        # Reuse the Paket-F/O node harness: it checks CFR4 when
        # cfr4.bin + expected.cform_p are present.
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "test_paket_o_positions",
            ROOT / "tests" / "test_paket_o_positions.py")
        paket_o = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(paket_o)
        paket_f = paket_o._load_paket_f()
        payload = encode_cform()
        # Locate the varint section for the corruption checks:
        # header + position table/blocks + colours + pad4.
        blocks = (VERTS + 63) // 64
        params = struct.unpack_from(f"<{blocks * 6}f", payload, 60)
        off = 60 + blocks * 24
        for b in range(blocks):
            cnt = min(64, VERTS - b * 64)
            off += cnt * 12 if params[b * 6 + 3] == -1 else cnt * 6
        off += VERTS * 3
        off += (4 - (off & 3)) & 3
        section_len = struct.unpack_from("<I", payload, off)[0]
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
            "cform_p": {
                "verts": VERTS, "faces": FACES, "catCounts": CATS,
                "indices": INDEX, "triMats": MATS, "triSectors": SECTORS,
                "varint_off": off, "section_len": section_len,
            },
        }
        with tempfile.TemporaryDirectory() as td:
            td = pathlib.Path(td)
            (td / "geom3.bin").write_bytes(paket_f.encode_geom())
            (td / "geom2.bin").write_bytes(paket_f.encode_geom(packed=False))
            (td / "cfr2.bin").write_bytes(paket_f.encode_cform())
            (td / "cfrm.bin").write_bytes(paket_f.encode_cform(packed=False))
            (td / "cfr4.bin").write_bytes(payload)
            (td / "expected.json").write_text(json.dumps(expected))
            result = subprocess.run(
                ["node", str(ROOT / "tests" / "payload_decode_node_test.js"),
                 str(td)],
                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0,
                         result.stdout + result.stderr)
        self.assertIn("CFR4 varint indices roundtrip", result.stdout)
        self.assertIn("corrupt CFR4 payloads rejected", result.stdout)
        self.assertIn("all checks passed", result.stdout)


class FrontendWiringTests(unittest.TestCase):
    def test_index_packed_stats_and_decoder_constants(self):
        index = (ROOT / "frontend" / "index.html").read_text(
            encoding="utf-8")
        self.assertIn("cformIndexPacked: cform.indexPacked", index)
        decoder = (ROOT / "frontend" / "payload_decode.js").read_text(
            encoding="utf-8")
        self.assertIn("CFORM_MAGIC_V4", decoder)
        self.assertIn("decodeVarintIndices", decoder)


if __name__ == "__main__":
    unittest.main()

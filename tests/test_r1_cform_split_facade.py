#!/usr/bin/env python3
"""
Facade/delegation tests for the R1 cform_service split.

Proves backend/cform_service.py is a thin shell over the focused
modules (cform_wire / cform_native / cform_cache / cform_packers /
cform_encode / cform_load / cform_height) and that every patch point
the existing tests use (FAST_CFORM_LIB, the three capability flags,
resolve_level_dir) still reaches the implementation at call time.
Behavior is covered by the paket_* / m32 / wave2 suites; this file
pins the wiring and the live-binding contract.
"""
from __future__ import annotations

import ctypes
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import cform_cache  # noqa: E402
import cform_encode  # noqa: E402
import cform_height  # noqa: E402
import cform_load  # noqa: E402
import cform_native  # noqa: E402
import cform_packers  # noqa: E402
import cform_service  # noqa: E402
import cform_wire  # noqa: E402


def _tiny_cform(verts=1, faces=1, bbox=(0.0, 0.0, 0.0, 1.0, 1.0, 1.0)):
    """Minimal level.cform: 36-byte header + float32x3 vertices +
    uint32x4 faces (3 indices + material)."""
    body = struct.pack("<III", 4, verts, faces)
    body += struct.pack("<ffffff", *bbox)
    body += b"".join(struct.pack("<fff", 0.0, 0.0, 0.0)
                     for _ in range(verts))
    body += b"".join(struct.pack("<IIII", 0, 0, 0, 0)
                     for _ in range(faces))
    return body


class TestCformSplitFacade(unittest.TestCase):
    def test_reexports_pure_helpers_constants_and_caps(self):
        self.assertIs(cform_service._count_backed,
                      cform_packers._count_backed)
        self.assertIs(cform_service._buffer_len,
                      cform_packers._buffer_len)
        self.assertIs(cform_service._GeomDrawSpec,
                      cform_wire._GeomDrawSpec)
        self.assertIs(cform_service._triangle_height_at_xz,
                      cform_height._triangle_height_at_xz)
        self.assertIs(cform_service.cform_cache_get,
                      cform_cache.cform_cache_get)
        self.assertIs(cform_service.cform_cache_put,
                      cform_cache.cform_cache_put)
        self.assertIs(cform_service.invalidate_cform_cache,
                      cform_cache.invalidate_cform_cache)
        self.assertIs(cform_service.FAST_CFORM_LIB,
                      cform_native.FAST_CFORM_LIB)
        self.assertIs(cform_service.FAST_CFORM_SO,
                      cform_native.FAST_CFORM_SO)
        self.assertIs(cform_service.MEM_CFORM_CACHE,
                      cform_cache.MEM_CFORM_CACHE)
        for name in ("GEOM_MAGIC_V2", "GEOM_MAGIC_V3", "GEOM_MAGIC_V4",
                     "GEOM_MAGIC_V5", "CFORM_MAGIC_V1", "CFORM_MAGIC_V2",
                     "CFORM_MAGIC_V3", "CFORM_MAGIC_V4",
                     "GEOM_FLAG_U16_LOCAL_INDICES",
                     "GEOM_FLAG_POS_U16_BLOCKS", "GEOM_FLAG_VARINT_INDICES",
                     "GEOM_UV_SCALE", "POS_BLOCK_VERTS", "POS_MAX_STEP_M",
                     "MAX_CFORM_FILE_BYTES", "MAX_CFORM_VERTICES",
                     "MAX_CFORM_FACES"):
            self.assertEqual(getattr(cform_service, name),
                             getattr(cform_wire, name), msg=name)
        for name in ("PACKERS_AVAILABLE", "POS_PACKER_AVAILABLE",
                     "VARINT_PACKER_AVAILABLE"):
            self.assertEqual(getattr(cform_service, name),
                             getattr(cform_native, name), msg=name)
        self.assertEqual(cform_service.MAX_CFORM_CACHE_BYTES,
                         cform_cache.MAX_CFORM_CACHE_BYTES)
        self.assertIs(cform_service.logger, cform_native.logger)

    def test_pack_floats_forwards_patched_flags_and_library(self):
        # Capability off -> None even though the real lib can pack.
        with mock.patch.object(cform_service, "PACKERS_AVAILABLE", False):
            self.assertIsNone(
                cform_service.pack_floats("u8", (ctypes.c_float * 3)(1, 2, 3),
                                         3, 255.0))
        # Forwarded fake library is the one that gets called.
        seen = {}

        def fake_pack(float_array, count, scale, out):
            seen["count"] = count
            seen["scale"] = scale
            seen["out"] = out
            for i in range(min(count, len(out))):
                out[i] = int(max(-127, min(127, float_array[i] * scale)))
            return count

        fake_lib = mock.Mock()
        fake_lib.pack_f32_s8.side_effect = fake_pack
        arr = (ctypes.c_float * 3)(2.0, -2.0, 0.5)
        with mock.patch.object(cform_service, "PACKERS_AVAILABLE", True), \
                mock.patch.object(cform_service, "FAST_CFORM_LIB", fake_lib):
            packed, clamped = cform_service.pack_floats("s8", arr, 3, 127.0)
        self.assertEqual(clamped, 3)
        self.assertEqual(struct.unpack("<3b", packed), (127, -127, 63))
        self.assertEqual(seen["count"], 3)
        self.assertEqual(seen["scale"], 127.0)
        self.assertIs(seen["out"], fake_lib.pack_f32_s8.call_args.args[3])

    def test_encode_forwards_patched_flags(self):
        verts = (ctypes.c_float * 6)(0, 0, 0, 1, 0, 0)
        colors = (ctypes.c_float * 6)(1, 1, 1, 0, 0, 0)
        indices = (ctypes.c_uint32 * 3)(0, 1, 0)
        mats = (ctypes.c_uint16 * 1)(1)
        sectors = (ctypes.c_uint16 * 1)(0)
        bbox = (0.0, 0.0, 0.0, 1.0, 1.0, 1.0)
        cats = [1, 0, 0, 0, 0, 0]
        # Every packer off -> legacy CFRM layout, no native symbols.
        with mock.patch.object(cform_service, "PACKERS_AVAILABLE", False), \
                mock.patch.object(cform_service, "POS_PACKER_AVAILABLE",
                                  False), \
                mock.patch.object(cform_service, "VARINT_PACKER_AVAILABLE",
                                  False):
            legacy = cform_service.encode_cform_payload(
                2, 1, bbox, cats, verts, colors, indices, mats, sectors)
        self.assertEqual(
            struct.unpack_from("<I", legacy, 0)[0],
            cform_service.CFORM_MAGIC_V1)
        # Direct impl with the same flags must be byte-identical.
        direct = cform_encode.encode_cform_payload(
            2, 1, bbox, cats, verts, colors, indices, mats, sectors,
            fast_cform_lib=cform_service.FAST_CFORM_LIB,
            packers_available=False,
            pos_packer_available=False,
            varint_packer_available=False)
        self.assertEqual(legacy, direct)

    def test_load_forwards_patched_library_and_resolver(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "level.cform").write_bytes(
                _tiny_cform(verts=1, faces=1))
            fake_lib = mock.Mock()
            fake_lib.build_cform_multilayer.return_value = 0
            with mock.patch.object(cform_service, "FAST_CFORM_LIB",
                               fake_lib), \
                mock.patch.object(cform_service, "resolve_level_dir",
                                  return_value=Path(td)), \
                mock.patch.object(cform_service, "PACKERS_AVAILABLE",
                                  False), \
                mock.patch.object(cform_service, "POS_PACKER_AVAILABLE",
                                  False), \
                mock.patch.object(cform_service,
                                  "VARINT_PACKER_AVAILABLE", False):
                payload = cform_service.load_cform_binary_payload("lvl")
                self.assertIsNotNone(payload)
                self.assertEqual(
                    struct.unpack_from("<I", payload, 0)[0],
                    cform_service.CFORM_MAGIC_V1)
                fake_lib.build_cform_multilayer.assert_called_once()
                # Cached on the second call: the native builder is not re-run.
                cached = cform_service.load_cform_binary_payload("lvl")
                self.assertIs(payload, cached)
                self.assertEqual(
                    fake_lib.build_cform_multilayer.call_count, 1)

    def test_load_passes_live_deps_to_implementation(self):
        with mock.patch.object(cform_load, "load_cform_binary_payload",
                               return_value=b"payload") as impl, \
                mock.patch.object(cform_service, "FAST_CFORM_LIB", "LIB"), \
                mock.patch.object(cform_service, "resolve_level_dir",
                                  "RESOLVER"):
            self.assertEqual(
                cform_service.load_cform_binary_payload("lvl"), b"payload")
        self.assertIs(impl.call_args.kwargs["fast_cform_lib"], "LIB")
        self.assertIs(impl.call_args.kwargs["resolver"], "RESOLVER")
        self.assertIs(impl.call_args.kwargs["encode_payload"],
                      cform_service.encode_cform_payload)
        self.assertIs(impl.call_args.kwargs["cache_get"],
                      cform_cache.cform_cache_get)

    def test_load_uses_patched_facade_cache_functions(self):
        # The facade re-exports the cache helpers as patch targets (the
        # monolith's load resolved them through cform_service globals).
        # The split must forward those facade globals, not hardcode the
        # implementation module's functions.
        with mock.patch.object(
                cform_load, "load_cform_binary_payload",
                return_value=b"payload") as impl, \
                mock.patch.object(cform_service, "cform_cache_get", "FACADE_GET"), \
                mock.patch.object(cform_service, "cform_cache_put", "FACADE_PUT"):
            self.assertEqual(
                cform_service.load_cform_binary_payload("lvl"), b"payload")
        self.assertIs(impl.call_args.kwargs["cache_get"], "FACADE_GET")
        self.assertIs(impl.call_args.kwargs["cache_put"], "FACADE_PUT")

    def test_ground_height_forwards_patched_resolver(self):
        sentinel = object()
        with mock.patch.object(cform_height, "ground_height_at",
                               return_value=sentinel) as impl, \
                mock.patch.object(cform_service, "resolve_level_dir",
                                  return_value=Path("/fake")):
            expected = cform_service.resolve_level_dir
            self.assertIs(
                cform_service.ground_height_at("l", 1.0, 2.0), sentinel)
        self.assertIs(impl.call_args.kwargs["resolver"], expected)


if __name__ == "__main__":
    unittest.main()
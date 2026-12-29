"""Regression guards for the backend/texture_pipeline.py monolith split (R1).

The original 728-line texture_pipeline.py is now a thin facade: it owns the
shared, patchable state and re-exports texture_thm.py (sidecar/alpha),
texture_dds.py (DDS lookup/decode/PNG cache) and texture_splat.py (terrain
splat).  Historical names stay importable and identical, the facade-owned
caps/Image/paths are read through the facade at call time (so patching
texture_pipeline.* still reaches the implementation), and the cache
invalidator clears every owner's cache.
"""
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import texture_dds  # noqa: E402
import texture_pipeline as tp  # noqa: E402
import texture_splat  # noqa: E402
import texture_thm  # noqa: E402


def _dds_header(w, h, bitcnt=32,
                masks=(0xFF0000, 0x00FF00, 0x0000FF, 0xFF000000),
                pitch=0, pf_flags=0x41):
    pf = struct.pack("<II4sIIIII", 32, pf_flags, b"\x00\x00\x00\x00",
                     bitcnt, *masks)
    return (b"DDS " + struct.pack("<IIIIIII", 124, 0x1007, h, w, pitch, 0, 1)
            + b"\x00" * 44 + pf + struct.pack("<IIIII", 0x1000, 0, 0, 0, 0))


def _bgra_dds(pixels, w, h):
    """pixels: list of (r, g, b, a) top-to-bottom, stored BGRA."""
    rows = []
    for y in range(h):
        rows.append(b"".join(bytes([b, g, r, a])
                            for (r, g, b, a) in pixels[y * w:(y + 1) * w]))
    return _dds_header(w, h) + b"".join(rows)


class TestTextureSplitFacade(unittest.TestCase):
    def test_shell_is_thin_and_delegates(self):
        src = (ROOT / "backend" / "texture_pipeline.py").read_text(
            encoding="utf-8")
        for moved in (
            "def load_texture_bytes",
            "def resolve_dds_path",
            "def open_dds_fast",
            "def build_level_terrain_splat_png",
            "def parse_thm_params",
            "def is_alpha_texture",
            "def _atomic_write",
            "def _resize_bands",
            "def _png_bytes_ok",
            "def _check_dds_header_file",
            "def terrain_texture_set",
        ):
            self.assertNotIn(moved, src, moved)
        self.assertIn("from texture_dds import", src)
        self.assertIn("from texture_thm import", src)
        self.assertIn("from texture_splat import", src)
        # The shell only keeps the facade state + coordinator.
        self.assertIn("def invalidate_texture_caches", src)
        self.assertIn('_reg_cache("textures", invalidate_texture_caches)', src)

    def test_historical_names_stay_importable_and_identical(self):
        self.assertIs(tp.load_texture_bytes, texture_dds.load_texture_bytes)
        self.assertIs(tp.resolve_dds_path, texture_dds.resolve_dds_path)
        self.assertIs(tp.open_dds_fast, texture_dds.open_dds_fast)
        self.assertIs(tp._atomic_write, texture_dds._atomic_write)
        self.assertIs(tp._png_bytes_ok, texture_dds._png_bytes_ok)
        self.assertIs(tp._resize_bands, texture_dds._resize_bands)
        self.assertIs(tp.parse_thm_params, texture_thm.parse_thm_params)
        self.assertIs(tp.is_alpha_texture, texture_thm.is_alpha_texture)
        self.assertIs(tp.normalize_tex_rel, texture_thm.normalize_tex_rel)
        self.assertIs(tp.build_level_terrain_splat_png,
                      texture_splat.build_level_terrain_splat_png)
        self.assertIs(tp.terrain_texture_set,
                      texture_splat.terrain_texture_set)
        self.assertIs(tp.TERRAIN_DETAIL_CHANNELS,
                      texture_splat.TERRAIN_DETAIL_CHANNELS)
        # Facade-owned state is the same object the owners read.
        self.assertIs(tp.MEM_TEX_CACHE, texture_dds._facade().MEM_TEX_CACHE)
        self.assertIs(tp._TEX_CACHE_LOCK,
                      texture_dds._facade()._TEX_CACHE_LOCK)
        self.assertIs(tp.MEM_TERRAIN_RGBA_CACHE,
                      texture_splat._facade().MEM_TERRAIN_RGBA_CACHE)
        self.assertIs(tp._THM_CACHE, texture_thm._THM_CACHE)
        self.assertIs(tp.Image, texture_dds._facade().Image)
        self.assertEqual(tp.MAX_DDS_PIXELS,
                         texture_dds._facade().MAX_DDS_PIXELS)

    def test_facade_patches_reach_implementation(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            unpacked = root / "unpacked"
            (unpacked / "textures" / "act").mkdir(parents=True)
            loose = unpacked / "textures" / "act" / "ok.dds"
            loose.write_bytes(b"DDS not-even-valid-but-found-by-path")
            patches = [
                mock.patch.object(tp, "UNPACKED_DIR", unpacked),
                mock.patch.object(tp, "ADDONS_DIR", root / "no_addons"),
                mock.patch.object(tp.db0_vfs, "ensure_vfs_file",
                                  side_effect=Exception("no vfs in tests")),
            ]
            for p in patches:
                p.start()
            try:
                # Facade UNPACKED_DIR/ADDONS_DIR/db0_vfs reach texture_dds.
                self.assertEqual(tp.resolve_dds_path("act/ok"),
                                 loose.resolve())
            finally:
                for p in patches:
                    p.stop()

    def test_facade_image_patch_reaches_all_owners(self):
        with tempfile.TemporaryDirectory() as td:
            dds_path = Path(td) / "t.dds"
            dds_path.write_bytes(_bgra_dds([(255, 0, 0, 255)] * 4, 2, 2))
            with mock.patch.object(tp, "Image", None):
                with self.assertRaises(RuntimeError):
                    tp.open_dds_fast(dds_path)
                self.assertIsNone(tp.load_texture_bytes("act/whatever"))
                self.assertIsNone(tp.build_level_terrain_splat_png("l01_escape"))

    def test_facade_cache_dir_and_mem_cache_reach_load(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            unpacked = root / "unpacked"
            (unpacked / "textures" / "act").mkdir(parents=True)
            (unpacked / "textures" / "act" / "ok.dds").write_bytes(
                _bgra_dds([(255, 0, 0, 255), (0, 255, 0, 255),
                           (0, 0, 255, 255), (255, 255, 255, 255)], 2, 2))
            cache = root / "cache"
            cache.mkdir()
            patches = [
                mock.patch.object(tp, "UNPACKED_DIR", unpacked),
                mock.patch.object(tp, "ADDONS_DIR", root / "no_addons"),
                mock.patch.object(tp, "TEXTURE_CACHE_DIR", cache),
                mock.patch.object(tp.db0_vfs, "ensure_vfs_file",
                                  side_effect=Exception("no vfs in tests")),
            ]
            for p in patches:
                p.start()
            tp.MEM_TEX_CACHE.clear()
            try:
                data, mime = tp.load_texture_bytes("act/ok")
                self.assertEqual(mime, "image/png")
                self.assertTrue(tp._png_bytes_ok(data))
                self.assertTrue(tp.MEM_TEX_CACHE)  # facade mem cache populated
                self.assertTrue(list(cache.glob("*.png")))  # facade cache dir used
            finally:
                tp.MEM_TEX_CACHE.clear()
                for p in patches:
                    p.stop()

    def test_invalidate_clears_every_owner_cache(self):
        tp.MEM_TEX_CACHE["k"] = b"v"
        tp.MEM_TERRAIN_RGBA_CACHE["k"] = b"v"
        tp._THM_CACHE["k"] = {"binary_alpha": True}
        tp.invalidate_texture_caches()
        self.assertEqual(tp.MEM_TEX_CACHE, {})
        self.assertEqual(tp.MEM_TERRAIN_RGBA_CACHE, {})
        self.assertEqual(tp._THM_CACHE, {})


if __name__ == "__main__":
    unittest.main()  # pragma: no cover
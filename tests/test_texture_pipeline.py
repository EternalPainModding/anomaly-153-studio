"""Texture pipeline tests with synthetic DDS fixtures (no game files).

Covers the Phase-1 texture audit: DDS decoding (DXT1/DXT5/uncompressed,
channel order, pitch, orientation), path normalization, alpha heuristics,
cache invalidation, missing Pillow, and the level atlas builder.
"""
import io
import os
import struct
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import level_geometry
import texture_pipeline as tp

try:
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None


def dds_header(w, h, fourcc=b"\x00\x00\x00\x00", bitcnt=0,
               masks=(0, 0, 0, 0), pitch=0, mips=1, pf_flags=0x4):
    pf = struct.pack("<II4sIIIII", 32, pf_flags, fourcc, bitcnt, *masks)
    return (b"DDS " + struct.pack("<IIIIIII", 124, 0x1007, h, w, pitch, 0, mips)
            + b"\x00" * 44 + pf + struct.pack("<IIIII", 0x1000, 0, 0, 0, 0))


def rgb565(r, g, b):
    return ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)


def dxt1_dds(color=(255, 0, 0), w=4, h=4):
    block = struct.pack("<HHI", rgb565(*color), rgb565(*color), 0)
    return dds_header(w, h, b"DXT1") + block * ((w // 4) * (h // 4))


def dxt5_dds(color=(0, 255, 0), alpha=128):
    block = bytes([alpha, alpha, 0, 0, 0, 0, 0, 0]) + struct.pack(
        "<HHI", rgb565(*color), rgb565(*color), 0)
    return dds_header(4, 4, b"DXT5") + block


def bgra_dds(pixels, w, h, masks=(0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000),
             pitch=0):
    """pixels: list of (r,g,b,a) top-to-bottom; stored BGRA."""
    rows = []
    for y in range(h):
        row = b"".join(bytes([b, g, r, a]) for (r, g, b, a)
                       in pixels[y * w:(y + 1) * w])
        if pitch > len(row):
            row += b"\xEE" * (pitch - len(row))
        rows.append(row)
    return dds_header(w, h, bitcnt=32, masks=masks, pitch=pitch,
                      pf_flags=0x41) + b"".join(rows)


@unittest.skipIf(Image is None, "Pillow required")
class DdsDecodeTests(unittest.TestCase):
    def _open_fast(self, data):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "t.dds"
            p.write_bytes(data)
            return tp.open_dds_fast(p)

    def test_dxt1_color_and_opaque(self):
        im = self._open_fast(dxt1_dds((255, 0, 0)))
        self.assertEqual(im.size, (4, 4))
        self.assertEqual(im.convert("RGBA").getpixel((0, 0)), (255, 0, 0, 255))

    def test_dxt1_one_bit_alpha(self):
        # c0 < c1 + index 3 => transparent texel
        block = struct.pack("<HHI", rgb565(0, 0, 0), rgb565(255, 255, 255),
                            0xFFFFFFFF)
        im = self._open_fast(dds_header(4, 4, b"DXT1") + block)
        self.assertEqual(im.convert("RGBA").getpixel((0, 0))[3], 0)

    def test_dxt5_alpha(self):
        im = self._open_fast(dxt5_dds((0, 255, 0), alpha=128))
        self.assertEqual(im.convert("RGBA").getpixel((2, 2)), (0, 255, 0, 128))

    def test_uncompressed_bgra_orientation_top_first(self):
        # top row red/green, bottom blue/white: PNG/DDS row 0 is the top
        px = [(255, 0, 0, 255), (0, 255, 0, 255),
              (0, 0, 255, 255), (255, 255, 255, 255)]
        im = self._open_fast(bgra_dds(px, 2, 2))
        self.assertEqual(im.getpixel((0, 0)), (255, 0, 0, 255))
        self.assertEqual(im.getpixel((1, 0)), (0, 255, 0, 255))
        self.assertEqual(im.getpixel((0, 1)), (0, 0, 255, 255))

    def test_uncompressed_zero_masks_default_bgra_not_rgba(self):
        px = [(255, 0, 0, 255)]
        im = self._open_fast(bgra_dds(px, 1, 1, masks=(0, 0, 0, 0)))
        self.assertEqual(im.getpixel((0, 0)), (255, 0, 0, 255))

    def test_uncompressed_pitch_padding_not_skewed(self):
        px = [(255, 0, 0, 255), (0, 255, 0, 255),
              (0, 0, 255, 255), (255, 255, 0, 255)]
        im = self._open_fast(bgra_dds(px, 2, 2, pitch=16))
        self.assertEqual(im.getpixel((0, 1)), (0, 0, 255, 255))
        self.assertEqual(im.getpixel((1, 1)), (255, 255, 0, 255))

    def test_missing_pillow_is_honest_error(self):
        with mock.patch.object(tp, "Image", None):
            with tempfile.TemporaryDirectory() as td:
                p = Path(td) / "t.dds"
                p.write_bytes(dxt1_dds())
                with self.assertRaises(RuntimeError):
                    tp.open_dds_fast(p)
            self.assertIsNone(tp.load_texture_bytes("act/whatever"))
            self.assertIsNone(tp.build_level_terrain_splat_png("l01_escape"))


class PathNormalizationTests(unittest.TestCase):
    def test_normalize_variants(self):
        cases = {
            r"textures\act\stalker.dds": "act/stalker",
            "act/stalker.thm": "act/stalker",
            "gamedata/textures/act/stalker.dds": "act/stalker",
            "/act/stalker/": "act/stalker",
            "./act/stalker": "act/stalker",
            "act/stalker": "act/stalker",
        }
        for raw, want in cases.items():
            self.assertEqual(tp.normalize_tex_rel(raw), want, raw)

    def test_alpha_heuristic_bark_excluded(self):
        self.assertTrue(tp.is_alpha_texture("trees/bush_01"))
        self.assertFalse(tp.is_alpha_texture("trees/tree_bark_01"))
        self.assertFalse(tp.is_alpha_texture("wpn/ballistic_plate"))
        self.assertFalse(tp.is_alpha_texture("crete/crete_beton"))


@unittest.skipIf(Image is None, "Pillow required")
class LoadTextureBytesTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        root = Path(self.td.name)
        self.unpacked = root / "unpacked"
        (self.unpacked / "textures" / "act").mkdir(parents=True)
        (self.unpacked / "textures" / "trees").mkdir(parents=True)
        self.cache = root / "cache"
        self.cache.mkdir()
        self._patches = [
            mock.patch.object(tp, "UNPACKED_DIR", self.unpacked),
            mock.patch.object(tp, "ADDONS_DIR", root / "no_addons"),
            mock.patch.object(tp, "TEXTURE_CACHE_DIR", self.cache),
            mock.patch.object(tp.db0_vfs, "ensure_vfs_file",
                              side_effect=Exception("no vfs in tests")),
        ]
        for p in self._patches:
            p.start()
        tp.MEM_TEX_CACHE.clear()

    def tearDown(self):
        for p in self._patches:
            p.stop()
        tp.MEM_TEX_CACHE.clear()
        self.td.cleanup()

    def _write(self, rel, data):
        p = self.unpacked / "textures" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return p

    def test_resolve_case_insensitive_and_prefixed(self):
        self._write("act/stalker.dds", dxt1_dds())
        for rel in (r"textures\ACT\Stalker.dds", "act/stalker.thm"):
            hit = tp.resolve_dds_path(rel)
            self.assertIsNotNone(hit, rel)
            self.assertEqual(hit.name, "stalker.dds")

    def test_missing_texture_returns_none(self):
        self.assertIsNone(tp.load_texture_bytes("act/does_not_exist"))

    def test_conversion_preserves_aspect_when_downscaling(self):
        # 2048x512 DXT1 -> 1024x256, not squashed 1024x1024
        self._write("act/wide.dds", dxt1_dds((200, 30, 30), w=2048, h=512))
        data, mime = tp.load_texture_bytes("act/wide")
        self.assertEqual(mime, "image/png")
        im = Image.open(io.BytesIO(data))
        self.assertEqual(im.size, (1024, 256))

    def test_specular_alpha_dropped_bush_alpha_kept(self):
        # alpha=0 everywhere: structural tex must come back opaque RGB,
        # foliage tex keeps its cutout alpha.
        px = [(120, 60, 30, 0)] * 4
        self._write("act/wall.dds", bgra_dds(px, 2, 2))
        self._write("trees/bush_01.dds", bgra_dds(px, 2, 2))
        wall = Image.open(io.BytesIO(tp.load_texture_bytes("act/wall")[0]))
        bush = Image.open(io.BytesIO(tp.load_texture_bytes("trees/bush_01")[0]))
        self.assertEqual(wall.mode, "RGB")
        self.assertEqual(bush.mode, "RGBA")
        self.assertEqual(bush.getpixel((0, 0))[3], 0)

    def test_cache_invalidated_when_source_changes(self):
        p = self._write("act/swap.dds", dxt1_dds((255, 0, 0)))
        first = tp.load_texture_bytes("act/swap")[0]
        time.sleep(0.01)
        p.write_bytes(dxt1_dds((0, 0, 255)))
        os.utime(p, None)
        second = tp.load_texture_bytes("act/swap")[0]
        self.assertNotEqual(first, second)
        px = Image.open(io.BytesIO(second)).convert("RGB").getpixel((0, 0))
        self.assertGreater(px[2], px[0])  # blue now

    def test_corrupt_disk_cache_regenerated(self):
        self._write("act/ok.dds", dxt1_dds((0, 200, 0)))
        data, _ = tp.load_texture_bytes("act/ok")
        tp.MEM_TEX_CACHE.clear()
        for f in self.cache.glob("*.png"):
            f.write_bytes(b"not a png at all, truncated write")
        again, _ = tp.load_texture_bytes("act/ok")
        self.assertTrue(tp._png_bytes_ok(again))
        self.assertEqual(Image.open(io.BytesIO(again)).size, (4, 4))


@unittest.skipIf(Image is None, "Pillow required")
class AtlasTests(unittest.TestCase):
    def test_atlas_builder_does_not_name_error(self):
        # Regression: level_geometry referenced Image without importing
        # it; every atlas build without a disk cache crashed with
        # NameError and buildings stayed plain grey.
        self.assertIsNotNone(level_geometry.Image)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tex_dir = root / "unpacked" / "textures" / "crete"
            tex_dir.mkdir(parents=True)
            (tex_dir / "wall.dds").write_bytes(dxt1_dds((180, 40, 40)))
            cache = root / "cache"
            cache.mkdir()
            level_geometry.MEM_LEVEL_GEOM_TEX_LIST["testlvl"] = ["crete/wall"]
            try:
                with mock.patch.object(level_geometry, "TEXTURE_CACHE_DIR", cache), \
                     mock.patch.object(tp, "UNPACKED_DIR", root / "unpacked"), \
                     mock.patch.object(tp, "ADDONS_DIR", root / "none"), \
                     mock.patch.object(tp.db0_vfs, "ensure_vfs_file",
                                       side_effect=Exception("no vfs")):
                    tp.MEM_TEX_CACHE.clear()
                    res = level_geometry.build_level_geom_atlas_png("testlvl")
            finally:
                level_geometry.MEM_LEVEL_GEOM_TEX_LIST.pop("testlvl", None)
                tp.MEM_TEX_CACHE.clear()
            self.assertIsNotNone(res)
            data, mime = res
            self.assertEqual(mime, "image/png")
            atlas = Image.open(io.BytesIO(data))
            self.assertEqual(atlas.size, (2048, 2048))
            r, g, b, a = atlas.getpixel((64, 64))
            self.assertGreater(r, g)  # red tile landed in slot 0


if __name__ == "__main__":
    unittest.main()

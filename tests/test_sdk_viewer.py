"""SDK viewer fix: .thm alpha truth, checker tiles, terrain set,
sRGB pipeline, honest FPS and plain view mode."""
import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import level_geometry as geom  # noqa: E402
import texture_pipeline as tp  # noqa: E402


def thm_bytes(flags, detail=b"", detail_scale=1.0):
    def chunk(cid, body):
        return struct.pack("<II", cid, len(body)) + body

    params = struct.pack("<IIIIIIII", 0, flags, 0, 0, 0, 0, 256, 256)
    out = chunk(0x0810, struct.pack("<H", 0x12))
    out += chunk(0x0812, params)
    if detail:
        out += chunk(0x0815, detail + b"\x00" + struct.pack("<f", detail_scale))
    return out


class ThmParserTests(unittest.TestCase):
    def test_parse_flags_and_detail(self):
        data = thm_bytes(
            tp.THM_FLAG_BINARY_ALPHA | tp.THM_FLAG_HAS_ALPHA
            | tp.THM_FLAG_DIFFUSE_DETAIL,
            detail=b"detail\\detail_rock", detail_scale=0.5)
        params = tp.parse_thm_params(data)
        self.assertTrue(params["binary_alpha"])
        self.assertTrue(params["has_alpha"])
        self.assertTrue(params["diffuse_detail"])
        self.assertEqual(params["detail_name"], "detail/detail_rock")
        self.assertAlmostEqual(params["detail_scale"], 0.5)
        self.assertEqual(params["width"], 256)

    def test_parse_rejects_garbage(self):
        self.assertIsNone(tp.parse_thm_params(b""))
        self.assertIsNone(tp.parse_thm_params(b"\x00" * 64))
        self.assertIsNone(tp.parse_thm_params(b"x" * (2 * 1024 * 1024)))

    def test_thm_alpha_truth_beats_name_heuristic(self):
        # Name says foliage, .thm says no alpha -> flora hint wins
        # (some flora .thm lack alpha flags despite bimodal DDS
        # cutout; opaque rendering gave black cards, 2026-12-20).
        tp._THM_CACHE["x:trees/leaf"] = {
            "binary_alpha": False, "has_alpha": False}
        try:
            self.assertTrue(tp.is_alpha_texture("trees/leaf", "x"))
        finally:
            tp._THM_CACHE.pop("x:trees/leaf", None)
        # Name says bark, .thm says binary alpha -> cutout.
        tp._THM_CACHE["x:trees/bark"] = {
            "binary_alpha": True, "has_alpha": True}
        try:
            self.assertTrue(tp.is_alpha_texture("trees/bark", "x"))
        finally:
            tp._THM_CACHE.pop("x:trees/bark", None)

    def test_name_heuristic_only_as_fallback(self):
        tp._THM_CACHE["x:trees/leaf2"] = None
        try:
            self.assertTrue(tp.is_alpha_texture("trees/leaf2", "x"))
            self.assertFalse(tp.is_alpha_texture("trees/bark2", "x"))
        finally:
            tp._THM_CACHE.pop("x:trees/leaf2", None)


class AtlasHonestyTests(unittest.TestCase):
    def test_tile_size_256(self):
        self.assertEqual(geom.ATLAS_TILE_PX, 256)

    def test_missing_tile_is_checker_not_beige(self):
        # _missing_texture_tile draws Pillow images; without Pillow there
        # is nothing to check -- skip cleanly instead of erroring.
        if geom.Image is None:
            self.skipTest("Pillow not installed")
        tile = geom._missing_texture_tile(256)
        # getcolors() avoids the Pillow 12+ deprecation of Image.getdata().
        colors = {
            color for _count, color in tile.convert("RGB").getcolors(maxcolors=1 << 24)
        }
        self.assertIn((160, 110, 55), colors)   # amber
        self.assertIn((90, 92, 88), colors)  # concrete grey
        self.assertNotIn((150, 146, 138), colors)

    def test_no_brightness_lut_in_backend(self):
        for name in ("texture_pipeline.py", "level_geometry.py",
                     "level_geom_atlas.py"):
            src = (ROOT / "backend" / name).read_text(encoding="utf-8")
            self.assertNotIn("v * 1.38", src, name)
            self.assertNotIn("enhance(1.22)", src, name)


class TerrainSetTests(unittest.TestCase):
    def test_channels(self):
        channels = [c for c, _ in tp.TERRAIN_DETAIL_CHANNELS]
        self.assertEqual(channels, ["r", "g", "b", "a"])

    def test_unknown_level_returns_none(self):
        self.assertIsNone(tp.terrain_texture_set("no_such_level_xyz"))


from frontend_shell_sources import read_shell_js


class FrontendInvariantTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = read_shell_js()
        # Level-load material/terrain code now lives in the mesh and progress
        # modules after the R1 split; read both for the shader/atlas invariants.
        cls.lvl = ((ROOT / "frontend" / "modules" / "map_viewport_level_meshes.js"
                   ).read_text(encoding="utf-8")
                   + "\n"
                   + (ROOT / "frontend" / "modules" / "map_viewport_level_progress.js"
                      ).read_text(encoding="utf-8"))
        cls.view = (ROOT / "frontend" / "modules" / "map_viewport_view.js"
                    ).read_text(encoding="utf-8")

    def test_srgb_and_tonemapping(self):
        self.assertIn("mapRenderer.outputEncoding = THREE.sRGBEncoding",
                      self.index)
        self.assertIn("ACESFilmicToneMapping", self.index)
        self.assertIn("atlasTex.encoding = THREE.sRGBEncoding", self.lvl)

    def test_fps_under_one_is_honest(self):
        self.assertIn("FPS: <1", self.index)

    def test_terrain_shader_not_only_splat(self):
        self.assertIn("/api/terrain_textures/", self.lvl)
        self.assertIn("detailRepeat", self.lvl)
        self.assertIn("mask / wSum", self.lvl)

    def test_plain_category_colours_no_neon_vertex(self):
        self.assertIn("plainCategoryColors", self.view)
        self.assertNotIn("terrainMat.vertexColors = true", self.index)

    def test_all_trees_and_lod_included(self):
        src = (ROOT / "backend" / "level_geom_loader.py").read_text(
            encoding="utf-8")
        self.assertNotIn("in_key_area", src)
        self.assertIn("mtype not in (0, 2, 6, 7, 11)", src)

    def test_atlas_missing_header_shown(self):
        self.assertIn("X-Studio-Atlas", self.lvl)
        self.assertIn("amber checker tiles", self.lvl)


if __name__ == "__main__":
    unittest.main()

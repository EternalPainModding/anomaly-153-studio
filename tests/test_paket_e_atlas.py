"""Paket E: N-01 placed-object refresh + multi-page atlas / draw calls.

N-01 (found in Paket D): placed objects from backend state did not
appear in the list when a level loaded (list showed 0); they only
surfaced after the first place, because the init-time fetch listed
the default level (l01_escape) and the level load never refreshed.
The wiring tests pin the fix; the backend list behaviour itself is
exercised directly against the placement service.
"""
import pathlib
import sys
import unittest
from frontend_shell_sources import read_shell_js

from v010_sources import read_v010_alpha_js
ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
sys.path.insert(0, str(ROOT / "backend"))


def read(name):
    return (FE / name).read_text(encoding="utf-8")


class N01PlacedObjectsOnLevelLoadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = read_shell_js()
        cls.v010 = read_v010_alpha_js()

    def test_level_load_refreshes_placed_objects(self):
        # Inside loadLevel3DInner (map_viewport_level.js), after the level
        # is marked loaded.
        lvl = read("modules/map_viewport_level.js")
        inner = lvl.split("async function loadLevel3DInner", 1)[1]
        self.assertIn("window.refreshPlacedObjectsForLevel?.(levelName)", inner)
        self.assertLess(
            inner.index("setLoadedLevelName(levelName)"),
            inner.index("refreshPlacedObjectsForLevel"),
        )

    def test_refresh_has_stale_level_guard(self):
        fn = self.v010.split("window.refreshPlacedObjectsForLevel = function", 1)[1]
        fn = fn.split("let _placedShared", 1)[0]
        self.assertIn("window.currentLevel !== level", fn)
        self.assertIn("renderPlaced3DObjectsOnMap()", fn)

    def test_init_uses_same_refresh_path(self):
        init = self.v010.split("function initV010Alpha", 1)[1]
        self.assertIn("window.refreshPlacedObjectsForLevel?.(", init)
        # The old init-time raw list fetch (wrong default level, no
        # stale guard) is gone.
        self.assertNotIn('body: JSON.stringify({ op: "list", level: window.currentLevel', init)

    def test_backend_list_returns_existing_objects_for_level(self):
        import v010_core_service as v010

        saved = list(v010.CURRENT_STATE.get("placed_objects") or [])
        saved_level = v010.CURRENT_STATE.get("active_level")
        try:
            v010.CURRENT_STATE["placed_objects"] = [
                {"id": "obj_old", "name": "medkit_old", "section": "medkit",
                 "level": "promzona", "x": 2.0, "y": -23.0, "z": -22.0},
                {"id": "obj_other", "name": "box_other", "section": "box",
                 "level": "l01_escape", "x": 0.0, "y": 0.0, "z": 0.0},
            ]
            res = v010.handle_placement_action(
                {"op": "list", "level": "promzona"})
            self.assertTrue(res["ok"])
            self.assertEqual([o["id"] for o in res["objects"]], ["obj_old"])
        finally:
            v010.CURRENT_STATE["placed_objects"] = saved
            v010.CURRENT_STATE["active_level"] = saved_level


if __name__ == "__main__":
    unittest.main()


class MultiPageAtlasTests(unittest.TestCase):
    """Paket E: >256 textures must keep their geometry (pages)."""

    def test_page_constants(self):
        import level_geometry as geom

        self.assertEqual(geom.ATLAS_PAGE_TILES, 16 * 16)
        self.assertEqual(
            geom.ATLAS_TILE_CAP,
            geom.ATLAS_PAGE_TILES * geom.ATLAS_MAX_PAGES)
        self.assertGreaterEqual(geom.ATLAS_TILE_CAP, 575)  # Promzone

    def test_backend_pages_and_local_tile_index(self):
        src = (ROOT / "backend" / "level_geometry.py").read_text(encoding="utf-8")
        # Draw spec carries the page-local tile (C extractor emits
        # page-local aTile); groups carry global tile + page.
        self.assertIn("t_idx % ATLAS_PAGE_TILES", src)
        self.assertIn('"page": t_idx // ATLAS_PAGE_TILES', src)
        self.assertIn('"atlas_pages"', src)
        # Alpha flag uses the atlas RGBA heuristic (single
        # alphaTest material per page is then exact).
        self.assertIn("is_alpha = is_alpha_texture(tex, level_name)", src)

    def test_atlas_builder_page_slicing_and_bounds(self):
        import level_geometry as geom

        saved = dict(geom.MEM_LEVEL_GEOM_TEX_LIST)
        try:
            geom.MEM_LEVEL_GEOM_TEX_LIST["fake"] = [
                f"tex/{i}" for i in range(300)]
            # Page past the texture count / invalid pages: honest
            # None, no exception, no fake atlas.
            self.assertIsNone(geom.build_level_geom_atlas_png("fake", page=2))
            self.assertIsNone(geom.build_level_geom_atlas_png("fake", page=-1))
            self.assertIsNone(
                geom.build_level_geom_atlas_png(
                    "fake", page=geom.ATLAS_MAX_PAGES))
        finally:
            geom.MEM_LEVEL_GEOM_TEX_LIST.clear()
            geom.MEM_LEVEL_GEOM_TEX_LIST.update(saved)

    def test_server_page_param_and_header(self):
        src = (ROOT / "backend" / "routes" / "vfs_level.py").read_text(
            encoding="utf-8")
        self.assertIn('qs.get("page"', src)
        self.assertIn("page=atlas_page", src)
        self.assertIn(";pages=", src)

    def test_frontend_atlas_shader_one_material_per_page(self):
        level = read("modules/map_viewport_level.js")
        self.assertIn("page=${page}", level)
        self.assertIn("attribute vec2 aTile;", level)
        self.assertIn("textureGrad(map, atlasUv, gradX, gradY)", level)
        self.assertIn("customProgramCacheKey", level)
        # The old per-texture canvas slicing (256 textures/materials)
        # is gone.
        self.assertNotIn("tileCanvas", level)
        self.assertNotIn("CanvasTexture(tileCanvas)", level)

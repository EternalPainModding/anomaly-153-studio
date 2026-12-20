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

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
sys.path.insert(0, str(ROOT / "backend"))


def read(name):
    return (FE / name).read_text(encoding="utf-8")


class N01PlacedObjectsOnLevelLoadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = read("index.html")
        cls.v010 = read("studio_v010_alpha.js")

    def test_level_load_refreshes_placed_objects(self):
        # Inside loadLevel3DInner, after the level is marked loaded.
        inner = self.index.split("async function loadLevel3DInner", 1)[1]
        inner = inner.split("async function fetchOgfCached", 1)[0]
        self.assertIn("window.refreshPlacedObjectsForLevel?.(levelName)", inner)
        self.assertLess(
            inner.index("loadedLevelName = levelName"),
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

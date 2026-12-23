"""M2.3: cross-module window bridges required after the ES-module split."""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend" / "modules"


class TestEsModuleGlobalBridges(unittest.TestCase):
    def test_ogf_tab_publishes_viewport_globals(self):
        src = (FE / "ogf_viewer_tab.js").read_text(encoding="utf-8")
        self.assertIn("let ogfScene", src)
        self.assertIn("window.ogfScene = ogfScene", src)
        self.assertIn("window.currentOgfPath = currentOgfPath", src)

    def test_map_viewport_does_not_own_duplicate_ogf_state(self):
        src = (FE / "map_viewport.js").read_text(encoding="utf-8")
        self.assertNotIn("let ogfScene", src)
        self.assertIn("window.initOgf3D?.()", src)
        self.assertIn("window.ogfRenderer", src)

    def test_placement_exports_inject_bar_for_v010(self):
        src = (FE / "placement_3d_workspace.js").read_text(encoding="utf-8")
        self.assertIn("window.inject3DPlacementBar = inject3DPlacementBar", src)
        self.assertIn("async function postPlacementAction", src)
        self.assertIn("window.postPlacementAction = postPlacementAction", src)
        v010 = (ROOT / "frontend" / "studio_v010_alpha.js").read_text(encoding="utf-8")
        self.assertIn("window.inject3DPlacementBar?.()", v010)
        self.assertNotIn("async function postPlacementAction", v010)

    def test_index_shell_loads_ogf_before_map_viewport(self):
        agg = (FE / "index_app.js").read_text(encoding="utf-8")
        self.assertLess(agg.index("ogf_viewer_tab"), agg.index("map_viewport"))


if __name__ == "__main__":
    unittest.main()
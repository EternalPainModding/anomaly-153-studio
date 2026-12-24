from v010_sources import read_v010_alpha_js
"""Tutorial-shot fixes: invisible visuals, F framing, zoom.

- inventory_box visual is glow/glow_ghost (alpha 0, model_aref):
  engine-invisible; editor must keep the role placeholder.
- Blanket alphaTest discarded models with unused alpha.
- F frames from rendered bounds/FOV (~4 m single object), not ~20 m.
- Wheel zoom: min 0.4 m / max 2500 m, damped, dynamic near plane.
- Selection cage is clean amber edges, gizmo larger.
"""
import pathlib
import unittest
from frontend_shell_sources import read_shell_js

ROOT = pathlib.Path(__file__).resolve().parent.parent


class Case(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = read_shell_js()
        cls.js = read_v010_alpha_js()
        cls.render = (ROOT / "frontend" / "modules" / "placement_render.js"
                      ).read_text(encoding="utf-8")
        cls.ogf = (ROOT / "frontend" / "modules" / "map_viewport_ogf.js"
                   ).read_text(encoding="utf-8")

    def test_invisible_visual_flagged_and_placeholder_kept(self):
        self.assertIn("invisibleVisual", self.ogf)
        self.assertIn("glow_ghost", self.ogf)
        self.assertIn("ogfObj.userData.invisibleVisual", self.render)
        self.assertIn("keep the", self.render)

    def test_alpha_test_only_for_aref(self):
        self.assertIn("/aref/i.test(ch.shader", self.ogf)
        self.assertNotIn("alphaTest: 0.1", self.html)

    def test_f_frames_from_bounds_and_fov(self):
        self.assertIn("Box3", self.render)
        self.assertIn("fit * 1.35", self.render)
        self.assertNotIn("span * 0.9 + 10", self.render)

    def test_zoom_limits_and_gizmo_size(self):
        self.assertIn("mapControls.minDistance = 0.4", self.html)
        self.assertIn("mapControls.maxDistance = 2500", self.html)
        self.assertIn("mapControls.zoomSpeed = 0.9", self.html)
        self.assertIn("transformControl.setSize(1.15)", self.html)
        self.assertIn("orbitDist / 200", self.html)  # dynamic near

    def test_selection_cage_clean_edges(self):
        self.assertIn("EdgesGeometry", self.render)
        self.assertIn("LineSegments", self.render)


if __name__ == "__main__":
    unittest.main()

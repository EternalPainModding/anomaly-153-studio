from v010_sources import read_v010_alpha_js
"""NPC/item meshes: visible role placeholders, real OGF replaces them."""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
JS = (ROOT / "frontend" / "modules" / "placement_render.js").read_text(
    encoding="utf-8"
)
BASE = (ROOT / "backend" / "promzone_base_service.py").read_text(encoding="utf-8")


class PlacedPlaceholderTests(unittest.TestCase):
    def test_placeholder_builder_and_roles(self):
        self.assertIn("buildPlacedPlaceholder", JS)
        for label in ("NPC · Trader", "NPC · Mechanic", "NPC · Guard",
                      "NPC · Patrol", "NPC · Stalker", "Campfire",
                      "Personal stash", "Sleeping place", "Workbench"):
            self.assertIn(label, JS)

    def test_placeholder_shown_and_removed_on_real_mesh(self):
        self.assertIn("g.add(placeholder)", JS)
        self.assertIn("g.remove(placeholder)", JS)

    def test_empty_mesh_no_fake_default_box(self):
        self.assertIn('const meshPath = (o.mesh || "")', JS)

    def test_campfire_has_real_mesh(self):
        self.assertIn("dynamics/campfires/fireplace_1.ogf", BASE)


if __name__ == "__main__":
    unittest.main()

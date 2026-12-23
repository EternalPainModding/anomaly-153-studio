"""Header overlap fix, icon removal, list navigation, ultrawide.

Static checks; behaviour verified by Playwright (docs/AUDIT.md).
"""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
HTML = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
CSS = (ROOT / "frontend" / "studio_redesign.css").read_text(encoding="utf-8")
PRO = (ROOT / "frontend" / "studio_pro_tabs.js").read_text(encoding="utf-8")


class HeaderOverlapTest(unittest.TestCase):
    def test_no_header_icon(self):
        self.assertNotIn("eternalpainmodding_icon", HTML)
        self.assertNotIn('class="brand-banner"', HTML)

    def test_grid_areas_two_rows_narrow(self):
        self.assertIn('grid-template-areas:"brand nav actions"', CSS)
        self.assertIn('"brand actions" "nav nav"', CSS)
        self.assertIn("@media (max-width:1400px)", CSS)

    def test_project_ellipsis_export_primary(self):
        self.assertIn("#btnV010ProjectMgr{max-width:210px", CSS)
        self.assertIn("#btnV010ExportDb0{background:var(--rd-accent)", CSS)

    def test_ultrawide_breakpoints(self):
        self.assertIn("@media (min-aspect-ratio:21/10)", CSS)
        self.assertIn("@media (min-aspect-ratio:3/1)", CSS)
        self.assertIn("clamp(320px,14vw,430px)", CSS)


class ListNavigationTest(unittest.TestCase):
    def test_spawn_grouping_chips(self):
        for token in ("spawnCategory", "spawn-chips", "spawn-group-head",
                      "Anomaly Zones", "Smart Terrains", "Transitions",
                      "SPAWN_GROUP_RENDER_CAP"):
            self.assertIn(token, HTML)

    def test_level_and_path_grouping(self):
        for token in ("renderGroupedPathList", "Base Anomaly",
                      "levelListState", "pathListState"):
            self.assertIn(token, HTML)

    def test_quest_dialog_particle_caps(self):
        for token in ("_listNavState", "_showMoreHtml", "_groupHeads",
                      "questShown", "dialogShown"):
            self.assertIn(token, PRO)
        # particleShown now lives in frontend/modules/particles_panel.js (M2.3 slice 22).
        particles = (ROOT / "frontend" / "modules" / "particles_panel.js").read_text(
            encoding="utf-8", errors="replace")
        self.assertIn("particleShown", particles)
        self.assertNotIn("particleShown", PRO)

    def test_spawn_item_ellipsis_layout(self):
        for token in (".spawn-name{", "text-overflow:ellipsis",
                      ".spawn-index{", ".spawn-chip.active"):
            self.assertIn(token, CSS)


if __name__ == "__main__":
    unittest.main()

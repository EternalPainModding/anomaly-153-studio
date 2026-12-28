#!/usr/bin/env python3
"""Wave 3: frontend state / UX regressions (i18n, quest sub-tabs, bookmarks)."""
from __future__ import annotations

import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"


class TestWave3FrontendSources(unittest.TestCase):
    def test_set_language_reapplies_v010_nav_labels(self):
        src = (FE / "modules" / "studio_bootstrap.js").read_text(encoding="utf-8")
        self.assertIn("NAV_TAB_I18N_KEYS", src)
        self.assertIn("applyV010NavTabLabels", src)

    def test_ogf_ltx_use_browse_endpoints(self):
        ogf = (FE / "modules" / "ogf_viewer_tab.js").read_text(encoding="utf-8")
        ltx = (FE / "modules" / "ltx_editor_tab.js").read_text(encoding="utf-8")
        self.assertIn("/api/ogf_browse", ogf)
        self.assertIn("/api/ltx_browse", ltx)
        self.assertIn("createVfsLazyTree", ogf)
        self.assertIn("createVfsLazyTree", ltx)

    def test_quest_subtab_resets_inspector(self):
        ev = (FE / "modules" / "quest_graph_events.js").read_text(encoding="utf-8")
        insp = "".join(
            (FE / "modules" / name).read_text(encoding="utf-8")
            for name in (
                "quest_graph_inspector.js",
                "quest_graph_inspector_tips.js",
            )
        )
        self.assertIn("resetQuestInspectorForSubTab", ev)
        self.assertIn("resetQuestInspectorForSubTab", insp)

    def test_camera_bookmarks_wired_for_map_toolbar(self):
        ui = (FE / "modules" / "map_viewport_ui.js").read_text(encoding="utf-8")
        pro = (FE / "studio_pro_tabs.js").read_text(encoding="utf-8")
        self.assertIn("ensureMapCameraBookmarks", ui)
        self.assertIn("ensureMapCameraBookmarks", pro)

    def test_handbook_tab_has_logic_guide_section(self):
        # M2.3 slice 27: handbook/shortcuts markup lives in the reference module.
        ref = (FE / "modules" / "pro_tab_reference.js").read_text(encoding="utf-8")
        self.assertIn("Studio Handbook &amp; Logic Guide", ref)
        self.assertIn("btnHowtoOpenLogicGuide", ref)
        pro = (FE / "studio_pro_tabs.js").read_text(encoding="utf-8")
        self.assertIn("createProTabReference", pro)
        self.assertNotIn("Studio Handbook &amp; Logic Guide", pro)

    def test_shortcuts_use_in_place_modal(self):
        html = (FE / "index.html").read_text(encoding="utf-8")
        self.assertIn("toggleShortcutsModal", html)
        self.assertNotIn("switchTab('howto')", html)


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestWave3NodeSuites(unittest.TestCase):
    def test_i18n_tab_numbering_suite(self):
        proc = subprocess.run(
            ["node", str(ROOT / "tests" / "m23_i18n_node_test.js")],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_quest_subtab_node_suite(self):
        proc = subprocess.run(
            ["node", str(ROOT / "tests" / "m23_quest_subtab_node_test.js")],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
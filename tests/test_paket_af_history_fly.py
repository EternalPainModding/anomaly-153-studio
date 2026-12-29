from pro_tabs_sources import read_pro_tabs_js
"""Paket AF: history panel + jump, Eden RMB-hold WASD fly.

The jump logic itself is executed for real under Node
(tests/history_node_test.js, driven by test_studio_history.py);
these tests pin the wiring that needs a browser: panel element,
textContent-only rendering (labels carry user object names),
honest cap footnote, RMB fly that cannot steal W/E/S/Q outside
the hold, and shortcuts-tab/HUD honesty about pan moving to Ctrl+LMB.
"""
import pathlib
import unittest
from frontend_shell_sources import read_shell_js

from v010_sources import read_v010_alpha_js
ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"


def read(name):
    return (FE / name).read_text(encoding="utf-8")


class TestHistoryPanelWiring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = read("index.html")
        cls.hist = read("studio_history.js")
        cls.v010 = read_v010_alpha_js()
        cls.pro = read_pro_tabs_js()

    def test_panel_element_in_inspector(self):
        self.assertIn('id="historyPanel"', self.index)
        self.assertIn('id="historySummary"', self.index)
        self.assertIn('id="historyList"', self.index)

    def test_panel_renders_labels_via_textcontent_only(self):
        self.assertIn("renderHistoryPanel", self.hist)
        self.assertIn("text.textContent = entry.label", self.hist)
        # No innerHTML anywhere in the history module: labels can
        # contain user object names and must never become markup.
        self.assertNotIn(".innerHTML", self.hist)

    def test_panel_cap_is_honest(self):
        self.assertIn("HISTORY_PANEL_CAP = 30", self.hist)
        self.assertIn("reaches all of them", self.hist)
        self.assertIn("No edits yet", self.hist)

    def test_click_jumps_and_partial_is_reported(self):
        self.assertIn("global.jumpStudioHistory(direction, steps)", self.hist)
        # R1: the jump wiring lives in frontend/modules/studio_v010_history.js.
        history = read("modules/studio_v010_history.js")
        self.assertIn("window.jumpStudioHistory = async function", history)
        self.assertIn("stopped after ${res.applied}/${res.requested} steps", history)
        self.assertNotIn("window.jumpStudioHistory = async function", self.v010)
        self.assertIn("jump,", self.hist)  # core exposes jump()

    def test_shortcuts_tab_documents_undo_redo(self):
        # Handbook removed 2026-12-21 (shortcuts only).
        self.assertIn("Ctrl/Cmd + Z", self.pro)
        self.assertIn("Ctrl/Cmd + Y", self.pro)
        self.assertNotIn("Complete Handbook", self.pro)


class TestRmbFlyWiring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = read_shell_js()
        cls.index_html = read("index.html")
        cls.pro = read_pro_tabs_js()

    def test_rmb_is_fly_not_pan_and_pan_survives_on_ctrl_lmb(self):
        self.assertIn("mapControls.mouseButtons.RIGHT = -1", self.index)
        # §4.1: shortcut hints are no longer a canvas HUD paragraph
        # (#mapHud removed); pan-on-Ctrl+LMB is standard OrbitControls.
        self.assertNotIn("Ctrl+LMB: Pan", self.index_html)
        self.assertIn("Ctrl/Cmd + Left-drag", self.pro)
        self.assertNotIn("right-click pan", self.pro)

    def test_wasd_only_fly_during_rmb_hold(self):
        self.assertIn("if (rmbFlyActive && FLY_CODES.includes(e.code))", self.index)
        self.assertIn("rmbFlyActive ? (flyKeys['KeyW']", self.index)
        self.assertIn("rmbFlyActive ? (flyKeys['KeyE']", self.index)
        # Gizmo meanings outside the hold are untouched (delegated to gizmo_transform.js).
        self.assertIn("if (keyLower === 'w' || e.key === '1') gizmo.setGizmoMode('translate')",
                      self.index)

    def test_release_and_blur_clear_fly_keys(self):
        self.assertIn("const endRmbFly = () => {", self.index)
        self.assertIn("if (e.button === 2) endRmbFly()", self.index)
        self.assertIn("endRmbFly();\n  });", self.index)  # blur handler

    def test_pitch_clamped_and_context_menu_suppressed(self):
        self.assertIn("const maxPitch = 89 * Math.PI / 180", self.index)
        self.assertIn("addEventListener('contextmenu'", self.index)

    def test_hud_and_shortcuts_document_fly(self):
        # §4.1: shortcut hints are no longer a canvas HUD paragraph
        # (#mapHud removed); fly docs live in the shortcuts modal (?).
        self.assertNotIn("Hold RMB + WASD/QE + Mouse: Fly", self.index_html)
        self.assertIn("Hold Right Mouse + W A S D", self.pro)
        self.assertIn("Hold Right Mouse + Q / E", self.pro)


if __name__ == "__main__":
    unittest.main()

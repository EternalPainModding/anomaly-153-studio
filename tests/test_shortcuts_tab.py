from pro_tabs_sources import read_pro_tabs_js
"""Tab 5 (howto) Handbook & Shortcuts (M3.6).

The tab lists only implemented §4.6 shortcuts. Reserved v0.3 keys Q (Zone
Director) and L (Landscape) are not bound as shortcuts in v0.2 and are not
presented as active shortcuts in the handbook.

Two layers, both honest about what they prove:

1. Executed behaviour (testshonesty-grade): the real
   frontend/modules/pro_tab_reference.js is imported and its howtoTab() and
   shortcutsModal() generators are CALLED, then the two generated surfaces are
   compared -- shared core keys must match, Q/L must never be active, the
   modal Close button must call window.toggleShortcutsModal(), the modal's
   editing rows must be real handler bindings, and rows must not duplicate
   within a context. See tests/r1_shortcuts_harness.mjs. The shipped keydown
   handler itself is executed per key by
   tests/map_viewport_shortcuts_node_test.js.
2. Static markup/wiring contract: the handbook still lives in the extracted
   module, the monolith keeps only the delegate, and index.html opens the
   modal instead of switching tabs.

Run: python3 -m unittest tests.test_shortcuts_tab (or discover).
"""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
HARNESS = ROOT / "tests" / "r1_shortcuts_harness.mjs"


def read(name):
    return (FE / name).read_text(encoding="utf-8")


class TestShortcutsTab(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pro = read_pro_tabs_js()
        ref = read("modules/pro_tab_reference.js")
        start = ref.index("howtoTab() {")
        end = ref.index("    `;\n    },", start) + len("    `;\n    },")
        cls.tab = ref[start:end]

    def test_tab_label_kept(self):
        self.assertIn("i18nKey: 'tab_howto'", read("modules/studio_segment_nav_core.js"))
        self.assertIn("Handbook & Shortcuts", read("modules/i18n.js"))

    def test_monolith_no_longer_builds_howto_markup(self):
        mono = read("studio_pro_tabs.js")
        self.assertNotIn('pHowto.id = "tab-howto"', mono)
        self.assertNotIn("bodyEl.appendChild(pHowto)", mono)
        self.assertIn('appendProWorkspace("tab-howto", reference.howtoTab())', mono)

    def test_handbook_accurate_no_reserved_shortcuts(self):
        self.assertIn("Keyboard & Mouse Shortcuts", self.tab)
        self.assertIn("Implemented shortcuts in this build", self.tab)
        self.assertNotIn("the handbook comes later", self.tab)
        # Q (Zone Director) and L (Landscape) are reserved for v0.3.
        self.assertIn("Q (Zone Director) and L (Landscape) are reserved for v0.3", self.tab)
        self.assertNotIn('<span class="sc-keys">Q</span><span>Toggle Zone 3D Director', self.tab)
        self.assertNotIn('<span class="sc-keys">L</span><span>Toggle Landscape panel', self.tab)
        self.assertNotIn("Complete Handbook", self.tab)
        self.assertNotIn("Credits & Attribution", self.tab)
        self.assertNotIn("Workflow Guide", self.tab)

    def test_core_shortcuts_listed(self):
        for token in (
                "Hold Right Mouse + W A S D", "Arrow Keys", "PgUp / PgDn",
                "F</span>", "Home", "W or 1", "E or 2", "R or 3",
                "S or 4", "Shift + Left-drag", "Marquee",
                "Ctrl/Cmd + Z", "Ctrl/Cmd + Y", "Ctrl/Cmd + D",
                "Ctrl/Cmd + C", "Ctrl/Cmd + V", "Ctrl/Cmd + A",
                "Ctrl/Cmd + S", "Del / Backspace", "Alt + W",
                "H or ?", "Esc"):
            self.assertIn(token, self.tab, token)


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestShortcutsModalExecuted(unittest.TestCase):
    def test_shortcut_surfaces_agree_and_are_wired(self):
        """Execute the real generators; no source greps for this layer."""
        proc = subprocess.run(
            ["node", str(HARNESS)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=60,
        )
        output = proc.stdout + proc.stderr
        self.assertEqual(proc.returncode, 0, output)
        self.assertIn("R1_SHORTCUTS_HARNESS_PASS", output, output)
        self.assertNotIn("FAIL -", output, output)
        self.assertIn("0 failed", output, output)


if __name__ == "__main__":
    unittest.main()

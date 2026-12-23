from pro_tabs_sources import read_pro_tabs_js
"""Tab 5 (howto) is shortcuts only; the handbook comes later.

Nils, 2026-12-21: "handbook shortcuts nur shortcuts, handbuecher
kommen spaeter". The tab label stays "Handbook & Shortcuts", but
the panel must list only real keyboard/mouse shortcuts (verified
against the handlers in index.html / studio_play_mode.js), no
handbook prose.
"""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"


def read(name):
    return (FE / name).read_text(encoding="utf-8")


class TestShortcutsTab(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pro = read_pro_tabs_js()
        start = cls.pro.index('pHowto.id = "tab-howto"')
        end = cls.pro.index("bodyEl.appendChild(pHowto)", start)
        cls.tab = cls.pro[start:end]

    def test_tab_label_kept(self):
        self.assertIn("Handbook & Shortcuts", read("studio_segment_nav.js"))

    def test_shortcuts_only_no_handbook_prose(self):
        self.assertIn("Keyboard & Mouse Shortcuts", self.tab)
        self.assertIn("the handbook comes later", self.tab)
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
                "H or ?", "F5", "Space", "Esc"):
            self.assertIn(token, self.tab, token)


if __name__ == "__main__":
    unittest.main()

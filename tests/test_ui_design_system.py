"""UI design system: modular tokens, components, responsive breakpoints.

Static checks only (no browser): the stylesheet must stay linked last,
define the token/component/layout layers and cover 4K down to 720p
plus very narrow stacking. Behaviour is verified by Playwright runs
documented in docs/AUDIT.md.
"""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
CSS = (ROOT / "frontend" / "studio_design_system.css").read_text(encoding="utf-8")
INDEX_HTML = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")


class DesignSystemTest(unittest.TestCase):
    def test_linked_last(self):
        self.assertIn("/studio_design_system.css", INDEX_HTML)
        self.assertLess(INDEX_HTML.index("studio_cleanup.css"),
                        INDEX_HTML.index("studio_design_system.css"))

    def test_tokens(self):
        for token in ("--ds-accent:#c58a3a", "--ds-olive:#51583b", "--ds-petrol:#174b50", "--ds-concrete:#777873", "--ds-bg:", "--ds-surface:",
                      "--ds-space-3:", "--ds-radius:", "--ds-sidebar-w:",
                      "--ds-inspector-w:", "--ds-control-h:"):
            self.assertIn(token, CSS)

    def test_components_and_layout(self):
        for sel in (".sidebar", ".sidebar-right", ".viewport-container",
                    ".viewport-toolbar", ".nav-btn.active", ".btn.primary",
                    ".list-item.selected", ".panel-header", ".bp-node",
                    '[id$="Modal"]>div', "#studioConsolePanel"):
            self.assertIn(sel, CSS)

    def test_breakpoints_4k_to_720p(self):
        for bp in ("min-width:2560px", "min-width:1920px",
                   "max-width:1439px", "max-width:1024px",
                   "max-width:760px"):
            self.assertIn(bp, CSS)

    def test_no_horizontal_main_scroll(self):
        self.assertIn("overflow-x:hidden", CSS)
        self.assertIn("min-width:0", CSS)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Wave 4: CSS consolidation, scrollable World sidebar, responsive layout."""
from __future__ import annotations

import pathlib
import re
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"


def read(name: str) -> str:
    return (FE / name).read_text(encoding="utf-8")


class TestWave4CssInvariants(unittest.TestCase):
    def test_design_system_authoritative_toolbar_popover_rules(self):
        ds = read("studio_design_system.css")
        cleanup = read("studio_cleanup.css")
        self.assertIn("studio-popover--open", ds)
        self.assertIn("#studioPopoverHost", ds)
        self.assertIn("#tab-map>.sidebar", ds)
        self.assertIn("overflow-y:auto", ds)
        self.assertNotRegex(
            cleanup,
            r"\.viewport-toolbar[^{]*\{[^}]*overflow:\s*visible",
            "cleanup must not override toolbar overflow (design system owns layout)",
        )

    def test_no_conflicting_cleanup_sidebar_width_overrides(self):
        cleanup = read("studio_cleanup.css")
        self.assertNotIn("width:225px!important", cleanup)
        self.assertNotIn("max-height:92px", cleanup)

    def test_responsive_uses_1440_breakpoint_not_duplicate_sidebars(self):
        resp = read("studio_responsive.css")
        self.assertIn("max-width: 1440px", resp)
        self.assertNotIn("width: 260px !important", resp)

    def test_world_sidebar_scroll_and_1366_tokens(self):
        ds = read("studio_design_system.css")
        self.assertIn("max-width:1366px", ds)
        self.assertIn("max-height:none!important", ds)
        self.assertIn("#tab-quests #qInspectorBody", ds)


class TestWave4EscapeWiring(unittest.TestCase):
    def test_global_escape_installed_from_utils(self):
        utils = read("studio_utils.js")
        self.assertIn("studioDismissOverlays", utils)
        self.assertIn("studioInstallGlobalEscape", utils)
        self.assertIn('ev.key !== "Escape"', utils)

    def test_popover_portal_module_wired(self):
        interaction = (FE / "modules" / "map_viewport_interaction.js").read_text(encoding="utf-8")
        self.assertIn("studio_popover.js", interaction)
        self.assertIn("toggleStudioPopoverById", interaction)
        popover = (FE / "modules" / "studio_popover.js").read_text(encoding="utf-8")
        self.assertIn("closeAllStudioPopovers", popover)
        self.assertIn("layoutStudioPopover", popover)


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestWave4NodeSuites(unittest.TestCase):
    def test_wave4_popover_node_suite(self):
        proc = subprocess.run(
            ["node", str(ROOT / "tests" / "wave4_studio_popover_node_test.js")],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_wave4_overlay_dismiss_node_suite(self):
        proc = subprocess.run(
            ["node", str(ROOT / "tests" / "wave4_overlay_dismiss_node_test.js")],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
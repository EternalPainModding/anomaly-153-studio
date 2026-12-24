#!/usr/bin/env python3
"""M2.3: spawn category + marker visibility module (headless Node tests)."""
from __future__ import annotations

import pathlib
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
NODE_TEST = ROOT / "tests" / "m23_map_viewport_spawn_categories_node_test.js"
MODULE = ROOT / "frontend" / "modules" / "map_viewport_spawn_categories.js"


class TestMapViewportSpawnCategoriesModule(unittest.TestCase):
    def test_module_syntax_and_node_logic(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_map_viewport_imports_live_module(self):
        mv = (ROOT / "frontend" / "modules" / "map_viewport.js").read_text(
            encoding="utf-8")
        render = (ROOT / "frontend" / "modules" / "map_viewport_render.js").read_text(
            encoding="utf-8")
        cats = (ROOT / "frontend" / "modules" / "map_viewport_spawn_categories.js").read_text(
            encoding="utf-8")
        # Thin shell wires state live; render imports the categories module.
        self.assertIn('from "./map_viewport_state.js"', mv)
        self.assertIn('from "./map_viewport_spawn_categories.js"', render)
        # installMarkerCategoryGlobals is defined in the categories module
        # (wired live through map_viewport_state.js), not inline in the shell.
        self.assertIn("export function installMarkerCategoryGlobals", cats)
        self.assertIn("export function spawnCategory", cats)


if __name__ == "__main__":
    unittest.main()
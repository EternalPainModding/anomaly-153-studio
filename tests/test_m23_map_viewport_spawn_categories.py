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
        self.assertIn(
            'from "./map_viewport_spawn_categories.js"', mv)
        self.assertIn("installMarkerCategoryGlobals", mv)
        src = MODULE.read_text(encoding="utf-8")
        self.assertIn("export function spawnCategory", src)


if __name__ == "__main__":
    unittest.main()
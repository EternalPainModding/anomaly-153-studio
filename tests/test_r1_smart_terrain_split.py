#!/usr/bin/env python3
"""R1 endless-v02-012: smart-terrain service stays split, not a monolith.

The 1185-line ``smart_terrain_waypoint_service.py`` is now a thin facade
over focused modules.  These guards stop the monolith from regrowing and
pin the facade/owner split that production and tests import.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

FACADE = BACKEND / "smart_terrain_waypoint_service.py"
IMPLEMENTATION_MODULES = (
    "smart_terrain_paths.py",
    "smart_terrain_resolution.py",
    "smart_terrain_read.py",
    "smart_terrain_chains.py",
    "smart_terrain_render.py",
    "smart_terrain_write.py",
    "smart_terrain_build.py",
)
MODULE_LIMIT = 400


class SmartTerrainSplitTests(unittest.TestCase):
    def test_facade_is_thin_and_delegates(self):
        src = FACADE.read_text(encoding="utf-8")
        self.assertLess(len(src.splitlines()), 200)
        # The facade must not own the implementation: it imports the
        # pipeline from the focused modules instead of defining it.
        self.assertNotIn("def generate_smart_terrain_and_waypoints", src)
        self.assertNotIn("def list_level_smart_terrains", src)
        self.assertIn("from smart_terrain_build import", src)
        self.assertIn("from smart_terrain_read import", src)
        self.assertIn("from smart_terrain_resolution import", src)

    def test_public_api_is_re_exported(self):
        import smart_terrain_resolution as resolution
        import smart_terrain_waypoint_service as smart

        self.assertIs(
            smart.generate_smart_terrain_and_waypoints,
            __import__("smart_terrain_build", fromlist=["x"]
                       ).generate_smart_terrain_and_waypoints,
        )
        self.assertIs(
            smart.list_level_smart_terrains,
            __import__("smart_terrain_read", fromlist=["x"]
                       ).list_level_smart_terrains,
        )
        self.assertIs(
            smart.resolve_lvid_and_gvid,
            resolution.resolve_lvid_and_gvid,
        )
        for name in ("_GVID_CACHE", "_LEVEL_AI_CACHE", "_FAST_CFORM_LIB",
                     "_load_level_ai_bytes", "_load_gvid_table",
                     "_safe_ltx_name", "_normalize_chains"):
            self.assertTrue(hasattr(smart, name), name)

    def test_no_smart_terrain_module_exceeds_limit(self):
        oversized = []
        for name in IMPLEMENTATION_MODULES + ("smart_terrain_payload.py",):
            path = BACKEND / name
            self.assertTrue(path.is_file(), name)
            lines = len(path.read_text(encoding="utf-8").splitlines())
            if lines > MODULE_LIMIT:
                oversized.append((name, lines))
        self.assertEqual(oversized, [], oversized)


if __name__ == "__main__":
    unittest.main()
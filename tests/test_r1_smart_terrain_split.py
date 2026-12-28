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
        import atomic_io
        import cache_registry
        import path_security
        import smart_terrain_resolution as resolution
        import smart_terrain_waypoint_service as smart
        import studio_root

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
        # Historical names that the monolithic module exposed (and that
        # the split moved to their owning modules) must stay importable
        # from the facade; otherwise external callers/tests break.
        self.assertIs(smart.atomic_write_bytes, atomic_io.atomic_write_bytes)
        self.assertIs(
            smart._reg_cache, cache_registry.register_cache_invalidator)
        self.assertIs(smart._position_inside_bounds,
                      resolution._position_inside_bounds)
        self.assertIs(smart.get_studio_root, studio_root.get_studio_root)
        self.assertIs(smart.safe_join, path_security.safe_join)
        self.assertIs(smart.validate_write_target,
                      path_security.validate_write_target)
        self.assertIs(smart.sanitize_component,
                      path_security.sanitize_component)
        self.assertIs(smart.sanitize_ltx_value,
                      path_security.sanitize_ltx_value)
        self.assertIs(smart.PathTraversalError,
                      path_security.PathTraversalError)
        self.assertIs(smart.WriteTargetError, path_security.WriteTargetError)
        for name in ("_GVID_CACHE", "_LEVEL_AI_CACHE", "_FAST_CFORM_LIB",
                     "_load_level_ai_bytes", "_load_gvid_table",
                     "_safe_ltx_name", "_normalize_chains",
                     "_CACHE_LOCK", "_invalid_payload"):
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
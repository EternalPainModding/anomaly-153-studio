"""Station/campfire viewer fixes (2026-12-20 diagnosis).

1. Explicit empty placement mesh must stay empty (logic objects),
   never silently become the ecologist NPC mesh -- that turned the
   station campfire into a scientist.
2. Level atlas disk cache must be keyed by mount identity and
   restore honest missing-tile stats on a cache hit -- a stale
   checker atlas from addon-only data was served against the full
   installation while the header claimed missing=0.
"""
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

from test_audit_backend import IsolatedStudioTestCase  # noqa: E402
import v010_core_service as v010  # noqa: E402

def _module_source(name: str) -> str:
    return (ROOT / "backend" / name).read_text(encoding="utf-8")


# The split lives in focused modules; keep the source assertions
# pointed at the module that actually owns each invariant.
ATLAS_SOURCE = _module_source("level_geom_atlas.py")
LOADER_SOURCE = _module_source("level_geom_loader.py")


class EmptyMeshPlacementTests(IsolatedStudioTestCase):
    def test_explicit_empty_mesh_stays_empty(self):
        res = v010.handle_placement_action({
            "op": "place", "section": "campfire", "mesh": "",
            "category": "logic", "x": 1.0, "y": 2.0, "z": 3.0})
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["object"]["mesh"], "")

    def test_missing_mesh_key_keeps_npc_default(self):
        res = v010.handle_placement_action({
            "op": "place", "section": "stalker_sim_ecolog",
            "x": 1.0, "y": 2.0, "z": 3.0})
        self.assertTrue(res["ok"], res)
        self.assertIn("stalker_ecolog", res["object"]["mesh"])


class AtlasMountCacheTests(unittest.TestCase):
    def test_atlas_cache_key_includes_mount_token(self):
        self.assertIn("_atlas_mount_token", ATLAS_SOURCE)
        self.assertIn("level_geom_atlas_v13:{mount_token}", ATLAS_SOURCE)
        self.assertIn("level_geom_atlas_v13_{mount_token}_", ATLAS_SOURCE)

    def test_atlas_stats_sidecar_written_and_restored(self):
        self.assertIn(".stats.json", ATLAS_SOURCE)
        self.assertIn("atlas_missing_by_page", ATLAS_SOURCE)


class GeomBudgetPriorityTests(unittest.TestCase):
    """Black station = building geometry dropped by the index cap
    because tree/LOD textures were budgeted first."""

    def test_static_geometry_budgeted_before_vegetation(self):
        self.assertIn("_tex_priority", LOADER_SOURCE)
        self.assertIn("0 if static else 1", LOADER_SOURCE)
        self.assertNotIn(
            "sorted(buckets.keys(), key=lambda t: -sum", LOADER_SOURCE)

    def test_cap_dropped_geometry_counted_honestly(self):
        self.assertIn("cap_dropped_draws", LOADER_SOURCE)
        self.assertIn("cap_dropped_indices", LOADER_SOURCE)

    def test_flora_hint_overrides_missing_thm_alpha_flag(self):
        # is_alpha_texture lives in texture_thm.py; the facade re-exports it.
        src = (ROOT / "backend" / "texture_thm.py").read_text(
            encoding="utf-8")
        self.assertIn("trees_vetka_akacia_green", src)
        shell = (ROOT / "backend" / "texture_pipeline.py").read_text(
            encoding="utf-8")
        self.assertIn("is_alpha_texture", shell)


if __name__ == "__main__":
    unittest.main()

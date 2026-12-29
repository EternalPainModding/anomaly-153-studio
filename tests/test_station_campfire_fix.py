"""Station/campfire viewer fixes (2026-12-20 diagnosis).

1. Explicit empty placement mesh must stay empty (logic objects),
   never silently become the ecologist NPC mesh -- that turned the
   station campfire into a scientist.

The atlas cache-key / budget invariants that used to be asserted with
source-text greps in this file are now executed for real in
``test_station_campfire_behavior.py`` (missing-tile restore, mount/source
cache keys, static-first budget, honest cap accounting).
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_audit_backend import IsolatedStudioTestCase  # noqa: E402
import v010_core_service as v010  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
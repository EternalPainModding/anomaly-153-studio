"""R1: the placement numeric guard must not refuse finite plans whose
naive intermediate sum overflows, and must still refuse plans whose
final rotated positions are non-finite.

Regression context: ``placement_numeric_guard.safe_pivot`` /
``safe_align_mean`` used the naive ``sum(values) / len(values)``.  For
two objects at 1e308 the naive sum overflows to inf even though the true
mean (1e308) is finite, so a valid group_align mean / group_rotate was
refused.  ``_finite_mean`` now falls back to a scaled sum (divide before
scaling) so finite means are produced, while the per-object rotated
position check in ``safe_rotated_plan`` still refuses a plan whose final
coordinates would be inf/nan (e.g. a huge diagonal rotated 45 degrees).

Break proofs (verified while writing this):
  * reverting _finite_mean to the naive sum makes the two success tests
    fail (they get INVALID_PLACEMENT_PAYLOAD / unchanged state);
  * removing the per-object isfinite check in safe_rotated_plan makes the
    refusal test fail (the operation writes inf and mutates state).
"""
from __future__ import annotations

import json
import math
import pathlib
import sys
import tempfile
import unittest

from studio_autosave_testkit import patch_shared_autosave_globals

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

import v010_core_service as v010  # noqa: E402


class StableMeanTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = pathlib.Path(self._tmp.name)

        def patch_mod(mod, name, value):
            old = getattr(mod, name)
            setattr(mod, name, value)
            self.addCleanup(setattr, mod, name, old)

        patch_shared_autosave_globals(
            patch_mod, root, extra_state={"active_level": "promzona"})
        v010.UNDO_STACK.clear()
        v010.REDO_STACK.clear()

    def _obj(self, oid, x, z, rot=0.0):
        return {
            "id": oid, "name": oid, "section": "quest_case_01",
            "mesh": "meshes/quest_case_01.ogf", "category": "item",
            "level": "promzona", "x": x, "y": 0.0, "z": z,
            "rot_y": rot, "scale": 1.0, "lvid": 0, "gvid": 0,
            "story_id": "", "group": "",
        }

    def _set(self, objects):
        v010.CURRENT_STATE["placed_objects"] = objects
        v010.UNDO_STACK.clear()
        v010.REDO_STACK.clear()

    def _assert_finite_state(self):
        for obj in v010.CURRENT_STATE["placed_objects"]:
            for axis in ("x", "y", "z"):
                value = obj.get(axis)
                self.assertTrue(
                    isinstance(value, (int, float))
                    and not isinstance(value, bool)
                    and math.isfinite(value),
                    f"non-finite {axis} for {obj.get('id')}: {value!r}")

    def test_group_align_mean_huge_same_sign_succeeds_finite(self):
        # Naive sum overflows (1e308 + 1e308 = inf) but the mean is the
        # finite value 1e308; the guard must not refuse the operation.
        self._set([
            self._obj("a", 1e308, 0.0),
            self._obj("b", 1e308, 0.0),
        ])
        res = v010.handle_placement_action({
            "op": "group_align", "level": "promzona",
            "ids": ["a", "b"], "axis": "x", "mode": "mean",
        })
        self.assertTrue(res.get("ok"), res)
        for obj in v010.CURRENT_STATE["placed_objects"]:
            self.assertEqual(obj["x"], 1e308)
        self._assert_finite_state()

    def test_group_rotate_huge_same_sign_succeeds_finite(self):
        # Same naive pivot overflow, but the rotated plan is finite
        # (both objects sit on the pivot, so they do not move).
        self._set([
            self._obj("a", 1e308, 1e308),
            self._obj("b", 1e308, 1e308),
        ])
        res = v010.handle_placement_action({
            "op": "group_rotate", "level": "promzona",
            "ids": ["a", "b"], "angle_deg": 90,
        })
        self.assertTrue(res.get("ok"), res)
        for obj in v010.CURRENT_STATE["placed_objects"]:
            self.assertEqual(obj["x"], 1e308)
            self.assertEqual(obj["z"], 1e308)
        self._assert_finite_state()

    def test_rotation_level_overflow_still_refused_atomically(self):
        # Pivot is finite (0), but rotating the huge diagonal by 45
        # degrees overflows the final coordinates: the per-object check
        # must refuse the whole operation and leave state untouched.
        self._set([
            self._obj("a", 1.3e308, 1.3e308),
            self._obj("b", -1.3e308, -1.3e308),
        ])
        before = json.dumps(
            v010.CURRENT_STATE["placed_objects"], sort_keys=True)
        res = v010.handle_placement_action({
            "op": "group_rotate", "level": "promzona",
            "ids": ["a", "b"], "angle_deg": 45,
        })
        self.assertFalse(res.get("ok"), res)
        self.assertEqual(res.get("code"), "INVALID_PLACEMENT_PAYLOAD")
        self.assertEqual(
            json.dumps(v010.CURRENT_STATE["placed_objects"],
                       sort_keys=True),
            before,
            "refused rotation mutated the selection")

    def test_capped_group_move_near_max_stays_finite(self):
        # The group_move delta cap (10000 m) is far below the ULP near
        # max float, so a near-max finite position plus a capped delta
        # must stay finite (it rounds to max, never inf).
        max_float = sys.float_info.max
        self._set([self._obj("a", max_float, 0.0)])
        res = v010.handle_placement_action({
            "op": "group_move", "level": "promzona",
            "ids": ["a"], "dx": 10000.0,
        })
        self.assertTrue(res.get("ok"), res)
        obj = v010.CURRENT_STATE["placed_objects"][0]
        self.assertTrue(math.isfinite(obj["x"]))
        self.assertLessEqual(obj["x"], max_float)


if __name__ == "__main__":
    unittest.main()
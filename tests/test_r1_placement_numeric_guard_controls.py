"""R1: positive controls for the placement numeric guard.

The overflow regression test proves overflowing selections are refused
(or finite) but does not exercise the new layout guard on normal input.
These tests pin the guard down: valid align/distribute plans must still
match the pre-refactor results, and large-but-finite coordinates that
cancel must not be refused.
"""
from __future__ import annotations

import math
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

from studio_autosave_testkit import patch_shared_autosave_globals  # noqa: E402
import v010_core_service as v010  # noqa: E402


class NumericGuardControlTests(unittest.TestCase):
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

    def test_large_but_finite_coordinates_are_not_refused(self):
        # The guard must refuse overflow, not magnitude: 1e308 and -1e308
        # cancel to a finite pivot/mean, so these valid operations must
        # still succeed with finite results (no over-refusal).
        self._set([
            self._obj("a", 1e308, 0.0),
            self._obj("b", -1e308, 0.0),
        ])
        res = v010.handle_placement_action({
            "op": "group_rotate", "level": "promzona",
            "ids": ["a", "b"], "angle_deg": 90,
        })
        self.assertTrue(res.get("ok"), res)
        for obj in v010.CURRENT_STATE["placed_objects"]:
            for axis in ("x", "y", "z"):
                self.assertTrue(
                    math.isfinite(obj[axis]),
                    f"large-but-finite rotate produced non-finite {axis}: "
                    f"{obj[axis]!r}")

        self._set([
            self._obj("a", 1e308, 0.0),
            self._obj("b", -1e308, 0.0),
        ])
        res = v010.handle_placement_action({
            "op": "group_align", "level": "promzona",
            "ids": ["a", "b"], "axis": "x", "mode": "mean",
        })
        self.assertTrue(res.get("ok"), res)
        for obj in v010.CURRENT_STATE["placed_objects"]:
            self.assertEqual(obj["x"], 0.0)

    def test_group_align_normal_selection_still_aligns(self):
        # Positive control for the new layout guard: valid align/min/max/mean
        # plans must still match the pre-refactor results exactly (the guard
        # must not over-refuse or misplace a normal selection).
        cases = [
            ("min", "x", [0.0, 10.0, 5.0], 0.0),
            ("max", "x", [0.0, 10.0, 5.0], 10.0),
            ("mean", "x", [0.0, 10.0, 5.0], 5.0),
            ("min", "z", [0.0, -4.0, 2.5], -4.0),
            ("max", "z", [0.0, -4.0, 2.5], 2.5),
            ("mean", "z", [0.0, -4.0, 2.5], -0.5),
        ]
        for mode, axis, values, expected in cases:
            with self.subTest(mode=mode, axis=axis):
                objs = [self._obj(f"o{i}",
                                 values[i] if axis == "x" else 0.0,
                                 values[i] if axis == "z" else 0.0)
                        for i in range(len(values))]
                self._set(objs)
                res = v010.handle_placement_action({
                    "op": "group_align", "level": "promzona",
                    "ids": [o["id"] for o in objs],
                    "axis": axis, "mode": mode,
                })
                self.assertTrue(res.get("ok"), res)
                for o in objs:
                    self.assertEqual(o[axis], expected)
                    other = "z" if axis == "x" else "x"
                    self.assertEqual(o[other], 0.0)
                self.assertEqual(
                    res.get("changed_count"),
                    sum(1 for v in values if v != expected))

    def test_group_distribute_normal_selection_still_distributes_evenly(self):
        # Positive control for the new layout guard: valid distribute plans
        # must match the pre-refactor results, including order preservation
        # along the axis, id tie-breaking, rounding and the zero-span case.
        cases = [
            # unsorted ids, endpoints stay, interior evenly spaced
            ("x", [30.0, 0.0, 10.0],
             {"o0": 30.0, "o1": 0.0, "o2": 15.0}),
            # four objects: step 20/3 -> 0, 6.667, 13.333, 20
            ("x", [0.0, 10.0, 5.0, 20.0],
             {"o0": 0.0, "o1": 13.333, "o2": 6.667, "o3": 20.0}),
            ("z", [0.0, 5.0, 6.0],
             {"o0": 0.0, "o1": 3.0, "o2": 6.0}),
            # equal coordinates break ties by id (o0 before o1)
            ("x", [5.0, 5.0, 0.0],
             {"o0": 2.5, "o1": 5.0, "o2": 0.0}),
            # zero span: all stay, step 0
            ("x", [7.0, 7.0, 7.0],
             {"o0": 7.0, "o1": 7.0, "o2": 7.0}),
        ]
        for axis, values, expected in cases:
            with self.subTest(axis=axis, values=values):
                objs = [self._obj(f"o{i}",
                                 values[i] if axis == "x" else 0.0,
                                 values[i] if axis == "z" else 0.0)
                        for i in range(len(values))]
                self._set(objs)
                res = v010.handle_placement_action({
                    "op": "group_distribute", "level": "promzona",
                    "ids": [o["id"] for o in objs], "axis": axis,
                })
                self.assertTrue(res.get("ok"), res)
                for oid, value in expected.items():
                    obj = next(o for o in objs if o["id"] == oid)
                    self.assertAlmostEqual(obj[axis], value, places=3)
                # endpoints stay on the current extremes
                self.assertEqual(min(o[axis] for o in objs), min(values))
                self.assertEqual(max(o[axis] for o in objs), max(values))


if __name__ == "__main__":
    unittest.main()
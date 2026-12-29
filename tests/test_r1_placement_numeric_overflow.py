"""R1: multi-object placement ops must not turn finite coordinates
into inf/NaN.

Positions are finite but have no physical cap, so aggregates (mean,
pivot, distribute step) or a rotation can overflow even when every
input coordinate is finite.  The old code wrote those non-finite
values into the autosave and the Lua export.  The contract after the
fix: either the operation is refused atomically (state untouched) or
every resulting position/yaw is finite.

The overflowing selections below are adversarial but valid JSON
numbers (1e308 is representable); they are not NaN/inf inputs.
"""
from __future__ import annotations

import copy
import math
import pathlib
import tempfile
import unittest

from studio_autosave_testkit import patch_shared_autosave_globals

ROOT = pathlib.Path(__file__).resolve().parent.parent
import sys  # noqa: E402

sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

import v010_core_service as v010  # noqa: E402


class Case(unittest.TestCase):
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

    def _assert_safe(self, res, before, op):
        if res.get("ok"):
            for obj in v010.CURRENT_STATE["placed_objects"]:
                for axis in ("x", "y", "z"):
                    value = obj.get(axis)
                    self.assertTrue(
                        isinstance(value, (int, float))
                        and not isinstance(value, bool)
                        and math.isfinite(value),
                        f"{op} produced non-finite {axis} for "
                        f"{obj.get('id')}: {value!r} (result: {res})")
        else:
            self.assertEqual(
                v010.CURRENT_STATE["placed_objects"], before,
                f"{op} refused but mutated the selection: {res}")

    def test_group_rotate_overflowing_selection_is_refused_or_finite(self):
        self._set([
            self._obj("a", 1e308, 1e308),
            self._obj("b", 1e308, 1e308),
        ])
        before = copy.deepcopy(v010.CURRENT_STATE["placed_objects"])
        res = v010.handle_placement_action({
            "op": "group_rotate", "level": "promzona",
            "ids": ["a", "b"], "angle_deg": 90,
        })
        self._assert_safe(res, before, "group_rotate")

    def test_group_align_mean_overflowing_selection_is_refused_or_finite(self):
        self._set([
            self._obj("a", 1e308, 0.0),
            self._obj("b", 1e308, 0.0),
        ])
        before = copy.deepcopy(v010.CURRENT_STATE["placed_objects"])
        res = v010.handle_placement_action({
            "op": "group_align", "level": "promzona",
            "ids": ["a", "b"], "axis": "x", "mode": "mean",
        })
        self._assert_safe(res, before, "group_align mean")

    def test_group_distribute_overflowing_span_is_refused_or_finite(self):
        self._set([
            self._obj("a", 1e308, 0.0),
            self._obj("b", -1e308, 0.0),
            self._obj("c", 0.0, 0.0),
        ])
        before = copy.deepcopy(v010.CURRENT_STATE["placed_objects"])
        res = v010.handle_placement_action({
            "op": "group_distribute", "level": "promzona",
            "ids": ["a", "b", "c"], "axis": "x",
        })
        self._assert_safe(res, before, "group_distribute")

    def test_normal_rotation_still_works(self):
        self._set([
            self._obj("a", 0.0, 0.0),
            self._obj("b", 10.0, 0.0),
        ])
        res = v010.handle_placement_action({
            "op": "group_rotate", "level": "promzona",
            "ids": ["a", "b"], "angle_deg": 90,
        })
        self.assertTrue(res.get("ok"), res)
        a = next(o for o in v010.CURRENT_STATE["placed_objects"]
                 if o["id"] == "a")
        b = next(o for o in v010.CURRENT_STATE["placed_objects"]
                 if o["id"] == "b")
        self.assertEqual((a["x"], a["z"]), (5.0, 5.0))
        self.assertEqual((b["x"], b["z"]), (5.0, -5.0))
        for obj in (a, b):
            self.assertTrue(math.isfinite(obj["x"]))
            self.assertTrue(math.isfinite(obj["z"]))


if __name__ == "__main__":
    unittest.main()
"""Paket Z: pivot rotation for multi-select + hardening leftovers.

Prioritization (honest): the release blockers still need Nils'
machine (playtest, Windows DLL, CI, version bump at release
time), dialog/spawn-catalog depth needs base configs, trash
rotation is Nils' deletion decision and group hierarchy is a
concept topic.  The biggest solvable editor gap after Paket Y
(multi-delete/duplicate) was pivot rotation: multi-select could
move/copy/delete but not turn a built base (e.g. the Promzone
station setup) as a whole.  Scale stays single-object on
purpose: scale is not part of the Lua spawn export, so scaling
a selection would promise an in-game effect that does not
exist.

Sign convention under test: the editor renders
rotation.y = rot_y degrees at position (x, y, z) (Three.js), so
a +90 degree pivot rotation maps an offset (dx, dz) to
(dz, -dx).  The export writes yaw_rad = radians(rot_y), i.e.
the same rot_y the viewport shows.
"""
import math
import pathlib
import sys
import tempfile
import unittest

from v010_sources import read_v010_alpha_js
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import v010_core_service as v010  # noqa: E402

from studio_autosave_testkit import patch_shared_autosave_globals  # noqa: E402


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

    def place(self, level="promzona", **kw):
        body = {"op": "place", "section": "quest_case_01",
                "x": 0.0, "y": 2.0, "z": 0.0, "level": level}
        body.update(kw)
        res = v010.handle_placement_action(body)
        self.assertTrue(res["ok"], res)
        return res["object"]["id"]

    def act(self, body, fn=None):
        return v010.handle_placement_action(body, fn)

    def rotate(self, ids, angle, fn=None):
        return self.act({"op": "group_rotate", "level": "promzona",
                         "ids": ids, "angle_deg": angle}, fn)

    def objs(self):
        return v010.CURRENT_STATE["placed_objects"]

    def by_id(self, oid):
        return next(o for o in self.objs() if o["id"] == oid)

    def lock(self, group):
        res = self.act({"op": "group_state", "level": "promzona",
                        "group": group, "locked": True})
        self.assertTrue(res["ok"], res)


class TestPivotRotate(Case):
    def test_rotate_90_around_centre_one_undo_redo(self):
        a = self.place(x=0.0, z=0.0, rot_y=10.0)
        b = self.place(x=4.0, z=0.0, rot_y=-170.0, y=5.0)
        v010.UNDO_STACK.clear()
        # Duplicate id must not double-weight the pivot.
        res = self.rotate([a, b, a], 90.0)
        self.assertTrue(res["ok"] and res["changed"], res)
        self.assertEqual(res["changed_count"], 2)
        self.assertEqual(res["pivot"], {"x": 2.0, "z": 0.0})
        self.assertEqual(res["angle_deg"], 90.0)
        oa, ob = self.by_id(a), self.by_id(b)
        # Offset (dx, dz) -> (dz, -dx) for +90 (Three.js Y).
        self.assertEqual((oa["x"], oa["y"], oa["z"]), (2.0, 2.0, 2.0))
        self.assertEqual((ob["x"], ob["y"], ob["z"]), (2.0, 5.0, -2.0))
        # Yaw turns along, normalised to (-180, 180].
        self.assertEqual(oa["rot_y"], 100.0)
        self.assertEqual(ob["rot_y"], -80.0)
        self.assertEqual(len(v010.UNDO_STACK), 1)
        self.assertTrue(v010.perform_undo()["ok"])
        self.assertEqual((self.by_id(a)["x"], self.by_id(a)["rot_y"]),
                         (0.0, 10.0))
        self.assertTrue(v010.perform_redo()["ok"])
        self.assertEqual((self.by_id(a)["x"], self.by_id(a)["z"]),
                         (2.0, 2.0))

    def test_centroid_and_distances_preserved(self):
        ids = [self.place(x=x, z=z, rot_y=r) for x, z, r in
               [(0.0, 0.0, 0.0), (6.0, 0.0, 30.0), (0.0, 3.0, -45.0)]]
        before = [(self.by_id(i)["x"], self.by_id(i)["z"])
                  for i in ids]
        res = self.rotate(ids, 37.0)
        self.assertTrue(res["ok"], res)
        after = [(self.by_id(i)["x"], self.by_id(i)["z"])
                 for i in ids]
        for axis in (0, 1):
            self.assertAlmostEqual(
                sum(p[axis] for p in before) / 3,
                sum(p[axis] for p in after) / 3, places=2)
        for i in range(3):
            for j in range(i + 1, 3):
                d0 = math.dist(before[i], before[j])
                d1 = math.dist(after[i], after[j])
                self.assertAlmostEqual(d0, d1, places=2)
        self.assertEqual([self.by_id(i)["rot_y"] for i in ids],
                         [37.0, 67.0, -8.0])

    def test_angle_normalisation_and_single_object(self):
        a = self.place(x=3.0, z=-1.0, rot_y=170.0)
        res = self.rotate([a], 270.0)  # == -90
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["angle_deg"], -90.0)
        oa = self.by_id(a)
        # Single object: pivot is itself, position unchanged.
        self.assertEqual((oa["x"], oa["z"]), (3.0, -1.0))
        self.assertEqual(oa["rot_y"], 80.0)
        res = self.rotate([a], 180.0)
        self.assertEqual(self.by_id(a)["rot_y"], -100.0)
        res = self.rotate([a], -180.0)  # half turn stays +180
        self.assertEqual(res["angle_deg"], 180.0)
        self.assertEqual(self.by_id(a)["rot_y"], 80.0)

    def test_full_turn_and_tiny_angle_are_noops(self):
        a = self.place(group="Base")
        b = self.place(x=4.0)
        self.lock("Base")
        v010.UNDO_STACK.clear()
        for angle in (0.0, 360.0, -720.0, 0.001):
            res = self.rotate([a, b], angle)
            self.assertTrue(res["ok"], (angle, res))
            self.assertFalse(res["changed"], (angle, res))
            self.assertEqual(res["changed_count"], 0)
        self.assertEqual(len(v010.UNDO_STACK), 0)
        self.assertEqual((self.by_id(b)["x"], self.by_id(b)["z"]),
                         (4.0, 0.0))

    def test_refusals_change_nothing_no_undo(self):
        a = self.place(group="Base")
        b = self.place(x=5.0, rot_y=20.0)
        other = self.place(level="l01_escape")
        self.lock("Base")
        v010.UNDO_STACK.clear()
        cases = [
            {"ids": [], "angle_deg": 45.0},
            {"ids": "x", "angle_deg": 45.0},
            {"ids": [123], "angle_deg": 45.0},
            {"ids": [b, "missing"], "angle_deg": 45.0},
            {"ids": [b, other], "angle_deg": 45.0},   # wrong level
            {"ids": [b, a], "angle_deg": 45.0},       # locked member
            {"ids": [f"id{i}" for i in range(1001)],
             "angle_deg": 45.0},                       # id cap
            {"ids": [b], "angle_deg": "x"},
            {"ids": [b], "angle_deg": float("nan")},
            {"ids": [b], "angle_deg": float("inf")},
            {"ids": [b], "angle_deg": True},
            {"ids": [b], "angle_deg": 3600.1},         # angle cap
            {"ids": [b]},                              # angle missing
        ]
        for extra in cases:
            # Missing angle_deg defaults to 0 = honest no-op, not
            # a refusal; it is covered by the no-op test instead.
            if "angle_deg" not in extra:
                continue
            res = self.act({"op": "group_rotate",
                            "level": "promzona", **extra})
            self.assertFalse(res["ok"], (extra, res))
            self.assertEqual((self.by_id(b)["x"],
                              self.by_id(b)["rot_y"]), (5.0, 20.0),
                             extra)
            self.assertEqual(len(v010.UNDO_STACK), 0, extra)

    def test_corrupt_position_or_yaw_refuses(self):
        a = self.place()
        b = self.place(x=5.0)
        v010.UNDO_STACK.clear()
        for key, val in (("x", "bad"), ("z", None),
                         ("rot_y", "bad"), ("rot_y", float("nan")),
                         ("y", True)):
            old = self.by_id(b).get(key)
            self.by_id(b)[key] = val
            res = self.rotate([a, b], 45.0)
            self.assertFalse(res["ok"], (key, val, res))
            self.assertEqual(self.by_id(a)["rot_y"], 0.0)
            self.by_id(b)[key] = old
        self.assertEqual(len(v010.UNDO_STACK), 0)

    def test_ai_rebind_counted_honestly(self):
        a = self.place(x=0.0)
        b = self.place(x=4.0)

        def ai_ok(level, x, y, z):
            return {"level_vertex_id": 11, "game_vertex_id": 22}

        res = self.rotate([a, b], 90.0, ai_ok)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["ai_rebound"], 2)
        self.assertEqual((self.by_id(a)["lvid"],
                          self.by_id(a)["gvid"]), (11, 22))

        def ai_fail(level, x, y, z):
            raise RuntimeError("no ai graph")

        res = self.rotate([a, b], 90.0, ai_fail)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["ai_rebound"], 0)

        # Single object rotates in place: no rebind call at all.
        calls = []
        res = self.rotate([a], 45.0,
                          lambda *args: calls.append(args))
        self.assertTrue(res["ok"], res)
        self.assertEqual(calls, [])
        self.assertEqual(res["ai_rebound"], 0)


class TestWiring(unittest.TestCase):
    def test_frontend_rotate_and_honest_labels(self):
        bar = (ROOT / "frontend" / "modules" / "placement_bar.js").read_text(
            encoding="utf-8")
        grp = (ROOT / "frontend" / "modules" / "placement_group.js").read_text(
            encoding="utf-8")
        ops = (ROOT / "frontend" / "modules" / "placement_group_ops.js").read_text(
            encoding="utf-8")
        state = (ROOT / "frontend" / "modules" / "placement_state.js").read_text(
            encoding="utf-8")
        js = bar + "\n" + grp + "\n" + ops + "\n" + state
        for token in ("btnRotatePlacedGroup", "inpPlacedRotateDeg",
                      "rotateSelectedPlacedGroup", '"group_rotate"',
                      "selection centre", "placedDeltaValues",
                      "empty is not 0"):
            self.assertIn(token, js)
        for stale in ("rotate/scale need a single",
                      "Move Selected only",
                      "Rotation/scale stay single-object"):
            self.assertNotIn(stale, js)
        # Handbook removed 2026-12-21; label is the button in v010.
        self.assertIn("Rotate Selected", js)
        self.assertNotIn("Rotate/delete need a single", js)


if __name__ == "__main__":
    unittest.main()

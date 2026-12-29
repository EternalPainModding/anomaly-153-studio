from frontend_shell_sources import read_shell_js
"""Paket AC: align/distribute multi-select + hover highlight.

Align sets every selected object's axis coordinate (object
origin -- the backend has no mesh bounding boxes, so no
edge-of-mesh claim) to the selection min/max/mean; distribute
spaces objects evenly between the current axis extremes
(endpoints stay).  Both atomic like group_move/group_rotate:
validate everything (ids, level, numeric position, lock)
before mutation/undo, one undo step, honest no-op when
nothing would move, AI ids rebound only for moved objects.

Hover: onMapPointerMove used to raycast placed objects but
only ever resolved spawn/patrol hits, so placed objects had
no tooltip/cursor/highlight and blocked the spawn behind
them.  Now the first resolvable hit wins, placed objects and
spawns get a tooltip + amber hover ring, and the hover state
is exposed (window.studioHover) and cleared on leave/drag/
place-mode.  Multi-selected (non-primary) placed objects get
their own ring colour, and F frames the whole multi-selection
instead of collapsing it to the primary object.
"""
import pathlib
import sys
import tempfile
import unittest

from v010_sources import read_v010_alpha_js
ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
sys.path.insert(0, str(ROOT / "backend"))


def read(name):
    return (FE / name).read_text(encoding="utf-8")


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

    def align(self, ids, axis="x", mode="mean", fn=None):
        return self.act({"op": "group_align", "level": "promzona",
                         "ids": ids, "axis": axis, "mode": mode}, fn)

    def distribute(self, ids, axis="x", fn=None):
        return self.act({"op": "group_distribute",
                         "level": "promzona", "ids": ids,
                         "axis": axis}, fn)

    def by_id(self, oid):
        return next(o for o in v010.CURRENT_STATE["placed_objects"]
                    if o["id"] == oid)

    def lock(self, group):
        res = self.act({"op": "group_state", "level": "promzona",
                        "group": group, "locked": True})
        self.assertTrue(res["ok"], res)


class TestAlign(Case):
    def test_align_mean_one_undo_redo_other_axes_untouched(self):
        a = self.place(x=0.0, y=1.0, z=7.0)
        b = self.place(x=4.0, y=3.0, z=-2.0)
        c = self.place(x=5.0, y=9.0, z=0.0)
        v010.UNDO_STACK.clear()
        # Duplicate id must not double-weight the mean.
        res = self.align([a, b, c, a], "x", "mean")
        self.assertTrue(res["ok"] and res["changed"], res)
        self.assertEqual(res["target"], 3.0)
        self.assertEqual(res["changed_count"], 3)
        self.assertEqual([self.by_id(i)["x"] for i in (a, b, c)],
                         [3.0, 3.0, 3.0])
        self.assertEqual([(self.by_id(i)["y"], self.by_id(i)["z"])
                          for i in (a, b, c)],
                         [(1.0, 7.0), (3.0, -2.0), (9.0, 0.0)])
        self.assertEqual(len(v010.UNDO_STACK), 1)
        self.assertTrue(v010.perform_undo()["ok"])
        self.assertEqual([self.by_id(i)["x"] for i in (a, b, c)],
                         [0.0, 4.0, 5.0])
        self.assertTrue(v010.perform_redo()["ok"])
        self.assertEqual(self.by_id(b)["x"], 3.0)

    def test_align_min_max_and_y_axis(self):
        a = self.place(x=2.0, y=10.0)
        b = self.place(x=-6.0, y=4.0)
        res = self.align([a, b], "x", "min")
        self.assertEqual(res["target"], -6.0)
        # Only the object that actually moves counts.
        self.assertEqual(res["changed_count"], 1)
        self.assertEqual(res["moved_ids"], [a])
        res = self.align([a, b], "y", "max")
        self.assertEqual([self.by_id(i)["y"] for i in (a, b)],
                         [10.0, 10.0])
        self.assertEqual(res["moved_ids"], [b])

    def test_already_aligned_is_noop_even_when_locked(self):
        a = self.place(x=3.0, group="Base")
        b = self.place(x=3.0)
        self.lock("Base")
        v010.UNDO_STACK.clear()
        res = self.align([a, b], "x", "mean")
        self.assertTrue(res["ok"], res)
        self.assertFalse(res["changed"])
        self.assertEqual(res["changed_count"], 0)
        self.assertEqual(len(v010.UNDO_STACK), 0)

    def test_align_refusals_change_nothing_no_undo(self):
        a = self.place(x=0.0, group="Base")
        b = self.place(x=5.0)
        other = self.place(level="l01_escape", x=9.0)
        self.lock("Base")
        v010.UNDO_STACK.clear()
        cases = [
            {"ids": [b], "axis": "x", "mode": "mean"},   # < 2
            {"ids": [], "axis": "x", "mode": "mean"},
            {"ids": [b, "missing"], "axis": "x", "mode": "mean"},
            {"ids": [b, other], "axis": "x", "mode": "mean"},
            {"ids": [b, a], "axis": "x", "mode": "mean"},  # locked
            {"ids": [b, b], "axis": "x", "mode": "mean"},  # dedupe<2
            {"ids": [f"id{i}" for i in range(1001)],
             "axis": "x", "mode": "mean"},                  # cap
            {"ids": [b, other], "axis": "w", "mode": "mean"},
            {"ids": [b, other], "axis": "x", "mode": "edge"},
            {"ids": [b, other], "axis": None, "mode": "mean"},
            {"ids": [b, other], "mode": "mean"},            # no axis
        ]
        for extra in cases:
            res = self.act({"op": "group_align",
                            "level": "promzona", **extra})
            self.assertFalse(res["ok"], (extra, res))
            self.assertEqual(self.by_id(b)["x"], 5.0, extra)
            self.assertEqual(len(v010.UNDO_STACK), 0, extra)

    def test_corrupt_position_refuses(self):
        a = self.place(x=0.0)
        b = self.place(x=5.0)
        v010.UNDO_STACK.clear()
        for key, val in (("x", "bad"), ("y", None), ("z", True),
                         ("x", float("nan"))):
            old = self.by_id(b).get(key)
            self.by_id(b)[key] = val
            res = self.align([a, b], "x", "mean")
            self.assertFalse(res["ok"], (key, val, res))
            self.assertEqual(self.by_id(a)["x"], 0.0)
            self.by_id(b)[key] = old
        self.assertEqual(len(v010.UNDO_STACK), 0)


class TestDistribute(Case):
    def test_distribute_even_endpoints_stay_order_kept(self):
        a = self.place(x=10.0)
        b = self.place(x=0.0)
        c = self.place(x=1.0)
        d = self.place(x=9.0)
        v010.UNDO_STACK.clear()
        res = self.distribute([a, b, c, d], "x")
        self.assertTrue(res["ok"] and res["changed"], res)
        self.assertEqual(res["span"], [0.0, 10.0])
        self.assertAlmostEqual(res["step"], 3.333)
        # Sorted by x: b(0) c(3.333) d(6.667) a(10).
        self.assertEqual(self.by_id(b)["x"], 0.0)
        self.assertEqual(self.by_id(c)["x"], 3.333)
        self.assertEqual(self.by_id(d)["x"], 6.667)
        self.assertEqual(self.by_id(a)["x"], 10.0)
        self.assertEqual(res["changed_count"], 2)
        self.assertEqual(len(v010.UNDO_STACK), 1)
        self.assertTrue(v010.perform_undo()["ok"])
        self.assertEqual(self.by_id(c)["x"], 1.0)

    def test_distribute_z_axis_and_ties_deterministic(self):
        ids = [self.place(z=z) for z in (0.0, 0.0, 6.0)]
        res = self.distribute(ids, "z")
        self.assertTrue(res["ok"], res)
        zs = sorted(self.by_id(i)["z"] for i in ids)
        self.assertEqual(zs, [0.0, 3.0, 6.0])

    def test_distribute_noops_and_refusals(self):
        a = self.place(x=2.0, group="Base")
        b = self.place(x=2.0)
        c = self.place(x=2.0)
        self.lock("Base")
        v010.UNDO_STACK.clear()
        # Zero span: honest no-op, no undo, even locked.
        res = self.distribute([a, b, c], "x")
        self.assertTrue(res["ok"], res)
        self.assertFalse(res["changed"])
        # Already even: no-op.
        d = self.place(x=0.0)
        e = self.place(x=5.0)
        f = self.place(x=10.0)
        v010.UNDO_STACK.clear()
        res = self.distribute([d, e, f], "x")
        self.assertTrue(res["ok"] and not res["changed"], res)
        self.assertEqual(len(v010.UNDO_STACK), 0)
        # Refusals: < 3, locked member that would move, bad axis.
        for extra in ({"ids": [d, e], "axis": "x"},
                      {"ids": [a, d, f], "axis": "x"},
                      {"ids": [d, e, f], "axis": "q"},
                      {"ids": [d, e, "missing"], "axis": "x"}):
            res = self.act({"op": "group_distribute",
                            "level": "promzona", **extra})
            self.assertFalse(res["ok"], (extra, res))
            self.assertEqual(len(v010.UNDO_STACK), 0, extra)
        self.assertEqual(self.by_id(e)["x"], 5.0)

    def test_ai_rebind_only_for_moved_counted_honestly(self):
        a = self.place(x=0.0)
        b = self.place(x=4.0)
        c = self.place(x=4.0)

        def ai_ok(level, x, y, z):
            return {"level_vertex_id": 11, "game_vertex_id": 22}

        # Align to max: only a moves -> exactly one rebind.
        res = self.align([a, b, c], "x", "max", ai_ok)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["ai_rebound"], 1)
        self.assertEqual((self.by_id(a)["lvid"],
                          self.by_id(a)["gvid"]), (11, 22))

        def ai_fail(level, x, y, z):
            raise RuntimeError("no ai graph")

        res = self.distribute([a, b, c], "x", ai_fail)
        # a/b/c all at x=4: zero span no-op, no rebind attempt.
        self.assertTrue(res["ok"] and not res["changed"], res)
        self.assertEqual(res["ai_rebound"], 0)


class TestWiring(unittest.TestCase):
    def test_frontend_align_distribute_honest_labels(self):
        bar = read("modules/placement_bar.js")
        grp = read("modules/placement_group.js")
        ops = read("modules/placement_group_ops.js")
        render = read("modules/placement_render.js")
        js = bar + "\n" + grp + "\n" + ops + "\n" + render
        for token in ("btnAlignPlacedGroup",
                      "btnDistributePlacedGroup",
                      "selPlacedAlignAxis", "selPlacedAlignMode",
                      "alignSelectedPlacedGroup",
                      "distributeSelectedPlacedGroup",
                      '"group_align"', '"group_distribute"',
                      "object origin", "at least 2",
                      "at least 3", "ringMatMulti"):
            self.assertIn(token, js)
        # Handbook removed 2026-12-21; labels are the buttons in v010.
        self.assertIn("Align Selected", js)
        self.assertIn("Distribute Selected", js)

    def test_hover_highlight_and_focus_wiring(self):
        html = read_shell_js()
        for token in ("hoverRingMesh", "studioHover",
                      "clearStudioHover", "pointerleave",
                      "studioObjectId"):
            self.assertIn(token, html)
        # F frames the whole multi-selection: keepMulti: true lives in the
        # camera module (map_viewport_camera.js), wired from the shell.
        cam = (ROOT / "frontend" / "modules" / "map_viewport_camera.js"
               ).read_text(encoding="utf-8")
        self.assertIn("keepMulti: true", cam)
        self.assertIn("framePlacedSelection", read("modules/placement_render.js"))


if __name__ == "__main__":
    unittest.main()

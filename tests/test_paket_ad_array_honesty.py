from frontend_shell_sources import read_shell_js
"""Paket AD: array placement + honest truncation + camera near.

Array (audit placement row: "kein Array/Copy-Paste"): N
additional copies of every selected placed object, each one
Move-delta step further along -- rows of fence posts/lamps
without N duplicate+move rounds.  Atomic like the other
group ops: validate ids/level/position/lock/count/step
before mutation or undo, one undo step, story_id cleared on
copies, group/rotation/scale preserved.

Same machinery fixes a duplicate bug: copies inherited the
source LVID/GVID even when offset far away, so the Lua
export (alife_create(section, pos, lvid, gvid)) spawned
them with AI ids belonging to the source position.  Both
duplicate and array now rebind AI ids per copy and report
the rebound count honestly.

Honesty fixes in the same package: the spawn list render
cap (350) and the patrol render cap (400) truncated
silently -- a 975-spawn level just ended its list at 350.
Both now say so with exact counts.  The map camera near
plane was a fixed 1 m (clipped close inspection); it now
follows the orbit distance (overview ~1 m, close-up
0.05 m) instead of z-fighting with a fixed small near.
"""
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

    def array(self, ids, count=3, dx=2.0, dy=0.0, dz=0.0, fn=None):
        return self.act({"op": "group_array", "level": "promzona",
                         "ids": ids, "count": count,
                         "dx": dx, "dy": dy, "dz": dz}, fn)

    def by_id(self, oid):
        return next(o for o in v010.CURRENT_STATE["placed_objects"]
                    if o["id"] == oid)

    def lock(self, group):
        res = self.act({"op": "group_state", "level": "promzona",
                        "group": group, "locked": True})
        self.assertTrue(res["ok"], res)


class TestArray(Case):
    def test_array_copies_stepped_one_undo_redo(self):
        a = self.place(x=0.0, z=0.0, group="Base",
                       story_id="prom_case", rot_y=45.0)
        b = self.place(x=10.0, z=5.0)
        v010.UNDO_STACK.clear()
        res = self.array([a, b], count=3, dx=2.0, dz=-1.0)
        self.assertTrue(res["ok"] and res["changed"], res)
        self.assertEqual(res["changed_count"], 6)
        self.assertEqual(res["count"], 3)
        self.assertEqual(len(res["array_ids"]), 6)
        self.assertEqual(res["source_ids"], [a, b])
        copies_a = [self.by_id(i) for i in res["array_ids"][:3]]
        self.assertEqual([(c["x"], c["z"]) for c in copies_a],
                         [(2.0, -1.0), (4.0, -2.0), (6.0, -3.0)])
        # Group/rotation preserved, story_id cleared (unique),
        # fresh ids and array names, originals untouched.
        for c in copies_a:
            self.assertEqual(c["group"], "Base")
            self.assertEqual(c["rot_y"], 45.0)
            self.assertEqual(c["story_id"], "")
            self.assertIn("_array", c["name"])
        self.assertEqual(res["story_ids_cleared"], 3)
        self.assertEqual(self.by_id(a)["x"], 0.0)
        self.assertEqual(
            len(v010.CURRENT_STATE["placed_objects"]), 8)
        self.assertEqual(len(v010.UNDO_STACK), 1)
        self.assertTrue(v010.perform_undo()["ok"])
        self.assertEqual(
            len(v010.CURRENT_STATE["placed_objects"]), 2)
        self.assertTrue(v010.perform_redo()["ok"])
        self.assertEqual(
            len(v010.CURRENT_STATE["placed_objects"]), 8)

    def test_array_ai_rebound_per_copy_counted(self):
        a = self.place(x=0.0, lvid=111, gvid=222)

        def ai_ok(level, x, y, z):
            return {"level_vertex_id": int(x * 10),
                    "game_vertex_id": 900 + int(x)}

        res = self.array([a], count=2, dx=3.0, fn=ai_ok)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["ai_rebound"], 2)
        copies = [self.by_id(i) for i in res["array_ids"]]
        self.assertEqual([(c["lvid"], c["gvid"]) for c in copies],
                         [(30, 903), (60, 906)])

        def ai_fail(level, x, y, z):
            raise RuntimeError("no ai graph")

        res = self.array([a], count=1, dx=3.0, fn=ai_fail)
        self.assertTrue(res["ok"], res)
        # Honest zero: copy keeps inherited ids, count says so.
        self.assertEqual(res["ai_rebound"], 0)
        self.assertEqual(self.by_id(res["array_ids"][0])["lvid"],
                         111)

    def test_duplicate_rebinds_ai_ids_regression(self):
        # Before Paket AD the copy kept lvid/gvid 111/222 at a
        # position 50 m away; the export spawned it with the
        # source's AI ids.
        a = self.place(x=0.0, lvid=111, gvid=222)

        def ai_ok(level, x, y, z):
            return {"level_vertex_id": 555,
                    "game_vertex_id": 666}

        res = self.act({"op": "group_duplicate",
                        "level": "promzona", "ids": [a],
                        "dx": 50.0, "dy": 0.0, "dz": 0.0}, ai_ok)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["ai_rebound"], 1)
        dup = self.by_id(res["duplicated_ids"][0])
        self.assertEqual((dup["x"], dup["lvid"], dup["gvid"]),
                         (50.0, 555, 666))
        self.assertIn("_copy_", dup["name"])

    def test_array_refusals_change_nothing_no_undo(self):
        a = self.place(x=0.0, group="Base")
        b = self.place(x=5.0)
        other = self.place(level="l01_escape", x=9.0)
        self.lock("Base")
        v010.UNDO_STACK.clear()
        before = len(v010.CURRENT_STATE["placed_objects"])
        cases = [
            {"ids": [b], "count": 0, "dx": 1.0},
            {"ids": [b], "count": 101, "dx": 1.0},
            {"ids": [b], "count": 2.5, "dx": 1.0},
            {"ids": [b], "count": "3", "dx": 1.0},
            {"ids": [b], "count": True, "dx": 1.0},
            {"ids": [b], "dx": 1.0},                    # no count
            {"ids": [b], "count": 3, "dx": 0.0},         # zero step
            {"ids": [b], "count": 100, "dx": 200.0},     # span cap
            {"ids": [b], "count": 3, "dx": "bad"},
            {"ids": [b, "missing"], "count": 3, "dx": 1.0},
            {"ids": [b, other], "count": 3, "dx": 1.0},
            {"ids": [b, a], "count": 3, "dx": 1.0},      # locked
            {"ids": [], "count": 3, "dx": 1.0},
        ]
        for extra in cases:
            body = {"op": "group_array", "level": "promzona",
                    "dy": 0.0, "dz": 0.0, **extra}
            res = self.act(body)
            self.assertFalse(res["ok"], (extra, res))
            self.assertEqual(
                len(v010.CURRENT_STATE["placed_objects"]),
                before, extra)
            self.assertEqual(len(v010.UNDO_STACK), 0, extra)

    def test_array_placed_limit_and_corrupt_position(self):
        a = self.place(x=0.0)
        b = self.place(x=5.0)
        old = v010.MAX_PLACED_OBJECTS
        v010.MAX_PLACED_OBJECTS = 5
        self.addCleanup(setattr, v010, "MAX_PLACED_OBJECTS", old)
        v010.UNDO_STACK.clear()
        # 2 sources x 2 copies = 4 new -> 6 > limit 5: refuse all.
        res = self.array([a, b], count=2, dx=1.0)
        self.assertFalse(res["ok"], res)
        self.assertEqual(res["code"], "PLACED_OBJECTS_LIMIT")
        self.assertEqual(
            len(v010.CURRENT_STATE["placed_objects"]), 2)
        self.assertEqual(len(v010.UNDO_STACK), 0)
        v010.MAX_PLACED_OBJECTS = old
        self.by_id(b)["x"] = "bad"
        res = self.array([a, b], count=2, dx=1.0)
        self.assertFalse(res["ok"], res)
        self.assertEqual(
            len(v010.CURRENT_STATE["placed_objects"]), 2)


class TestWiring(unittest.TestCase):
    def test_frontend_array_wiring_and_honest_labels(self):
        js = (ROOT / "frontend" / "modules" / "placement_group_ops.js").read_text(
            encoding="utf-8") + "\n" + (
            ROOT / "frontend" / "modules" / "placement_group_list.js").read_text(
            encoding="utf-8")
        for token in ("btnArrayPlacedGroup",
                      "inpPlacedArrayCount",
                      "arraySelectedPlacedGroup",
                      '"group_array"',
                      "additional copies per selected object",
                      "step is 0/0/0",
                      "AI ids rebound for"):
            self.assertIn(token, js)
        # Handbook removed 2026-12-21; label is the button in v010.
        self.assertIn("Array Selected", js)

    def test_spawn_patrol_truncation_and_dynamic_near(self):
        state = (ROOT / "frontend" / "modules" / "map_viewport_render.js"
                 ).read_text(encoding="utf-8")
        ent = (ROOT / "frontend" / "modules" / "map_viewport_level_entities.js"
               ).read_text(encoding="utf-8")
        html = read_shell_js()
        # Spawn/patrol list truncation honesty now lives in the render module
        # and the patrol note in the load finalization module.
        for token in ("SPAWN_GROUP_RENDER_CAP", "spawn-chips",
                      "No spawns match", "Show more"):
            self.assertIn(token, state)
        self.assertIn("Patrols shown 400/", ent)
        # Dynamic near plane follows orbit distance (shell animate loop).
        self.assertIn("orbitDist / 200", html)
        self.assertIn("wantNear", html)


if __name__ == "__main__":
    unittest.main()

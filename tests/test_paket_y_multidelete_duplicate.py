"""Paket Y: atomic multi-delete + multi-duplicate.

Prioritization (honest): the release blockers all need Nils'
machine (playtest, Windows DLL, CI, version bump at release
time), dialog/spawn-catalog depth needs base configs the test
data does not have, and trash rotation is Nils' deletion
decision.  The biggest solvable editor gap left after Paket X
(multi-move) was that multi-select still could not delete or
duplicate -- base building (Promzone) needs both, one-by-one
was the only way.  Duplicate must never copy story_id (unique
identity in the export).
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
                "x": 1.0, "y": 2.0, "z": 3.0, "level": level}
        body.update(kw)
        res = v010.handle_placement_action(body)
        self.assertTrue(res["ok"], res)
        return res["object"]["id"]

    def act(self, body):
        return v010.handle_placement_action(body)

    def objs(self):
        return v010.CURRENT_STATE["placed_objects"]

    def lock(self, group):
        res = self.act({"op": "group_state", "level": "promzona",
                        "group": group, "locked": True})
        self.assertTrue(res["ok"], res)


class TestGroupDelete(Case):
    def test_delete_many_one_undo_redo(self):
        ids = [self.place(x=float(i)) for i in range(3)]
        keep = self.place(x=99.0)
        v010.UNDO_STACK.clear()
        res = self.act({"op": "group_delete", "level": "promzona",
                        "ids": ids + [ids[0]]})
        self.assertTrue(res["ok"] and res["changed"], res)
        self.assertEqual(res["changed_count"], 3)
        self.assertEqual([o["id"] for o in self.objs()], [keep])
        self.assertEqual(len(v010.UNDO_STACK), 1)
        self.assertTrue(v010.perform_undo()["ok"])
        self.assertEqual(len(self.objs()), 4)
        self.assertTrue(v010.perform_redo()["ok"])
        self.assertEqual([o["id"] for o in self.objs()], [keep])

    def test_refusals_change_nothing_no_undo(self):
        a = self.place(group="Base")
        b = self.place(x=5.0)
        other = self.place(level="l01_escape")
        self.lock("Base")
        v010.UNDO_STACK.clear()
        cases = [
            {"ids": []}, {"ids": "x"}, {"ids": [123]},
            {"ids": [""]}, {"ids": ["x" * 257]},
            {"ids": [b, "missing"]},          # missing
            {"ids": [b, other]},              # wrong level
            {"ids": [b, a]},                  # locked member
            {"ids": [f"id{i}" for i in range(1001)]},  # cap
        ]
        for extra in cases:
            res = self.act({"op": "group_delete",
                            "level": "promzona", **extra})
            self.assertFalse(res["ok"], (extra, res))
            self.assertEqual(len(self.objs()), 3, extra)
            self.assertEqual(len(v010.UNDO_STACK), 0, extra)


class TestGroupDuplicate(Case):
    def test_duplicate_offset_fresh_identity_story_cleared(self):
        a = self.place(x=0.0, group="Base", story_id="base_case",
                       name="case_a", rot_y=45.0, scale=1.5)
        b = self.place(x=4.0, group="Base")
        v010.UNDO_STACK.clear()
        res = self.act({"op": "group_duplicate",
                        "level": "promzona", "ids": [a, b],
                        "dx": 10.0, "dy": 0.5, "dz": -2.0})
        self.assertTrue(res["ok"] and res["changed"], res)
        self.assertEqual(res["changed_count"], 2)
        self.assertEqual(res["story_ids_cleared"], 1)
        self.assertEqual(len(self.objs()), 4)
        self.assertEqual(len(v010.UNDO_STACK), 1)
        copies = [o for o in self.objs()
                  if o["id"] in res["duplicated_ids"]]
        self.assertEqual(len(copies), 2)
        self.assertTrue(all(c["id"] not in (a, b) for c in copies))
        self.assertEqual(len({c["name"] for c in copies}), 2)
        self.assertTrue(all(c["story_id"] == "" for c in copies))
        ca = next(c for c in copies
                  if c["name"].startswith("case_a_copy_"))
        self.assertEqual((ca["x"], ca["y"], ca["z"]),
                         (10.0, 2.5, 1.0))
        self.assertEqual((ca["group"], ca["rot_y"], ca["scale"]),
                         ("Base", 45.0, 1.5))
        # Originals untouched, story_id intact.
        orig = next(o for o in self.objs() if o["id"] == a)
        self.assertEqual(orig["story_id"], "base_case")
        self.assertTrue(v010.perform_undo()["ok"])
        self.assertEqual(len(self.objs()), 2)

    def test_duplicate_in_place_zero_offset(self):
        a = self.place()
        res = self.act({"op": "group_duplicate",
                        "level": "promzona", "ids": [a]})
        self.assertTrue(res["ok"], res)
        self.assertEqual(len(self.objs()), 2)

    def test_refusals_change_nothing_no_undo(self):
        a = self.place(group="Base")
        b = self.place(x=5.0)
        other = self.place(level="l01_escape")
        # Corrupt position must refuse, not crash/copy garbage.
        self.objs()[1]["x"] = "bad"
        self.lock("Base")
        v010.UNDO_STACK.clear()
        cases = [
            {"ids": []}, {"ids": [b, "missing"]},
            {"ids": [b, other]}, {"ids": [a]},       # locked
            {"ids": [b]},                              # bad pos
            {"ids": [b], "dx": "x"},
            {"ids": [b], "dx": float("nan")},
            {"ids": [b], "dx": True},
            {"ids": [b], "dx": 10001.0},
        ]
        for extra in cases:
            res = self.act({"op": "group_duplicate",
                            "level": "promzona", **extra})
            self.assertFalse(res["ok"], (extra, res))
            self.assertEqual(len(self.objs()), 3, extra)
            self.assertEqual(len(v010.UNDO_STACK), 0, extra)

    def test_placed_cap_refuses_whole_duplicate(self):
        a = self.place()
        b = self.place(x=5.0)
        old = v010.MAX_PLACED_OBJECTS
        v010.MAX_PLACED_OBJECTS = 3
        self.addCleanup(setattr, v010, "MAX_PLACED_OBJECTS", old)
        v010.UNDO_STACK.clear()
        res = self.act({"op": "group_duplicate",
                        "level": "promzona", "ids": [a, b]})
        self.assertFalse(res["ok"], res)
        self.assertEqual(res["code"], "PLACED_OBJECTS_LIMIT")
        self.assertEqual(len(self.objs()), 2)
        self.assertEqual(len(v010.UNDO_STACK), 0)


class TestWiring(unittest.TestCase):
    def test_frontend_buttons_and_ops(self):
        bar = (ROOT / "frontend" / "modules" / "placement_bar.js").read_text(
            encoding="utf-8")
        grp = (ROOT / "frontend" / "modules" / "placement_group.js").read_text(
            encoding="utf-8")
        ops = (ROOT / "frontend" / "modules" / "placement_group_ops.js").read_text(
            encoding="utf-8")
        clipboard = (ROOT / "frontend" / "modules" / "placement_group_clipboard.js").read_text(
            encoding="utf-8")
        js = bar + "\n" + grp + "\n" + ops + "\n" + clipboard
        for token in ("btnDuplicatePlacedGroup",
                      "btnDeletePlacedGroup",
                      "duplicateSelectedPlacedGroup",
                      "deleteSelectedPlacedGroup",
                      '"group_duplicate"', '"group_delete"',
                      "story_id cleared"):
            self.assertIn(token, js)
        self.assertNotIn("rotate/delete need a single", js)


if __name__ == "__main__":
    unittest.main()

from pro_tabs_sources import read_pro_tabs_js
"""Paket AE: copy/paste placed objects + select all + honesty.

Copy/paste was the last open half of the audit placement row
("kein Array/Copy-Paste"; Paket AD closed Array).  The
clipboard snapshot survives a level switch in the frontend, so
a built base can be pasted into another level -- the GVID/LVID
question Paket AD left open is answered honestly: clipboard
AI ids are never read, pasted objects start at lvid/gvid 0
and are rebound at the paste position, with ai_ids_missing
reporting how many got no fresh ids (no level.ai mounted).
story_id is cleared and counted, locked target groups refuse
the whole paste, everything validates before mutation/undo.

Same package: Select All (Ctrl+A, respects the search/group
filter and says filtered-vs-total) and the last silent list
truncations (particles 300, SDK-0.7 items 250) plus graph
validation silently seeing only the first 2000 spawns.
"""
import pathlib
import sys
import tempfile
import unittest
from frontend_shell_sources import read_shell_js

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

    def entry(self, **kw):
        base = {"name": "case_a", "section": "quest_case_01",
                "mesh": "dynamics\\quest\\box.ogf",
                "category": "item", "group": "Base",
                "x": 1.0, "y": 2.0, "z": 3.0,
                "rot_y": 45.0, "scale": 1.0, "story_id": ""}
        base.update(kw)
        return base

    def paste(self, objects, level="promzona", fn=None, **kw):
        body = {"op": "group_paste", "level": level,
                "objects": objects, "dx": 0.0, "dy": 0.0,
                "dz": 0.0}
        body.update(kw)
        return v010.handle_placement_action(body, fn)

    def objs(self):
        return v010.CURRENT_STATE["placed_objects"]


class TestPaste(Case):
    def test_paste_offset_fresh_ids_one_undo_redo(self):
        res = self.paste(
            [self.entry(story_id="prom_case"),
             self.entry(name="case_b", x=5.0)],
            dx=10.0, dz=-1.0, source_level="promzona")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["changed_count"], 2)
        self.assertFalse(res["cross_level"])
        self.assertEqual(res["story_ids_cleared"], 1)
        # No AI callback: honestly all missing, ids start at 0.
        self.assertEqual(res["ai_rebound"], 0)
        self.assertEqual(res["ai_ids_missing"], 2)
        pasted = self.objs()
        self.assertEqual(len(pasted), 2)
        a, b = pasted
        self.assertEqual((a["x"], a["y"], a["z"]), (11.0, 2.0, 2.0))
        self.assertEqual((b["x"], b["z"]), (15.0, 2.0))
        self.assertTrue(a["name"].startswith("case_a_paste_"))
        self.assertNotEqual(a["id"], b["id"])
        self.assertEqual(a["story_id"], "")
        self.assertEqual((a["lvid"], a["gvid"]), (0, 0))
        self.assertEqual(a["group"], "Base")
        self.assertEqual(a["rot_y"], 45.0)
        self.assertEqual(len(v010.UNDO_STACK), 1)
        # Undo removes the whole paste, redo restores it.
        self.assertTrue(v010.perform_undo()["ok"])
        self.assertEqual(self.objs(), [])
        self.assertTrue(v010.perform_redo()["ok"])
        self.assertEqual(len(self.objs()), 2)

    def test_cross_level_paste_rebinds_ai_ignores_clipboard_ids(self):
        seen = []

        def fake_ai(level, x, y, z):
            seen.append((level, x, y, z))
            return {"level_vertex_id": 777,
                    "game_vertex_id": 888}

        res = self.paste(
            [self.entry(lvid=111, gvid=222)],
            level="l03_agroprom", source_level="promzona",
            fn=fake_ai)
        self.assertTrue(res["ok"], res)
        self.assertTrue(res["cross_level"])
        self.assertEqual(res["ai_rebound"], 1)
        self.assertEqual(res["ai_ids_missing"], 0)
        self.assertEqual(seen, [("l03_agroprom", 1.0, 2.0, 3.0)])
        obj = self.objs()[0]
        self.assertEqual(obj["level"], "l03_agroprom")
        # Clipboard ids (111/222) never used; fresh ones instead.
        self.assertEqual((obj["lvid"], obj["gvid"]), (777, 888))

    def test_locked_target_group_refuses_whole_paste(self):
        # A group only carries lock state with a member object.
        res = v010.handle_placement_action({
            "op": "place", "section": "quest_case_01",
            "x": 0.0, "y": 0.0, "z": 0.0, "level": "promzona",
            "group": "Base", "name": "member"})
        self.assertTrue(res["ok"], res)
        res = v010.handle_placement_action({
            "op": "group_state", "level": "promzona",
            "group": "Base", "locked": True})
        self.assertTrue(res["ok"], res)
        undo_before = len(v010.UNDO_STACK)
        res = self.paste([self.entry(group="Free"),
                          self.entry(name="x", group="Base")])
        self.assertFalse(res["ok"], res)
        self.assertEqual(len(self.objs()), 1)  # only the member
        self.assertEqual(len(v010.UNDO_STACK), undo_before)

    def test_refusals_without_mutation_or_undo(self):
        bad = [
            [],                                   # empty clipboard
            "nope",                               # not a list
            [self.entry()] * 1001,                # over cap
            ["nope"],                             # entry not dict
            [self.entry(section="")],             # empty section
            [self.entry(section=42)],             # section type
            [self.entry(name="x" * 257)],         # name cap
            [self.entry(group="g" * 65)],         # group cap
            [self.entry(x="1")],                  # string position
            [self.entry(x=True)],                 # bool position
            [self.entry(y=float("nan"))],         # NaN
            [self.entry(z=float("inf"))],         # Inf
            [self.entry(scale=0)],                # scale bounds
            [self.entry(scale=21)],
            [self.entry(rot_y="45")],             # string yaw
            [{k: v for k, v in self.entry().items()
              if k != "x"}],                      # missing x
        ]
        for objects in bad:
            res = self.paste(objects)
            self.assertFalse(res["ok"], objects)
            self.assertEqual(self.objs(), [])
            self.assertEqual(len(v010.UNDO_STACK), 0)
        # Bad offset / source_level refuse too.
        for kw in ({"dx": 10001.0}, {"dy": "up"},
                   {"source_level": "s" * 129},
                   {"source_level": 42}):
            res = self.paste([self.entry()], **kw)
            self.assertFalse(res["ok"], kw)
            self.assertEqual(self.objs(), [])
            self.assertEqual(len(v010.UNDO_STACK), 0)

    def test_placed_limit_refuses_whole_paste(self):
        old = v010.MAX_PLACED_OBJECTS
        v010.MAX_PLACED_OBJECTS = 1
        self.addCleanup(setattr, v010, "MAX_PLACED_OBJECTS", old)
        res = self.paste([self.entry(), self.entry(name="b")])
        self.assertFalse(res["ok"], res)
        self.assertEqual(self.objs(), [])
        self.assertEqual(len(v010.UNDO_STACK), 0)

    def test_defaults_for_optional_fields(self):
        res = self.paste([{"section": "quest_case_01",
                           "x": 0, "y": 0, "z": 0}])
        self.assertTrue(res["ok"], res)
        obj = self.objs()[0]
        self.assertEqual(obj["category"], "npc")
        self.assertEqual(obj["group"], "")
        self.assertEqual(obj["rot_y"], 0.0)
        self.assertEqual(obj["scale"], 1.0)
        self.assertTrue(obj["name"].startswith(
            "quest_case_01_paste_"))


class TestFrontendWiring(unittest.TestCase):
    def read(self, rel):
        return (ROOT / rel).read_text(encoding="utf-8")

    def test_copy_paste_select_all_wiring(self):
        bar = self.read("frontend/modules/placement_bar.js")
        grp = self.read("frontend/modules/placement_group.js")
        clipboard = self.read("frontend/modules/placement_group_clipboard.js")
        state = self.read("frontend/modules/placement_state.js")
        js = bar + "\n" + grp + "\n" + clipboard + "\n" + state
        for token in ("btnCopyPlacedGroup", "btnPastePlacedGroup",
                      "btnSelectAllPlaced",
                      "window.copySelectedPlacedGroup",
                      "window.pastePlacedClipboard",
                      "window.selectAllPlacedObjects",
                      "studioPlacedClipboard", '"group_paste"',
                      "ai_ids_missing", "cross_level"):
            self.assertIn(token, js)
        index_js = read_shell_js()
        index_html = self.read("frontend/index.html")
        for token in ("copySelectedPlacedGroup",
                      "pastePlacedClipboard",
                      "selectAllPlacedObjects"):
            self.assertIn(token, index_js)
        # §4.1: shortcut hints are no longer a canvas HUD paragraph
        # (#mapHud removed); they live in the shortcuts modal (?).
        self.assertNotIn("Ctrl+C/V: Copy/Paste Placed", index_html)
        self.assertNotIn("Ctrl+A: Select All Placed", index_html)
        tabs = read_pro_tabs_js()
        # Shortcuts tab lists the keys (handbook removed 2026-12-21).
        self.assertIn("Ctrl/Cmd + C", tabs)
        self.assertIn("Ctrl/Cmd + A", tabs)

    def test_no_silent_truncation_left(self):
        tabs = read_pro_tabs_js()
        self.assertNotIn("]).slice(0, 2000)", tabs)
        module = self.read("frontend/modules/particles_panel.js")
        self.assertIn("Showing first ${filtered.length} of "
                      "${matching.length} particles", module)
        self.assertIn("No particles match", module)
        self.assertNotIn("Showing first ${filtered.length} of ", tabs)
        self.assertNotIn("No particles match", tabs)
        # M2.3 slice 16: the SDK07 list render (truncation notice + empty
        # state) moved verbatim into frontend/modules/sdk07_tab.js; the
        # monolith keeps only a thin delegate.
        sdk07 = self.read("frontend/modules/sdk07_tab.js")
        self.assertIn("Showing first ${shownSdk07.length} of "
                      "${items.length} entries", sdk07)
        self.assertIn("No entries match the search", sdk07)
        self.assertIn("window.createStudioSdk07Tab", tabs)
        self.assertIn("modules/sdk07_tab.js", self.read("frontend/index.html"))


if __name__ == "__main__":
    unittest.main()

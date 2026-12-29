"""Paket AH: per-object hide/solo, level-load cancel, cloner panel.

Prioritisation (docs/AUDIT.md Paket AH): the release blockers
still need Nils' machine.  The largest solvable remainders were
the audit P1 rows "Lade-Pipeline mit Progress/Abbrechen"
(progress existed since Paket P, cancelling did not) and
"Quest-Item-Flow ohne Prompts" (the cloner was three stacked
window.prompt dialogs), plus the P2 layer row "keine
Per-Objekt-Hide/Solo" (only group hide existed).

Backend visibility is tested for real; the frontend logic
cores (quest-wire hidden check, cloner validation) are
extracted from the shipped files and executed under Node.
Load-cancel wiring that needs a browser is pinned by string
checks and the headless sight check in docs/AUDIT.md.
"""
import pathlib
import subprocess
import sys
import tempfile
import unittest
from frontend_shell_sources import read_shell_js

from v010_sources import read_v010_alpha_js
ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
sys.path.insert(0, str(ROOT / "backend"))

import v010_core_service as v010  # noqa: E402

from studio_autosave_testkit import patch_shared_autosave_globals  # noqa: E402


def read(name):
    return (FE / name).read_text(encoding="utf-8")


def extract(text, start, end):
    i = text.index(start)
    j = text.index(end, i)
    return text[i:j]


def run_node(code):
    proc = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=30)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return proc.stdout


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

    def act(self, body):
        return v010.handle_placement_action(body)

    def obj(self, obj_id):
        return next(o for o in v010.CURRENT_STATE["placed_objects"]
                    if o["id"] == obj_id)


class TestObjectVisibility(Case):
    def test_hide_show_solo_show_all_and_undo(self):
        a = self.place(x=0)
        b = self.place(x=5)
        c = self.place(x=9)
        other = self.place(level="l01_escape", x=1)
        undo_before = len(v010.UNDO_STACK)

        res = self.act({"op": "object_visibility", "mode": "hide",
                        "level": "promzona", "ids": [a, b]})
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["changed_count"], 2)
        self.assertEqual(res["hidden_count"], 2)
        self.assertIs(self.obj(a)["hidden"], True)
        self.assertNotIn("hidden", self.obj(c))
        self.assertEqual(len(v010.UNDO_STACK), undo_before + 1)

        # No-op: hiding the already hidden consumes no undo.
        res = self.act({"op": "object_visibility", "mode": "hide",
                        "level": "promzona", "ids": [a]})
        self.assertTrue(res["ok"], res)
        self.assertFalse(res["changed"])
        self.assertEqual(res["changed_count"], 0)
        self.assertEqual(len(v010.UNDO_STACK), undo_before + 1)

        # Solo shows the selection, hides the rest of the level,
        # and never touches other levels.
        res = self.act({"op": "object_visibility", "mode": "solo",
                        "level": "promzona", "ids": [b]})
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["changed_count"], 2)  # a stays, b shows, c hides
        self.assertEqual(res["hidden_count"], 2)
        self.assertNotIn("hidden", self.obj(b))
        self.assertIs(self.obj(a)["hidden"], True)
        self.assertIs(self.obj(c)["hidden"], True)
        self.assertNotIn("hidden", self.obj(other))

        res = self.act({"op": "object_visibility",
                        "mode": "show_all", "level": "promzona"})
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["changed_count"], 2)
        self.assertEqual(res["hidden_count"], 0)
        for oid in (a, b, c):
            self.assertNotIn("hidden", self.obj(oid))

        # One undo step restores the pre-show-all visibility.
        undo = v010.perform_undo()
        self.assertTrue(undo["ok"], undo)
        self.assertIs(self.obj(a)["hidden"], True)
        self.assertIs(self.obj(c)["hidden"], True)
        self.assertNotIn("hidden", self.obj(b))

    def test_refusals_change_nothing(self):
        a = self.place()
        undo_before = len(v010.UNDO_STACK)
        for body in (
            {"op": "object_visibility", "mode": "bogus",
             "level": "promzona", "ids": [a]},
            {"op": "object_visibility", "level": "promzona",
             "ids": [a]},
            {"op": "object_visibility", "mode": "hide",
             "level": "promzona", "ids": []},
            {"op": "object_visibility", "mode": "hide",
             "level": "promzona", "ids": ["missing"]},
            {"op": "object_visibility", "mode": "solo",
             "level": "l01_escape", "ids": [a]},  # wrong level
            {"op": "object_visibility", "mode": "hide",
             "level": "promzona", "ids": [a, 42]},
        ):
            res = self.act(body)
            self.assertFalse(res["ok"], body)
            self.assertNotIn("hidden", self.obj(a))
            self.assertEqual(len(v010.UNDO_STACK), undo_before)

    def test_copies_start_visible(self):
        a = self.place(x=0)
        self.act({"op": "object_visibility", "mode": "hide",
                  "level": "promzona", "ids": [a]})
        res = self.act({"op": "group_duplicate",
                        "level": "promzona", "ids": [a],
                        "dx": 3, "dy": 0, "dz": 0})
        self.assertTrue(res["ok"], res)
        copy_id = res["duplicated_ids"][0]
        self.assertNotIn("hidden", self.obj(copy_id))
        self.assertIs(self.obj(a)["hidden"], True)

    def test_hidden_sanitize_and_payload_validation(self):
        # Load path: only hidden=true survives; junk degrades to
        # visible instead of hiding an unfindable object.
        import json
        state = v010._default_state("default")
        state["placed_objects"] = [
            {"id": "a", "level": "promzona", "name": "a",
             "x": 0.0, "y": 0.0, "z": 0.0, "hidden": True},
            {"id": "b", "level": "promzona", "name": "b",
             "x": 0.0, "y": 0.0, "z": 0.0, "hidden": "yes"},
            {"id": "c", "level": "promzona", "name": "c",
             "x": 0.0, "y": 0.0, "z": 0.0, "hidden": False},
        ]
        autosave = (v010.PROJECTS_DIR / "default" / "autosave")
        autosave.mkdir(parents=True)
        (autosave / "state_latest.json").write_text(
            json.dumps(state), encoding="utf-8")
        loaded = v010.load_autosave_state("default")
        by_id = {o["id"]: o for o in loaded["placed_objects"]}
        self.assertIs(by_id["a"]["hidden"], True)
        self.assertNotIn("hidden", by_id["b"])
        self.assertNotIn("hidden", by_id["c"])
        # Payload path rejects a non-boolean hidden outright.
        res = v010.save_autosave_payload({
            "placed_objects": [
                {"id": "x", "level": "l01_escape", "name": "x",
                 "x": 0.0, "y": 0.0, "z": 0.0, "hidden": "yes"}]})
        self.assertFalse(res["ok"], res)
        self.assertIn("hidden", str(res))


class TestFrontendLogic(unittest.TestCase):
    def test_quest_wire_hidden_per_object_and_group(self):
        out = run_node(
            "const wire = require(%r);\n" % str(
                FE / "studio_quest_wire.js")
            + """
const gs = {promzona: {Base: {visible: false, locked: false}}};
const objs = [
  {id: "a", level: "promzona", group: ""},
  {id: "b", level: "promzona", group: "", hidden: true},
  {id: "c", level: "promzona", group: "Base"},
  {id: "d", level: "promzona", group: "", hidden: "yes"},
];
console.log(JSON.stringify({
  shown: wire.placedObjectsShownIn3D(objs, gs).map(o => o.id),
  hiddenB: wire.isPlacedObjectHidden(objs[1], gs),
  hiddenD: wire.isPlacedObjectHidden(objs[3], gs),
}));
""")
        self.assertIn('"shown":["a","d"]', out)
        self.assertIn('"hiddenB":true', out)
        # Only strict true hides; junk values stay visible.
        self.assertIn('"hiddenD":false', out)

    def test_cloner_validation_and_inv_name(self):
        seg = read("modules/studio_segment_nav_cloner.js")
        core = extract(seg, "function clonerSanitizeSectionId",
                       "function ensureQuestItemClonerPanel")
        out = run_node(core + """
console.log(JSON.stringify([
  clonerValidateInput("box_black", "quest_case_custom", "My Case"),
  clonerValidateInput("box_black", "  My Case! ", ""),
  clonerValidateInput("box_black", "9lives", ""),
  clonerValidateInput("box_black", "   ", "x"),
  clonerValidateInput("", "quest_x", "x"),
]));
""")
        self.assertIn('"section":"quest_case_custom"', out)
        self.assertIn('"invName":"st_quest_case_custom_name"', out)
        self.assertIn('"section":"my_case"', out)
        self.assertIn('"sanitized":true', out)
        self.assertIn('"section":"q_9lives"', out)
        self.assertEqual(out.count('"ok":false'), 2)
        # The display name is never sent as inv_name any more.
        self.assertNotIn("inv_name: invName", seg)
        self.assertNotIn("inv_name: v.name", seg)
        self.assertIn("name_en: v.name", seg)

    def test_no_prompt_cloner_and_panel_wiring(self):
        seg = read("modules/studio_segment_nav_cloner.js")
        self.assertNotIn("window.prompt(", seg)
        for token in ("questItemClonerPanel", "selClonerTemplate",
                      "inpClonerSection", "inpClonerName",
                      "lblClonerPreview", "btnClonerClone",
                      "data.replaced"):
            self.assertIn(token, seg)

    def test_visibility_ui_wiring(self):
        bar = read("modules/placement_bar.js")
        grp = read("modules/placement_group.js")
        state = read("modules/placement_group_state.js")
        lst = read("modules/placement_group_list.js")
        vg = bar + "\n" + grp + "\n" + state + "\n" + lst
        for token in ("btnHidePlacedGroup", "btnSoloPlacedGroup", "btnShowAllPlaced",
                      "lblPlacedHiddenCount", "setPlacedObjectVisibility",
                      'op: "object_visibility"', "[hidden]"):
            self.assertIn(token, vg)

    def test_load_cancel_wiring(self):
        lvl = (ROOT / "frontend" / "modules" / "map_viewport_level.js"
               ).read_text(encoding="utf-8")
        for token in ("btnCancelLevelLoad", "cancelLevelLoad",
                      "new AbortController()",
                      "{ signal: loadSignal }",
                      "Level load cancelled",
                      "_throwIfCancelled"):
            self.assertIn(token, lvl)
        # All four level-data fetches carry the signal: CFORM and spawns
        # directly, geom/AI via the Paket AP _optionalFetch helper (one
        # signal site covering both).  That yields three literal
        # "{ signal: loadSignal }" sites: the _optionalFetch definition
        # plus the CFORM and spawn fetches.
        self.assertEqual(lvl.count("{ signal: loadSignal }"), 3)
        self.assertIn("_optionalFetch(`/api/level_geom/", lvl)
        self.assertIn("_optionalFetch(`/api/level_ai/", lvl)

    def test_controls_exist_in_frontend(self):
        # Handbook removed 2026-12-21; pin the real controls instead.
        bar = read("modules/placement_bar.js")
        v010 = read_v010_alpha_js()
        index = read_shell_js()
        for token in ("Hide Selected", "Solo Selected", "Show All"):
            self.assertIn(token, bar)
        self.assertEqual(v010.count("window.scrubGermanStrings?.();"), 0)
        self.assertNotIn("/modules/german_scrubber.js", index)
        self.assertIn("Cancel load", read("modules/map_viewport_level.js"))


if __name__ == "__main__":
    unittest.main()

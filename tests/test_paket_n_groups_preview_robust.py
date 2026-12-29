from frontend_shell_sources import read_shell_js
from v010_sources import read_v010_alpha_js
"""Paket N: group depth (multi-select assignment, persisted
per-level+group visibility/lock), preview-panel honesty, and
fuzz/stress caps on the graph/config-index/persistence APIs."""
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import config_index_builder as builder  # noqa: E402
import config_index_service as cfg  # noqa: E402
import config_index_texts as texts  # noqa: E402
import graph_persistence as gp  # noqa: E402
import v010_core_service as v010  # noqa: E402

from studio_autosave_testkit import patch_shared_autosave_globals  # noqa: E402


class GroupStateCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name)

        def patch_mod(mod, name, value):
            old = getattr(mod, name)
            setattr(mod, name, value)
            self.addCleanup(setattr, mod, name, old)

        patch_shared_autosave_globals(
            patch_mod, self.root, extra_state={"active_level": "promzona"})

    def place(self, level="promzona", **kw):
        body = {"op": "place", "section": "quest_case_01",
                "x": 1.0, "y": 2.0, "z": 3.0, "level": level}
        body.update(kw)
        res = v010.handle_placement_action(body)
        self.assertTrue(res["ok"], res)
        return res["object"]["id"]

    def act(self, body):
        return v010.handle_placement_action(body)

    def groups_of(self):
        return {o["id"]: o.get("group", "")
                for o in v010.CURRENT_STATE["placed_objects"]}


class TestMultiSelectAssign(GroupStateCase):
    def test_assign_many_atomically_and_undo(self):
        ids = [self.place(x=i) for i in range(3)]
        other = self.place(level="l01_escape")
        v010.UNDO_STACK.clear()
        res = self.act({"op": "group_assign", "level": "promzona",
                        "ids": ids + [ids[0]], "group": "Base"})
        self.assertTrue(res["ok"] and res["changed"], res)
        self.assertEqual(res["changed_count"], 3)
        self.assertEqual(set(self.groups_of().values()), {"Base", ""})
        self.assertEqual(len(v010.UNDO_STACK), 1)  # one undo step
        self.assertTrue(v010.perform_undo()["ok"])
        self.assertEqual(set(self.groups_of().values()), {""})
        self.assertTrue(v010.perform_redo()["ok"])
        self.assertEqual(self.groups_of()[ids[0]], "Base")
        # No-op re-assign consumes no undo.
        depth = len(v010.UNDO_STACK)
        res = self.act({"op": "group_assign", "level": "promzona",
                        "ids": ids, "group": "Base"})
        self.assertTrue(res["ok"] and not res["changed"], res)
        self.assertEqual(len(v010.UNDO_STACK), depth)
        self.assertEqual(self.groups_of()[other], "")

    def test_assign_refuses_whole_batch_on_bad_id(self):
        ids = [self.place(x=i) for i in range(2)]
        wrong_level = self.place(level="l01_escape")
        v010.UNDO_STACK.clear()
        for bad_ids, code in (
                (ids + ["obj_missing"], "OBJ_NOT_FOUND"),
                (ids + [wrong_level], "INVALID_PLACEMENT_PAYLOAD"),
                ([], "INVALID_PLACEMENT_PAYLOAD"),
                ("not-a-list", "INVALID_PLACEMENT_PAYLOAD"),
                ([42], "INVALID_PLACEMENT_PAYLOAD"),
                (["x"] * (v010.MAX_GROUP_ASSIGN_IDS + 1),
                 "INVALID_PLACEMENT_PAYLOAD")):
            res = self.act({"op": "group_assign", "level": "promzona",
                            "ids": bad_ids, "group": "Base"})
            self.assertFalse(res["ok"], bad_ids)
            self.assertEqual(res["code"], code, res)
            self.assertEqual(set(self.groups_of().values()), {""})
            self.assertEqual(v010.UNDO_STACK, [])
        res = self.act({"op": "group_assign", "level": "promzona",
                        "ids": ids, "group": "y" * 65})
        self.assertFalse(res["ok"])
        self.assertEqual(set(self.groups_of().values()), {""})


class TestGroupVisibilityLock(GroupStateCase):
    def _base(self):
        ids = [self.place(x=i, group="Base") for i in range(2)]
        free = self.place(x=9)
        return ids, free

    def test_hide_lock_persist_and_reload(self):
        ids, _free = self._base()
        res = self.act({"op": "group_state", "level": "promzona",
                        "group": "Base", "visible": False,
                        "locked": True})
        self.assertTrue(res["ok"] and res["changed"], res)
        self.assertEqual(res["member_count"], 2)
        self.assertEqual(
            res["group_state"],
            {"promzona": {"Base": {"visible": False, "locked": True}}})
        # Persisted in the autosave and restored on load.
        loaded = v010.load_autosave_state("default")
        self.assertEqual(loaded["placed_group_state"],
                         res["group_state"])
        listed = self.act({"op": "list", "level": "promzona"})
        self.assertEqual(listed["group_state"], res["group_state"])
        # Same group name on another level is independent.
        other = self.place(level="l01_escape", group="Base")
        res2 = self.act({"op": "move", "id": other,
                         "level": "l01_escape", "x": 5, "y": 0, "z": 5})
        self.assertTrue(res2["ok"], res2)
        # Back to defaults: entry disappears from stored state.
        res3 = self.act({"op": "group_state", "level": "promzona",
                         "group": "Base", "visible": True,
                         "locked": False})
        self.assertTrue(res3["ok"] and res3["changed"], res3)
        self.assertEqual(res3["group_state"], {})

    def test_locked_group_refuses_edits_without_mutation(self):
        ids, free = self._base()
        self.act({"op": "group_state", "level": "promzona",
                  "group": "Base", "locked": True})
        v010.UNDO_STACK.clear()
        before = json.dumps(v010.CURRENT_STATE["placed_objects"],
                            sort_keys=True)
        attempts = [
            {"op": "move", "id": ids[0], "level": "promzona",
             "x": 9, "y": 9, "z": 9},
            {"op": "rotate_scale", "id": ids[0], "level": "promzona",
             "rot_y": 90, "scale": 2},
            {"op": "update", "id": ids[0], "level": "promzona",
             "name": "renamed"},
            {"op": "update", "id": ids[0], "level": "promzona",
             "group": "Other"},
            {"op": "update", "id": free, "level": "promzona",
             "group": "Base"},
            {"op": "delete", "id": ids[0], "level": "promzona"},
            {"op": "clear", "level": "promzona"},
            {"op": "place", "level": "promzona",
             "section": "quest_case_01", "group": "Base",
             "x": 0, "y": 0, "z": 0},
            {"op": "group_assign", "level": "promzona",
             "ids": [ids[0], free], "group": "Other"},
            {"op": "group_assign", "level": "promzona",
             "ids": [free], "group": "Base"},
        ]
        for body in attempts:
            res = self.act(body)
            self.assertFalse(res["ok"], body)
            self.assertEqual(res["code"], "GROUP_LOCKED", res)
            self.assertIn("still export", res["error"])
        self.assertEqual(
            json.dumps(v010.CURRENT_STATE["placed_objects"],
                       sort_keys=True), before)
        self.assertEqual(v010.UNDO_STACK, [])
        # Unlocking is always allowed; then edits work again.
        res = self.act({"op": "group_state", "level": "promzona",
                        "group": "Base", "locked": False})
        self.assertTrue(res["ok"], res)
        res = self.act({"op": "move", "id": ids[0],
                        "level": "promzona", "x": 9, "y": 9, "z": 9})
        self.assertTrue(res["ok"] and res["changed"], res)

    def test_group_state_validation_and_pruning(self):
        ids, _free = self._base()
        for body, code in (
                ({"op": "group_state", "level": "promzona",
                  "group": "Nope", "locked": True}, "GROUP_NOT_FOUND"),
                ({"op": "group_state", "level": "promzona",
                  "group": "Base"}, "INVALID_PLACEMENT_PAYLOAD"),
                ({"op": "group_state", "level": "promzona",
                  "group": "Base", "locked": "yes"},
                 "INVALID_PLACEMENT_PAYLOAD"),
                ({"op": "group_state", "level": "promzona",
                  "group": "x" * 65, "locked": True},
                 "INVALID_PLACEMENT_PAYLOAD")):
            res = self.act(body)
            self.assertFalse(res["ok"], body)
            self.assertEqual(res["code"], code, res)
        self.assertEqual(v010.CURRENT_STATE["placed_group_state"], {})
        # Hidden state is pruned when the group empties, so reusing
        # the name later does not resurrect stale flags.
        self.act({"op": "group_state", "level": "promzona",
                  "group": "Base", "visible": False})
        self.act({"op": "group_assign", "level": "promzona",
                  "ids": ids, "group": "Station"})
        self.assertEqual(v010.CURRENT_STATE["placed_group_state"], {})
        # Ungrouped can carry state too.
        res = self.act({"op": "group_state", "level": "promzona",
                        "group": "", "visible": False})
        self.assertTrue(res["ok"], res)
        self.assertEqual(
            res["group_state"],
            {"promzona": {"": {"visible": False, "locked": False}}})

    def test_corrupt_group_state_sanitized_on_load(self):
        self.place(group="Base")
        state_file = (self.root / "projects" / "default" / "autosave"
                      / "state_latest.json")
        data = json.loads(state_file.read_text(encoding="utf-8"))
        data["placed_group_state"] = {
            "promzona": {
                "Base": {"visible": False, "locked": "yes"},
                "Ghost": {"visible": False, "locked": True},
                "x" * 65: {"locked": True},
            },
            "bad-level": "not-an-object",
        }
        data["placed_objects"][0]["group"] = 42
        state_file.write_text(json.dumps(data), encoding="utf-8")
        loaded = v010.load_autosave_state("default")
        # Invalid entries dropped, valid kept; object group fixed.
        self.assertEqual(
            loaded["placed_group_state"],
            {"promzona": {"Ghost": {"visible": False, "locked": True}}})
        self.assertEqual(loaded["placed_objects"][0]["group"], "")
        # Applying prunes the ghost group (no objects carry it).
        v010.load_autosave_state("default", apply_to_current=True)
        self.assertEqual(v010.CURRENT_STATE["placed_group_state"], {})

    def test_autosave_payload_group_state_gate(self):
        self.place(group="Base")
        bad = v010.save_autosave_payload({
            "placed_group_state": {"promzona": {"Base": {"locked": 1}}}})
        self.assertFalse(bad["ok"], bad)
        self.assertEqual(bad["code"], "INVALID_AUTOSAVE_PAYLOAD")
        ok = v010.save_autosave_payload({
            "placed_group_state": {
                "promzona": {"Base": {"visible": False,
                                      "locked": True}}}})
        self.assertTrue(ok["ok"], ok)
        self.assertEqual(
            v010.CURRENT_STATE["placed_group_state"],
            {"promzona": {"Base": {"visible": False, "locked": True}}})
        too_many = v010.save_autosave_payload({
            "placed_objects": [{}] * (v010.MAX_PLACED_OBJECTS + 1)})
        self.assertFalse(too_many["ok"])


class TestPreviewHonestyWiring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from pro_tabs_sources import read_pro_tabs_js
        cls.pro = read_pro_tabs_js()
        cls.nav = (ROOT / "frontend" / "modules" / "studio_segment_nav_sdk07.js").read_text(
            encoding="utf-8", errors="replace")
        cls.v010js = read_v010_alpha_js()
        cls.index = read_shell_js()

    def test_groups_ui_wiring(self):
        placement = (ROOT / "frontend" / "modules" / "placement_bar.js").read_text(
            encoding="utf-8", errors="replace")
        self.assertIn("leftBar.id = \"v010PlacementBar\"", placement)
        self.assertNotIn("selPlacedEntityList", placement)
        for token in ("chkPlacedGroupHidden", "chkPlacedGroupLocked",
                      "lblPlacedGroupStateTarget", "editor only"):
            self.assertIn(token, placement)
        state = (ROOT / "frontend" / "modules" / "placement_state.js").read_text(
            encoding="utf-8", errors="replace")
        for token in ("effectiveSelectedPlacedIds", "guardSingleUnlockedSelection"):
            self.assertIn(token, state)
        render = (ROOT / "frontend" / "modules" / "placement_render.js").read_text(
            encoding="utf-8", errors="replace")
        self.assertIn("placedObjectsShownIn3D", render)
        group = (ROOT / "frontend" / "modules" / "placement_group_list.js").read_text(
            encoding="utf-8", errors="replace")
        self.assertIn("still exported", group)

    def test_no_fake_preview_claims(self):
        # Particle tab: no invented counts, no WebGL claim, save is
        # labelled local-only with no in-game effect.
        for token in ("All 37 Categories", "2,370 Effects",
                      "Live WebGL Emitter", "ShaderEditor (397)",
                      "Postprocess & Env (325)", "LTX Configs (1,148)",
                      "LTX Configs (1.148)"):
            self.assertNotIn(token, self.pro + self.index)
        particles_mod = (ROOT / "frontend" / "modules" / "particles_panel.js").read_text(
            encoding="utf-8", errors="replace")
        for token in ("Particle Preview (2D approximation)",
                      "does not change the game",
                      "Preview only: this tab shows a prebuilt index",
                      "not in this build"):
            self.assertIn(token, self.pro + particles_mod)
        # M2.3 slice 22: the particle panel moved to
        # frontend/modules/particles_panel.js, which renders the honest
        # "no catalog in this build" state.
        particles = (ROOT / "frontend" / "modules" / "particles_panel.js").read_text(
            encoding="utf-8", errors="replace")
        self.assertIn("no catalog in this build", particles)
        self.assertNotIn("no catalog in this build", self.pro)
        # M2.3 slice 16: "Validator is not in this build" moved with the
        # SDK07 tab into frontend/modules/sdk07_tab.js.
        sdk07 = (ROOT / "frontend" / "modules" / "sdk07_tab.js").read_text(
            encoding="utf-8", errors="replace")
        self.assertIn("Validator is not in this build", sdk07)
        self.assertNotIn("Validator is not in this build", self.pro)
        # Static-prop bake button is disabled like the other 503s.
        self.assertIn('id="btnPlaceStaticProp" type="button" disabled',
                      self.nav)
        self.assertIn("Bake Static 3D Prop + CFORM — not in this build",
                      self.nav)
        # AI layer is view-only, navmesh builder stays disabled.
        index_html = (ROOT / "frontend" / "index.html").read_text(
            encoding="utf-8", errors="replace")
        self.assertIn("AI nodes, view only (Z)", index_html)
        self.assertIn('id="btnNavMeshTools" type="button" disabled',
                      self.nav)


class TestGraphFuzzCaps(unittest.TestCase):
    def test_unhashable_and_wrong_types_do_not_crash(self):
        for entry in (
                {"kind": "quest", "graph_id": "custom",
                 "nodes": [{"id": "a"}], "edges": [],
                 "selected_id": []},
                {"kind": ["quest"], "graph_id": "custom",
                 "nodes": [], "edges": []},
                {"kind": "quest", "graph_id": " custom ",
                 "nodes": [], "edges": []},
                {"kind": "quest", "graph_id": "custom",
                 "label": {"x": 1}, "nodes": [], "edges": []},
                {"kind": "quest", "graph_id": "custom",
                 "nodes": [{"id": "a", "compiled_into": "nope"}],
                 "edges": [{"from": ["a"], "to": "a",
                            "from_pin": ["event_out"]}]},
                None, [], "graph", 42):
            problems = gp.validate_graph_entry(entry)
            self.assertTrue(problems, entry)
            self.assertLessEqual(len(problems), gp.MAX_PROBLEMS + 1)

    def test_compiled_into_explosion_is_bounded(self):
        entry = {
            "kind": "quest", "graph_id": "custom",
            "nodes": [{"id": f"n{i}", "compiled_into": [
                {"node_id": "missing", "field": "cond_0",
                 "token": "x"}] * 200} for i in range(2000)],
            "edges": [],
        }
        start = time.monotonic()
        problems = gp.validate_graph_entry(entry)
        self.assertLess(time.monotonic() - start, 5.0)
        self.assertLessEqual(len(problems), gp.MAX_PROBLEMS + 1)
        self.assertIn("further problems omitted", problems[-1])
        over = {"kind": "quest", "graph_id": "custom",
                "nodes": [{"id": "a", "compiled_into": [
                    {"node_id": "a", "field": "cond_0",
                     "token": "x"}] * (gp.MAX_COMPILED_INTO_PER_NODE + 1)}],
                "edges": []}
        self.assertTrue(any("compiled_into records" in p
                            for p in gp.validate_graph_entry(over)))

    def test_reset_and_save_fuzz_payloads(self):
        for payload in (None, [], {"kind": ["quest"]},
                        {"kind": "quest", "graph_id": "custom",
                         "confirm": "true"},
                        {"kind": "quest", "graph_id": "x" * 300,
                         "confirm": True}):
            res = v010.reset_graph_payload(payload)
            self.assertFalse(res["ok"], payload)
        for payload in (None, [], {"kind": "quest",
                                   "graph_id": "custom",
                                   "nodes": "nope", "edges": []},
                        {"kind": "quest", "graph_id": "custom",
                         "label": ["x"], "nodes": [], "edges": []}):
            res = v010.save_graph_payload(payload)
            self.assertFalse(res["ok"], payload)


class TestConfigIndexFuzzCaps(unittest.TestCase):
    def test_non_text_entries_skipped_honestly(self):
        index = cfg.build_index_from_texts({
            "system.ltx": "[a]\n",
            42: "[b]\n",
            "game.ltx": None,
            "items/x.ltx": b"[c]\n",
        })
        self.assertEqual(index["files_read"], 1)
        self.assertEqual(index["skipped_count"], 3)
        self.assertEqual(index["refs_complete_kinds"], [])
        self.assertTrue(index["incomplete_kinds"]["item"])

    def test_ref_and_section_caps_downgrade_completeness(self):
        old_refs, old_sections = builder.MAX_REF_IDS, builder.MAX_SECTIONS
        builder.MAX_REF_IDS = 5
        builder.MAX_SECTIONS = 3
        try:
            text = "\n".join(
                [f"[sec_{i}]\nkey = value" for i in range(10)]
                + ["[sim]\n"
                   + "\n".join(f"on_complete = %=give_task(t{i})%"
                               for i in range(10))])
            index = cfg.build_index_from_texts({
                "system.ltx": text, "game.ltx": "[g]\n",
                "items/items.ltx": "[i]\ninv_name = x\n",
            })
        finally:
            builder.MAX_REF_IDS, builder.MAX_SECTIONS = old_refs, old_sections
        self.assertLessEqual(len(index["give_task_targets"]), 5)
        self.assertTrue(index["cap_reasons"], index)
        self.assertNotIn("item", index["refs_complete_kinds"])
        reasons = " ".join(index["incomplete_kinds"]["item"])
        self.assertIn("cap", reasons)

    def test_skipped_names_bounded_count_exact(self):
        old = texts.MAX_SKIPPED_STORED
        texts.MAX_SKIPPED_STORED = 3
        try:
            index = cfg.build_index_from_texts(
                {"system.ltx": "[a]\n"},
                skipped=[f"f{i}.ltx" for i in range(50)])
        finally:
            texts.MAX_SKIPPED_STORED = old
        self.assertEqual(index["skipped_count"], 50)
        self.assertLessEqual(len(index["skipped_files"]), 3)

    def test_vfs_collector_guards(self):
        class Entry:
            def __init__(self, size):
                self.size_real = size

        class FakeVfs:
            entries = {
                "configs/system.ltx": Entry("not-a-number"),
                "configs/game.ltx": Entry(-5),
                "configs/items/items.ltx": Entry(10),
                42: Entry(10),
            }

            def read_bytes(self, key):
                return "not bytes"

        texts, origins, skipped, counter = {}, {}, [], [0]
        cfg._collect_vfs(FakeVfs(), texts, origins, skipped,
                         [cfg.MAX_TOTAL_BYTES], counter)
        self.assertEqual(texts, {})
        self.assertEqual(counter[0], 3)
        self.assertEqual(len(skipped), 3)


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestQuestWireNodeLogic(unittest.TestCase):
    def test_node_suite(self):
        res = subprocess.run(
            ["node", str(ROOT / "tests" / "quest_wire_node_test.js")],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("checks passed", res.stdout)


if __name__ == "__main__":
    unittest.main()

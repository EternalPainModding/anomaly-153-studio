#!/usr/bin/env python3
"""
Unit tests for backend/autosave_service.py (M2.1 slice: autosave / undo / redo).

Tests the extracted module directly against its own module-level globals
(`CURRENT_STATE`, `UNDO_STACK`, `REDO_STACK`, ...), and verifies that all
names remain on the `v010_core_service` namespace and stay patchable via
`mock.patch.object(v010, "NAME")` (anchor: tests/test_qa_fixes_20261220.py).
"""
from __future__ import annotations

import copy
import json
import pathlib
import re
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "backend"))

from placed_fixtures import placed_obj  # noqa: E402

import autosave_service as asvc  # noqa: E402
import console_log as cl  # noqa: E402 (undo/redo entries are logged via console_log)
import v010_core_service as v010  # noqa: E402


def _reset_asvc() -> None:
    """Return autosave_service to a pristine default-project state."""
    asvc.CURRENT_STATE.clear()
    asvc.CURRENT_STATE.update(copy.deepcopy(asvc._default_state("default")))
    asvc.UNDO_STACK.clear()
    asvc.REDO_STACK.clear()
    asvc._PROJECT_GENERATION = 0
    cl.CONSOLE_LOGS.clear()
    cl._LOG_SEQ = 0


class TestAutosaveServiceModule(unittest.TestCase):
    """Direct tests of the extracted autosave_service module (own globals)."""

    def setUp(self):
        _reset_asvc()
        self._tmpdir = tempfile.TemporaryDirectory()
        self._proj_patch = mock.patch.object(
            asvc, "PROJECTS_DIR", pathlib.Path(self._tmpdir.name))
        self._proj_patch.start()

    def tearDown(self):
        self._proj_patch.stop()
        self._tmpdir.cleanup()

    # --- undo / redo -----------------------------------------------------

    def test_undo_redo_round_trip_restores_state(self):
        asvc.CURRENT_STATE["placed_objects"] = [
            placed_obj("o1")]
        asvc.push_undo_snapshot("Place object 'o1'", "Object 'o1' placed")
        asvc.CURRENT_STATE["placed_objects"] = []
        res = asvc.perform_undo()
        self.assertTrue(res["ok"])
        self.assertEqual(res["action_en"], "Place object 'o1'")
        self.assertEqual(res["state"]["placed_objects"],
                         [placed_obj("o1")])
        self.assertEqual(res["undo_count"], 0)
        self.assertEqual(res["redo_count"], 1)
        undo_logs = [l for l in cl.CONSOLE_LOGS
                     if l["msg_en"].startswith("Undo applied")]
        self.assertEqual(len(undo_logs), 1)
        self.assertIn("Place object 'o1'", undo_logs[0]["msg_en"])

        # In-place restore: the returned state IS the global (no rebind).
        self.assertIs(res["state"], asvc.CURRENT_STATE)

        res = asvc.perform_redo()
        self.assertTrue(res["ok"])
        self.assertEqual(res["state"]["placed_objects"], [])
        self.assertEqual(res["undo_count"], 1)
        self.assertEqual(res["redo_count"], 0)
        redo_logs = [l for l in cl.CONSOLE_LOGS
                     if l["msg_en"].startswith("Redo applied")]
        self.assertEqual(len(redo_logs), 1)

    def test_undo_redo_with_nothing_recorded(self):
        res = asvc.perform_undo()
        self.assertFalse(res["ok"])
        self.assertEqual(res["message_en"], "Nothing to undo.")
        self.assertEqual(res["undo_count"], 0)
        self.assertEqual(res["redo_count"], 0)
        self.assertEqual(len([l for l in cl.CONSOLE_LOGS
                              if l["msg_en"].startswith("Undo: Nothing")]), 1)

        res = asvc.perform_redo()
        self.assertFalse(res["ok"])
        self.assertEqual(res["message_en"], "Nothing to redo.")
        self.assertEqual(res["undo_count"], 0)
        self.assertEqual(res["redo_count"], 0)

    def test_undo_stack_capped_at_sixty(self):
        for i in range(70):
            asvc.CURRENT_STATE["placed_objects"] = [placed_obj(f"o{i}")]
            asvc.push_undo_snapshot(f"snapshot {i}")
        self.assertEqual(len(asvc.UNDO_STACK), 60)
        self.assertEqual(asvc.UNDO_STACK[0]["action_en"], "snapshot 10")
        self.assertEqual(asvc.UNDO_STACK[-1]["action_en"], "snapshot 69")
        self.assertEqual(len(asvc.REDO_STACK), 0)

    def test_project_generation_bump_is_monotonic(self):
        self.assertEqual(asvc.get_project_generation(), 0)
        self.assertEqual(asvc.bump_project_generation(), 1)
        self.assertEqual(asvc.bump_project_generation(), 2)
        self.assertEqual(asvc.get_project_generation(), 2)

    def test_check_payload_project_guard_uses_facade_current_state(self):
        """Rebinding autosave_service.CURRENT_STATE must steer the guard."""
        import autosave_state as st  # noqa: PLC0415

        shared = asvc.CURRENT_STATE
        self.assertIs(shared, st.CURRENT_STATE)
        patched = copy.deepcopy(asvc._default_state("patched_project"))
        try:
            asvc.CURRENT_STATE = patched
            self.assertIsNot(asvc.CURRENT_STATE, st.CURRENT_STATE)
            self.assertEqual(st.CURRENT_STATE.get("project"), "default")

            err = asvc.check_payload_project_guard(
                {"project": "patched_project", "project_generation": 0})
            self.assertIsNone(err)

            mismatch = asvc.check_payload_project_guard(
                {"project": "still_default"})
            self.assertIsNotNone(mismatch)
            self.assertEqual(mismatch["code"], "PROJECT_MISMATCH")
            self.assertEqual(mismatch["active_project"], "patched_project")
        finally:
            asvc.CURRENT_STATE = shared

    # --- save_autosave_payload ------------------------------------------

    def test_save_autosave_payload_rejects_non_dict(self):
        res = asvc.save_autosave_payload(["not", "a", "dict"])
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "INVALID_AUTOSAVE_PAYLOAD")
        self.assertEqual(asvc.CURRENT_STATE["placed_objects"], [])

    def test_save_autosave_payload_rejects_bad_placed_objects(self):
        base = {"project": "default", "action_en": "x"}
        res = asvc.save_autosave_payload({**base, "placed_objects": "nope"})
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "INVALID_AUTOSAVE_PAYLOAD")
        res = asvc.save_autosave_payload(
            {**base, "placed_objects": [{"id": 1}, "not-an-object"]})
        self.assertFalse(res["ok"])
        huge = [{"id": i} for i in range(asvc.MAX_PLACED_OBJECTS + 1)]
        res = asvc.save_autosave_payload({**base, "placed_objects": huge})
        self.assertFalse(res["ok"])
        self.assertIn("limit", res["error"])
        # Nothing was applied.
        self.assertEqual(asvc.CURRENT_STATE["placed_objects"], [])

    def test_save_autosave_payload_applies_and_persists_to_disk(self):
        tmp = pathlib.Path(self._tmpdir.name)
        payload = {
            "project": "default",
            "action_en": "Place object",
            "placed_objects": [placed_obj("o1")],
        }
        res = asvc.save_autosave_payload(payload)
        self.assertTrue(res["ok"])
        self.assertTrue(res["changed"])
        self.assertEqual(res["state"]["placed_objects"], [placed_obj("o1")])
        self.assertEqual(res["undo_count"], 1)
        state_file = tmp / "default" / "autosave" / "state_latest.json"
        self.assertTrue(state_file.is_file())
        disk = json.loads(state_file.read_text(encoding="utf-8"))
        self.assertEqual(disk["placed_objects"], [placed_obj("o1")])

        # No actual change -> no new undo snapshot.
        res2 = asvc.save_autosave_payload(payload)
        self.assertTrue(res2["ok"])
        self.assertFalse(res2["changed"])
        self.assertEqual(res2["undo_count"], 1)

        # Real change -> new snapshot and a .bak backup of the previous write.
        payload2 = dict(payload,
                        placed_objects=[placed_obj("o2")])
        res3 = asvc.save_autosave_payload(payload2)
        self.assertTrue(res3["changed"])
        self.assertEqual(res3["undo_count"], 2)
        self.assertEqual(len(asvc.UNDO_STACK), 2)
        self.assertTrue((tmp / "default" / "autosave"
                         / "state_latest.json.bak").is_file())

    def test_save_autosave_payload_project_mismatch_refused(self):
        tmp = pathlib.Path(self._tmpdir.name)
        payload = {"project": "other-project", "action_en": "x",
                   "placed_objects": [{"id": "o1"}]}
        res = asvc.save_autosave_payload(payload)
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "AUTOSAVE_PROJECT_MISMATCH")
        self.assertEqual(asvc.CURRENT_STATE["placed_objects"], [])
        self.assertFalse((tmp / "other-project").exists())

    def test_save_autosave_payload_stale_generation_refused(self):
        asvc.bump_project_generation()  # active generation is now 1
        payload = {"project": "default", "action_en": "x",
                   "project_generation": 0,
                   "placed_objects": [{"id": "o1"}]}
        res = asvc.save_autosave_payload(payload)
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "PROJECT_GENERATION_STALE")
        self.assertEqual(asvc.CURRENT_STATE["placed_objects"], [])

    # --- load_autosave_state --------------------------------------------

    def test_load_autosave_state_read_only_does_not_mutate_global(self):
        ad = asvc._autosave_dir("default")
        ad.mkdir(parents=True, exist_ok=True)
        (ad / "state_latest.json").write_text(
            json.dumps({"project": "default",
                        "placed_objects": [placed_obj("disk-obj")]}),
            encoding="utf-8")
        asvc.CURRENT_STATE["placed_objects"] = []
        loaded = asvc.load_autosave_state("default")
        self.assertEqual(loaded["placed_objects"], [placed_obj("disk-obj")])
        self.assertEqual(asvc.CURRENT_STATE["placed_objects"], [])

    def test_load_autosave_state_missing_file_returns_defaults(self):
        asvc.CURRENT_STATE["placed_objects"] = [{"id": "leak-obj"}]
        loaded = asvc.load_autosave_state("default")
        self.assertEqual(loaded["project"], "default")
        self.assertEqual(loaded["placed_objects"], [])
        # Read-only: the global keeps its own state.
        self.assertEqual(asvc.CURRENT_STATE["placed_objects"],
                         [{"id": "leak-obj"}])

    def test_load_autosave_state_apply_to_current_restores_and_does_not_leak(self):
        ad = asvc._autosave_dir("default")
        ad.mkdir(parents=True, exist_ok=True)
        (ad / "state_latest.json").write_text(
            json.dumps({
                "project": "default",
                "placed_objects": [placed_obj("disk-obj")],
                "quest_edits": {"q1": {"x": 1}},
            }),
            encoding="utf-8")
        # Unrelated current state must not leak into the loaded project.
        asvc.CURRENT_STATE["placed_objects"] = [{"id": "leak-obj"}]
        asvc.CURRENT_STATE["graphs"] = {"k:g": {"junk": True}}
        loaded = asvc.load_autosave_state("default", apply_to_current=True)
        self.assertEqual(asvc.CURRENT_STATE["placed_objects"],
                         [placed_obj("disk-obj")])
        self.assertEqual(asvc.CURRENT_STATE["quest_edits"], {"q1": {"x": 1}})
        # Partial file carries no 'graphs' key -> reset to empty (no-leak).
        self.assertEqual(asvc.CURRENT_STATE["graphs"], {})
        self.assertIs(loaded, asvc.CURRENT_STATE)

    def test_load_autosave_state_corrupt_file_quarantined(self):
        ad = asvc._autosave_dir("default")
        ad.mkdir(parents=True, exist_ok=True)
        f = ad / "state_latest.json"
        f.write_text("{ not valid json", encoding="utf-8")
        asvc.CURRENT_STATE["placed_objects"] = [{"id": "current"}]
        loaded = asvc.load_autosave_state("default", apply_to_current=True)
        self.assertEqual(loaded["placed_objects"], [])
        backups = list(ad.glob("state_latest.json.corrupt-*"))
        self.assertEqual(len(backups), 1)
        self.assertTrue(f.is_file())  # original preserved, never overwritten
        # A corrupt restore must not leak the previous project's state.
        self.assertEqual(asvc.CURRENT_STATE["placed_objects"], [])

    def test_quarantine_corrupt_autosave_clean_file_returns_none(self):
        ad = asvc._autosave_dir("default")
        ad.mkdir(parents=True, exist_ok=True)
        (ad / "state_latest.json").write_text(
            json.dumps({"project": "default"}), encoding="utf-8")
        self.assertIsNone(asvc.quarantine_corrupt_autosave("default"))

    # --- placed group state --------------------------------------------

    def test_sanitize_placed_group_state_drops_defaults_and_invalid(self):
        raw = {
            "l01_escape": {
                "fence": {"visible": True, "locked": False},  # default: dropped
                "lights": {"visible": False, "locked": True},  # kept
                "secret": {"locked": True},  # visible defaults True, kept
                "bad": "not-a-dict",  # dropped
                "nostate": {"visible": True},  # default: dropped
            },
            "   ": {"x": {"visible": False, "locked": True}},  # blank level: dropped
        }
        clean = asvc._sanitize_placed_group_state(raw)
        self.assertEqual(clean, {
            "l01_escape": {
                "lights": {"visible": False, "locked": True},
                "secret": {"visible": True, "locked": True},
            },
        })
        self.assertEqual(asvc._sanitize_placed_group_state("nope"), {})

    def test_placed_group_state_problems_reports_limits(self):
        too_many = {f"lvl{i}": {} for i in range(asvc.MAX_GROUP_STATE_LEVELS + 1)}
        problems = asvc._placed_group_state_problems(too_many)
        self.assertTrue(any("levels" in p for p in problems))
        bad_groups = {"lvl": {("g" * (asvc.GROUP_NAME_MAX + 1)):
                              {"visible": False, "locked": False}}}
        problems = asvc._placed_group_state_problems(bad_groups)
        self.assertTrue(problems)
        self.assertTrue(any("group" in p for p in problems))

    def test_group_entry_and_obj_group_defaults(self):
        self.assertEqual(asvc._obj_group({}), "")
        self.assertEqual(asvc._obj_group({"group": "  fence  "}), "fence")
        asvc.CURRENT_STATE["placed_group_state"] = {
            "l01_escape": {"fence": {"visible": False, "locked": True}}}
        self.assertEqual(asvc._group_entry("l01_escape", "fence"),
                         {"visible": False, "locked": True})
        self.assertEqual(asvc._group_entry("l01_escape", "other"),
                         {"visible": True, "locked": False})

    # --- persistence -----------------------------------------------------

    def test_persist_autosave_writes_atomic_file_and_bak(self):
        asvc.CURRENT_STATE["placed_objects"] = [placed_obj("o1")]
        asvc._persist_autosave()
        f = pathlib.Path(self._tmpdir.name) / "default" / "autosave" \
            / "state_latest.json"
        self.assertTrue(f.is_file())
        self.assertFalse((f.parent / "state_latest.json.bak").is_file())
        disk = json.loads(f.read_text(encoding="utf-8"))
        self.assertEqual(disk["placed_objects"], [placed_obj("o1")])

        asvc.CURRENT_STATE["placed_objects"] = [placed_obj("o2")]
        asvc._persist_autosave("Second save", "Второе сохранение")
        self.assertTrue((f.parent / "state_latest.json.bak").is_file())
        disk = json.loads(f.read_text(encoding="utf-8"))
        self.assertEqual(disk["placed_objects"], [placed_obj("o2")])
        bak = json.loads((f.parent / "state_latest.json.bak")
                         .read_text(encoding="utf-8"))
        self.assertEqual(bak["placed_objects"], [placed_obj("o1")])

    # --- whole-graph persistence ----------------------------------------

    def test_graph_save_load_reset_round_trip(self):
        payload = {
            "kind": "quest",
            "graph_id": "tm_escape",
            "label": "Escape tutorial",
            "nodes": [{"id": "n1", "kind": "start", "position": [0, 0, 0]}],
            "edges": [],
        }
        res = asvc.save_graph_payload(payload)
        self.assertTrue(res["ok"])
        self.assertEqual(res["graph"]["kind"], "quest")
        self.assertEqual(res["graph"]["graph_id"], "tm_escape")
        self.assertEqual(res["graph"]["label"], "Escape tutorial")

        loaded = asvc.load_graph_payload("quest", "tm_escape")
        self.assertTrue(loaded["ok"])
        self.assertTrue(loaded["found"])
        self.assertEqual(loaded["graph"]["label"], "Escape tutorial")

        missing = asvc.load_graph_payload("quest", "nope")
        self.assertTrue(missing["ok"])
        self.assertFalse(missing["found"])
        self.assertIsNone(missing["graph"])

        refused = asvc.reset_graph_payload({
            "kind": "quest", "graph_id": "tm_escape", "confirm": False})
        self.assertEqual(refused["code"], "CONFIRM_REQUIRED")
        self.assertFalse(refused["ok"])
        # Nothing changed: the graph still loads.
        still = asvc.load_graph_payload("quest", "tm_escape")
        self.assertTrue(still["ok"])
        self.assertTrue(still["found"])

        before = len(asvc.UNDO_STACK)
        reset = asvc.reset_graph_payload({
            "kind": "quest", "graph_id": "tm_escape", "confirm": True})
        self.assertTrue(reset["ok"])
        self.assertTrue(reset["reset"])
        self.assertEqual(reset["backup"], "state_latest.json.bak")
        self.assertEqual(len(asvc.UNDO_STACK), before + 1)

        loaded = asvc.load_graph_payload("quest", "tm_escape")
        self.assertTrue(loaded["ok"])
        self.assertFalse(loaded["found"])

    def test_get_undo_history_state_shape(self):
        asvc.push_undo_snapshot("First action", "First step translated")
        asvc.push_undo_snapshot("Second action", "Second step translated")
        hist = asvc.get_undo_history_state()
        self.assertTrue(hist["ok"])
        self.assertEqual(hist["schema_version"], "1.0.0")
        self.assertEqual(hist["undo_count"], 2)
        self.assertEqual(hist["redo_count"], 0)
        self.assertEqual([c["action_en"] for c in hist["undo_commands"]],
                         ["First action", "Second action"])
        self.assertEqual(hist["undo_commands"][0]["action_ru"],
                         "First step translated")
        self.assertRegex(hist["undo_commands"][0]["ts"], r"^\d{2}:\d{2}:\d{2}$")


class TestAutosaveServiceOnV010Namespace(unittest.TestCase):
    """All autosave names must remain on v010 and behave patchably."""

    def setUp(self):
        _reset_asvc()
        cl.CONSOLE_LOGS.clear()
        cl._LOG_SEQ = 0

    def test_names_present_on_v010(self):
        for name in ("CURRENT_STATE", "UNDO_STACK", "REDO_STACK", "_STATE_LOCK",
                     "_AUTOSAVE_LOCK", "get_project_generation",
                     "bump_project_generation", "check_payload_project_guard",
                     "push_undo_snapshot", "perform_undo", "perform_redo",
                     "save_autosave_payload", "load_autosave_state",
                     "_persist_autosave", "_autosave_dir", "_default_state",
                     "bump_project_generation", "check_payload_project_guard"):
            self.assertTrue(hasattr(v010, name), name)

    def test_patchable_undo_redo_through_v010(self):
        # M2.4: v010 re-exports autosave_service; patches target the
        # canonical module while calling through the v010 namespace.
        with tempfile.TemporaryDirectory() as tmp:
            state = {
                "project": "default",
                "active_level": "l01_escape",
                "placed_objects": [placed_obj("o1")],
            }
            with mock.patch.object(asvc, "CURRENT_STATE", dict(state)), \
                    mock.patch.object(asvc, "UNDO_STACK", []), \
                    mock.patch.object(asvc, "REDO_STACK", []), \
                    mock.patch.object(asvc, "PROJECTS_DIR",
                                      pathlib.Path(tmp)):
                v010.push_undo_snapshot("Place 3D object 'o1'")
                asvc.CURRENT_STATE["placed_objects"] = []
                res = v010.perform_undo()
                self.assertTrue(res["ok"])
                self.assertEqual(len(asvc.UNDO_STACK), 0)
                self.assertEqual(len(asvc.REDO_STACK), 1)
                self.assertEqual(asvc.CURRENT_STATE["placed_objects"],
                                 [placed_obj("o1")])
                undo_logs = [l for l in cl.CONSOLE_LOGS
                             if l["msg_en"].startswith("Undo applied")]
                self.assertEqual(len(undo_logs), 1)
                state_file = pathlib.Path(tmp) / "default" / "autosave" \
                    / "state_latest.json"
                self.assertTrue(state_file.is_file())

                res = v010.perform_redo()
                self.assertTrue(res["ok"])
                self.assertEqual(len(asvc.REDO_STACK), 0)
                self.assertEqual(asvc.CURRENT_STATE["placed_objects"], [])
                redo_logs = [l for l in cl.CONSOLE_LOGS
                             if l["msg_en"].startswith("Redo applied")]
                self.assertEqual(len(redo_logs), 1)

    def test_save_autosave_payload_through_v010_applies_and_persists(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(asvc, "CURRENT_STATE",
                                   copy.deepcopy(asvc._default_state("default"))), \
                    mock.patch.object(asvc, "UNDO_STACK", []), \
                    mock.patch.object(asvc, "REDO_STACK", []), \
                    mock.patch.object(asvc, "PROJECTS_DIR",
                                      pathlib.Path(tmp)):
                res = v010.save_autosave_payload({
                    "project": "default", "action_en": "Place",
                    "placed_objects": [placed_obj("o1")],
                })
                self.assertTrue(res["ok"])
                self.assertTrue(res["changed"])
                self.assertEqual(asvc.CURRENT_STATE["placed_objects"],
                                 [placed_obj("o1")])
                self.assertTrue((pathlib.Path(tmp) / "default" / "autosave"
                                 / "state_latest.json").is_file())


if __name__ == "__main__":
    unittest.main()

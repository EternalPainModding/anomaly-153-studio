#!/usr/bin/env python3
"""
Unit tests for backend/placement_actions.py (M2.1 slice: placement CRUD).

Tests the extracted module directly against its module-level state
(`autosave_service`'s `CURRENT_STATE`, `UNDO_STACK`, `REDO_STACK`, ...),
and verifies that `handle_placement_action` remains on the
`v010_core_service` namespace and stays patchable via
`mock.patch.object(v010, "NAME")` (anchor: tests/test_qa_fixes_20261220.py).

State-sharing note: `placement_actions.handle_placement_action` closes over
`autosave_service`'s `CURRENT_STATE`/`UNDO_STACK`/`REDO_STACK`, while
`v010_core_service.handle_placement_action` keeps its own backward-compatible
implementation closing over v010's own module-level globals (the `CURRENT_STATE`
dict rebound at v010 line 198).  The two state copies are intentionally
separate (same precedent as `console_log` and `autosave_service`):
delegating v010's `handle_placement_action` to `placement_actions` would break
the `test_paket_*` suite, which patches `v010.CURRENT_STATE`/`UNDO_STACK`/
`REDO_STACK` and then calls `v010.handle_placement_action`.
"""
from __future__ import annotations

import copy
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import autosave_service as asvc  # noqa: E402
import console_log as cl  # noqa: E402 (placement logs via append_log)
import placement_actions as pa  # noqa: E402
import autosave_service as autosave  # noqa: E402
import v010_core_service as v010  # noqa: E402


def _reset_placement_state() -> None:
    """Return placement/autosave state to a pristine default-project state."""
    asvc.CURRENT_STATE.clear()
    asvc.CURRENT_STATE.update(copy.deepcopy(asvc._default_state("default")))
    asvc.UNDO_STACK.clear()
    asvc.REDO_STACK.clear()
    asvc._PROJECT_GENERATION = 0
    cl.CONSOLE_LOGS.clear()
    cl._LOG_SEQ = 0


class TestPlacementActionsModule(unittest.TestCase):
    """Direct tests of the extracted placement_actions module (own globals)."""

    def setUp(self):
        _reset_placement_state()
        self._tmpdir = tempfile.TemporaryDirectory()
        self._proj_patch = mock.patch.object(
            asvc, "PROJECTS_DIR", pathlib.Path(self._tmpdir.name))
        self._proj_patch.start()

    def tearDown(self):
        self._proj_patch.stop()
        self._tmpdir.cleanup()

    def _place(self, **kw):
        body = {"op": "place", "section": "quest_case_01",
                "x": 1.0, "y": 2.0, "z": 3.0, "level": "promzona"}
        body.update(kw)
        res = pa.handle_placement_action(body)
        self.assertTrue(res["ok"], res)
        return res["object"]["id"]

    # --- place / list ------------------------------------------------------

    def test_place_adds_object_and_list_returns_it(self):
        oid = self._place(x=1.0, y=2.0, z=3.0)
        listed = pa.handle_placement_action({"op": "list", "level": "promzona"})
        self.assertTrue(listed["ok"])
        ids = [o["id"] for o in listed["objects"]]
        self.assertIn(oid, ids)
        self.assertEqual(len(pa.CURRENT_STATE["placed_objects"]), 1)
        self.assertEqual(pa.CURRENT_STATE["placed_objects"][0]["id"], oid)
        self.assertEqual(pa.CURRENT_STATE["placed_objects"][0]["x"], 1.0)

    def test_place_defaults_mesh_and_category(self):
        res = pa.handle_placement_action({
            "op": "place", "section": "stalker_sim_ecolog",
            "x": 0.0, "y": 0.0, "z": 0.0, "level": "promzona",
        })
        self.assertTrue(res["ok"], res)
        self.assertTrue(res["object"]["mesh"])
        self.assertEqual(res["object"]["category"], "item")

    def test_place_explicit_empty_mesh_stays_empty(self):
        res = pa.handle_placement_action({
            "op": "place", "section": "campfire",
            "mesh": "", "x": 0.0, "y": 0.0, "z": 0.0, "level": "promzona",
        })
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["object"]["mesh"], "")

    def test_place_rejects_unknown_op(self):
        res = pa.handle_placement_action({"op": "bogus", "level": "promzona"})
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "INVALID_OP")

    def test_place_rejects_non_dict_payload(self):
        res = pa.handle_placement_action(["not", "a", "dict"])
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "INVALID_PLACEMENT_PAYLOAD")

    def test_place_scale_out_of_range_refused(self):
        res = pa.handle_placement_action({
            "op": "place", "section": "quest_case_01",
            "x": 0.0, "y": 0.0, "z": 0.0, "level": "promzona",
            "scale": 999.0,
        })
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "INVALID_PLACEMENT_PAYLOAD")

    # --- M3.2: level loading hardening -------------------------------------

    def test_place_rejects_unsafe_level_names(self):
        # '.' / '..' / separators are truthy and would be used as-is,
        # so they are rejected outright. Empty falls back to the active
        # level (existing behaviour) and is not rejected here.
        for bad in ["../x", "..", ".", "a/b", "a\\b", "c:d",
                     "x/y/z", "l01_escape/.."]:
            res = pa.handle_placement_action({
                "op": "place", "section": "quest_case_01",
                "x": 0.0, "y": 0.0, "z": 0.0, "level": bad,
            })
            self.assertFalse(res["ok"], f"level={bad!r}")
            self.assertEqual(res["code"], "INVALID_LEVEL", f"level={bad!r}")
        # nothing was mutated
        self.assertEqual(len(pa.CURRENT_STATE["placed_objects"]), 0)

    def test_move_rejects_unsafe_level(self):
        oid = self._place(x=0.0, y=0.0, z=0.0, level="promzona")
        before = copy.deepcopy(pa.CURRENT_STATE["placed_objects"])
        res = pa.handle_placement_action({
            "op": "move", "id": oid, "x": 9.0, "y": 9.0, "z": 9.0,
            "level": "../escape",
        })
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "INVALID_LEVEL")
        self.assertEqual(pa.CURRENT_STATE["placed_objects"], before)

    def test_place_accepts_safe_level(self):
        res = pa.handle_placement_action({
            "op": "place", "section": "quest_case_01",
            "x": 1.0, "y": 2.0, "z": 3.0, "level": "l01_escape",
        })
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["object"]["level"], "l01_escape")

    # --- move / rotate_scale ----------------------------------------------

    def test_move_updates_position_and_records_undo(self):
        oid = self._place(x=0.0, y=0.0, z=0.0)
        asvc.UNDO_STACK.clear()
        res = pa.handle_placement_action({
            "op": "move", "id": oid, "x": 5.0, "y": 6.0, "z": 7.0,
            "level": "promzona",
        })
        self.assertTrue(res["ok"] and res["changed"], res)
        self.assertEqual(res["object"]["x"], 5.0)
        self.assertEqual(res["object"]["y"], 6.0)
        self.assertEqual(res["object"]["z"], 7.0)
        self.assertEqual(len(asvc.UNDO_STACK), 1)
        self.assertEqual(len(asvc.REDO_STACK), 0)

    def test_move_unknown_id_refused_without_mutation(self):
        self._place()
        asvc.UNDO_STACK.clear()
        res = pa.handle_placement_action({
            "op": "move", "id": "obj_missing", "x": 1.0,
            "level": "promzona",
        })
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "OBJ_NOT_FOUND")
        self.assertEqual(len(asvc.UNDO_STACK), 0)

    def test_rotate_scale_updates_fields(self):
        oid = self._place(rot_y=0.0, scale=1.0)
        res = pa.handle_placement_action({
            "op": "rotate_scale", "id": oid, "rot_y": 90.0, "scale": 2.0,
            "level": "promzona",
        })
        self.assertTrue(res["ok"] and res["changed"], res)
        self.assertEqual(res["object"]["rot_y"], 90.0)
        self.assertEqual(res["object"]["scale"], 2.0)

    # --- delete ------------------------------------------------------------

    def test_delete_removes_object(self):
        oid = self._place()
        res = pa.handle_placement_action(
            {"op": "delete", "id": oid, "level": "promzona"})
        self.assertTrue(res["ok"], res)
        self.assertEqual(
            [o for o in pa.CURRENT_STATE["placed_objects"] if o["id"] == oid],
            [])

    def test_delete_unknown_id_refused(self):
        res = pa.handle_placement_action(
            {"op": "delete", "id": "obj_missing", "level": "promzona"})
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "OBJ_NOT_FOUND")

    # --- groups ------------------------------------------------------------

    def test_group_assign_records_one_undo(self):
        ids = [self._place(x=float(i)) for i in range(2)]
        asvc.UNDO_STACK.clear()
        res = pa.handle_placement_action({
            "op": "group_assign", "level": "promzona",
            "ids": ids, "group": "Base",
        })
        self.assertTrue(res["ok"] and res["changed"], res)
        self.assertEqual(res["changed_count"], 2)
        self.assertEqual(len(asvc.UNDO_STACK), 1)
        self.assertTrue(all(o.get("group") == "Base"
                            for o in pa.CURRENT_STATE["placed_objects"]))

    def test_locked_group_refuses_move_without_mutation(self):
        oid = self._place(x=1.0, y=0.0, z=0.0, group="Base")
        pa.handle_placement_action({
            "op": "group_state", "level": "promzona",
            "group": "Base", "locked": True,
        })
        asvc.UNDO_STACK.clear()
        before = copy.deepcopy(pa.CURRENT_STATE["placed_objects"])
        res = pa.handle_placement_action({
            "op": "move", "id": oid, "x": 9.0, "y": 9.0, "z": 9.0,
            "level": "promzona",
        })
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "GROUP_LOCKED")
        self.assertEqual(pa.CURRENT_STATE["placed_objects"], before)
        self.assertEqual(len(asvc.UNDO_STACK), 0)

    def test_unlock_then_edit_works(self):
        oid = self._place(x=1.0, group="Base")
        pa.handle_placement_action({
            "op": "group_state", "level": "promzona",
            "group": "Base", "locked": True,
        })
        res = pa.handle_placement_action({
            "op": "group_state", "level": "promzona",
            "group": "Base", "locked": False,
        })
        self.assertTrue(res["ok"], res)
        res = pa.handle_placement_action({
            "op": "move", "id": oid, "x": 9.0, "y": 0.0, "z": 0.0,
            "level": "promzona",
        })
        self.assertTrue(res["ok"] and res["changed"], res)
        self.assertEqual(pa.CURRENT_STATE["placed_objects"][0]["x"], 9.0)

    # --- AI rebinding ------------------------------------------------------

    def test_place_rebinds_ai_ids_per_object(self):
        res = pa.handle_placement_action({
            "op": "place", "section": "stalker_sim_ecolog",
            "x": 3.0, "y": 0.0, "z": 0.0, "level": "promzona",
        }, find_nearest_ai_fn=lambda l, x, y, z: {
            "level_vertex_id": int(x * 10),
            "game_vertex_id": 900 + int(x),
        })
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["object"]["lvid"], 30)
        self.assertEqual(res["object"]["gvid"], 903)

    def test_place_refuses_when_level_ai_missing(self):
        res = pa.handle_placement_action({
            "op": "place", "section": "stalker_sim_ecolog",
            "x": 3.0, "y": 0.0, "z": 0.0, "level": "promzona",
            "snap_to_ai_y": True,
        }, find_nearest_ai_fn=lambda l, x, y, z: {
            "error": "level.ai not found for promzona", "level": l})
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "LEVEL_AI_NOT_MOUNTED")
        self.assertIn("level AI/NavMesh", res["message_en"])

    def test_place_refuses_fake_gvid_when_ai_fn_errors(self):
        res = pa.handle_placement_action({
            "op": "place", "section": "stalker_sim_ecolog",
            "x": 3.0, "y": 0.0, "z": 0.0, "level": "promzona",
        }, find_nearest_ai_fn=lambda l, x, y, z: (_ for _ in ()).throw(
            RuntimeError("no ai graph")))
        self.assertFalse(res["ok"], res)
        self.assertEqual(res["code"], "LEVEL_AI_NOT_MOUNTED")

    def test_place_refuses_when_cform_ground_missing(self):
        res = pa.handle_placement_action({
            "op": "place", "section": "stalker_sim_ecolog",
            "x": 3.0, "y": 7.7, "z": 0.0, "level": "promzona",
            "snap_to_ground": True,
        }, find_nearest_ai_fn=lambda l, x, y, z: {
            "level_vertex_id": 1, "game_vertex_id": 42},
            get_ground_height_fn=lambda l, x, z: None)
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "LEVEL_CFORM_NOT_MOUNTED")

    # --- M3.2: CFORM/terrain ground-height snapping -----------------------

    def test_place_snaps_y_to_ground(self):
        res = pa.handle_placement_action({
            "op": "place", "section": "stalker_sim_ecolog",
            "x": 3.0, "y": 0.0, "z": 0.0, "level": "promzona",
            "snap_to_ground": True,
        }, get_ground_height_fn=lambda l, x, z: 12.345)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["object"]["y"], 12.345)

    def test_place_keeps_y_when_no_ground_fn(self):
        res = pa.handle_placement_action({
            "op": "place", "section": "stalker_sim_ecolog",
            "x": 3.0, "y": 7.7, "z": 0.0, "level": "promzona",
            "snap_to_ground": True,
        })
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["object"]["y"], 7.7)

    def test_place_refuses_when_ground_fn_fails_with_snap_to_ground(self):
        res = pa.handle_placement_action({
            "op": "place", "section": "stalker_sim_ecolog",
            "x": 3.0, "y": 7.7, "z": 0.0, "level": "promzona",
            "snap_to_ground": True,
        }, find_nearest_ai_fn=lambda l, x, y, z: {
            "level_vertex_id": 1, "game_vertex_id": 42},
            get_ground_height_fn=lambda l, x, z: (_ for _ in ()).throw(
            RuntimeError("no cform")))
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "LEVEL_CFORM_NOT_MOUNTED")


class TestPlacementActionsOnV010Namespace(unittest.TestCase):
    """placement_actions names must remain on v010 and behave patchably."""

    def setUp(self):
        v010.CURRENT_STATE.clear()
        v010.CURRENT_STATE.update(copy.deepcopy(v010._default_state("default")))
        v010.UNDO_STACK.clear()
        v010.REDO_STACK.clear()
        v010.CONSOLE_LOGS.clear()
        cl.CONSOLE_LOGS.clear()
        cl._LOG_SEQ = 0

    def test_names_present_on_v010(self):
        for name in ("handle_placement_action", "_PLACEMENT_OPS",
                     "_group_locked_error", "_placement_locked",
                     "_rebind_placed_ai", "_placement_group_state_copy"):
            self.assertTrue(hasattr(v010, name), name)

    def test_handle_placement_action_through_v010_uses_v010_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = {
                "project": "default", "active_level": "promzona",
                "placed_objects": [], "placed_group_state": {},
                "quest_edits": {}, "dialog_edits": {}, "graphs": {},
                "updated_at": "",
            }
            undo_stack, redo_stack = [], []
            state = dict(state)
            with mock.patch.object(v010, "CURRENT_STATE", state), \
                     mock.patch.object(autosave, "CURRENT_STATE", state), \
                     mock.patch.object(v010, "UNDO_STACK", undo_stack), \
                     mock.patch.object(autosave, "UNDO_STACK", undo_stack), \
                     mock.patch.object(v010, "REDO_STACK", redo_stack), \
                     mock.patch.object(autosave, "REDO_STACK", redo_stack), \
                     mock.patch.object(v010, "CONSOLE_LOGS", []), \
                     mock.patch.object(autosave, "PROJECTS_DIR",
                                       pathlib.Path(tmp)), \
                     mock.patch.object(v010, "PROJECTS_DIR",
                                       pathlib.Path(tmp)):
                res = v010.handle_placement_action({
                    "op": "place", "section": "quest_case_01",
                    "x": 1.0, "y": 2.0, "z": 3.0, "level": "promzona",
                })
                self.assertTrue(res["ok"], res)
                self.assertEqual(len(v010.CURRENT_STATE["placed_objects"]), 1)
                self.assertEqual(v010.CURRENT_STATE["placed_objects"][0]["x"],
                                 1.0)
                self.assertEqual(len(undo_stack), 1)
                self.assertEqual(len(v010.REDO_STACK), 0)
                state_file = pathlib.Path(tmp) / "default" / "autosave" \
                    / "state_latest.json"
                self.assertTrue(state_file.is_file())

    def test_patchable_via_mock_patch_object(self):
        # Mirrors tests/test_qa_fixes_20261220.py: rebinding v010's names
        # must steer v010.handle_placement_action (its own globals).
        with tempfile.TemporaryDirectory() as tmp:
            state = {
                "project": "default", "active_level": "promzona",
                "placed_objects": [], "placed_group_state": {},
                "quest_edits": {}, "dialog_edits": {}, "graphs": {},
                "updated_at": "",
            }
            undo_stack, redo_stack = [], []
            state = dict(state)
            with mock.patch.object(v010, "CURRENT_STATE", state), \
                     mock.patch.object(autosave, "CURRENT_STATE", state), \
                     mock.patch.object(v010, "UNDO_STACK", undo_stack), \
                     mock.patch.object(autosave, "UNDO_STACK", undo_stack), \
                     mock.patch.object(v010, "REDO_STACK", redo_stack), \
                     mock.patch.object(autosave, "REDO_STACK", redo_stack), \
                     mock.patch.object(v010, "CONSOLE_LOGS", []), \
                     mock.patch.object(autosave, "PROJECTS_DIR",
                                       pathlib.Path(tmp)), \
                     mock.patch.object(v010, "PROJECTS_DIR",
                                       pathlib.Path(tmp)):
                res = v010.handle_placement_action({
                    "op": "place", "section": "quest_case_01",
                    "x": 5.0, "y": 6.0, "z": 7.0, "level": "promzona",
                })
                self.assertTrue(res["ok"], res)
                self.assertEqual(len(v010.CURRENT_STATE["placed_objects"]), 1)
                self.assertEqual(v010.CURRENT_STATE["placed_objects"][0]["x"],
                                 5.0)
                self.assertEqual(len(undo_stack), 1)
                self.assertTrue(
                    (pathlib.Path(tmp) / "default" / "autosave"
                     / "state_latest.json").is_file())


if __name__ == "__main__":
    unittest.main()

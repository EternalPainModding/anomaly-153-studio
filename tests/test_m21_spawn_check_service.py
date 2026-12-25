#!/usr/bin/env python3
"""
Unit tests for backend/spawn_check_service.py (M2.1 slice: spawn_check_service).

Tests the extracted module directly against `autosave_service`'s
module-level `CURRENT_STATE`/`_STATE_LOCK`, with a synthetic in-memory
VFS (no game files needed), and verifies that `run_spawn_and_load_check`
remains on the `v010_core_service` namespace and stays patchable via
`mock.patch.object(v010, "NAME")` (anchor: tests/test_qa_fixes_20261220.py).

State-sharing note: `spawn_check_service.run_spawn_and_load_check` closes
over `autosave_service`'s `CURRENT_STATE`/`_STATE_LOCK`, while
`v010_core_service.run_spawn_and_load_check` keeps its own backward-compatible
shim closing over v010's own module-level globals (the `CURRENT_STATE` dict
rebound at v010 line ~198). Same precedent as `console_log`, `autosave_service`
and `placement_actions`.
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
import console_log as cl  # noqa: E402 (spawn-check log entries)
import spawn_check_service as scs  # noqa: E402
import v010_core_service as v010  # noqa: E402


class _FakeEntry:
    """Minimal Db0Entry stand-in: vfs_path + size_real."""

    def __init__(self, vfs_path: str, size_real: int = 0):
        self.vfs_path = vfs_path
        self.size_real = size_real


class _FakeVfs:
    """Synthetic packed .db0 VFS: no game files needed."""

    def __init__(self, entries=None, total_archives=2):
        self.entries = dict(entries or {})
        self.total_archives = total_archives
        self.anomaly_path = "/fake/anomaly"

    def exists(self, vfs_path: str) -> bool:
        return vfs_path in self.entries


def _reset_scs_state() -> None:
    """Return autosave_service state to a pristine default-project state."""
    asvc.CURRENT_STATE.clear()
    asvc.CURRENT_STATE.update(copy.deepcopy(asvc._default_state("default")))
    asvc.UNDO_STACK.clear()
    asvc.REDO_STACK.clear()
    asvc._PROJECT_GENERATION = 0
    cl.CONSOLE_LOGS.clear()
    cl._LOG_SEQ = 0


class _QuestModStub:
    """Stub quest_logic_mod: parse_all_tm_tasks / get_dialog_graph."""

    def __init__(self, campaigns=None, dialogs=None):
        self.campaigns = campaigns or {}
        self.dialogs = dialogs or {"nodes": [], "edges": []}

    def parse_all_tm_tasks(self):
        return {"campaigns": self.campaigns}

    def get_dialog_graph(self, dialog_id):
        return self.dialogs


class TestSpawnCheckServiceModule(unittest.TestCase):
    """Direct tests of the extracted spawn_check_service module (own globals)."""

    def setUp(self):
        _reset_scs_state()
        self._tmpdir = tempfile.TemporaryDirectory()
        self._proj_patch = mock.patch.object(
            asvc, "PROJECTS_DIR", pathlib.Path(self._tmpdir.name))
        self._proj_patch.start()
        # Synthetic VFS mounted on the module under test (no game files).
        self._vfs_patch = mock.patch.object(scs.db0_vfs, "get_global_vfs")
        self._vfs_mock = self._vfs_patch.start()

    def tearDown(self):
        self._vfs_patch.stop()
        self._proj_patch.stop()
        self._tmpdir.cleanup()

    def _mount(self, total_archives=2, entries=None):
        v = _FakeVfs(entries=entries, total_archives=total_archives)
        self._vfs_mock.return_value = v
        return v

    def _quest_mod(self, campaigns=None, dialogs=None):
        return _QuestModStub(campaigns, dialogs)

    def _place(self, name="obj_01", section="quest_case_01", mesh="static/mesh",
               level="l01_escape", lvid=7, gvid=123, x=1.0, y=2.0, z=3.0):
        asvc.CURRENT_STATE["placed_objects"].append({
            "id": "oid", "name": name, "section": section, "mesh": mesh,
            "level": level, "lvid": lvid, "gvid": gvid, "x": x, "y": y, "z": z,
        })

    # --- Check 1: .db0 VFS availability -----------------------------------

    def test_no_vfs_indexed_reports_db0_vfs_index_fail(self):
        self._mount(total_archives=0, entries={})
        res = scs.run_spawn_and_load_check({})
        self.assertFalse(res["ok"])
        vfs_check = [c for c in res["checks"] if c["code"] == "DB0_VFS_INDEX"]
        self.assertEqual(len(vfs_check), 1)
        self.assertEqual(vfs_check[0]["status"], "FAIL")
        self.assertGreater(res["fail_count"], 0)

    def test_indexed_vfs_reports_db0_vfs_index_pass(self):
        entries = {f"file_{i}.ltx": _FakeEntry(f"file_{i}.ltx") for i in range(2000)}
        self._mount(total_archives=3, entries=entries)
        res = scs.run_spawn_and_load_check({})
        vfs_check = [c for c in res["checks"] if c["code"] == "DB0_VFS_INDEX"]
        self.assertEqual(len(vfs_check), 1)
        self.assertEqual(vfs_check[0]["status"], "PASS")
        self.assertIn("2000 files indexed", vfs_check[0]["msg_en"])

    # --- Check 2: level geometry / AI navmesh -----------------------------

    def test_level_geometry_present_passes(self):
        self._mount(entries={
            "levels/l01_escape/level.cform": _FakeEntry("levels/l01_escape/level.cform", 1234),
            "levels/l01_escape/level.ai": _FakeEntry("levels/l01_escape/level.ai", 5678),
        })
        res = scs.run_spawn_and_load_check({})
        geom = [c for c in res["checks"] if c["code"] == "LEVEL_GEOM_AI"]
        self.assertEqual(len(geom), 1)
        self.assertEqual(geom[0]["status"], "PASS")
        self.assertIn("1,234 B", geom[0]["msg_en"])
        self.assertIn("5,678 B", geom[0]["msg_en"])

    def test_level_geometry_missing_fails(self):
        self._mount(entries={"levels/l01_escape/level.cform": _FakeEntry("x", 1)})
        res = scs.run_spawn_and_load_check({})
        geom = [c for c in res["checks"] if c["code"] == "LEVEL_GEOM_AI"]
        self.assertEqual(len(geom), 1)
        self.assertEqual(geom[0]["status"], "FAIL")
        self.assertFalse(res["ok"])

    # --- Check 3: campaign / quest LTX ------------------------------------

    def test_quest_logic_mod_none_skips_quest_and_dialog_checks(self):
        self._mount(entries={
            "levels/l01_escape/level.cform": _FakeEntry("x", 1),
            "levels/l01_escape/level.ai": _FakeEntry("x", 1),
        })
        res = scs.run_spawn_and_load_check({}, quest_logic_mod=None)
        codes = {c["code"] for c in res["checks"]}
        self.assertNotIn("QUEST_CAMPAIGN_LTX", codes)
        self.assertNotIn("DIALOG_DAG_LINKS", codes)

    def test_campaign_present_passes(self):
        camp = {"count": 2, "tasks": [
            {"id": "t1", "title_en": "Task One"},
            {"id": "t2", "title_en": "Task Two"},
        ]}
        self._mount(entries={
            "levels/l01_escape/level.cform": _FakeEntry("x", 1),
            "levels/l01_escape/level.ai": _FakeEntry("x", 1),
        })
        res = scs.run_spawn_and_load_check(
            {"campaign": "tm_escape.ltx"}, quest_logic_mod=self._quest_mod(
                campaigns={"tm_escape.ltx": camp}))
        q = [c for c in res["checks"] if c["code"] == "QUEST_CAMPAIGN_LTX"]
        self.assertEqual(len(q), 1)
        self.assertEqual(q[0]["status"], "PASS")
        self.assertIn("2 task sections", q[0]["msg_en"])

    def test_campaign_missing_warns(self):
        self._mount(entries={
            "levels/l01_escape/level.cform": _FakeEntry("x", 1),
            "levels/l01_escape/level.ai": _FakeEntry("x", 1),
        })
        res = scs.run_spawn_and_load_check(
            {"campaign": "tm_escape.ltx"}, quest_logic_mod=self._quest_mod(
                campaigns={"other.ltx": {"count": 1, "tasks": []}}))
        q = [c for c in res["checks"] if c["code"] == "QUEST_CAMPAIGN_LTX"]
        self.assertEqual(len(q), 1)
        self.assertEqual(q[0]["status"], "WARN")

    def test_missing_task_titles_warn(self):
        camp = {"count": 2, "tasks": [
            {"id": "t1", "title_en": "Task One"},
            {"id": "t2"},  # no title
        ]}
        entries = {f"file_{i}.ltx": _FakeEntry(f"file_{i}.ltx") for i in range(2000)}
        entries.update({
            "levels/l01_escape/level.cform": _FakeEntry("x", 1),
            "levels/l01_escape/level.ai": _FakeEntry("x", 1),
        })
        self._mount(entries=entries)
        res = scs.run_spawn_and_load_check(
            {"campaign": "tm_escape.ltx"}, quest_logic_mod=self._quest_mod(
                campaigns={"tm_escape.ltx": camp}))
        q = [c for c in res["checks"] if c["code"] == "QUEST_STRINGS"]
        self.assertEqual(len(q), 1)
        self.assertEqual(q[0]["status"], "WARN")
        self.assertTrue(res["ok"])  # WARNs do not fail the check

    # --- Check 4: dialog XML graph ----------------------------------------

    def test_dialog_graph_ok_passes(self):
        dlg = {"nodes": [{"id": 0}, {"id": 1}],
               "edges": [{"to": 1}, {"to": 0}]}
        self._mount(entries={
            "levels/l01_escape/level.cform": _FakeEntry("x", 1),
            "levels/l01_escape/level.ai": _FakeEntry("x", 1),
        })
        res = scs.run_spawn_and_load_check(
            {"dialog": "inf_trader_buy_transitions"},
            quest_logic_mod=self._quest_mod(dialogs=dlg))
        d = [c for c in res["checks"] if c["code"] == "DIALOG_DAG_LINKS"]
        self.assertEqual(len(d), 1)
        self.assertEqual(d[0]["status"], "PASS")
        self.assertIn("0 broken <next> links", d[0]["msg_en"])

    def test_dialog_broken_edges_fail(self):
        dlg = {"nodes": [{"id": 0}],
               "edges": [{"to": 5}]}
        self._mount(entries={
            "levels/l01_escape/level.cform": _FakeEntry("x", 1),
            "levels/l01_escape/level.ai": _FakeEntry("x", 1),
        })
        res = scs.run_spawn_and_load_check(
            {"dialog": "inf_trader_buy_transitions"},
            quest_logic_mod=self._quest_mod(dialogs=dlg))
        d = [c for c in res["checks"] if c["code"] == "DIALOG_DAG_LINKS"]
        self.assertEqual(len(d), 1)
        self.assertEqual(d[0]["status"], "FAIL")
        self.assertFalse(res["ok"])

    def test_dialog_zero_phrases_warns(self):
        dlg = {"nodes": [], "edges": []}
        self._mount(entries={
            "levels/l01_escape/level.cform": _FakeEntry("x", 1),
            "levels/l01_escape/level.ai": _FakeEntry("x", 1),
        })
        res = scs.run_spawn_and_load_check(
            {"dialog": "inf_trader_buy_transitions"},
            quest_logic_mod=self._quest_mod(dialogs=dlg))
        d = [c for c in res["checks"] if c["code"] == "DIALOG_DAG_LINKS"]
        self.assertEqual(len(d), 1)
        self.assertEqual(d[0]["status"], "WARN")

    # --- Check 5: placed 3D objects ---------------------------------------

    def test_no_placed_objects_passes(self):
        self._mount(entries={
            "levels/l01_escape/level.cform": _FakeEntry("x", 1),
            "levels/l01_escape/level.ai": _FakeEntry("x", 1),
        })
        res = scs.run_spawn_and_load_check({})
        p = [c for c in res["checks"] if c["code"] == "PLACED_OBJECTS_CHECK"]
        self.assertEqual(len(p), 1)
        self.assertEqual(p[0]["status"], "PASS")
        self.assertIn("0 custom 3D objects", p[0]["msg_en"])

    def test_placed_object_mesh_missing_fails(self):
        self._place(mesh="static/missing.ogf")
        self._mount(entries={
            "levels/l01_escape/level.cform": _FakeEntry("x", 1),
            "levels/l01_escape/level.ai": _FakeEntry("x", 1),
        })
        res = scs.run_spawn_and_load_check({})
        m = [c for c in res["checks"] if c["code"] == "SPAWN_MESH_MISSING"]
        self.assertEqual(len(m), 1)
        self.assertEqual(m[0]["status"], "FAIL")
        self.assertIn("missing OGF mesh", m[0]["msg_en"])
        self.assertFalse(res["ok"])

    def test_placed_object_lvid_unset_warns(self):
        self._place(mesh="static/mesh.ogf", lvid=-1)
        self._mount(entries={"meshes/static/mesh.ogf": _FakeEntry("x", 1)})
        res = scs.run_spawn_and_load_check({})
        w = [c for c in res["checks"] if c["code"] == "SPAWN_LVID_UNSET"]
        self.assertEqual(len(w), 1)
        self.assertEqual(w[0]["status"], "WARN")

    def test_placed_object_malformed_lvid_warns_without_crash(self):
        self._place(mesh="static/mesh.ogf", lvid="not_a_number")
        self._mount(entries={"meshes/static/mesh.ogf": _FakeEntry("x", 1)})
        res = scs.run_spawn_and_load_check({})
        bad = [c for c in res["checks"] if c["code"] == "SPAWN_LVID_INVALID"]
        self.assertEqual(len(bad), 1)
        self.assertEqual(bad[0]["status"], "WARN")
        self.assertIn("not_a_number", bad[0]["msg_en"])

    def test_placed_object_valid_passes(self):
        self._place(mesh="static/mesh.ogf", lvid=7, gvid=123)
        self._mount(entries={"meshes/static/mesh.ogf": _FakeEntry("x", 1)})
        res = scs.run_spawn_and_load_check({})
        p = [c for c in res["checks"] if c["code"] == "SPAWN_ENTITY_VALID"]
        self.assertEqual(len(p), 1)
        self.assertEqual(p[0]["status"], "PASS")
        self.assertIn("LVID=7", p[0]["msg_en"])
        self.assertIn("GVID=123", p[0]["msg_en"])

    def test_mesh_path_normalized(self):
        # mesh without "meshes/" prefix and without ".ogf" suffix.
        self._place(mesh="static/mesh", lvid=7)
        self._mount(entries={"meshes/static/mesh.ogf": _FakeEntry("x", 1)})
        res = scs.run_spawn_and_load_check({})
        p = [c for c in res["checks"] if c["code"] == "SPAWN_ENTITY_VALID"]
        self.assertEqual(len(p), 1)
        self.assertEqual(p[0]["status"], "PASS")

    # --- Summary + logs ---------------------------------------------------

    def test_summary_counts_and_elapsed_ms(self):
        self._place(mesh="static/missing.ogf")
        entries = {f"file_{i}.ltx": _FakeEntry(f"file_{i}.ltx") for i in range(2000)}
        entries.update({
            "levels/l01_escape/level.cform": _FakeEntry("x", 1),
            "levels/l01_escape/level.ai": _FakeEntry("x", 1),
        })
        self._mount(entries=entries)
        res = scs.run_spawn_and_load_check({})
        self.assertEqual(res["fail_count"], 1)
        self.assertEqual(res["warn_count"], 0)
        self.assertEqual(res["pass_count"], 2)  # VFS + geometry PASS
        self.assertFalse(res["ok"])
        self.assertIsInstance(res["elapsed_ms"], float)
        self.assertGreaterEqual(res["elapsed_ms"], 0.0)
        self.assertEqual(res["level"], "l01_escape")
        self.assertEqual(res["campaign"], "tm_escape.ltx")
        self.assertEqual(res["dialog"], "inf_trader_buy_transitions")

    def test_logs_written_with_spawn_check_category(self):
        self._mount(entries={
            "levels/l01_escape/level.cform": _FakeEntry("x", 1),
            "levels/l01_escape/level.ai": _FakeEntry("x", 1),
        })
        scs.run_spawn_and_load_check({})
        sc_logs = [l for l in cl.CONSOLE_LOGS if l["category"] == "spawn_check"]
        self.assertGreaterEqual(len(sc_logs), 2)  # start + complete lines
        levels = {l["level"] for l in sc_logs}
        self.assertIn("INFO", levels)

    # --- Defaults taken from CURRENT_STATE --------------------------------

    def test_defaults_taken_from_current_state(self):
        asvc.CURRENT_STATE["active_level"] = "pripyat"
        asvc.CURRENT_STATE["active_campaign"] = "tm_pripyat.ltx"
        asvc.CURRENT_STATE["active_dialog"] = "inf_monolith_talk"
        self._mount(entries={
            "levels/pripyat/level.cform": _FakeEntry("x", 1),
            "levels/pripyat/level.ai": _FakeEntry("x", 1),
        })
        res = scs.run_spawn_and_load_check({})
        self.assertEqual(res["level"], "pripyat")
        self.assertEqual(res["campaign"], "tm_pripyat.ltx")
        self.assertEqual(res["dialog"], "inf_monolith_talk")


class TestV010ShimPatchable(unittest.TestCase):
    """v010's run_spawn_and_load_check stays patchable via v010 namespace."""

    def setUp(self):
        _reset_scs_state()
        self._tmpdir = tempfile.TemporaryDirectory()
        self._proj_patch = mock.patch.object(
            asvc, "PROJECTS_DIR", pathlib.Path(self._tmpdir.name))
        self._proj_patch.start()

    def tearDown(self):
        self._proj_patch.stop()
        self._tmpdir.cleanup()

    def test_v010_shim_is_separate_function_and_uses_own_state(self):
        # v010 and spawn_check_service each own their implementation.
        self.assertIsNot(v010.run_spawn_and_load_check, scs.run_spawn_and_load_check)

    def test_v010_shim_uses_patched_v010_state_not_autosave_state(self):
        # Patch v010's own CURRENT_STATE; the shim must read from it, not
        # from autosave_service.CURRENT_STATE.
        patched_state = copy.deepcopy(asvc._default_state("default"))
        patched_state["active_level"] = "l10_radar"
        patched_state["placed_objects"] = [
            {"name": "patched_obj", "section": "sec", "mesh": "static/m.ogf",
             "level": "l10_radar", "lvid": 3, "gvid": 9,
             "x": 1.0, "y": 2.0, "z": 3.0}]
        entries = {"meshes/static/m.ogf": _FakeEntry("x", 1)}
        with mock.patch.object(v010, "CURRENT_STATE", patched_state), \
                mock.patch.object(v010.db0_vfs, "get_global_vfs",
                                  return_value=_FakeVfs(entries=entries)):
            res = v010.run_spawn_and_load_check({})
        self.assertEqual(res["level"], "l10_radar")
        p = [c for c in res["checks"] if c["code"] == "SPAWN_ENTITY_VALID"]
        self.assertEqual(len(p), 1)
        self.assertEqual(p[0]["status"], "PASS")
        # autosave_service state was not consulted: its level stays default.
        self.assertEqual(asvc.CURRENT_STATE.get("active_level"), "l01_escape")


if __name__ == "__main__":
    unittest.main()

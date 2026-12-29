#!/usr/bin/env python3
"""
Unit tests for backend/debug_console_service.py (M2.1 slice: debug console).

Tests the extracted `execute_debug_console_command` directly against its
module-level state (`autosave_service`'s `CURRENT_STATE`/`_STATE_LOCK` plus
the module's own `QUEST_RUNTIME_INSTANCES`), and verifies that
`execute_debug_console_command` remains on the `v010_core_service` namespace
and stays patchable via `mock.patch.object(v010, "NAME")` (anchor:
tests/test_qa_fixes_20261220.py).

State-sharing note: `debug_console_service.execute_debug_console_command`
closes over `autosave_service`'s `CURRENT_STATE`/`_STATE_LOCK`, while
`v010_core_service.execute_debug_console_command` keeps its own backward-
compatible implementation closing over v010's own module-level globals (the
`CURRENT_STATE` dict rebound at v010 line 198 and `QUEST_RUNTIME_INSTANCES`
at v010 line 3579).  The two state copies are intentionally separate (same
precedent as `console_log`, `autosave_service`, `placement_actions`).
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
import console_log as cl  # noqa: E402
import debug_console_service as dcs  # noqa: E402
import project_service  # noqa: E402 (list_projects scans project_service.PROJECTS_DIR)
import settings_service  # noqa: E402 (list_projects reads active_project from settings)
import v010_core_service as v010  # noqa: E402


def _reset_console_state() -> None:
    """Return autosave + console state to a pristine default-project state."""
    asvc.CURRENT_STATE.clear()
    asvc.CURRENT_STATE.update(copy.deepcopy(asvc._default_state("default")))
    asvc.UNDO_STACK.clear()
    asvc.REDO_STACK.clear()
    dcs.QUEST_RUNTIME_INSTANCES.clear()
    cl.CONSOLE_LOGS.clear()
    cl._LOG_SEQ = 0


class TestDebugConsoleServiceModule(unittest.TestCase):
    """Direct tests of the extracted debug_console_service module (own globals)."""

    def setUp(self):
        _reset_console_state()
        self._tmpdir = tempfile.TemporaryDirectory()
        self._proj_patch = mock.patch.object(
            asvc, "PROJECTS_DIR", pathlib.Path(self._tmpdir.name))
        self._svc_proj_patch = mock.patch.object(
            project_service, "PROJECTS_DIR", pathlib.Path(self._tmpdir.name))
        self._proj_patch.start()
        self._svc_proj_patch.start()

    def tearDown(self):
        self._svc_proj_patch.stop()
        self._proj_patch.stop()
        _reset_console_state()

    def test_empty_command_is_rejected(self):
        for bad in ("", "   ", None):
            res = dcs.execute_debug_console_command(bad)
            self.assertFalse(res["ok"], bad)
            self.assertEqual(res["code"], "EMPTY_CMD")
        self.assertEqual(len(cl.CONSOLE_LOGS), 3)
        self.assertTrue(all(l["level"] == "ERROR" for l in cl.CONSOLE_LOGS))

    def test_unknown_command_is_rejected(self):
        res = dcs.execute_debug_console_command("frobnicate the things")
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "UNKNOWN_CONSOLE_CMD")
        self.assertIn("'frobnicate'", res["error"])
        self.assertIn("help", res["hint_en"])

    def test_help_lists_supported_commands(self):
        res = dcs.execute_debug_console_command("help")
        self.assertTrue(res["ok"])
        self.assertEqual(res["command"], "help")
        for token in ("quest.complete", "quest.reset", "quest.abandon",
                      "quest.validate", "project.info", "project.lua",
                      "vfs.reload", "undo", "redo"):
            self.assertIn(token, res["message_en"])
        self.assertEqual(len(cl.CONSOLE_LOGS), 1)
        self.assertEqual(cl.CONSOLE_LOGS[0]["category"], "console_cmd")

    def test_quest_complete_transition(self):
        res = dcs.execute_debug_console_command("quest.complete alpha_1")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["quest_id"], "alpha_1")
        inst = res["instance"]
        self.assertEqual(inst["id"], "alpha_1")
        self.assertEqual(inst["state"], "Complete")
        self.assertEqual(inst["history"][0]["from"], "Inactive")
        self.assertEqual(inst["history"][0]["to"], "Complete")
        self.assertEqual(dcs.QUEST_RUNTIME_INSTANCES["alpha_1"]["state"],
                         "Complete")

    def test_quest_complete_default_arg_uses_active_campaign(self):
        # No <id>: falls back to CURRENT_STATE.active_campaign.
        with asvc._STATE_LOCK:
            asvc.CURRENT_STATE["active_campaign"] = "tm_escape.ltx"
        res = dcs.execute_debug_console_command("quest.complete")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["quest_id"], "tm_escape.ltx")

    def test_quest_abandon_and_reset_cycle(self):
        r1 = dcs.execute_debug_console_command("quest.abandon alpha_1")
        self.assertTrue(r1["ok"])
        self.assertEqual(r1["instance"]["state"], "Abandoned")
        self.assertEqual(r1["instance"]["history"][0]["from"], "Active")
        self.assertEqual(r1["instance"]["history"][0]["to"], "Abandoned")

        r2 = dcs.execute_debug_console_command("quest.reset alpha_1")
        self.assertTrue(r2["ok"])
        # setdefault preserves the existing instance, so the transition
        # starts from the abandon result ("Abandoned"), matching v010.
        # The reset appends a second history entry.
        self.assertEqual(r2["instance"]["state"], "Inactive")
        self.assertEqual(r2["instance"]["history"][-1]["from"], "Abandoned")
        self.assertEqual(r2["instance"]["history"][-1]["to"], "Inactive")
        self.assertEqual(len(r2["instance"]["history"]), 2)

        # Re-completing appends another history entry instead of replacing.
        r3 = dcs.execute_debug_console_command("quest.complete alpha_1")
        self.assertEqual(len(r3["instance"]["history"]), 3)
        self.assertEqual(r3["instance"]["history"][2]["from"], "Inactive")
        self.assertEqual(r3["instance"]["history"][2]["to"], "Complete")

    def test_quest_validate_passes_clean_graph(self):
        with asvc._STATE_LOCK:
            asvc.CURRENT_STATE["graphs"] = {
                "quest:alpha": {"nodes": [{"id": "phr_0"}, {"id": "n1"}],
                                "edges": [{"from": "phr_0", "to": "n1"}]}}
        res = dcs.execute_debug_console_command("quest.validate alpha")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["command"], "quest.validate")
        self.assertEqual(res["quest_id"], "alpha")
        v = res["validation"]
        self.assertEqual(v["graph_id"], "alpha")
        self.assertEqual(v["node_count"], 2)
        self.assertEqual(v["edge_count"], 1)
        self.assertEqual(v["error_count"], 0)
        self.assertTrue(v["ok"])
        self.assertIn("[QuestValidator] Graph 'alpha'", res["message_en"])
        self.assertIn("PASS", res["message_en"])
        val_logs = [l for l in cl.CONSOLE_LOGS if l["category"] == "quest_validate"]
        self.assertEqual(len(val_logs), 1)
        self.assertEqual(val_logs[0]["level"], "INFO")

    def test_quest_validate_reports_errors_on_cyclic_graph(self):
        with asvc._STATE_LOCK:
            asvc.CURRENT_STATE["graphs"] = {
                "dialog:cyc": {"nodes": [{"id": "a"}, {"id": "b"}],
                               "edges": [{"from": "a", "to": "b"},
                                         {"from": "b", "to": "a"}]}}
        res = dcs.execute_debug_console_command("quest.validate cyc")
        self.assertFalse(res["ok"], res)
        v = res["validation"]
        self.assertEqual(v["graph_id"], "cyc")
        self.assertGreater(v["error_count"], 0)
        self.assertFalse(v["ok"])
        self.assertIn("FAIL", res["message_en"])
        codes = {i["code"] for i in v["issues"] if i["severity"] == "ERROR"}
        self.assertIn("SOFTLOCK_NO_ENTRY", codes)
        self.assertIn("SOFTLOCK_INFINITE_LOOP", codes)
        val_logs = [l for l in cl.CONSOLE_LOGS if l["category"] == "quest_validate"]
        self.assertEqual(len(val_logs), 1)
        self.assertEqual(val_logs[0]["level"], "WARN")

    def test_quest_validate_missing_graph_is_rejected(self):
        res = dcs.execute_debug_console_command("quest.validate does_not_exist")
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "GRAPH_NOT_FOUND")
        self.assertIn("does_not_exist", res["error"])
        self.assertIn("quest.validate <id>", res["hint_en"])

    def test_quest_validate_default_id_uses_active_campaign(self):
        with asvc._STATE_LOCK:
            asvc.CURRENT_STATE["active_campaign"] = "tm_escape.ltx"
            asvc.CURRENT_STATE["graphs"] = {
                "quest:tm_escape.ltx": {"nodes": [{"id": "phr_0"}], "edges": []}}
        res = dcs.execute_debug_console_command("quest.validate")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["quest_id"], "tm_escape.ltx")
        self.assertTrue(res["validation"]["ok"])

    def test_project_list_with_no_projects(self):
        res = dcs.execute_debug_console_command("project.list")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["command"], "project.list")
        self.assertEqual(res["project"], {})
        self.assertIn("Total Projects: 0", res["message_en"])

    def test_project_info_with_one_project(self):
        proj_dir = pathlib.Path(self._tmpdir.name) / "alpha"
        proj_dir.mkdir(parents=True, exist_ok=True)
        (proj_dir / "project.anomaly").write_text(
            '{"title": "Alpha", "version": "0.1.0"}', encoding="utf-8")
        with mock.patch.object(settings_service, "load_settings",
                               return_value={"active_project": "alpha"}):
            res = dcs.execute_debug_console_command("project.info")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["project"]["project_id"], "alpha")
        self.assertIn("Total Projects: 1", res["message_en"])
        self.assertIn("Alpha", res["message_en"])

    def test_project_lua_writes_spawn_script(self):
        fake = {"ok": True, "script_rel": "projects/alpha/spawn_script.lua",
                "entity_count": 7}
        with mock.patch("project_service.generate_lua_spawn_script",
                        return_value=fake):
            res = dcs.execute_debug_console_command("project.lua")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["lua_spawn_script"], fake)
        self.assertIn("7 placed 3D objects", res["message_en"])

    def test_project_lua_reports_encoding_failure(self):
        fake = {"ok": False, "code": "LUA_ENCODING_NOT_REPRESENTABLE",
                "http_status": 400, "error": "boom"}
        with mock.patch("project_service.generate_lua_spawn_script",
                        return_value=fake):
            res = dcs.execute_debug_console_command("project.lua")
        self.assertFalse(res["ok"], res)
        self.assertEqual(res["code"], "LUA_ENCODING_NOT_REPRESENTABLE")

    def test_vfs_reload_returns_report(self):
        fake_vfs = mock.Mock()
        fake_vfs.total_archives = 3
        fake_vfs.entries = {"a": 1, "b": 2, "c": 3}
        fake_cache_report = {"caches_cleared": 2}
        with mock.patch.object(dcs.db0_vfs, "get_global_vfs",
                               return_value=fake_vfs), \
                mock.patch.object(dcs.config_index_service, "clear_cache"), \
                mock.patch.object(dcs.db0_vfs, "ensure_core_configs_mounted"), \
                mock.patch.object(dcs.cache_registry, "invalidate_caches",
                           return_value=fake_cache_report) as inv_mock, \
                mock.patch.object(dcs, "load_autosave_state",
                                  return_value=None) as load_mock:
            res = dcs.execute_debug_console_command("vfs.reload")
        self.assertTrue(res["ok"], res)
        # time.perf_counter() has sub-ms resolution even on Windows where
        # time.time() can round a fast, fully-mocked reload to 0.0 ms.
        self.assertGreaterEqual(res["elapsed_ms"], 0)
        self.assertEqual(res["archives_count"], 3)
        self.assertEqual(res["total_files"], 3)
        self.assertEqual(res["cache_invalidation"], fake_cache_report)
        fake_vfs.build_index.assert_called_once_with(force_rescan=False)
        inv_mock.assert_called_once_with("hot_reload")
        load_mock.assert_called_once_with("default", apply_to_current=True)

    def test_vfs_reload_fails_honestly_when_config_cache_clear_raises(self):
        fake_vfs = mock.Mock()
        fake_vfs.total_archives = 1
        fake_vfs.entries = {"a": 1}
        with mock.patch.object(dcs.db0_vfs, "get_global_vfs",
                               return_value=fake_vfs), \
                mock.patch.object(dcs.config_index_service, "clear_cache",
                                  side_effect=RuntimeError("cache busted")), \
                mock.patch.object(dcs.db0_vfs, "ensure_core_configs_mounted"), \
                mock.patch.object(dcs.cache_registry, "invalidate_caches"), \
                mock.patch.object(dcs, "load_autosave_state"):
            res = dcs.execute_debug_console_command("vfs.reload")
        self.assertFalse(res.get("ok"), res)
        self.assertEqual(res.get("code"), "CONFIG_INDEX_CLEAR_FAILED")
        self.assertIn("cache busted", res.get("error", ""))
        fake_vfs.build_index.assert_called_once_with(force_rescan=False)

    def test_undo_redo_through_console(self):
        # Seed one undo step directly on the shared autosave state.
        asvc.push_undo_snapshot("Place 3D object 'o1'")
        self.assertEqual(len(asvc.UNDO_STACK), 1)
        with asvc._STATE_LOCK:
            asvc.CURRENT_STATE["placed_objects"] = []

        res = dcs.execute_debug_console_command("undo")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["action_en"], "Place 3D object 'o1'")
        self.assertEqual(len(asvc.UNDO_STACK), 0)
        self.assertEqual(len(asvc.REDO_STACK), 1)

        res = dcs.execute_debug_console_command("redo")
        self.assertTrue(res["ok"], res)
        self.assertEqual(len(asvc.UNDO_STACK), 1)
        self.assertEqual(len(asvc.REDO_STACK), 0)

    def test_undo_and_redo_empty(self):
        res = dcs.execute_debug_console_command("undo")
        self.assertFalse(res["ok"])
        self.assertEqual(res["message_en"], "Nothing to undo.")
        res = dcs.execute_debug_console_command("redo")
        self.assertFalse(res["ok"])
        self.assertEqual(res["message_en"], "Nothing to redo.")


class TestDebugConsoleOnV010Namespace(unittest.TestCase):
    """execute_debug_console_command names must remain on v010 and behave
    patchably, operating on v010's own state (not autosave_service's)."""

    def setUp(self):
        v010.CURRENT_STATE.clear()
        v010.CURRENT_STATE.update(copy.deepcopy(v010._default_state("default")))
        v010.UNDO_STACK.clear()
        v010.REDO_STACK.clear()
        v010.CONSOLE_LOGS.clear()
        cl.CONSOLE_LOGS.clear()
        cl._LOG_SEQ = 0

    def test_name_present_on_v010(self):
        self.assertTrue(hasattr(v010, "execute_debug_console_command"))

    def test_execute_debug_console_command_through_v010_uses_v010_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            # v010's CURRENT_STATE is a separate dict from autosave_service's.
            with mock.patch.object(v010, "CURRENT_STATE",
                                   dict(v010.CURRENT_STATE)), \
                     mock.patch.object(v010, "QUEST_RUNTIME_INSTANCES",
                                       {}), \
                     mock.patch.object(v010, "CONSOLE_LOGS", []), \
                     mock.patch.object(v010, "PROJECTS_DIR",
                                       pathlib.Path(tmp)):
                # No <id>: v010's command must read v010's active_campaign.
                v010.CURRENT_STATE["active_campaign"] = "custom_campaign.ltx"
                res = v010.execute_debug_console_command("quest.complete")
                self.assertTrue(res["ok"], res)
                self.assertEqual(res["quest_id"], "custom_campaign.ltx")
                # v010's own QUEST_RUNTIME_INSTANCES, not the module's.
                self.assertEqual(
                    v010.QUEST_RUNTIME_INSTANCES["custom_campaign.ltx"]
                    ["state"], "Complete")
                self.assertNotIn("custom_campaign.ltx",
                                 dcs.QUEST_RUNTIME_INSTANCES)
                self.assertEqual(len(v010.CONSOLE_LOGS), 1)

    def test_patchable_via_mock_patch_object(self):
        # Mirrors tests/test_qa_fixes_20261220.py: rebinding v010's names
        # must steer v010.execute_debug_console_command (its own globals).
        with tempfile.TemporaryDirectory() as tmp:
            state = {
                "project": "default", "active_level": "promzona",
                "active_campaign": "zzz.ltx",
                "placed_objects": [], "placed_group_state": {},
                "quest_edits": {}, "dialog_edits": {}, "graphs": {},
                "updated_at": "",
            }
            with mock.patch.object(v010, "CURRENT_STATE", dict(state)), \
                     mock.patch.object(v010, "QUEST_RUNTIME_INSTANCES", {}), \
                     mock.patch.object(v010, "CONSOLE_LOGS", []), \
                     mock.patch.object(v010, "PROJECTS_DIR",
                                       pathlib.Path(tmp)):
                res = v010.execute_debug_console_command("quest.abandon zzz")
                self.assertTrue(res["ok"], res)
                self.assertEqual(res["quest_id"], "zzz")
                self.assertEqual(v010.QUEST_RUNTIME_INSTANCES["zzz"]
                                 ["state"], "Abandoned")
                res = v010.execute_debug_console_command("help")
                self.assertTrue(res["ok"])
                self.assertIn("quest.complete", res["message_en"])

    def test_quest_validate_through_v010_uses_v010_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(v010, "CURRENT_STATE",
                                   dict(v010.CURRENT_STATE)), \
                     mock.patch.object(v010, "QUEST_RUNTIME_INSTANCES",
                                       {}), \
                     mock.patch.object(v010, "CONSOLE_LOGS", []), \
                     mock.patch.object(v010, "PROJECTS_DIR",
                                       pathlib.Path(tmp)):
                v010.CURRENT_STATE["active_campaign"] = "camp.ltx"
                v010.CURRENT_STATE["graphs"] = {
                    "quest:camp.ltx": {"nodes": [{"id": "phr_0"}], "edges": []}}
                res = v010.execute_debug_console_command("quest.validate")
                self.assertTrue(res["ok"], res)
                self.assertEqual(res["quest_id"], "camp.ltx")
                self.assertTrue(res["validation"]["ok"])
                self.assertIn("ПРОЙДЁН", res["message_ru"])
                # v010 operates on its own state copy, not autosave_service's.
                self.assertNotIn("camp.ltx",
                                 [k for k in dcs.QUEST_RUNTIME_INSTANCES])
                self.assertEqual(len(v010.CONSOLE_LOGS), 1)
                self.assertEqual(v010.CONSOLE_LOGS[0]["category"],
                                 "quest_validate")


if __name__ == "__main__":
    unittest.main()

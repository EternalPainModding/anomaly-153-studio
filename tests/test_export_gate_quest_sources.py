#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Export gate must validate the NEW quest data sources, not just the legacy
quest_edits map (regression test for the gap where a broken graph or a
broken compiled LTX in the overrides store passed pre-flight AND export).

Hermetic: temp projects/overrides store, mocked bundle/spawn/VFS so no
local Anomaly install is required; the quest gate itself runs for real.
"""
from __future__ import annotations

import contextlib
import json
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(REPO))

import export_service  # noqa: E402
import server  # noqa: E402
import settings_service  # noqa: E402
import autosave_state  # noqa: E402
import autosave_service  # noqa: E402


def _broken_ltx(task_id: str) -> str:
    return (f"[{task_id}]\n"
            "icon = ui_inGame2_Put_v_pripyat\n"
            "storyline = false\n"
            "prior = 20\n"
            f"title = st_{task_id}_title\n"
            f"descr = st_{task_id}_descr\n"
            "target = esc_smart_terrain_7_11\n"
            "condlist_0 = {=reward_money(100}%\n"  # unbalanced brace/paren
            "on_complete = %=reward_money(100)%\n")


def _valid_ltx(task_id: str) -> str:
    return (f"[{task_id}]\n"
            "icon = ui_inGame2_Put_v_pripyat\n"
            "storyline = false\n"
            "prior = 20\n"
            f"title = st_{task_id}_title\n"
            f"descr = st_{task_id}_descr\n"
            "target = esc_smart_terrain_7_11\n"
            "condlist_0 = {=reward_money(100)}\n"
            "on_complete = %=reward_money(100)%\n")


def _write_overrides(projects_dir: pathlib.Path, tasks: dict) -> None:
    index = projects_dir.parent / "index"
    index.mkdir(parents=True, exist_ok=True)
    (index / "quests_custom_overrides.json").write_text(
        json.dumps({"tasks": tasks, "strings": {}, "string_projects": {}}),
        encoding="utf-8")


def _write_project(projects_dir: pathlib.Path, project: str,
                   state: dict) -> None:
    proj = projects_dir / project
    (proj / "autosave").mkdir(parents=True, exist_ok=True)
    (proj / "project.anomaly").write_text("{}", encoding="utf-8")
    (proj / "autosave" / "state_latest.json").write_text(
        json.dumps(state), encoding="utf-8")


def _fast_ok_patches():
    """Keep the non-quest preflight domains fast/hermetic; the quest
    gate under test runs unpatched."""
    fake_vfs = type("VFS", (), {"total_archives": 0, "entries": {}})()
    return [
        patch.object(export_service, "get_global_vfs", return_value=fake_vfs),
        patch("export_bundle.bundle_into_gamedata",
              return_value={"ok": True, "errors": [], "warnings": [],
                            "written_files": []}),
        patch("export_bundle.reference_validation",
              return_value={"ok": True, "errors": [], "warnings": [],
                            "typechecker": {}}),
        patch.object(export_service, "run_spawn_and_load_check",
                     return_value={"ok": True, "checks": []}),
    ]


def _preflight(projects_dir, state, payload=None):
    with contextlib.ExitStack() as stack:
        for p in _fast_ok_patches():
            stack.enter_context(p)
        return export_service.run_preflight_check(
            payload or {"project": state["project"],
                        "level": state.get("active_level", "l01_escape")},
            state=state, projects_dir=projects_dir)


class TestGateNewQuestSources(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.projects_dir = pathlib.Path(self._tmp.name) / "projects"
        self.projects_dir.mkdir(parents=True, exist_ok=True)

    def _broken_graph_entry(self, graph_id="audit_graph"):
        return {
            "schema_version": "1.0.0",
            "kind": "quest",
            "graph_id": graph_id,
            "label": "Audit broken graph",
            "nodes": [
                {"id": "start", "cond_0": "complete",
                 "on_complete": "%=give_task(audit_broken)%"},
                {"id": "bad", "cond_0": "{=reward_money(100}%",
                 "on_complete": "%=reward_money(1)%"},
            ],
            "edges": [{"from": "start", "to": "bad", "label": "event"}],
        }

    def _assert_quest_blocked(self, res, code="INVALID_CONDLIST_SYNTAX"):
        self.assertFalse(res["ok"], msg=json.dumps(res, indent=2)[:2000])
        quests = next(c for c in res["checks"] if c["domain"] == "quests")
        self.assertFalse(quests["ok"])
        codes = {i.get("code") for i in res["errors"]}
        self.assertIn(code, codes, msg=json.dumps(res["errors"], indent=2)[:2000])

    def test_broken_overrides_compiled_ltx_blocks_preflight(self):
        proj = "flow_proj"
        state = {"project": proj, "active_level": "l01_escape",
                 "quest_edits": {}, "graphs": {}}
        _write_project(self.projects_dir, proj, state)
        _write_overrides(self.projects_dir, {
            "audit_broken": {
                "task_id": "audit_broken",
                "compiled_ltx": _broken_ltx("audit_broken"),
                "_project": proj,
            }
        })
        res = _preflight(self.projects_dir, state)
        self._assert_quest_blocked(res)

    def test_broken_persisted_graph_blocks_preflight(self):
        proj = "flow_proj"
        state = {"project": proj, "active_level": "l01_escape",
                 "quest_edits": {}, "graphs": {
                     "quest:audit_graph": self._broken_graph_entry()}}
        _write_project(self.projects_dir, proj, state)
        res = _preflight(self.projects_dir, state)
        self._assert_quest_blocked(res)

    def test_broken_inline_single_quest_node_blocks_preflight(self):
        proj = "flow_proj"
        state = {"project": proj, "active_level": "l01_escape",
                 "quest_edits": {}, "graphs": {}}
        _write_project(self.projects_dir, proj, state)
        payload = {
            "project": proj, "level": "l01_escape",
            "single_quest_id": "audit_single",
            "single_quest_node": {
                "id": "audit_single",
                "condlist_0": "{=reward_money(100}%",
                "on_complete": "%=reward_money(1)%",
                "target_functor": "esc_smart_terrain_7_11",
            },
        }
        res = _preflight(self.projects_dir, state, payload)
        self._assert_quest_blocked(res)

    def test_valid_sources_pass_preflight(self):
        proj = "flow_proj"
        state = {"project": proj, "active_level": "l01_escape",
                 "quest_edits": {}, "graphs": {}}
        _write_project(self.projects_dir, proj, state)
        _write_overrides(self.projects_dir, {
            "audit_ok": {
                "task_id": "audit_ok",
                "compiled_ltx": _valid_ltx("audit_ok"),
                "_project": proj,
            }
        })
        res = _preflight(self.projects_dir, state)
        self.assertTrue(res["ok"], msg=json.dumps(res, indent=2)[:2000])
        quests = next(c for c in res["checks"] if c["domain"] == "quests")
        self.assertTrue(quests["ok"])

    def test_non_active_project_uses_its_own_broken_graph(self):
        active = "active_proj"
        other = "other_proj"
        active_state = {"project": active, "active_level": "l01_escape",
                        "quest_edits": {}, "graphs": {}}
        other_state = {"project": other, "active_level": "l01_escape",
                       "quest_edits": {},
                       "graphs": {"quest:audit_graph": self._broken_graph_entry()}}
        _write_project(self.projects_dir, active, active_state)
        _write_project(self.projects_dir, other, other_state)
        res = export_service.run_preflight_check(
            {"project": other, "level": "l01_escape"},
            state=active_state, projects_dir=self.projects_dir)
        self._assert_quest_blocked(res)

    def test_overrides_of_other_project_do_not_block(self):
        proj = "flow_proj"
        state = {"project": proj, "active_level": "l01_escape",
                 "quest_edits": {}, "graphs": {}}
        _write_project(self.projects_dir, proj, state)
        _write_overrides(self.projects_dir, {
            "audit_broken": {
                "task_id": "audit_broken",
                "compiled_ltx": _broken_ltx("audit_broken"),
                "_project": "some_other_project",
            }
        })
        res = _preflight(self.projects_dir, state)
        self.assertTrue(res["ok"], msg=json.dumps(res, indent=2)[:2000])

    def test_legacy_quest_edits_still_gate(self):
        proj = "flow_proj"
        state = {"project": proj, "active_level": "l01_escape",
                 "quest_edits": {
                     "audit_legacy": {"condlist_0": "{=reward_money(100}%",
                                      "on_complete": "%=reward_money(1)%"},
                 },
                 "graphs": {}}
        _write_project(self.projects_dir, proj, state)
        res = _preflight(self.projects_dir, state)
        self._assert_quest_blocked(res)

    def test_direct_gate_accepts_context_and_single_node(self):
        from export_quest_gate import _validate_quest_edits_for_export
        res = _validate_quest_edits_for_export(
            {},
            state={"graphs": {}},
            project="p",
            overrides_path=pathlib.Path(self._tmp.name) / "missing.json",
            single_quest_id="audit_single",
            single_quest_node={"condlist_0": "{=reward_money(100}%",
                               "on_complete": "%=reward_money(1)%"},
        )
        self.assertFalse(res["ok"])
        self.assertIn("INVALID_CONDLIST_SYNTAX",
                      {i.get("code") for i in res["errors"]})


class TestExportRoutesBlockNewSources(unittest.TestCase):
    """Live export routes must block broken new-format sources before
    writing any archive (preflight gate on /api/export_db0 and
    /api/quests/export_mod)."""

    def _setup(self, td):
        root = pathlib.Path(td)
        projects_dir = root / "projects"
        projects_dir.mkdir()
        proj = "route_proj"
        state = {"project": proj, "active_level": "l01_escape",
                 "quest_edits": {}, "graphs": {}}
        _write_project(projects_dir, proj, state)
        _write_overrides(projects_dir, {
            "audit_broken": {
                "task_id": "audit_broken",
                "compiled_ltx": _broken_ltx("audit_broken"),
                "_project": proj,
            }
        })
        return root, projects_dir, state

    def _patched(self, root, projects_dir, state):
        return [
            patch.object(export_service, "CURRENT_STATE", state),
            patch.object(export_service, "PROJECTS_DIR", projects_dir),
            patch.object(export_service, "EXPORTS_DIR", root / "exports"),
            patch.object(export_service, "get_global_vfs",
                         return_value=type(
                             "VFS", (),
                             {"total_archives": 0, "entries": {}})()),
            patch("export_bundle.bundle_into_gamedata",
                  return_value={"ok": True, "errors": [], "warnings": [],
                                "written_files": []}),
            patch("export_bundle.reference_validation",
                  return_value={"ok": True, "errors": [], "warnings": [],
                                "typechecker": {}}),
            patch.object(export_service, "run_spawn_and_load_check",
                         return_value={"ok": True, "checks": []}),
            patch.object(settings_service, "load_settings",
                         return_value={
                             "active_project": state["project"],
                             "anomaly_path": "",
                             "mo2_path": "",
                             "mods_output_path": str(root / "exports"),
                         }),
            patch.object(autosave_state, "CURRENT_STATE", state),
            patch.object(autosave_service, "CURRENT_STATE", state),
        ]

    def _post(self, path, body):
        raw = json.dumps(body).encode("utf-8")
        status, _ctype, payload = server.dispatch_inprocess_request(
            "POST", path, raw)
        try:
            return status, json.loads(payload.decode("utf-8"))
        except Exception:
            return status, {}

    def test_export_db0_route_blocks_broken_overrides(self):
        with tempfile.TemporaryDirectory() as td:
            root, projects_dir, state = self._setup(td)
            with contextlib.ExitStack() as stack:
                for p in self._patched(root, projects_dir, state):
                    stack.enter_context(p)
                status, data = self._post(
                    "/api/export_db0",
                    {"project": state["project"], "mod_name": "BlockedMod",
                     "archive_name": "should_not_exist.db0",
                     "deploy_target": "exports"})
            self.assertEqual(status, 400, msg=data)
            self.assertFalse(data["ok"])
            self.assertIn("INVALID_CONDLIST_SYNTAX",
                          {i.get("code") for i in data.get("errors", [])})
            self.assertFalse((root / "exports").exists()
                             or list((root / "exports").glob("*.db0")))

    def test_export_mod_route_blocks_broken_overrides(self):
        with tempfile.TemporaryDirectory() as td:
            root, projects_dir, state = self._setup(td)
            with contextlib.ExitStack() as stack:
                for p in self._patched(root, projects_dir, state):
                    stack.enter_context(p)
                status, data = self._post(
                    "/api/quests/export_mod",
                    {"mod_name": "BlockedMod", "version": "1.0.0",
                     "author": "Test", "level": "l01_escape"})
            self.assertEqual(status, 400)
            self.assertFalse(data["ok"])
            self.assertIn("INVALID_CONDLIST_SYNTAX",
                          {i.get("code") for i in data.get("errors", [])})
            self.assertFalse((root / "exports").exists()
                             or list((root / "exports").glob("*.zip")))


class TestNonActiveProjectExportState(unittest.TestCase):
    """Regression: exporting/pre-flighting a non-active project must use
    that project's own autosave state for both the quest gate and the
    collector -- never the active project's in-memory state.  The active
    project's graphs (including untagged legacy ones) must not block or
    leak into another project's export."""

    def _bundle_stub(self):
        return {
            "ok": True, "errors": [], "warnings": [], "written_files": [],
            "spawn_override_levels": [], "spawn_override_count": 0,
            "quest_item_count": 0, "quest_item_sections": [],
            "missing_meshes": [], "ltx_override_count": 0,
            "ltx_override_files": [],
        }

    def _export_non_active(self, root, projects_dir, active_state,
                           project="other_proj"):
        import export_db0
        import db0_vfs
        fake_vfs = type("VFS", (), {"total_archives": 0, "entries": {}})()
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch(
                "export_bundle.bundle_into_gamedata",
                return_value=self._bundle_stub()))
            stack.enter_context(patch(
                "export_bundle.reference_validation",
                return_value={"ok": True, "errors": [], "warnings": [],
                              "typechecker": {}}))
            stack.enter_context(patch.object(
                db0_vfs, "get_global_vfs", return_value=fake_vfs))
            stack.enter_context(patch.object(
                export_service, "run_spawn_and_load_check",
                return_value={"ok": True, "checks": [], "pass_count": 0,
                              "warn_count": 0, "fail_count": 0}))
            stack.enter_context(patch.object(
                settings_service, "load_settings",
                return_value={"active_project": active_state["project"],
                              "anomaly_path": "", "mo2_path": ""}))
            res = export_db0.export_project_to_db0(
                {"project": project, "mod_name": "OtherMod",
                 "archive_name": "other.db0", "deploy_target": "exports"},
                state=active_state, projects_dir=projects_dir,
                exports_dir=root / "exports")
        return res

    def _valid_graph(self, graph_id, task_id, project):
        return {
            "schema_version": "1.0.0", "kind": "quest", "graph_id": graph_id,
            "_project": project,
            "nodes": [{"id": task_id, "cond_0": "{=reward_money(100)}",
                       "on_complete": "%=reward_money(1)%"}],
            "edges": [],
        }

    def _broken_untagged_graph(self, graph_id="active_broken"):
        return {
            "schema_version": "1.0.0", "kind": "quest", "graph_id": graph_id,
            "nodes": [{"id": "bad", "cond_0": "{=reward_money(100}%",
                       "on_complete": "%=reward_money(1)%"}],
            "edges": [],
        }

    def test_active_project_graph_does_not_block_or_leak_into_other_export(self):
        from db0_vfs import read_db0_toc
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            projects_dir = root / "projects"
            projects_dir.mkdir()
            active_state = {
                "project": "active_proj", "active_level": "l01_escape",
                "quest_edits": {},
                "graphs": {"quest:active_broken":
                           self._broken_untagged_graph()},
            }
            other_state = {
                "project": "other_proj", "active_level": "l01_escape",
                "quest_edits": {},
                "graphs": {"quest:other_graph": self._valid_graph(
                    "other_graph", "other_task", "other_proj")},
            }
            _write_project(projects_dir, "active_proj", active_state)
            _write_project(projects_dir, "other_proj", other_state)
            _write_overrides(projects_dir, {})

            pre = _preflight(projects_dir, active_state,
                             {"project": "other_proj",
                              "level": "l01_escape"})
            self.assertTrue(pre["ok"], msg=json.dumps(pre)[:2000])

            res = self._export_non_active(root, projects_dir, active_state)
            self.assertTrue(res.get("ok"), msg=json.dumps(res)[:2000])
            archives = list((root / "exports").glob("*.db0"))
            self.assertEqual(len(archives), 1)
            toc = read_db0_toc(str(archives[0]))
            paths = [e.vfs_path for e in toc]
            self.assertIn("configs/misc/task/tm_othermod.ltx", paths)
            # Regression: the source manifest must be updated inside the
            # caller-supplied projects_dir, never leaked into the real
            # projects/ tree (which would dirty the repo fixture).
            manifest = json.loads(
                (projects_dir / "other_proj" / "project.anomaly")
                .read_text(encoding="utf-8"))
            self.assertEqual(manifest.get("archive_name"), "other.db0",
                msg="export must persist the manifest inside projects_dir")

    def test_other_project_broken_graph_blocks_export_route(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            projects_dir = root / "projects"
            projects_dir.mkdir()
            active_state = {
                "project": "active_proj", "active_level": "l01_escape",
                "quest_edits": {}, "graphs": {},
            }
            other_state = {
                "project": "other_proj", "active_level": "l01_escape",
                "quest_edits": {},
                "graphs": {"quest:other_broken": {
                    "schema_version": "1.0.0", "kind": "quest",
                    "graph_id": "other_broken", "_project": "other_proj",
                    "nodes": [{"id": "bad",
                               "cond_0": "{=reward_money(100}%",
                               "on_complete": "%=reward_money(1)%"}],
                    "edges": [],
                }},
            }
            _write_project(projects_dir, "active_proj", active_state)
            _write_project(projects_dir, "other_proj", other_state)
            _write_overrides(projects_dir, {})
            res = self._export_non_active(root, projects_dir, active_state)
            self.assertFalse(res.get("ok"))
            self.assertEqual(res.get("code"), "EXPORT_VALIDATION_FAILED")
            self.assertFalse(list((root / "exports").glob("*.db0")))

    def test_other_project_without_autosave_ignores_active_state(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            projects_dir = root / "projects"
            projects_dir.mkdir()
            active_state = {
                "project": "active_proj", "active_level": "l01_escape",
                "quest_edits": {},
                "graphs": {"quest:active_broken":
                           self._broken_untagged_graph()},
            }
            # Manifest only: the other project has never been saved.
            proj = projects_dir / "other_proj"
            proj.mkdir(parents=True)
            (proj / "project.anomaly").write_text("{}", encoding="utf-8")
            _write_overrides(projects_dir, {})
            pre = _preflight(projects_dir, active_state,
                             {"project": "other_proj",
                              "level": "l01_escape"})
            self.assertTrue(pre["ok"], msg=json.dumps(pre)[:2000])
            res = self._export_non_active(root, projects_dir, active_state)
            self.assertTrue(res.get("ok"), msg=json.dumps(res)[:2000])


class TestPreflightRouteBlocksNewSources(unittest.TestCase):
    """Live POST /api/preflight must block broken new-format sources."""

    def test_route_preflight_blocks_broken_overrides(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            projects_dir = root / "projects"
            projects_dir.mkdir()
            proj = "route_proj"
            state = {"project": proj, "active_level": "l01_escape",
                     "quest_edits": {}, "graphs": {}}
            _write_project(projects_dir, proj, state)
            _write_overrides(projects_dir, {
                "audit_broken": {
                    "task_id": "audit_broken",
                    "compiled_ltx": _broken_ltx("audit_broken"),
                    "_project": proj,
                }
            })
            with patch.object(export_service, "CURRENT_STATE", state), \
                 patch.object(export_service, "PROJECTS_DIR", projects_dir), \
                 patch.object(export_service, "EXPORTS_DIR", root / "exports"), \
                 patch.object(export_service, "get_global_vfs",
                              return_value=type(
                                  "VFS", (),
                                  {"total_archives": 0, "entries": {}})()), \
                 patch("export_bundle.bundle_into_gamedata",
                       return_value={"ok": True, "errors": [], "warnings": [],
                                     "written_files": []}), \
                 patch("export_bundle.reference_validation",
                       return_value={"ok": True, "errors": [], "warnings": [],
                                     "typechecker": {}}), \
                 patch.object(export_service, "run_spawn_and_load_check",
                              return_value={"ok": True, "checks": []}):
                raw = json.dumps({"project": proj, "level": "l01_escape"}).encode()
                status, _ctype, payload = server.dispatch_inprocess_request(
                    "POST", "/api/preflight", raw)
            data = json.loads(payload.decode("utf-8"))
            self.assertEqual(status, 400)
            self.assertFalse(data["ok"])
            self.assertIn("INVALID_CONDLIST_SYNTAX",
                          {i.get("code") for i in data.get("errors", [])})


if __name__ == "__main__":
    unittest.main()

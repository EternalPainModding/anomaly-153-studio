#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
R1 export-workflow regression: the pre-flight/export gate must never silently
drop persisted quest nodes that have no id.

`export_quest_gate._validate_quest_sources_for_export` used to filter graph
nodes to those with a truthy id before validation, so a corrupted persisted
graph could pass 4/4 pre-flight while the export omitted those nodes with no
warning.  A node with no id is ambiguous (it cannot be linked, saved or
shipped) and must block the export with MISSING_NODE_ID.

Hermetic: temp projects/overrides, mocked bundle/spawn/VFS so no local
Anomaly install is required; the real quest gate runs unpatched.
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


def _graph_with_missing_id(only_missing: bool = False) -> dict:
    nodes = [
        {"id": "audit_start", "cond_0": "complete",
         "on_complete": "%=give_task(audit_end)%"},
        {"id": "audit_end", "cond_0": "complete",
         "on_complete": "%=reward_money(1)%"},
        # No "id" key: the old gate dropped this node instead of reporting it.
        {"task_id": "audit_orphan", "type": "story", "title": "No id",
         "cond_0": "complete", "on_complete": "%=reward_money(1)%"},
        # Empty id is the same ambiguity after JSON round-tripping.
        {"id": "", "task_id": "audit_orphan_empty", "type": "story",
         "title": "Empty id", "cond_0": "complete",
         "on_complete": "%=reward_money(1)%"},
    ]
    if only_missing:
        nodes = nodes[2:]
    return {
        "schema_version": "1.0.0",
        "kind": "quest",
        "graph_id": "audit_missing_id",
        "label": "Audit graph with id-less nodes",
        "nodes": nodes,
        "edges": [{"from": "audit_start", "to": "audit_end",
                   "label": "event"}],
    }


def _write_project(projects_dir: pathlib.Path, project: str,
                   state: dict) -> None:
    proj = projects_dir / project
    (proj / "autosave").mkdir(parents=True, exist_ok=True)
    (proj / "project.anomaly").write_text("{}", encoding="utf-8")
    (proj / "autosave" / "state_latest.json").write_text(
        json.dumps(state), encoding="utf-8")


def _fast_ok_patches():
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


def _assert_missing_node_id(res):
    assert not res["ok"], json.dumps(res, indent=2)[:2000]
    quests = next(c for c in res["checks"] if c["domain"] == "quests")
    assert not quests["ok"], json.dumps(res, indent=2)[:2000]
    assert "MISSING_NODE_ID" in {i.get("code") for i in res["errors"]}, \
        json.dumps(res["errors"], indent=2)[:2000]


class TestPersistedGraphIdLessNodes(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.projects_dir = pathlib.Path(self._tmp.name) / "projects"
        self.projects_dir.mkdir(parents=True, exist_ok=True)

    def _state(self, graph):
        proj = "flow_proj"
        state = {"project": proj, "active_level": "l01_escape",
                 "quest_edits": {}, "graphs": {"quest:audit_graph": graph}}
        _write_project(self.projects_dir, proj, state)
        return state

    def test_valid_persisted_graph_still_passes(self):
        state = self._state({
            "schema_version": "1.0.0", "kind": "quest",
            "graph_id": "audit_ok",
            "nodes": [
                {"id": "audit_start", "cond_0": "complete",
                 "on_complete": "%=give_task(audit_end)%"},
                {"id": "audit_end", "cond_0": "complete",
                 "on_complete": "%=reward_money(1)%"},
            ],
            "edges": [{"from": "audit_start", "to": "audit_end",
                       "label": "event"}],
        })
        res = _preflight(self.projects_dir, state)
        self.assertTrue(res["ok"], msg=json.dumps(res, indent=2)[:2000])
        quests = next(c for c in res["checks"] if c["domain"] == "quests")
        self.assertTrue(quests["ok"])

    def test_id_less_node_among_valid_nodes_blocks_preflight(self):
        state = self._state(_graph_with_missing_id(only_missing=False))
        res = _preflight(self.projects_dir, state)
        _assert_missing_node_id(res)

    def test_graph_with_only_id_less_nodes_blocks_preflight(self):
        # Regression: the old code skipped a graph with no id-bearing nodes
        # (`if not entry_nodes: continue`), so this passed 4/4 silently.
        state = self._state(_graph_with_missing_id(only_missing=True))
        res = _preflight(self.projects_dir, state)
        _assert_missing_node_id(res)

    def _route_patches(self, state, root, projects_dir):
        return [
            patch.object(export_service, "CURRENT_STATE", state),
            patch.object(export_service, "PROJECTS_DIR", projects_dir),
            patch.object(export_service, "EXPORTS_DIR", root / "exports"),
            patch.object(export_service, "get_global_vfs",
                         return_value=type(
                             "VFS", (),
                             {"total_archives": 0, "entries": {}})()),
            patch("export_bundle.bundle_into_gamedata",
                  return_value={"ok": True, "errors": [],
                                "warnings": [],
                                "written_files": []}),
            patch("export_bundle.reference_validation",
                  return_value={"ok": True, "errors": [],
                                "warnings": [],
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

    def test_export_db0_route_blocks_id_less_graph_without_writing(self):
        proj = "route_proj"
        state = {"project": proj, "active_level": "l01_escape",
                 "quest_edits": {},
                 "graphs": {"quest:audit_graph":
                            _graph_with_missing_id(only_missing=False)}}
        _write_project(self.projects_dir, proj, state)
        root = self.projects_dir.parent
        raw = json.dumps({
            "project": proj, "mod_name": "BlockedMod",
            "archive_name": "must_not_exist.db0",
            "deploy_target": "exports",
        }).encode("utf-8")
        with contextlib.ExitStack() as stack:
            for p in self._route_patches(state, root, self.projects_dir):
                stack.enter_context(p)
            status, _ctype, payload = server.dispatch_inprocess_request(
                "POST", "/api/export_db0", raw)
        data = json.loads(payload.decode("utf-8"))
        self.assertEqual(status, 400, msg=data)
        self.assertFalse(data["ok"])
        self.assertIn("MISSING_NODE_ID",
                      {i.get("code") for i in data.get("errors", [])})
        exports = root / "exports"
        self.assertFalse(exports.exists()
                         or (exports / "must_not_exist.db0").exists(),
                         msg="blocked export must not write an archive")


if __name__ == "__main__":
    unittest.main()
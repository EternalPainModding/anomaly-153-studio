#!/usr/bin/env python3
"""
M3.5 — Tab 4 unified pre-flight check (POST /api/preflight).

Covers backend/export_service.run_preflight_check (unit, hermetic — mocks
export_bundle / spawn_check_service / db0_vfs so no local Anomaly install
is required) plus end-to-end integration tests proving the live route
POST /api/preflight hits export_service.run_preflight_check via
server.dispatch_inprocess_request (no real HTTP socket).

``backend/`` is added to ``sys.path`` (same as server.py) so ``import server``
and ``import routes`` resolve.
"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(REPO))

import server  # noqa: E402
import routes  # noqa: E402
import export_service  # noqa: E402


def _call(method, path, body=None):
    raw = json.dumps(body).encode("utf-8") if body is not None else b""
    status, _ctype, payload = server.dispatch_inprocess_request(method, path, raw)
    try:
        data = json.loads(payload.decode("utf-8"))
    except Exception:
        data = {}
    return status, data


class TestRunPreflightCheckUnit(unittest.TestCase):
    """Hermetic unit tests for export_service.run_preflight_check."""

    def _clean_state(self):
        return {"project": "default", "active_level": "l01_escape",
                "quest_edits": {}}

    def test_preflight_ok_when_all_checks_pass(self):
        state = self._clean_state()
        with patch.object(export_service, "CURRENT_STATE", state), \
             patch.object(export_service, "_validate_quest_edits_for_export",
                          return_value={"ok": True, "errors": [], "warnings": []}), \
             patch("export_bundle.bundle_into_gamedata",
                   return_value={"ok": True, "errors": [], "warnings": []}), \
             patch.object(export_service, "get_global_vfs",
                          return_value=type("VFS", (), {"total_archives": 1,
                                                        "entries": {}})()), \
             patch("export_bundle.reference_validation",
                   return_value={"ok": True, "errors": [], "warnings": []}), \
             patch.object(export_service, "run_spawn_and_load_check",
                          return_value={"ok": True, "checks": []}):
            res = export_service.run_preflight_check({"project": "default",
                                                      "level": "l01_escape"})
        self.assertTrue(res["ok"])
        self.assertEqual(res["summary"]["error_count"], 0)
        domains = {c["domain"] for c in res["checks"]}
        self.assertEqual(domains, {"quests", "bundle", "assets", "spawns"})
        self.assertEqual(res["summary"]["checks_run"], 4)
        self.assertEqual(res["summary"]["checks_passed"], 4)

    def test_preflight_blocks_on_quest_graph_error(self):
        state = self._clean_state()
        with patch.object(export_service, "CURRENT_STATE", state), \
             patch.object(export_service, "_validate_quest_edits_for_export",
                          return_value={"ok": False, "error_count": 1,
                                        "warn_count": 0,
                                        "errors": [{"severity": "ERROR",
                                                    "code": "SOFTLOCK_NO_ENTRY",
                                                    "message_en": "no entry"}],
                                        "warnings": []}), \
             patch("export_bundle.bundle_into_gamedata",
                   return_value={"ok": True, "errors": [], "warnings": []}), \
             patch.object(export_service, "get_global_vfs",
                          return_value=type("VFS", (), {"total_archives": 1,
                                                        "entries": {}})()), \
             patch("export_bundle.reference_validation",
                   return_value={"ok": True, "errors": [], "warnings": []}), \
             patch.object(export_service, "run_spawn_and_load_check",
                          return_value={"ok": True, "checks": []}):
            res = export_service.run_preflight_check({"project": "default"})
        self.assertFalse(res["ok"])
        self.assertEqual(res["summary"]["error_count"], 1)
        quests = next(c for c in res["checks"] if c["domain"] == "quests")
        self.assertFalse(quests["ok"])
        self.assertEqual(quests["error_count"], 1)

    def test_preflight_spawn_check_fail_blocks(self):
        state = self._clean_state()
        with patch.object(export_service, "CURRENT_STATE", state), \
             patch.object(export_service, "_validate_quest_edits_for_export",
                          return_value={"ok": True, "errors": [], "warnings": []}), \
             patch("export_bundle.bundle_into_gamedata",
                   return_value={"ok": True, "errors": [], "warnings": []}), \
             patch.object(export_service, "get_global_vfs",
                          return_value=type("VFS", (), {"total_archives": 1,
                                                        "entries": {}})()), \
             patch("export_bundle.reference_validation",
                   return_value={"ok": True, "errors": [], "warnings": []}), \
             patch.object(export_service, "run_spawn_and_load_check",
                          return_value={"ok": False, "checks": [
                              {"status": "FAIL", "code": "LVL_MISSING",
                               "msg_en": "level not found",
                               "msg_ru": "уровень не найден"}]}):
            res = export_service.run_preflight_check({"project": "default"})
        self.assertFalse(res["ok"])
        spawns = next(c for c in res["checks"] if c["domain"] == "spawns")
        self.assertFalse(spawns["ok"])
        self.assertEqual(spawns["error_count"], 1)
        self.assertIn("LVL_MISSING", str(res["errors"]))

    def test_preflight_spawn_pass_not_counted_as_warning(self):
        """A spawn check with status PASS must not inflate warnings/warn_count."""
        state = self._clean_state()
        with patch.object(export_service, "CURRENT_STATE", state), \
             patch.object(export_service, "_validate_quest_edits_for_export",
                          return_value={"ok": True, "errors": [], "warnings": []}), \
             patch("export_bundle.bundle_into_gamedata",
                   return_value={"ok": True, "errors": [], "warnings": []}), \
             patch.object(export_service, "get_global_vfs",
                          return_value=type("VFS", (), {"total_archives": 1,
                                                        "entries": {}})()), \
             patch("export_bundle.reference_validation",
                   return_value={"ok": True, "errors": [], "warnings": []}), \
             patch.object(export_service, "run_spawn_and_load_check",
                          return_value={"ok": True, "checks": [
                              {"status": "PASS", "code": "SPAWN_ENTITY_VALID",
                               "msg_en": "Object 'test' verified.",
                               "msg_ru": "Объект 'test' проверен."}]}):
            res = export_service.run_preflight_check({"project": "default"})
        self.assertTrue(res["ok"])
        self.assertEqual(res["summary"]["error_count"], 0)
        self.assertEqual(res["summary"]["warn_count"], 0)
        spawns = next(c for c in res["checks"] if c["domain"] == "spawns")
        self.assertEqual(spawns["warn_count"], 0)
        self.assertEqual(spawns["error_count"], 0)
        self.assertEqual(len(spawns["warnings"]), 0)

    def test_preflight_non_active_project_unknown_is_honest_error(self):
        """Requesting a project without a project.anomaly manifest is an
        honest error (ok=False, PROJECT_NOT_FOUND), never an empty ok:true
        pre-flight of the active project's state."""
        with tempfile.TemporaryDirectory() as td:
            projects_dir = pathlib.Path(td)
            state = {"project": "active_proj", "active_level": "l01_escape",
                     "quest_edits": {}}
            res = export_service.run_preflight_check(
                {"project": "ghost_proj"}, state=state,
                projects_dir=projects_dir)
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "PROJECT_NOT_FOUND")
        self.assertIn("ghost_proj", res["error"])
        self.assertIn("active_proj", res["error"])

    def test_preflight_uses_non_active_project_autosave_state(self):
        """A non-active project that exists (manifest present) is pre-flighted
        from its own autosave/state_latest.json — its quest_edits and
        active_level — never the active project's in-memory edits (no data
        leak). Matches export_db0.py's export gate."""
        with tempfile.TemporaryDirectory() as td:
            projects_dir = pathlib.Path(td)
            proj_dir = projects_dir / "other_proj"
            (proj_dir / "autosave").mkdir(parents=True)
            (proj_dir / "project.anomaly").write_text("{}", encoding="utf-8")
            state_file = proj_dir / "autosave" / "state_latest.json"
            state_file.write_text(
                json.dumps({"project": "other_proj",
                            "active_level": "l02_garbage",
                            "quest_edits": {"q1": {"title_text": "Q1"}}}),
                encoding="utf-8")

            active_state = {"project": "active_proj",
                            "active_level": "l01_escape",
                            "quest_edits": {"ACTIVE": {"title_text": "X"}}}

            seen = {}

            def fake_validate(edits, **kwargs):
                seen["edits"] = edits
                return {"ok": True, "errors": [], "warnings": []}

            bundle_calls = []

            def fake_bundle(root, project, staging_gd):
                bundle_calls.append(project)
                return {"ok": True, "errors": [], "warnings": []}

            with patch.object(export_service, "_validate_quest_edits_for_export",
                              side_effect=fake_validate), \
                 patch("export_bundle.bundle_into_gamedata",
                       side_effect=fake_bundle), \
                 patch.object(export_service, "get_global_vfs",
                              return_value=type("VFS", (), {"total_archives": 1,
                                                            "entries": {}})()), \
                 patch("export_bundle.reference_validation",
                       return_value={"ok": True, "errors": [], "warnings": []}), \
                 patch.object(export_service, "run_spawn_and_load_check",
                              return_value={"ok": True, "checks": []}):
                res = export_service.run_preflight_check(
                    {"project": "other_proj"}, state=active_state,
                    projects_dir=projects_dir)
        self.assertTrue(res["ok"])
        # quest gate validated the non-active project's autosave edits,
        # not the active project's in-memory edits
        self.assertEqual(seen["edits"], {"q1": {"title_text": "Q1"}})
        # bundle was asked to stage the non-active project
        self.assertEqual(bundle_calls, ["other_proj"])

    def test_preflight_defaults_to_active_project_and_level(self):
        """With no project/level in the payload, pre-flight defaults to the
        active project ("my_proj") and its active_level ("l02_garbage"):
        bundle_into_gamedata is asked to stage that project and
        run_spawn_and_load_check is given that level."""
        state = {"project": "my_proj", "active_level": "l02_garbage",
                 "quest_edits": {}}
        seen = {}
        def fake_validate(edits, **kwargs):
            seen["edits"] = edits
            return {"ok": True, "errors": [], "warnings": []}

        bundle_calls = []
        def fake_bundle(root, project, staging_gd):
            bundle_calls.append(project)
            return {"ok": True, "errors": [], "warnings": []}

        spawn_calls = []
        def fake_spawn(payload):
            spawn_calls.append(payload)
            return {"ok": True, "checks": []}

        with patch.object(export_service, "CURRENT_STATE", state), \
             patch.object(export_service, "_validate_quest_edits_for_export",
                          side_effect=fake_validate), \
             patch("export_bundle.bundle_into_gamedata",
                   side_effect=fake_bundle), \
             patch.object(export_service, "get_global_vfs",
                          return_value=type("VFS", (), {"total_archives": 1,
                                                        "entries": {}})()), \
             patch("export_bundle.reference_validation",
                   return_value={"ok": True, "errors": [], "warnings": []}), \
             patch.object(export_service, "run_spawn_and_load_check",
                          side_effect=fake_spawn):
            export_service.run_preflight_check({})  # no project/level payload

        self.assertEqual(seen["edits"], {})
        # bundle_into_gamedata staged the project from state, not active default
        self.assertEqual(bundle_calls, ["my_proj"])
        # run_spawn_and_load_check was given the active_level from state
        self.assertEqual(spawn_calls, [{"level": "l02_garbage"}])


class TestPreflightRouteIntegration(unittest.TestCase):
    """End-to-end: live POST /api/preflight hits export_service via server."""

    def test_preflight_route_hits_export_service(self):
        with patch.object(
            export_service, "run_preflight_check",
            return_value={"ok": True, "checks": [], "summary": {},
                          "errors": [], "warnings": []}) as mock_preflight:
            status, data = _call("POST", "/api/preflight",
                                 {"project": "default", "level": "l01_escape"})
        mock_preflight.assert_called_once()
        self.assertEqual(status, 200)
        self.assertTrue(data.get("ok"))

    def test_preflight_route_returns_400_when_blocked(self):
        with patch.object(
            export_service, "run_preflight_check",
            return_value={"ok": False, "checks": [],
                          "summary": {"error_count": 2},
                          "errors": [{"code": "SOFTLOCK_NO_ENTRY"}],
                          "warnings": []}) as mock_preflight:
            status, data = _call("POST", "/api/preflight", {"project": "x"})
        mock_preflight.assert_called_once()
        self.assertEqual(status, 400)
        self.assertFalse(data.get("ok"))

    def test_preflight_route_checks_all_four_domains(self):
        with patch.object(
            export_service, "run_preflight_check",
            return_value={"ok": True,
                          "checks": [
                              {"domain": "quests", "ok": True,
                               "error_count": 0, "warn_count": 0,
                               "errors": [], "warnings": []},
                              {"domain": "spawns", "ok": True,
                               "error_count": 0, "warn_count": 0,
                               "errors": [], "warnings": []},
                              {"domain": "bundle", "ok": True,
                               "error_count": 0, "warn_count": 0,
                               "errors": [], "warnings": []},
                              {"domain": "assets", "ok": True,
                               "error_count": 0, "warn_count": 0,
                               "errors": [], "warnings": []}],
                          "summary": {"error_count": 0, "warn_count": 0,
                                      "checks_run": 4, "checks_passed": 4},
                          "errors": [], "warnings": []}):
            status, data = _call("POST", "/api/preflight", {})
        self.assertEqual(status, 200)
        domains = {c["domain"] for c in data.get("checks", [])}
        self.assertEqual(domains, {"quests", "spawns", "bundle", "assets"})
        self.assertEqual(data["summary"]["checks_run"], 4)


if __name__ == "__main__":
    unittest.main()

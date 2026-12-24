#!/usr/bin/env python3
"""
Regression test: server.dispatch_inprocess_request live routes execute
the M2.1 extracted modules via v010 thin delegating shims.

Proves that POST /api/export_db0, POST /api/spawn_load_check and
POST /api/quests/validate_graph hit the extracted modules
(backend/export_service.py, backend/spawn_check_service.py,
backend/quest_validation_service.py) through their v010 shims, not
inline monolith bodies in v010_core_service.py.  This guards against
regression where v010 reverts to inline copies while the extracted
modules become dead sidecar copies.

``backend/`` is added to ``sys.path`` (same as server.py and every
other backend test) so ``import server`` and ``import routes`` resolve.
"""
from __future__ import annotations

import json
import pathlib
import sys
import unittest
from unittest.mock import patch

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(REPO))

import server  # noqa: E402
import routes  # noqa: E402
import export_service  # noqa: E402
import spawn_check_service  # noqa: E402
import quest_validation_service  # noqa: E402
import placement_actions  # noqa: E402


def _call(method, path, body=None):
    raw = json.dumps(body).encode("utf-8") if body is not None else b""
    status, _ctype, payload = server.dispatch_inprocess_request(method, path, raw)
    try:
        data = json.loads(payload.decode("utf-8"))
    except Exception:
        data = {}
    return status, data


class TestM21LivePathDelegation(unittest.TestCase):
    """Prove live routes execute extracted modules via v010 shims."""

    def test_export_db0_hits_export_service(self):
        """POST /api/export_db0 calls export_service.export_project_to_db0."""
        with patch.object(
            export_service, "run_preflight_check",
            return_value={"ok": True, "checks": [], "summary": {},
                          "errors": [], "warnings": []}) as mock_preflight, \
             patch.object(
            export_service, "export_project_to_db0"
        ) as mock_export:
            mock_export.return_value = {"ok": True}
            status, data = _call("POST", "/api/export_db0", {})
            mock_preflight.assert_called_once()
            mock_export.assert_called_once()
            self.assertEqual(status, 200)
            self.assertTrue(data.get("ok"))

    def test_export_db0_blocked_when_preflight_fails(self):
        """POST /api/export_db0 returns the pre-flight report (400) and
        never calls export_project_to_db0 when pre-flight fails."""
        with patch.object(
            export_service, "run_preflight_check",
            return_value={"ok": False,
                          "checks": [{"domain": "quests", "ok": False,
                                      "error_count": 1,
                                      "errors": [{"code": "SOFTLOCK_NO_ENTRY"}],
                                      "warnings": []}],
                          "summary": {"error_count": 1, "warn_count": 0,
                                      "checks_run": 1, "checks_passed": 0},
                          "errors": [{"code": "SOFTLOCK_NO_ENTRY"}],
                          "warnings": []}) as mock_preflight, \
             patch.object(
            export_service, "export_project_to_db0"
        ) as mock_export:
            status, data = _call("POST", "/api/export_db0", {})
            mock_preflight.assert_called_once()
            mock_export.assert_not_called()
            self.assertEqual(status, 400)
            self.assertFalse(data.get("ok"))

    def test_spawn_load_check_hits_spawn_check_service(self):
        """POST /api/spawn_load_check calls spawn_check_service.run_spawn_and_load_check."""
        with patch.object(
            spawn_check_service, "run_spawn_and_load_check"
        ) as mock_check:
            mock_check.return_value = {"ok": True}
            status, data = _call("POST", "/api/spawn_load_check", {})
            mock_check.assert_called_once()
            self.assertEqual(status, 200)
            self.assertTrue(data.get("ok"))

    def test_validate_graph_hits_quest_validation_service(self):
        """POST /api/quests/validate_graph calls quest_validation_service.validate_quest_or_dialog_graph."""
        with patch.object(
            quest_validation_service, "validate_quest_or_dialog_graph"
        ) as mock_validate:
            mock_validate.return_value = {"ok": True}
            status, data = _call("POST", "/api/quests/validate_graph", {})
            mock_validate.assert_called_once()
            self.assertEqual(status, 200)
            self.assertTrue(data.get("ok"))

    def test_placement_action_hits_placement_actions(self):
        """POST /api/placement/action calls placement_actions.handle_placement_action."""
        with patch.object(
            placement_actions, "handle_placement_action"
        ) as mock_place:
            mock_place.return_value = {"ok": True}
            status, data = _call(
                "POST", "/api/placement/action", {"op": "list"})
            mock_place.assert_called_once()
            self.assertEqual(status, 200)
            self.assertTrue(data.get("ok"))


if __name__ == "__main__":
    unittest.main()

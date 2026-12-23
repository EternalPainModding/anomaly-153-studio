#!/usr/bin/env python3
"""
Direct unit tests for the M3.1 quest/preset route group delegated into
``backend/routes/quest_dialog.py``.

GET    /api/spawns/catalog
POST   /api/quests/instantiate_template
POST   /api/quests/save_template, /api/quest_templates/save_custom

These tests call ``quest_dialog.handle_get`` / ``handle_post`` directly with a
fake request handler (canonical, directly tested implementation) and also
prove ``server.dispatch_inprocess_request`` delegates these live routes to
the extracted module rather than running inline copies in server.py.
"""

from __future__ import annotations

import io
import json
import pathlib
import sys
import unittest
from unittest.mock import patch

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(REPO))

import routes.quest_dialog as quest_dialog  # noqa: E402
import server  # noqa: E402  (patch server.story_campaign_presets_service / server.spawn_catalog_service)
import routes  # noqa: E402


class FakeHandler:
    """Minimal stand-in for the server request handler used by route modules."""

    def __init__(self):
        self.sent = []  # ("json", payload, status)
        self.headers = {}
        self.status_code = None
        self.wfile = io.BytesIO()

    def send_json(self, payload, status=200):
        self.sent.append(("json", payload, status))

    def send_service_json(self, payload):
        status = 200
        if isinstance(payload, dict) and payload.get("ok") is False:
            code = str(payload.get("code") or "")
            if code.endswith("_NOT_FOUND") or code == "NOT_FOUND":
                status = 404
            elif code.endswith(("_EXISTS", "_COLLISION", "_NOT_ACTIVE")):
                status = 409
            else:
                status = 400
        self.send_json(payload, status)

    def send_response(self, code):
        self.status_code = code

    def send_header(self, name, value):
        self.headers.setdefault(name, []).append(value)

    def end_headers(self):
        pass

    def parse_int(self, qs, name, default, min_value=None, max_value=None):
        return default

    def parse_float(self, qs, name, default, min_value=None, max_value=None):
        return float(default)


def _call(method, path, body=None, query=None):
    raw = json.dumps(body).encode("utf-8") if body is not None else b""
    full_path = path if query is None else f"{path}?{query}"
    status, _ctype, payload = server.dispatch_inprocess_request(method, full_path, raw)
    try:
        data = json.loads(payload.decode("utf-8"))
    except Exception:
        data = {}
    return status, data


class TestQuestPresetRouteModule(unittest.TestCase):
    """Direct handler tests for the delegated M3.1 routes."""

    def test_module_exposes_handlers(self):
        self.assertTrue(callable(quest_dialog.handle_get))
        self.assertTrue(callable(quest_dialog.handle_post))

    def test_get_spawns_catalog(self):
        with patch.object(quest_dialog, "spawn_catalog_service") as mock_scs:
            mock_scs.get_verified_spawn_catalog.return_value = {
                "ok": True, "items": [{"section": "wpn_ak74"}]
            }
            h = FakeHandler()
            self.assertTrue(
                quest_dialog.handle_get(
                    h, "/api/spawns/catalog",
                    {"category": ["weapons"], "q": ["ak"]})
            )
        mock_scs.get_verified_spawn_catalog.assert_called_once_with(
            category="weapons", query="ak")
        self.assertEqual(h.sent[0][1], {"ok": True, "items": [{"section": "wpn_ak74"}]})
        self.assertEqual(h.sent[0][2], 200)

    def test_get_spawns_catalog_defaults(self):
        with patch.object(quest_dialog, "spawn_catalog_service") as mock_scs:
            mock_scs.get_verified_spawn_catalog.return_value = {"ok": True}
            h = FakeHandler()
            self.assertTrue(quest_dialog.handle_get(h, "/api/spawns/catalog", {}))
        mock_scs.get_verified_spawn_catalog.assert_called_once_with(
            category=None, query="")

    def test_get_spawns_catalog_503_when_service_missing(self):
        with patch.object(quest_dialog, "spawn_catalog_service", None):
            h = FakeHandler()
            self.assertTrue(quest_dialog.handle_get(h, "/api/spawns/catalog", {}))
        self.assertEqual(h.sent[0][2], 503)
        self.assertEqual(
            h.sent[0][1], {"ok": False, "error": "spawn_catalog_service not loaded"})

    def test_post_instantiate_template(self):
        with patch.object(server, "story_campaign_presets_service") as mock_scp:
            mock_scp.instantiate_quest_template.return_value = {"ok": True}
            h = FakeHandler()
            self.assertTrue(
                quest_dialog.handle_post(
                    h, "/api/quests/instantiate_template",
                    {"template_id": "t1", "level": "l01_escape"})
            )
        mock_scp.instantiate_quest_template.assert_called_once_with(
            {"template_id": "t1", "level": "l01_escape"})
        self.assertEqual(h.sent[0][1], {"ok": True})

    def test_post_instantiate_template_503_when_service_missing(self):
        with patch.object(server, "story_campaign_presets_service", None):
            h = FakeHandler()
            self.assertTrue(
                quest_dialog.handle_post(
                    h, "/api/quests/instantiate_template", {"template_id": "t1"})
            )
        self.assertEqual(h.sent[0][2], 503)
        self.assertEqual(
            h.sent[0][1],
            {"ok": False, "error": "story_campaign_presets_service not loaded"})

    def test_post_save_template(self):
        with patch.object(server, "story_campaign_presets_service") as mock_scp:
            mock_scp.save_custom_template.return_value = {"ok": True}
            h = FakeHandler()
            self.assertTrue(
                quest_dialog.handle_post(
                    h, "/api/quests/save_template", {"name": "My Quest"})
            )
        mock_scp.save_custom_template.assert_called_once_with({"name": "My Quest"})
        self.assertEqual(h.sent[0][1], {"ok": True})

    def test_post_save_custom_template(self):
        with patch.object(server, "story_campaign_presets_service") as mock_scp:
            mock_scp.save_custom_template.return_value = {"ok": True}
            h = FakeHandler()
            self.assertTrue(
                quest_dialog.handle_post(
                    h, "/api/quest_templates/save_custom", {"name": "Custom"})
            )
        mock_scp.save_custom_template.assert_called_once_with({"name": "Custom"})
        self.assertEqual(h.sent[0][1], {"ok": True})

    def test_post_save_template_503_when_service_missing(self):
        with patch.object(server, "story_campaign_presets_service", None):
            h = FakeHandler()
            self.assertTrue(
                quest_dialog.handle_post(
                    h, "/api/quest_templates/save_custom", {"name": "Custom"})
            )
        self.assertEqual(h.sent[0][2], 503)
        self.assertEqual(
            h.sent[0][1],
            {"ok": False, "error": "story_campaign_presets_service not loaded"})

    def test_handle_post_returns_false_for_unknown_path(self):
        h = FakeHandler()
        self.assertFalse(quest_dialog.handle_post(h, "/api/no/such/route", {}))
        self.assertEqual(h.sent, [])


class TestServerDelegatesQuestPresetRoutes(unittest.TestCase):
    """Prove dispatch_inprocess_request hits routes.quest_dialog for M3.1 routes."""

    def test_get_spawns_catalog_delegates(self):
        with patch.object(routes.quest_dialog, "handle_get") as mock_handle:
            mock_handle.return_value = True
            _call("GET", "/api/spawns/catalog?category=weapons&q=ak")
            mock_handle.assert_called_once()
            self.assertEqual(mock_handle.call_args[0][1], "/api/spawns/catalog")
            self.assertEqual(mock_handle.call_args[0][2]["category"], ["weapons"])

    def test_post_instantiate_template_delegates(self):
        with patch.object(routes.quest_dialog, "handle_post") as mock_handle:
            mock_handle.return_value = True
            _call("POST", "/api/quests/instantiate_template",
                  body={"template_id": "t1"})
            mock_handle.assert_called_once()
            self.assertEqual(mock_handle.call_args[0][1],
                             "/api/quests/instantiate_template")
            self.assertEqual(mock_handle.call_args[0][2]["template_id"], "t1")

    def test_post_save_template_delegates(self):
        with patch.object(routes.quest_dialog, "handle_post") as mock_handle:
            mock_handle.return_value = True
            _call("POST", "/api/quests/save_template", body={"name": "x"})
            mock_handle.assert_called_once()
            self.assertEqual(mock_handle.call_args[0][1], "/api/quests/save_template")

    def test_post_save_custom_template_delegates(self):
        with patch.object(routes.quest_dialog, "handle_post") as mock_handle:
            mock_handle.return_value = True
            _call("POST", "/api/quest_templates/save_custom", body={"name": "x"})
            mock_handle.assert_called_once()
            self.assertEqual(mock_handle.call_args[0][1],
                             "/api/quest_templates/save_custom")


class TestNoDeadInlineCopiesInServer(unittest.TestCase):
    """M3.1: the moved routes must not linger as dead inline copies in server.py."""

    def test_no_inline_spawns_catalog_in_server(self):
        src = pathlib.Path(server.__file__).read_text(encoding="utf-8")
        self.assertNotIn('path == "/api/spawns/catalog"', src)
        self.assertNotIn("spawn_catalog_service not loaded", src)

    def test_no_inline_quest_presets_in_server(self):
        src = pathlib.Path(server.__file__).read_text(encoding="utf-8")
        self.assertNotIn('path == "/api/quests/instantiate_template"', src)
        self.assertNotIn(
            'path in ("/api/quests/save_template", "/api/quest_templates/save_custom")',
            src)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""
Direct unit tests for backend/routes/quest_dialog.py (M2.2 slice 2).

These tests call ``quest_dialog.handle_get`` / ``handle_post`` directly with a
fake request handler.  They deliberately do NOT use
``server.dispatch_inprocess_request`` -- server.py keeps its own inline copies
of these handlers (source-stable for the source-text audit tests) and is
covered by the audit tests; this module is the canonical, directly tested
implementation of the quest/dialog route group.

``backend/`` is on ``sys.path`` (same as server.py and every other backend
test) so the route module's top-level imports (``studio_context``-free here;
``v010_core_service``, ``quest_logic_service``, ...) resolve.
"""
from __future__ import annotations

import io
import unittest
from unittest.mock import patch

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

import routes.quest_dialog as quest_dialog  # noqa: E402
import server  # noqa: E402  (patch server.quest_logic_service; quest_dialog reads it lazily via _quest_logic_service())


class FakeHandler:
    """Minimal stand-in for the server request handler used by route modules."""

    def __init__(self):
        self.sent = []  # ("json", payload, status) | ("unavailable", feature)
        self.headers = {}
        self.status_code = None
        self.wfile = io.BytesIO()

    def send_json(self, payload, status=200):
        self.sent.append(("json", payload, status))

    def send_json_bytes(self, body, status=200):
        self.sent.append(("bytes", body, status))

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

    def _unavailable(self, feature):
        self.sent.append(("unavailable", feature))
        self.send_json(
            {"ok": False, "code": "FEATURE_UNAVAILABLE",
             "error": f"Feature '{feature}' is not part of this build"}, 503)


class TestQuestDialogRouteModule(unittest.TestCase):
    def test_module_exposes_handle_get_and_handle_post(self):
        self.assertTrue(callable(quest_dialog.handle_get))
        self.assertTrue(callable(quest_dialog.handle_post))

    def test_handle_post_returns_false_for_unknown_path(self):
        h = FakeHandler()
        self.assertFalse(quest_dialog.handle_post(h, "/api/no/such/route", {}))
        self.assertEqual(h.sent, [])

    def test_handle_get_returns_false_for_unknown_path(self):
        h = FakeHandler()
        self.assertFalse(quest_dialog.handle_get(h, "/api/no/such/route", {}))
        self.assertEqual(h.sent, [])

    def test_get_quests_graph_passes_query_through(self):
        with patch.object(quest_dialog, "v010_core_service") as mock_v010:
            mock_v010.load_graph_payload.return_value = {"ok": True, "graph": {}}
            h = FakeHandler()
            self.assertTrue(
                quest_dialog.handle_get(
                    h,
                    "/api/quests/graph",
                    {"kind": ["dialog"], "graph_id": ["my_graph"], "project": ["p1"]},
                )
            )
        self.assertEqual(len(h.sent), 1)
        kind, payload, status = h.sent[0]
        self.assertEqual(kind, "json")
        self.assertEqual(status, 200)
        self.assertEqual(payload, {"ok": True, "graph": {}})
        mock_v010.load_graph_payload.assert_called_once_with(
            "dialog", "my_graph", project="p1")

    def test_get_quests_graph_uses_defaults(self):
        with patch.object(quest_dialog, "v010_core_service") as mock_v010:
            mock_v010.load_graph_payload.return_value = {"ok": False, "code": "NOT_FOUND"}
            h = FakeHandler()
            self.assertTrue(quest_dialog.handle_get(h, "/api/quests/graph", {}))
        mock_v010.load_graph_payload.assert_called_once_with(
            "quest", "custom", project=None)

    def test_get_quests_campaign_decodes_path_segment(self):
        with patch.object(server, "quest_logic_service") as mock_ql:
            mock_ql.build_campaign_graph.return_value = {"ok": True}
            h = FakeHandler()
            self.assertTrue(
                quest_dialog.handle_get(
                    h, "/api/quests/campaign/tm_escape%201.ltx", {})
            )
        mock_ql.build_campaign_graph.assert_called_once_with("tm_escape 1.ltx")
        self.assertEqual(h.sent[0][1], {"ok": True})

    def test_get_quests_dialog(self):
        with patch.object(server, "quest_logic_service") as mock_ql:
            mock_ql.get_dialog_graph.return_value = {"ok": True, "dialog": "d1"}
            h = FakeHandler()
            self.assertTrue(
                quest_dialog.handle_get(h, "/api/quests/dialog/inf_trader", {})
            )
        mock_ql.get_dialog_graph.assert_called_once_with("inf_trader")
        self.assertEqual(h.sent[0][1], {"ok": True, "dialog": "d1"})

    def test_get_loadscreen_tips(self):
        with patch.object(server, "quest_logic_service") as mock_ql:
            mock_ql.get_loadscreen_tips.return_value = ["tip one", "tip two"]
            h = FakeHandler()
            self.assertTrue(quest_dialog.handle_get(h, "/api/loadscreen_tips", {}))
        self.assertEqual(h.sent[0][1], {"tips": ["tip one", "tip two"]})
        self.assertEqual(h.sent[0][2], 200)

    def test_post_quests_graph_persists_body(self):
        with patch.object(quest_dialog, "v010_core_service") as mock_v010:
            mock_v010.save_graph_payload.return_value = {"ok": True}
            h = FakeHandler()
            body = {"kind": "quest", "nodes": []}
            self.assertTrue(quest_dialog.handle_post(h, "/api/quests/graph", body))
        mock_v010.save_graph_payload.assert_called_once_with(body)
        self.assertEqual(h.sent[0][1], {"ok": True})

    def test_post_quests_graph_reset(self):
        with patch.object(quest_dialog, "v010_core_service") as mock_v010:
            mock_v010.reset_graph_payload.return_value = {"ok": True, "code": "GRAPH_RESET"}
            h = FakeHandler()
            self.assertTrue(quest_dialog.handle_post(h, "/api/quests/graph/reset", {"graph_id": "x"}))
        mock_v010.reset_graph_payload.assert_called_once_with({"graph_id": "x"})

    def test_post_quests_validate_graph_enriches_payload(self):
        with patch.object(quest_dialog, "spawn_data_service") as mock_spawn, \
                patch.object(quest_dialog, "v010_core_service") as mock_v010:
            mock_spawn.enrich_validation_payload.return_value = {"enriched": True}
            mock_v010.validate_quest_or_dialog_graph.return_value = {"ok": True}
            h = FakeHandler()
            body = {"quest_id": "q1"}
            self.assertTrue(quest_dialog.handle_post(h, "/api/quests/validate_graph", body))
        mock_spawn.enrich_validation_payload.assert_called_once_with(body)
        mock_v010.validate_quest_or_dialog_graph.assert_called_once_with({"enriched": True})
        self.assertEqual(h.sent[0][1], {"ok": True})

    def test_post_quests_save_node(self):
        with patch.object(server, "quest_logic_service") as mock_ql:
            mock_ql.save_quest_and_text.return_value = {"ok": True, "code": "SAVED"}
            h = FakeHandler()
            self.assertTrue(
                quest_dialog.handle_post(h, "/api/quests/save_node", {"task_id": "q1"})
            )
        mock_ql.save_quest_and_text.assert_called_once_with({"task_id": "q1"})

    def test_post_quests_save_rejects_missing_identity(self):
        with patch.object(server, "quest_logic_service") as mock_ql:
            h = FakeHandler()
            self.assertTrue(quest_dialog.handle_post(h, "/api/quests/save", {}))
        self.assertEqual(h.sent[0][1], {
            "ok": False,
            "code": "BAD_REQUEST",
            "error": "Dialog/quest save needs task_id, title_id or descr_id",
        })
        self.assertEqual(h.sent[0][2], 400)
        mock_ql.save_quest_and_text.assert_not_called()

    def test_post_quests_save_maps_status(self):
        with patch.object(server, "quest_logic_service") as mock_ql:
            mock_ql.save_quest_and_text.return_value = {"ok": False, "error": "bad"}
            h = FakeHandler()
            self.assertTrue(
                quest_dialog.handle_post(
                    h, "/api/quests/save", {"task_id": "q1", "title_id": "t"}
                )
            )
        self.assertEqual(h.sent[0][2], 400)
        mock_ql.save_quest_and_text.return_value = {"ok": True}
        h2 = FakeHandler()
        quest_dialog.handle_post(h2, "/api/quests/save", {"task_id": "q1"})
        self.assertEqual(h2.sent[0][2], 200)

    def test_post_quests_export_mod_maps_http_status(self):
        with patch.object(server, "quest_logic_service") as mock_ql:
            mock_ql.build_moddb_addon_zip.return_value = {
                "ok": False, "http_status": 409, "code": "PROJECT_EXISTS"}
            h = FakeHandler()
            self.assertTrue(
                quest_dialog.handle_post(h, "/api/quests/export_mod", {"mod_name": "m"})
            )
            self.assertEqual(h.sent[0][2], 409)
            self.assertEqual(h.sent[0][1]["code"], "PROJECT_EXISTS")
            mock_ql.build_moddb_addon_zip.return_value = {"ok": True}
            h2 = FakeHandler()
            quest_dialog.handle_post(h2, "/api/quests/export_mod", {"mod_name": "m"})
            self.assertEqual(h2.sent[0][2], 200)

    def test_post_quests_clone_item_normalizes_fields(self):
        with patch.object(quest_dialog, "quest_item_cloner_service") as mock_clone:
            mock_clone.clone_quest_item_to_ltx.return_value = {"ok": True}
            h = FakeHandler()
            body = {
                "new_section": "my_item",
                "inv_name": "My Item",
                "description": "A desc",
            }
            self.assertTrue(quest_dialog.handle_post(h, "/api/quests/clone_item", body))
        # Body is mutated in place: original keys (new_section, inv_name,
        # description) remain alongside the normalized keys.  Mirrors server.py.
        expected = {
            "new_section": "my_item",
            "inv_name": "My Item",
            "description": "A desc",
            "section_id": "my_item",
            "template_id": "device_pda_1",
            "name_en": "My Item",
            "name_de": "My Item",
            "descr_en": "A desc",
            "descr_de": "A desc",
        }
        mock_clone.clone_quest_item_to_ltx.assert_called_once_with(expected)
        self.assertEqual(h.sent[0][2], 200)

    def test_post_quests_clone_item_invalid_input_is_400(self):
        with patch.object(quest_dialog, "quest_item_cloner_service") as mock_clone:
            mock_clone.clone_quest_item_to_ltx.return_value = {
                "ok": False, "code": "INVALID_INPUT", "error": "bad section"}
            h = FakeHandler()
            self.assertTrue(
                quest_dialog.handle_post(h, "/api/quests/clone_item", {"new_section": "x"})
            )
        self.assertEqual(h.sent[0][2], 400)

    def test_post_quests_clone_item_service_missing_is_503(self):
        with patch.object(quest_dialog, "quest_item_cloner_service", None):
            h = FakeHandler()
            self.assertTrue(
                quest_dialog.handle_post(h, "/api/quests/clone_item", {"new_section": "x"})
            )
        self.assertEqual(h.sent[0][1], {
            "ok": False, "error": "quest_item_cloner_service not loaded",
        })
        self.assertEqual(h.sent[0][2], 503)

    def test_post_save_loadscreen_tip(self):
        with patch.object(server, "quest_logic_service") as mock_ql:
            mock_ql.save_loadscreen_tip.return_value = {"ok": True}
            h = FakeHandler()
            self.assertTrue(
                quest_dialog.handle_post(h, "/api/save_loadscreen_tip", {"id": "tip"})
            )
        mock_ql.save_loadscreen_tip.assert_called_once_with({"id": "tip"})


if __name__ == "__main__":
    unittest.main()

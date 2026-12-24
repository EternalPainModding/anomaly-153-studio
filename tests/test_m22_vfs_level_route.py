#!/usr/bin/env python3
"""
Direct unit tests for backend/routes/vfs_level.py (M2.2 slice 1).

These tests call ``vfs_level.handle_get`` / ``handle_post`` directly with a
fake request handler.  They deliberately do NOT use
``server.dispatch_inprocess_request`` / ``server._SPAWN_RESPONSE_CACHE`` --
those stay pinned in server.py and are covered by the audit tests.  The vfs
level module is pure-read and touches no server module-level state, so it can
be tested in isolation.

``backend/`` is on ``sys.path`` (same as server.py and every other backend
test) so the route module's top-level imports (``studio_context``,
``ai_graph``, ``config_index_service``, ...) resolve.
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

import routes.vfs_level as vfs_level  # noqa: E402
import server  # noqa: E402  (patch server.OGF_FILES; vfs_level reads it lazily via _ogf_files())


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
        raw = qs.get(name, [None])[0]
        if raw is None or raw == "":
            return default
        try:
            value = int(str(raw).strip(), 10)
        except (TypeError, ValueError):
            self.send_json(
                {"ok": False, "code": "BAD_PARAM",
                 "error": f"Query parameter '{name}' must be a number"}, 400)
            return None
        if min_value is not None:
            value = max(min_value, value)
        if max_value is not None:
            value = min(max_value, value)
        return value

    def parse_float(self, qs, name, default, min_value=None, max_value=None):
        raw = qs.get(name, [None])[0]
        if raw is None or raw == "":
            return float(default)
        try:
            value = float(str(raw).strip())
        except (TypeError, ValueError):
            self.send_json(
                {"ok": False, "code": "BAD_PARAM",
                 "error": f"Query parameter '{name}' must be a number"}, 400)
            return None
        if min_value is not None:
            value = max(min_value, value)
        if max_value is not None:
            value = min(max_value, value)
        return value

    def _unavailable(self, feature):
        self.sent.append(("unavailable", feature))
        self.send_json(
            {"ok": False, "code": "FEATURE_UNAVAILABLE",
             "error": f"Feature '{feature}' is not part of this build"}, 503)


class TestVfsLevelRouteModule(unittest.TestCase):
    def test_module_exposes_handle_get_and_handle_post(self):
        self.assertTrue(callable(vfs_level.handle_get))
        self.assertTrue(callable(vfs_level.handle_post))

    def test_handle_post_returns_false_read_only(self):
        h = FakeHandler()
        self.assertFalse(vfs_level.handle_post(h, "/api/ogf_list", {}))
        self.assertEqual(h.sent, [])

    def test_unknown_path_returns_false(self):
        h = FakeHandler()
        self.assertFalse(vfs_level.handle_get(h, "/api/does_not_exist", {}))
        self.assertEqual(h.sent, [])


class TestOgfLtxListing(unittest.TestCase):
    def _listing_calls(self, path, qs):
        h = FakeHandler()
        handled = vfs_level.handle_get(h, path, qs)
        return h, handled

    def test_ogf_list_structure(self):
        h, handled = self._listing_calls("/api/ogf_list", {"q": [""], "limit": ["10"]})
        self.assertTrue(handled)
        self.assertEqual(len(h.sent), 1)
        kind, payload, status = h.sent[0]
        self.assertEqual(kind, "json")
        self.assertEqual(status, 200)
        self.assertEqual(set(payload), {"total", "matches", "returned", "limit", "truncated"})
        self.assertEqual(payload["limit"], 10)

    def test_ogf_list_filters_by_q(self):
        with patch.object(server, "OGF_FILES", ["a/level.ogf", "b/dynamic.ogf", "c.ogf"]):
            h, handled = self._listing_calls("/api/ogf_list", {"q": ["level"], "limit": ["5"]})
            self.assertTrue(handled)
            payload = h.sent[0][1]
            self.assertEqual(payload["matches"], ["a/level.ogf"])
            self.assertEqual(payload["total"], 1)
            self.assertEqual(payload["returned"], 1)

    def test_ogf_list_bad_limit_sends_400(self):
        h, handled = self._listing_calls("/api/ogf_list", {"limit": ["notanumber"]})
        self.assertTrue(handled)  # handler bailed after sending 400
        self.assertEqual(h.sent[0][0], "json")
        self.assertEqual(h.sent[0][1]["code"], "BAD_PARAM")
        self.assertEqual(h.sent[0][2], 400)

    def test_ltx_list_structure(self):
        h, handled = self._listing_calls("/api/ltx_list", {})
        self.assertTrue(handled)
        payload = h.sent[0][1]
        self.assertEqual(set(payload), {"total", "matches", "returned", "limit", "truncated"})
        self.assertEqual(payload["limit"], 300)


class TestOgfLoad(unittest.TestCase):
    def test_ogf_route_sends_mesh_payload(self):
        h = FakeHandler()
        handled = vfs_level.handle_get(h, "/api/ogf/levels/l01_escape/buildings/some.ogf", {"level": ["l01_escape"]})
        self.assertTrue(handled)
        self.assertEqual(len(h.sent), 1)
        self.assertEqual(h.sent[0][0], "json")
        self.assertIsInstance(h.sent[0][1], dict)


class TestLevelAi(unittest.TestCase):
    _AI_PAYLOAD = {
        "level": "l01_escape",
        "version": 13,
        "total_nodes": 4,
        "sampled_nodes": 2,
        "cell_size": 0.5,
        "aabb_min": [-100.0, -100.0, -100.0],
        "aabb_max": [100.0, 100.0, 100.0],
        "positions": [0.0, 0.0, 0.0, 10.0, 20.0, 30.0],
        "covers": [0.5, 0.25],
    }

    def test_level_ai_sends_payload_200(self):
        # Hermetic: level.ai is not required on clean CI; the route module is
        # patched instead of reading local game files (see
        # docs/REVIEW_INBOX.md M2.2 CI-breaking unmocked tests fix).
        with patch.object(vfs_level, "load_ai_point_cloud",
                          return_value=dict(self._AI_PAYLOAD)):
            h = FakeHandler()
            handled = vfs_level.handle_get(
                h, "/api/level_ai/l01_escape", {"max_nodes": ["100"], "addon": ["anomaly153"]})
            self.assertTrue(handled)
            self.assertEqual(h.sent[0][0], "json")
            self.assertEqual(h.sent[0][1], self._AI_PAYLOAD)
            self.assertEqual(h.sent[0][2], 200)

    def test_level_ai_error_payload_sends_200_graceful(self):
        # Graceful degradation: an error payload from the AI service (e.g.
        # missing level.ai on a clean install) surfaces as HTTP 200 with an
        # empty AI point cloud so the frontend renders an empty level instead
        # of logging a browser 404 resource error.
        with patch.object(vfs_level, "load_ai_point_cloud",
                          return_value={"error": "level.ai not found for l01_escape", "level": "l01_escape"}):
            h = FakeHandler()
            handled = vfs_level.handle_get(
                h, "/api/level_ai/l01_escape", {"max_nodes": ["100"]})
            self.assertTrue(handled)
            self.assertEqual(h.sent[0][0], "json")
            self.assertEqual(h.sent[0][1], {"positions": [], "covers": [], "total_nodes": 0})
            self.assertEqual(h.sent[0][2], 200)

    def test_level_ai_bad_max_nodes_sends_400(self):
        h = FakeHandler()
        handled = vfs_level.handle_get(h, "/api/level_ai/l01_escape", {"max_nodes": ["abc"]})
        self.assertTrue(handled)
        self.assertEqual(h.sent[0][1]["code"], "BAD_PARAM")
        self.assertEqual(h.sent[0][2], 400)


class TestNearestAiNode(unittest.TestCase):
    _NEAREST_PAYLOAD = {
        "level_vertex_id": 42,
        "distance": 1.25,
        "node_pos": [10.0, 20.0, 30.0],
        "level": "l01_escape",
        "game_vertex_id": 0,
        "gvid_min": 0,
        "gvid_max": 0,
        "gvid_pos": [0.0, 0.0, 0.0],
        "gvid_index_status": "missing",
        "gvid_unavailable_reason": "no game vertices indexed for l01_escape",
    }

    def test_nearest_ai_node_happy_200(self):
        # Hermetic: level.ai is not required on clean CI; the route module is
        # patched instead of reading local game files (see
        # docs/REVIEW_INBOX.md M2.2 CI-breaking unmocked tests fix).
        with patch.object(vfs_level, "find_nearest_ai_node",
                          return_value=dict(self._NEAREST_PAYLOAD)):
            h = FakeHandler()
            handled = vfs_level.handle_get(
                h, "/api/nearest_ai_node/l01_escape",
                {"x": ["10"], "y": ["20"], "z": ["30"], "addon": ["anomaly153"]})
            self.assertTrue(handled)
            self.assertEqual(h.sent[0][0], "json")
            self.assertEqual(h.sent[0][1], self._NEAREST_PAYLOAD)
            self.assertEqual(h.sent[0][2], 200)

    def test_nearest_ai_node_error_payload_sends_404(self):
        # Regression: an error payload from the AI service must surface as
        # HTTP 404, never 200.
        with patch.object(vfs_level, "find_nearest_ai_node",
                          return_value={"error": "level.ai not found for l01_escape", "level": "l01_escape"}):
            h = FakeHandler()
            handled = vfs_level.handle_get(
                h, "/api/nearest_ai_node/l01_escape",
                {"x": ["10"], "y": ["20"], "z": ["30"]})
            self.assertTrue(handled)
            self.assertEqual(h.sent[0][0], "json")
            self.assertEqual(h.sent[0][1]["error"], "level.ai not found for l01_escape")
            self.assertEqual(h.sent[0][2], 404)

    def test_nearest_ai_node_bad_coord_sends_400(self):
        h = FakeHandler()
        # A missing coordinate falls back to the default (0.0); a bad value
        # is what triggers the 400.
        handled = vfs_level.handle_get(h, "/api/nearest_ai_node/l01_escape",
                                       {"x": ["1"], "y": ["2"], "z": ["abc"]})
        self.assertTrue(handled)
        self.assertEqual(h.sent[0][1]["code"], "BAD_PARAM")
        self.assertEqual(h.sent[0][2], 400)


class TestBinaryRoutes(unittest.TestCase):
    def test_level_cform_bin_not_found_200_empty(self):
        # Graceful degradation: no cform mounted on clean CI -> HTTP 200 with
        # an empty octet stream so the frontend renders an empty level.
        h = FakeHandler()
        with patch.object(vfs_level, "load_cform_binary_payload", return_value=None):
            handled = vfs_level.handle_get(h, "/api/level_cform_bin/l01_escape", {})
            self.assertTrue(handled)
            self.assertEqual(h.status_code, 200)
            self.assertEqual(h.headers.get("Content-Type"), ["application/octet-stream"])
            self.assertEqual(h.wfile.getvalue(), b"")

    def test_level_cform_bin_success_octet_stream(self):
        h = FakeHandler()
        with patch.object(vfs_level, "load_cform_binary_payload", return_value=b"\x01\x02\x03"):
            handled = vfs_level.handle_get(h, "/api/level_cform_bin/l01_escape", {})
            self.assertTrue(handled)
            self.assertEqual(h.status_code, 200)
            self.assertEqual(h.headers.get("Content-Type"), ["application/octet-stream"])
            self.assertEqual(h.wfile.getvalue(), b"\x01\x02\x03")

    def test_level_geom_not_found_200_empty(self):
        # Graceful degradation: no level.geom mounted on clean CI -> HTTP 200
        # with an empty body so the frontend renders an empty level.
        h = FakeHandler()
        with patch.object(vfs_level, "load_level_geom_binary_payload", return_value=None):
            handled = vfs_level.handle_get(h, "/api/level_geom/l01_escape", {})
            self.assertTrue(handled)
            self.assertEqual(h.status_code, 200)
            self.assertEqual(h.headers.get("Content-Type"), ["application/octet-stream"])
            self.assertEqual(h.wfile.getvalue(), b"")

    def test_level_geom_success_sets_geom_texture_header(self):
        h = FakeHandler()
        stats = {"l01_escape": {
            "textures_kept": 5, "textures_total": 7, "textures_dropped": 2,
            "dropped_indices": [], "atlas_pages": 1}}
        with patch.object(vfs_level, "load_level_geom_binary_payload", return_value=b"\x01\x02\x03"), \
             patch.object(vfs_level, "MEM_LEVEL_GEOM_TEX_STATS", stats):
            handled = vfs_level.handle_get(h, "/api/level_geom/l01_escape", {})
            self.assertTrue(handled)
            self.assertEqual(h.status_code, 200)
            self.assertEqual(h.headers.get("Content-Type"), ["application/octet-stream"])
            self.assertEqual(h.wfile.getvalue(), b"\x01\x02\x03")
            self.assertEqual(h.headers.get("X-Studio-Geom-Textures"),
                             ["kept=5;total=7;dropped=2;dropped_indices=[];pages=1"])


class TestTerrainTextures(unittest.TestCase):
    def test_terrain_textures_empty_200_graceful(self):
        # Graceful degradation: no terrain textures mounted on clean CI ->
        # HTTP 200 with an empty texture set so the frontend skips terrain
        # shading instead of logging a browser 404 resource error.
        h = FakeHandler()
        with patch.object(vfs_level, "terrain_texture_set", return_value=None):
            handled = vfs_level.handle_get(h, "/api/terrain_textures/l01_escape", {})
            self.assertTrue(handled)
            self.assertEqual(h.sent[0][0], "json")
            self.assertEqual(h.sent[0][1], {"base": None, "mask": None, "details": []})
            self.assertEqual(h.sent[0][2], 200)

    def test_terrain_textures_success(self):
        h = FakeHandler()
        tex = {"level": "l01_escape", "base": "terrain/terrain_escape"}
        with patch.object(vfs_level, "terrain_texture_set", return_value=tex):
            handled = vfs_level.handle_get(h, "/api/terrain_textures/l01_escape", {})
            self.assertTrue(handled)
            self.assertEqual(h.sent[0][0], "json")
            self.assertEqual(h.sent[0][1], tex)


class TestConfigIndex(unittest.TestCase):
    def test_config_index_uses_send_service_json(self):
        h = FakeHandler()
        summary = {"ok": True, "levels": 3}
        with patch.object(vfs_level.config_index_service, "index_summary", return_value=summary), \
             patch.object(vfs_level.config_index_service, "config_index", return_value={}):
            handled = vfs_level.handle_get(h, "/api/config_index", {})
            self.assertTrue(handled)
            self.assertEqual(h.sent[0][0], "json")
            self.assertEqual(h.sent[0][1], summary)


class TestHomSnd(unittest.TestCase):
    def test_hom_snd_unavailable(self):
        h = FakeHandler()
        handled = vfs_level.handle_get(h, "/api/hom_snd/something", {})
        self.assertTrue(handled)
        self.assertEqual(h.sent[0], ("unavailable", "hom_snd_env"))
        self.assertEqual(h.sent[1][2], 503)


class TestLevelDetails(unittest.TestCase):
    def test_level_details_503_when_service_missing(self):
        h = FakeHandler()
        with patch.object(vfs_level, "level_details_grass_service", None):
            handled = vfs_level.handle_get(h, "/api/level_details/l01_escape", {})
            self.assertTrue(handled)
            self.assertEqual(h.sent[0][0], "json")
            self.assertEqual(h.sent[0][1]["error"], "level_details_grass_service not loaded")
            self.assertEqual(h.sent[0][2], 503)


class TestSpawnRoutes(unittest.TestCase):
    def test_level_transitions_uses_send_service_json(self):
        h = FakeHandler()
        data = {"ok": True, "level": "l01_escape", "transitions": []}
        with patch.object(vfs_level.spawn_data_service, "level_transitions", return_value=data):
            handled = vfs_level.handle_get(h, "/api/level_transitions/l01_escape", {})
            self.assertTrue(handled)
            self.assertEqual(h.sent[0][0], "json")
            self.assertEqual(h.sent[0][1], data)

    def test_parsed_spawns_uses_send_service_json(self):
        h = FakeHandler()
        data = {"ok": True, "level": "l01_escape", "spawns": []}
        with patch.object(vfs_level.spawn_data_service, "level_spawns", return_value=data):
            handled = vfs_level.handle_get(h, "/api/parsed_spawns/l01_escape", {})
            self.assertTrue(handled)
            self.assertEqual(h.sent[0][1], data)

    def test_all_spawn_inspect_default_patrol_limit(self):
        h = FakeHandler()
        data = {"ok": True}
        with patch.object(vfs_level.spawn_data_service, "inspect_all_spawn", return_value=data) as m:
            handled = vfs_level.handle_get(h, "/api/all_spawn/inspect", {})
            self.assertTrue(handled)
            self.assertEqual(h.sent[0][1], data)
            _, kwargs = m.call_args
            self.assertEqual(kwargs["patrol_limit"], 50)

    def test_all_spawn_inspect_bad_patrol_limit_400(self):
        h = FakeHandler()
        handled = vfs_level.handle_get(h, "/api/all_spawn/inspect", {"patrol_limit": ["x"]})
        self.assertTrue(handled)
        self.assertEqual(h.sent[0][1]["code"], "BAD_PARAM")
        self.assertEqual(h.sent[0][2], 400)

    def test_all_spawn_reference_registry_uses_send_service_json(self):
        h = FakeHandler()
        data = {"summary": {"ok": True}}
        with patch.object(vfs_level.spawn_data_service, "combined_reference_registry", return_value=data):
            handled = vfs_level.handle_get(h, "/api/all_spawn/reference_registry", {})
            self.assertTrue(handled)
            self.assertEqual(h.sent[0][1], {"ok": True})


if __name__ == "__main__":
    unittest.main()

"""Regression guards for the backend/server.py monolith split (R1).

The original 731-line server.py is now a thin shell.  The HTTP handler
lives in server_handler.py, the in-process adapter/dispatcher in
server_live.py, and shared imports/locks/helpers in server_core.py.
Historical names stay importable, the facade delegates to its owners, and
the spawn helpers still observe the facade's patchable globals (the route
layer relies on that).
"""
import json
import pathlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import server  # noqa: E402
import server_core  # noqa: E402
import server_handler  # noqa: E402
import server_live  # noqa: E402


class TestServerSplitFacade(unittest.TestCase):
    def test_shell_is_thin_and_delegates(self):
        source = (ROOT / "backend" / "server.py").read_text(encoding="utf-8")
        self.assertNotIn("class StudioRequestHandler", source)
        self.assertNotIn("def dispatch_inprocess_request", source)
        self.assertIn("from server_handler import StudioRequestHandler", source)
        self.assertIn("from server_live import", source)
        self.assertIs(server.StudioRequestHandler,
                      server_handler.StudioRequestHandler)
        self.assertIs(server.dispatch_inprocess_request,
                      server_live.dispatch_inprocess_request)
        self.assertIs(server._InProcessRequestAdapter,
                      server_live._InProcessRequestAdapter)
        self.assertTrue(issubclass(
            server_live._InProcessRequestAdapter,
            server_handler.StudioRequestHandler))

    def test_historical_names_stay_importable(self):
        for name in (
            # public entry points / handler surface
            "StudioRequestHandler", "_InProcessRequestAdapter",
            "dispatch_inprocess_request", "SERVER_BOOT_ID",
            "ThreadingHTTPServer", "SimpleHTTPRequestHandler",
            # shared support / patchable names
            "_service_status", "_spawns_studio_root",
            "_project_spawns_file", "_legacy_spawn_claim",
            "_particles_catalog_payload", "_contained",
            "_SPAWN_WRITE_LOCK", "_SPAWN_RESPONSE_CACHE",
            "_BOOT_VFS", "_CFORM_NAME", "_GAME_GRAPH_GVID_CACHE",
            "_get_level_ai_raw", "_load_spawns_summary",
            # commonly imported service names
            "FRONTEND_DIR", "MAX_BODY_BYTES", "TOKEN_COOKIE",
            "SESSION_TOKEN", "QA_ENABLED", "routes", "v010_core_service",
            "project_scope",
        ):
            self.assertTrue(hasattr(server, name), name)

    def test_shared_support_identity(self):
        self.assertIs(server._service_status, server_core._service_status)
        self.assertIs(server._contained, server_core._contained)
        self.assertIs(server._particles_catalog_payload,
                      server_core._particles_catalog_payload)
        self.assertIs(server._SPAWN_WRITE_LOCK,
                      server_core._SPAWN_WRITE_LOCK)
        self.assertIs(server._SPAWN_RESPONSE_CACHE,
                      server_core._SPAWN_RESPONSE_CACHE)

    def test_spawn_helpers_read_facade_globals(self):
        # Regression: the route layer imports server._project_spawns_file /
        # _legacy_spawn_claim and tests patch server.SPAWNS_CACHE_DIR.  The
        # facade wrappers must observe the patched values, not the copies
        # captured in server_core.
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cache = root / "cache"
            parsed = root / "parsed"
            cache.mkdir()
            parsed.mkdir()
            with mock.patch.multiple(
                    server, ROOT=root, SPAWNS_CACHE_DIR=cache,
                    SPAWNS_PARSED_DIR=parsed):
                self.assertEqual(
                    server._project_spawns_file("l01_escape", "alpha"),
                    root / "projects" / "alpha" / "spawns"
                    / "l01_escape_spawns.json")
                (cache / "l01_escape_spawns.meta.json").write_text(
                    json.dumps({"project": "alpha"}), encoding="utf-8")
                claim, reason = server._legacy_spawn_claim("l01_escape")
                self.assertEqual(claim, "alpha")
                self.assertIsNone(reason)

    def test_handler_and_dispatch_behaviour(self):
        status, _ctype, body = server.dispatch_inprocess_request(
            "GET", "/api/nope", b"")
        self.assertEqual(status, 404)
        self.assertEqual(json.loads(body)["code"], "UNKNOWN_API_GET")
        status, _ctype, body = server.dispatch_inprocess_request(
            "POST", "/api/nope", b"{}")
        self.assertEqual(status, 404)
        self.assertEqual(json.loads(body)["code"], "UNKNOWN_ENDPOINT")
        # The UI shell is still served by the moved handler.
        status, ctype, body = server.dispatch_inprocess_request("GET", "/", b"")
        self.assertEqual(status, 200)
        self.assertIn("text/html", ctype)
        self.assertIn(b"ANOMALY", body.upper())


if __name__ == "__main__":
    unittest.main()
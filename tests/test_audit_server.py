"""Phase 1.5 audit regression tests (server robustness, Team D).

Covers: QA gate also applies to the trusted in-process dispatch,
corrupt spawn cache is an honest error (no resurrection of deleted
spawns from the base file), save_spawns writes atomically with backup,
corrupt particle store is not overwritten, token comparison survives
non-ASCII input, service-status mapping.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "backend"))
import server  # noqa: E402


def call(method, path, body=None):
    raw = json.dumps(body).encode("utf-8") if body is not None else b""
    status, _ctype, payload = server.dispatch_inprocess_request(method, path, raw)
    try:
        data = json.loads(payload.decode("utf-8"))
    except Exception:
        data = {}
    return status, data


class QaGateInProcessTests(unittest.TestCase):
    def test_qa_endpoint_disabled_even_in_process(self):
        with mock.patch.object(server, "QA_ENABLED", False):
            status, data = call("GET", "/api/qa_hold")
        self.assertEqual(status, 404)
        self.assertEqual(data.get("code"), "QA_DISABLED")


class SpawnCacheCorruptionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.cache = root / "cache"
        self.parsed = root / "parsed"
        self.cache.mkdir()
        self.parsed.mkdir()
        self.patches = [
            mock.patch.object(server, "SPAWNS_CACHE_DIR", self.cache),
            mock.patch.object(server, "SPAWNS_PARSED_DIR", self.parsed),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_corrupt_cache_is_error_not_base_fallback(self):
        (self.cache / "l01_escape_spawns.json").write_text("{corrupt", encoding="utf-8")
        (self.parsed / "l01_escape_spawns.json").write_text(
            json.dumps([{"name": "base_spawn"}]), encoding="utf-8")
        status, data = call("GET", "/api/level_spawns/l01_escape")
        self.assertEqual(status, 500)
        self.assertEqual(data.get("code"), "SPAWN_CACHE_CORRUPT")
        self.assertNotIn("spawns", data)

    def test_save_spawns_atomic_with_backup(self):
        status, data = call("POST", "/api/save_spawns",
                            {"level": "l01_escape", "spawns": [{"name": "a"}]})
        self.assertEqual(status, 200)
        self.assertTrue(data.get("ok"))
        status, data = call("POST", "/api/save_spawns",
                            {"level": "l01_escape", "spawns": []})
        self.assertEqual(status, 200)
        saved = json.loads((self.cache / "l01_escape_spawns.json").read_text(encoding="utf-8"))
        self.assertEqual(saved, [])
        backups = list(self.cache.glob("*.bak"))
        self.assertTrue(backups, "previous spawn cache must be backed up")


class ParticleStoreTests(unittest.TestCase):
    def test_corrupt_store_not_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            index_dir = Path(tmp)
            store = index_dir / "particles_custom.json"
            store.write_text("{corrupt", encoding="utf-8")
            with mock.patch.object(server, "INDEX_DIR", index_dir):
                status, data = call("POST", "/api/save_particle", {"name": "x"})
            self.assertEqual(status, 500)
            self.assertEqual(data.get("code"), "PARTICLE_STORE_CORRUPT")
            self.assertEqual(store.read_text(encoding="utf-8"), "{corrupt")


class TokenAndStatusTests(unittest.TestCase):
    def test_non_ascii_token_is_401_not_500(self):
        handler = server._InProcessRequestAdapter("GET", "/api/projects")
        handler._trusted_inprocess = False
        handler.headers = {"Host": "127.0.0.1", "X-Studio-Token": "tök€n-ü"}
        self.assertFalse(handler._token_ok())

    def test_service_status_mapping(self):
        self.assertEqual(server._service_status({"ok": True}), 200)
        self.assertEqual(server._service_status({"ok": False, "code": "X_NOT_FOUND"}), 404)
        self.assertEqual(server._service_status({"ok": False, "code": "PROJECT_EXISTS"}), 409)
        self.assertEqual(server._service_status({"ok": False}), 400)
        self.assertEqual(server._service_status({"ok": False, "http_status": 503}), 503)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Wave 1 stabilization regressions."""
from __future__ import annotations

import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

import autosave_state  # noqa: E402
import cache_registry  # noqa: E402
import server  # noqa: E402


def _call(method, path, body=None):
    raw = json.dumps(body).encode("utf-8") if body is not None else b""
    status, _ctype, payload = server.dispatch_inprocess_request(method, path, raw)
    data = json.loads(payload.decode("utf-8")) if payload else {}
    return status, data


class TestWave1Stabilization(unittest.TestCase):
    def test_spawn_load_check_returns_http_200_with_report(self):
        status, data = _call("POST", "/api/spawn_load_check", {})
        self.assertEqual(status, 200)
        self.assertIn("checks", data)
        self.assertIn("pass_count", data)
        self.assertIn("blockers", data)

    def test_sanitize_placed_objects_drops_stub(self):
        raw = [{"id": "o1"}, {"id": "ok1", "level": "l01_escape", "name": "n",
                "x": 1, "y": 2, "z": 3}]
        clean = autosave_state._sanitize_placed_objects(raw)
        self.assertEqual(len(clean), 1)
        self.assertEqual(clean[0]["id"], "ok1")

    def test_vfs_invalidation_debounces(self):
        calls = []
        cache_registry.register_cache_invalidator(
            "wave1_test", lambda: calls.append(1))
        try:
            cache_registry._LOCAL.immediate_vfs_invalidate = False
            for _ in range(5):
                cache_registry.invalidate_caches("vfs_reload")
            self.assertEqual(calls, [])
            cache_registry.flush_pending_invalidate_caches()
            self.assertEqual(len(calls), 1)
        finally:
            cache_registry._INVALIDATORS.pop("wave1_test", None)


if __name__ == "__main__":
    unittest.main()
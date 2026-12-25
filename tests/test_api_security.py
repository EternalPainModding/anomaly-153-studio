"""Regression tests: local API auth, CORS, host/origin, body hardening.

Boots the real server on 127.0.0.1 with a pinned session token.
"""
import http.client
import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PORT = 18780
TOKEN = "test-token-phase0"


def req(method, path, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    try:
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        data = resp.read()
        hdrs = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, hdrs, data
    finally:
        conn.close()


class ApiSecurityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        env = dict(os.environ, ANOMALY_STUDIO_TOKEN=TOKEN,
                   ANOMALY_STUDIO_PORT=str(PORT))
        env.pop("ANOMALY_STUDIO_QA", None)
        cls.proc = subprocess.Popen(
            [sys.executable, "backend/server.py"], cwd=REPO, env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                status, _, _ = req("GET", "/")
                if status == 200:
                    return
            except OSError:
                time.sleep(0.1)
        cls._stop_server()
        raise RuntimeError("server did not start")

    @classmethod
    def _stop_server(cls):
        proc = getattr(cls, "proc", None)
        if proc is None or proc.poll() is not None:
            return
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)

    @classmethod
    def tearDownClass(cls):
        cls._stop_server()

    def test_index_sets_httponly_cookie(self):
        status, hdrs, _ = req("GET", "/")
        self.assertEqual(status, 200)
        cookie = hdrs.get("set-cookie", "")
        self.assertIn(f"anomaly_studio_token={TOKEN}", cookie)
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)

    def test_api_requires_token(self):
        status, _, _ = req("GET", "/api/projects")
        self.assertEqual(status, 401)
        status, _, _ = req("GET", "/api/projects",
                           headers={"X-Studio-Token": "wrong"})
        self.assertEqual(status, 401)
        status, hdrs, _ = req("GET", "/api/projects",
                              headers={"Cookie": f"anomaly_studio_token={TOKEN}"})
        self.assertEqual(status, 200)
        self.assertNotIn("access-control-allow-origin", hdrs)

    def test_mutating_post_requires_token_and_json(self):
        status, _, _ = req("POST", "/api/quests/validate_graph", body="{}",
                           headers={"Content-Type": "application/json"})
        self.assertEqual(status, 401)
        status, _, _ = req("POST", "/api/quests/validate_graph", body="{}",
                           headers={"Content-Type": "text/plain",
                                    "X-Studio-Token": TOKEN})
        self.assertEqual(status, 415)

    def test_foreign_origin_and_host_rejected(self):
        status, _, _ = req("POST", "/api/quests/validate_graph", body="{}",
                           headers={"Content-Type": "application/json",
                                    "X-Studio-Token": TOKEN,
                                    "Origin": "https://evil.example"})
        self.assertEqual(status, 403)
        status, _, _ = req("GET", "/api/projects",
                           headers={"X-Studio-Token": TOKEN,
                                    "Host": "evil.example"})
        self.assertEqual(status, 403)

    def test_invalid_json_and_oversized_body(self):
        status, _, data = req("POST", "/api/quests/validate_graph",
                              body="{not json",
                              headers={"Content-Type": "application/json",
                                       "X-Studio-Token": TOKEN})
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(data)["code"], "BAD_JSON")
        status, _, _ = req("POST", "/api/quests/validate_graph", body="[1,2]",
                           headers={"Content-Type": "application/json",
                                    "X-Studio-Token": TOKEN})
        self.assertEqual(status, 400)
        conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
        try:
            conn.putrequest("POST", "/api/quests/validate_graph")
            conn.putheader("Content-Type", "application/json")
            conn.putheader("X-Studio-Token", TOKEN)
            conn.putheader("Content-Length", str(65 * 1024 * 1024))
            conn.endheaders()
            resp = conn.getresponse()
            status = resp.status
            resp.read()
            self.assertEqual(status, 413)
        finally:
            conn.close()

    def test_qa_and_missing_features(self):
        auth = {"X-Studio-Token": TOKEN}
        status, _, _ = req("GET", "/api/qa_hold", headers=auth)
        self.assertEqual(status, 404)
        status, _, data = req("POST", "/api/landscape/preset", body="{}",
                              headers={"Content-Type": "application/json", **auth})
        self.assertEqual(status, 503)
        self.assertEqual(json.loads(data)["code"], "FEATURE_UNAVAILABLE")
        status, _, _ = req("GET", "/api/sdk07/validate", headers=auth)
        self.assertEqual(status, 503)

    def test_options_has_no_cors_wildcard(self):
        status, hdrs, _ = req("OPTIONS", "/api/projects",
                              headers={"Origin": "https://evil.example"})
        self.assertNotIn("access-control-allow-origin", hdrs)

    def test_no_directory_listing(self):
        status, _, _ = req("GET", "/assets/")
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
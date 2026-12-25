#!/usr/bin/env python3
"""Round 3 lead-engineer audit regression tests (console log, E2E settings, spawn)."""
from __future__ import annotations

import json
import os
import pathlib
import sys
import tempfile
import subprocess
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

import console_log as cl  # noqa: E402
import v010_core_service as v010  # noqa: E402
import server  # noqa: E402


def _dispatch(method: str, path: str, body=None):
    raw = json.dumps(body).encode("utf-8") if body is not None else b""
    status, _ctype, payload = server.dispatch_inprocess_request(method, path, raw)
    data = json.loads(payload.decode("utf-8")) if payload else {}
    return status, data


class TestUnifiedConsoleLogSequence(unittest.TestCase):
    def setUp(self):
        cl.CONSOLE_LOGS.clear()
        cl._LOG_SEQ = 0

    def test_v010_and_console_log_share_one_sequence(self):
        e1 = v010.append_log("INFO", "via v010")
        e2 = cl.append_log("INFO", "via cl")
        res = v010.get_logs(0)
        ids = [e["id"] for e in res["logs"]]
        self.assertEqual(ids, [1, 2])
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(ids[0] < ids[1])
        self.assertEqual(res["latest_id"], max(ids))
        self.assertEqual(res["latest_id"], 2)
        self.assertEqual(e1["id"], 1)
        self.assertEqual(e2["id"], 2)


class TestConsoleLogsIncrementalPoll(unittest.TestCase):
    def test_spawn_check_does_not_replay_boot_logs(self):
        status, boot = _dispatch("GET", "/api/console_logs?since_id=0")
        self.assertEqual(status, 200)
        latest = int(boot.get("latest_id") or 0)
        self.assertGreater(latest, 0)
        _dispatch("POST", "/api/spawn_load_check", {})
        status, tail = _dispatch("GET", f"/api/console_logs?since_id={latest}")
        self.assertEqual(status, 200)
        replay = [
            l for l in tail.get("logs", [])
            if l.get("msg_en", "").startswith("Anomaly Studio v0.2.0-alpha backend initialized")
        ]
        self.assertEqual(replay, [], "boot log must not reappear after since_id=latest")


class TestE2eFixtureDoesNotMutateRepoLocalSettings(unittest.TestCase):
    def test_setup_without_e2e_env_leaves_local_settings_alone(self):
        local = ROOT / "config" / "studio_settings.local.json"
        before = local.read_bytes() if local.is_file() else None
        proc = subprocess.run(
            [sys.executable, "tests/lib/e2e_fixture_setup.py"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        after = local.read_bytes() if local.is_file() else None
        self.assertEqual(before, after)
        if after is not None:
            data = json.loads(after.decode("utf-8"))
            self.assertNotIn(
                "e2e_anomaly",
                str(data.get("anomaly_path", "")),
                "repo local settings must not point at hermetic fixture without E2E env",
            )

    def test_setup_with_e2e_settings_override_writes_only_override(self):
        with tempfile.TemporaryDirectory() as td:
            settings = pathlib.Path(td) / "studio_settings.local.json"
            env = {
                **os.environ,
                "ANOMALY_STUDIO_E2E": "1",
                "ANOMALY_STUDIO_E2E_SETTINGS": str(settings),
            }
            proc = subprocess.run(
                [sys.executable, "tests/lib/e2e_fixture_setup.py"],
                cwd=ROOT,
                capture_output=True,
                text=True,
                env=env,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
            self.assertTrue(settings.is_file())
            data = json.loads(settings.read_text(encoding="utf-8"))
            self.assertIn("e2e_anomaly", data.get("anomaly_path", ""))
            self.assertTrue(data.get("e2e_hermetic"))


class TestSpawnCheckHermeticHonesty(unittest.TestCase):
    def test_e2e_anomaly_path_without_flag_is_not_hermetic(self):
        import spawn_check_service as scs  # noqa: E402

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ANOMALY_STUDIO_E2E", None)
            with mock.patch.object(
                scs.settings_service, "load_settings", return_value={},
            ):
                ok, _root = scs._hermetic_e2e_loose_level(
                    str(ROOT / "tests" / "fixtures" / "e2e_anomaly"),
                    "l01_escape",
                )
        self.assertFalse(ok)


if __name__ == "__main__":
    unittest.main()
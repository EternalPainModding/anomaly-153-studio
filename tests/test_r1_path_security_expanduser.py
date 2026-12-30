#!/usr/bin/env python3
"""R1 bug hunt: path handling must never turn bad paths into HTTP 500.

Bugs proven here (before the fix):

1. ``POST /api/settings`` with a path containing ``~user`` for a user
   that does not exist (``~no_such_user_xyz/mods``) raised
   ``RuntimeError: Could not determine home directory`` from
   ``settings_paths._normalize_anomaly_root_uncached_impl`` (and, for the
   other paths, ``path_security.is_system_path``) and the server answered
   500 ``BACKEND_POST_ERROR`` instead of a 400 that names the bad input.
   The same happened for a path with an embedded NUL byte
   (``ValueError: lstat: embedded null character``) and for ``~user`` in
   ``mo2_path``.

2. The same unhandled exceptions leaked through the pure path helpers:
   ``path_security.is_system_path`` raised ``ValueError`` on a NUL path
   and ``RuntimeError`` on an unknown ``~user``;
   ``path_security.validate_write_target`` / ``validate_gamedata_target``
   raised ``RuntimeError`` instead of the documented
   ``WriteTargetError``; ``settings_paths.validate_paths_impl`` and
   ``_normalize_anomaly_root_uncached_impl`` raised instead of returning
   an honest invalid result.  Callers that only catch
   ``WriteTargetError`` (e.g. the X-Ray typechecker) would turn these
   into 500s.

All valid-string behaviour is unchanged; the fix only adds the missing
expansion/NUL refusal.
"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import threading
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

import path_security  # noqa: E402
import server  # noqa: E402
import settings_core  # noqa: E402
import settings_paths  # noqa: E402
import settings_service  # noqa: E402


def _post(path: str, payload: dict):
    raw = json.dumps(payload).encode("utf-8")
    return server.dispatch_inprocess_request("POST", path, raw)


class SettingsPathRejectionTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name)
        self.settings_file = self.root / "settings.local.json"
        # Sentinel content: a rejected save must leave it byte-identical.
        self.settings_file.write_text(
            json.dumps({
                "anomaly_path": "/old/keep",
                "mo2_path": "",
                "addons_input_path": "",
                "mods_output_path": "",
            }),
            encoding="utf-8",
        )
        self.original_settings = self.settings_file.read_text(encoding="utf-8")
        self._patches = [
            mock.patch.object(settings_service, "SETTINGS_FILE", self.settings_file),
            mock.patch.object(settings_service, "SETTINGS_TEMPLATE_FILE",
                              self.root / "settings.json"),
            mock.patch.object(settings_service, "ADDONS_INPUT_DIR",
                              self.root / "addons_input"),
            mock.patch.object(settings_service, "EXPORTS_DIR",
                              self.root / "exports"),
            mock.patch.object(settings_service, "ensure_dirs", lambda: None),
            mock.patch.object(settings_service, "_SETTINGS_CACHE", {}),
            mock.patch.object(settings_service, "_SETTINGS_LOCK", threading.RLock()),
        ]
        for p in self._patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self._patches])

    def _save(self, payload):
        return _post("/api/settings", payload)

    def test_unresolvable_user_home_path_returns_400_not_500(self):
        for key in ("anomaly_path", "mo2_path", "addons_input_path",
                    "mods_output_path"):
            with self.subTest(key=key):
                payload = {key: "~no_such_user_xyz/mods"}
                status, _ctype, body = self._save(payload)
                self.assertEqual(
                    status, 400,
                    f"expected a clean 400, got {status}: {body[:300]!r}")
                parsed = json.loads(body)
                self.assertFalse(parsed["ok"])
                self.assertEqual(parsed["code"], "INVALID_PATH")
                self.assertIn("no_such_user_xyz", parsed["error"])
                # Nothing was written.
                self.assertEqual(self.settings_file.read_text(encoding="utf-8"),
                                 self.original_settings)

    def test_null_byte_path_returns_400_not_500(self):
        payload = {"anomaly_path": "/tmp/bad\u0000path"}
        status, _ctype, body = self._save(payload)
        self.assertEqual(status, 400)
        parsed = json.loads(body)
        self.assertFalse(parsed["ok"])
        self.assertEqual(parsed["code"], "INVALID_PATH")
        self.assertIn("not a valid path", parsed["error"])
        self.assertIn("\u0000", parsed["error"])
        # The rejected write must not have created/replaced the file.
        self.assertEqual(self.settings_file.read_text(encoding="utf-8"),
                         self.original_settings)


class PathHelperSafetyTests(unittest.TestCase):
    def test_is_system_path_never_raises_on_unknown_user_or_nul(self):
        for bad in ("~no_such_user_xyz/mods", "a\x00b", "/etc\x00"):
            with self.subTest(value=bad):
                # Must be a plain boolean refusal, not an exception.
                self.assertIsInstance(path_security.is_system_path(bad), bool)

    def test_validate_write_target_raises_write_target_error(self):
        for bad in ("~no_such_user_xyz/mods", "a\x00b"):
            with self.subTest(value=bad):
                with self.assertRaises(path_security.WriteTargetError):
                    path_security.validate_write_target(bad)

    def test_validate_gamedata_target_raises_write_target_error(self):
        with tempfile.TemporaryDirectory() as td:
            for bad in ("~no_such_user_xyz/gamedata", "a\x00b"):
                with self.subTest(value=bad):
                    with self.assertRaises(path_security.WriteTargetError):
                        path_security.validate_gamedata_target(
                            bad, root=td)

    def test_normalize_anomaly_root_does_not_raise(self):
        for bad in ("~no_such_user_xyz/mods", "a\x00b"):
            with self.subTest(value=bad):
                # Must return honestly (unchanged/empty), not raise.
                result = settings_paths._normalize_anomaly_root_uncached_impl(
                    bad, lambda _p: [])
                self.assertIsInstance(result, str)

    def test_validate_paths_reports_invalid_without_raising(self):
        with tempfile.TemporaryDirectory() as td:
            result = settings_paths.validate_paths_impl(
                "~no_such_user_xyz/mods", "", "", "",
                addons_input_dir=pathlib.Path(td),
                exports_dir=pathlib.Path(td),
                normalize_anomaly_root=lambda s: s,
                find_db0_archives=lambda _p: [],
            )
        self.assertFalse(result["anomaly_valid"])
        self.assertIsInstance(result["anomaly_path"], str)


if __name__ == "__main__":
    unittest.main()
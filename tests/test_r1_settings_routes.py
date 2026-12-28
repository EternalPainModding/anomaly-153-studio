#!/usr/bin/env python3
"""
R1 bug hunt: settings/projects POST route contract and directory-picker
input validation.

Bugs proven here (before the fix):

1. ``backend/routes/settings_projects.py`` returned the value of
   ``handler.send_service_json(...)``, which is ``None`` (the helper only
   writes the response).  The server therefore treated every one of those
   routes as "not handled", appended a second UNKNOWN_ENDPOINT 404 to the
   body, and reported HTTP 404 for successful calls to
   /api/settings/list_dirs, /api/settings/browse_dir,
   /api/settings/import_mod, /api/projects/create, /api/projects/switch,
   /api/projects/save, /api/projects/generate_lua_spawns and
   /api/projects/simulate_lua_spawns.  The real payload was still in the
   body, so clients that only parse JSON saw a corrupt/stale response and
   clients that check the status saw a 404.

2. ``settings_service.list_filesystem_dirs`` / ``browse_directory_dialog``
   passed non-string ``path`` / ``initial_dir`` values straight to
   ``Path()``.  int/float/bool/NaN raised TypeError -> HTTP 500; falsy
   non-strings (false, [], {}) silently fell back to the home directory.

All valid-string behaviour is unchanged.
"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

import project_service  # noqa: E402
import server  # noqa: E402
import settings_service  # noqa: E402


def _post(path: str, payload: dict):
    raw = json.dumps(payload).encode("utf-8")
    return server.dispatch_inprocess_request("POST", path, raw)


class ListDirsRouteTests(unittest.TestCase):
    def test_valid_path_returns_200_with_only_the_listing(self):
        with tempfile.TemporaryDirectory() as td:
            pathlib.Path(td, "alpha").mkdir()
            pathlib.Path(td, ".hidden").mkdir()
            status, _ctype, body = _post("/api/settings/list_dirs", {"path": td})
            self.assertEqual(status, 200)
            # json.loads would fail if a second 404 response were appended.
            payload = json.loads(body)
            self.assertTrue(payload["ok"])
            self.assertEqual(
                payload["current_path"], str(pathlib.Path(td).resolve()))
            names = [entry["name"] for entry in payload["subdirs"]]
            self.assertIn("alpha", names)
            self.assertNotIn(".hidden", names)

    def test_non_string_path_returns_400_not_500_or_home(self):
        for bad in (123, 1.5, True, False, [], {}, float("nan"),
                    float("inf")):
            with self.subTest(path=bad):
                status, _ctype, body = _post(
                    "/api/settings/list_dirs", {"path": bad})
                self.assertEqual(status, 400)
                payload = json.loads(body)
                self.assertFalse(payload["ok"])
                self.assertEqual(payload["code"], "INVALID_INPUT")

    def test_empty_string_still_means_home(self):
        status, _ctype, body = _post("/api/settings/list_dirs", {})
        self.assertEqual(status, 200)
        payload = json.loads(body)
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["current_path"])


class BrowseDirRouteTests(unittest.TestCase):
    def test_valid_strings_return_200_and_forward_arguments(self):
        with mock.patch.object(
                settings_service,
                "browse_directory_dialog",
                return_value={"ok": True, "path": "/chosen"},
        ) as dialog:
            status, _ctype, body = _post(
                "/api/settings/browse_dir",
                {"title": "Pick a folder", "initial_dir": "/tmp"},
            )
            self.assertEqual(status, 200)
            payload = json.loads(body)
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["path"], "/chosen")
            dialog.assert_called_once_with("Pick a folder", "/tmp")

    def test_non_string_title_or_initial_dir_returns_400(self):
        for payload in (
            {"title": 5, "initial_dir": "/tmp"},
            {"title": "Pick", "initial_dir": 123},
            {"title": [], "initial_dir": {}},
            {"title": None, "initial_dir": None},
        ):
            with self.subTest(payload=payload):
                status, _ctype, body = _post(
                    "/api/settings/browse_dir", payload)
                self.assertEqual(status, 400)
                parsed = json.loads(body)
                self.assertFalse(parsed["ok"])
                self.assertEqual(parsed["code"], "INVALID_INPUT")


class SettingsServiceInputTests(unittest.TestCase):
    def test_list_filesystem_dirs_rejects_non_strings(self):
        for bad in (123, 1.5, True, False, [], {}, float("nan"),
                    float("inf"), b"/tmp"):
            with self.subTest(path=bad):
                result = settings_service.list_filesystem_dirs(bad)
                self.assertFalse(result["ok"])
                self.assertEqual(result["code"], "INVALID_INPUT")
                self.assertIn("string", result["error"].lower())

    def test_browse_directory_dialog_rejects_non_strings(self):
        for bad in (123, 1.5, True, False, [], {}, float("nan"), b"/tmp"):
            with self.subTest(title=bad):
                result = settings_service.browse_directory_dialog(bad, "/tmp")
                self.assertFalse(result["ok"])
                self.assertEqual(result["code"], "INVALID_INPUT")
            with self.subTest(initial_dir=bad):
                result = settings_service.browse_directory_dialog("Pick", bad)
                self.assertFalse(result["ok"])
                self.assertEqual(result["code"], "INVALID_INPUT")


class SettingsImportRouteStatusTests(unittest.TestCase):
    def test_import_mod_returns_200_not_404(self):
        with mock.patch.object(
                settings_service,
                "import_mod_into_project",
                return_value={"ok": True, "project_id": "p"},
        ) as mocked:
            status, _ctype, body = _post(
                "/api/settings/import_mod", {"mod_path": "/tmp/mod.zip"})
            self.assertEqual(status, 200)
            payload = json.loads(body)
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["project_id"], "p")
            mocked.assert_called_once()


class ProjectPostRouteStatusTests(unittest.TestCase):
    """Every settings/projects POST branch must claim the route (return
    truthy), otherwise the server appends a spurious 404."""

    CASES = (
        ("/api/projects/create", "create_project"),
        ("/api/projects/switch", "switch_project"),
        ("/api/projects/save", "save_project_and_snapshot"),
        ("/api/projects/generate_lua_spawns", "generate_lua_spawn_script"),
        ("/api/projects/simulate_lua_spawns", "simulate_lua_spawn_script"),
    )

    def test_project_post_routes_return_200_not_404(self):
        for path, method_name in self.CASES:
            with self.subTest(path=path):
                with mock.patch.object(
                        project_service,
                        method_name,
                        return_value={"ok": True, "project_id": "p"},
                ) as mocked:
                    status, _ctype, body = _post(path, {})
                    self.assertEqual(status, 200)
                    payload = json.loads(body)
                    self.assertTrue(payload["ok"])
                    self.assertEqual(payload["project_id"], "p")
                    mocked.assert_called_once()


if __name__ == "__main__":
    unittest.main()
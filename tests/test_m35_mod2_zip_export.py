#!/usr/bin/env python3
"""
M3.5 — Tab 4 MO2 `.zip` end-to-end export flow.

Proves the live `/api/quests/export_mod` route (`build_moddb_addon_zip`)
produces a real Mod Organizer 2 / ModDB ready `.zip` archive, and that the
route delegates to it. All archive creation happens in a temp directory
(patching `quest_logic_service.ROOT`/`INDEX_DIR`) so the real `exports/`
tree is never touched. Bundle and reference validation are mocked because
they need a local Anomaly install; the zip creation itself is genuine.

`backend/` and the repo root are added to `sys.path` so `import server`,
`import routes` and `import quest_logic_service` resolve (same as server.py).
"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(REPO))

import project_scope  # noqa: E402
import quest_logic_service  # noqa: E402
import server  # noqa: E402
import routes  # noqa: E402
import export_bundle  # noqa: E402
import export_service  # noqa: E402


def _call(method, path, body=None):
    raw = json.dumps(body).encode("utf-8") if body is not None else b""
    status, _ctype, payload = server.dispatch_inprocess_request(method, path, raw)
    try:
        data = json.loads(payload.decode("utf-8"))
    except Exception:
        data = {}
    return status, data


class TestMod2ZipExportEndToEnd(unittest.TestCase):
    """Real `.zip` archive creation in a temp dir (never real `exports/`)."""

    def _mock_bundle_and_refs(self):
        return (
            patch("export_bundle.bundle_into_gamedata",
                  return_value={"ok": True, "errors": [], "warnings": [],
                                "written_files": [],
                                "spawn_override_count": 0, "quest_item_count": 0}),
            patch("export_bundle.reference_validation",
                  return_value={"ok": True, "errors": [], "warnings": []}),
        )

    def test_build_moddb_addon_zip_creates_real_zip_in_temp_dir(self):
        with tempfile.TemporaryDirectory(prefix="anomaly_m35_zip_") as td:
            tmp = pathlib.Path(td)
            root = tmp / "studio_root"
            index = tmp / "index"
            root.mkdir(parents=True)
            index.mkdir(parents=True)
            bundle_patch, refs_patch = self._mock_bundle_and_refs()
            with patch.object(quest_logic_service, "ROOT", root), \
                 patch.object(quest_logic_service, "INDEX_DIR", index), \
                 patch.object(project_scope, "active_project_id",
                              return_value="default"), \
                 bundle_patch, refs_patch:
                res = quest_logic_service.build_moddb_addon_zip({
                    "mod_name": "My_Test_Mod",
                    "version": "1.0.0",
                    "author": "Tester",
                    "description": "Created with S.T.A.L.K.E.R. Anomaly 1.5.3 Studio",
                    "include_loadscreen": True,
                })
            self.assertTrue(res.get("ok"), msg=res.get("error"))
            zip_path = pathlib.Path(res["zip_path"]).resolve()
            # Archive written under the patched (temp) root, never real exports/.
            # Compare resolved paths (Windows short-name/casing can differ).
            self.assertTrue(zip_path.is_relative_to((root / "exports").resolve()))
            self.assertFalse(zip_path.is_relative_to((REPO / "exports").resolve()))
            self.assertTrue(zip_path.is_file())
            self.assertGreater(res["size_bytes"], 0)
            self.assertEqual(res["zip_filename"], "My_Test_Mod_v1.0.0.zip")
            self.assertEqual(res["download_url"],
                             "/api/quests/download_mod/My_Test_Mod_v1.0.0.zip")
            # The produced file is a genuine zip containing the MO2 meta + readme.
            with zipfile.ZipFile(zip_path) as zf:
                names = set(zf.namelist())
                self.assertIn("meta.ini", names)
                self.assertIn("README_ModDB.txt", names)
                meta = zf.read("meta.ini").decode("utf-8", "replace")
                self.assertIn("modid=0", meta)
                self.assertIn("version=1.0.0", meta)
            # Cleanup: temp dir (and its exports/) removed automatically.

    def test_build_moddb_addon_zip_rejects_oversized_mod_name(self):
        res = quest_logic_service.build_moddb_addon_zip({
            "mod_name": "A" * 200,
            "version": "1.0.0",
            "author": "Tester",
        })
        self.assertFalse(res.get("ok"))
        self.assertIn("at most 128", res.get("error", ""))

    def test_build_moddb_addon_zip_rejects_non_dict_payload(self):
        res = quest_logic_service.build_moddb_addon_zip("not a dict")
        self.assertFalse(res.get("ok"))


class TestExportModRouteIntegration(unittest.TestCase):
    """Live POST /api/quests/export_mod delegates to build_moddb_addon_zip."""

    def test_export_mod_route_returns_download_url(self):
        fake = {"ok": True, "zip_filename": "My_Test_Mod_v1.0.0.zip",
                "download_url": "/api/quests/download_mod/My_Test_Mod_v1.0.0.zip",
                "size_bytes": 12345, "included_files": ["meta.ini"]}
        with patch.object(export_service, "run_preflight_check",
                          return_value={"ok": True, "checks": [],
                                        "summary": {}, "errors": [],
                                        "warnings": []}), \
             patch.object(quest_logic_service, "build_moddb_addon_zip",
                          return_value=fake) as m:
            status, data = _call("POST", "/api/quests/export_mod", {
                "mod_name": "My_Test_Mod", "version": "1.0.0",
                "author": "Tester", "include_loadscreen": True,
            })
        m.assert_called_once()
        called_payload = m.call_args[0][0]
        self.assertEqual(called_payload["mod_name"], "My_Test_Mod")
        self.assertEqual(status, 200)
        self.assertTrue(data.get("ok"))
        self.assertEqual(data["download_url"],
                         "/api/quests/download_mod/My_Test_Mod_v1.0.0.zip")

    def test_export_mod_route_maps_failed_export_to_400(self):
        fake = {"ok": False, "error": "Export validation failed"}
        with patch.object(export_service, "run_preflight_check",
                          return_value={"ok": True, "checks": [],
                                        "summary": {}, "errors": [],
                                        "warnings": []}), \
             patch.object(quest_logic_service, "build_moddb_addon_zip",
                          return_value=fake):
            status, data = _call("POST", "/api/quests/export_mod", {})
        self.assertEqual(status, 400)
        self.assertFalse(data.get("ok"))
        self.assertEqual(data.get("error"), "Export validation failed")

    def test_export_mod_route_blocked_when_preflight_fails(self):
        pre = {
            "ok": False,
            "checks": [{"domain": "spawns", "ok": False, "error_count": 1,
                        "warn_count": 0, "errors": [{"code": "LVL_MISSING"}],
                        "warnings": []}],
            "summary": {"error_count": 1, "warn_count": 0,
                        "checks_run": 4, "checks_passed": 3},
            "errors": [{"code": "LVL_MISSING"}],
            "warnings": [],
        }
        with patch.object(export_service, "run_preflight_check",
                          return_value=pre) as pre_mock, \
             patch.object(quest_logic_service, "build_moddb_addon_zip") as zip_mock:
            status, data = _call("POST", "/api/quests/export_mod", {
                "mod_name": "Blocked_Mod", "version": "1.0.0",
            })
        pre_mock.assert_called_once()
        zip_mock.assert_not_called()
        self.assertEqual(status, 400)
        self.assertFalse(data.get("ok"))
        self.assertEqual(data["summary"]["error_count"], 1)


if __name__ == "__main__":
    unittest.main()

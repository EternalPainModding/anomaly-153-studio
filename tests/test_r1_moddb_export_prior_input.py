#!/usr/bin/env python3
"""R1 regression: a non-finite inline single-quest "prior" is a 400, not a 500.

POST /api/quests/export_mod accepts an inline ``single_quest_node``.  Its
numeric ``prior`` field was converted with a bare ``int()``; JSON ``1e999``
is valid JSON syntax and Python decodes it to ``inf``, so ``int(inf)``
raised ``OverflowError`` and the HTTP layer returned HTTP 500 even though
the request was simply invalid.  The export must reject it with a
structured 400 before writing a quest or archive, while finite priors
keep working.
"""
from __future__ import annotations

import contextlib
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

import autosave_service  # noqa: E402
import export_bundle  # noqa: E402
import export_service  # noqa: E402
import project_scope  # noqa: E402
import project_service  # noqa: E402
import quest_logic_service  # noqa: E402
import quest_logic_moddb_export  # noqa: E402
import server  # noqa: E402
import settings_service  # noqa: E402
import studio_root  # noqa: E402
from moddb_export_input import coerce_prior  # noqa: E402


def _ok_bundle():
    return {"ok": True, "errors": [], "warnings": [], "written_files": [],
            "spawn_override_count": 0, "quest_item_count": 0}


def _ok_reference():
    return {"ok": True, "errors": [], "warnings": [], "typechecker": {}}


def _patched(root: pathlib.Path):
    """Redirect every export write into *root* and stub the bundle gate."""
    return [
        patch.object(quest_logic_service, "ROOT", root),
        patch.object(quest_logic_service, "INDEX_DIR", root / "index"),
        patch.object(quest_logic_service, "CONFIGS", root / "configs"),
        patch.object(project_scope, "active_project_id",
                     return_value="default"),
        patch.object(settings_service, "load_settings",
                     return_value={"active_project": "default",
                                   "mods_output_path": str(root / "exports")}),
        patch.object(project_service, "PROJECTS_DIR", root / "projects"),
        patch.object(studio_root, "get_studio_root", return_value=root),
        patch.object(autosave_service, "CURRENT_STATE",
                     {"project": "default", "quest_edits": {}, "graphs": {}}),
        patch.object(export_bundle, "bundle_into_gamedata",
                     return_value=_ok_bundle()),
        patch.object(export_bundle, "reference_validation",
                     return_value=_ok_reference()),
    ]


def _post_single_quest(payload):
    raw = json.dumps(payload).encode("utf-8")
    status, _ctype, body = server.dispatch_inprocess_request(
        "POST", "/api/quests/export_mod", raw)
    try:
        return status, json.loads(body.decode("utf-8"))
    except Exception:
        return status, {}


class TestCoercePrior(unittest.TestCase):
    def test_non_finite_prior_is_rejected(self):
        for value in (float("inf"), float("-inf"), 1e999, -1e999):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    coerce_prior(value)

    def test_finite_and_legacy_shapes_keep_historical_behavior(self):
        self.assertEqual(coerce_prior(7), 7)
        self.assertEqual(coerce_prior(3.9), 3)  # int() truncation, unchanged
        self.assertEqual(coerce_prior("7"), 7)
        self.assertEqual(coerce_prior(None), 25)
        self.assertEqual(coerce_prior("not-a-number"), 25)
        self.assertEqual(coerce_prior({"nested": 1}), 25)
        self.assertEqual(coerce_prior(True), 1)
        self.assertEqual(coerce_prior(10 ** 100), 10 ** 100)


class TestSingleQuestPriorExport(unittest.TestCase):
    def _payload(self, prior):
        return {
            "mod_name": "Prior_Malformed_Test",
            "version": "1.0.0",
            "author": "Regression",
            "single_quest_id": "prior_probe",
            "single_quest_node": {
                "id": "prior_probe",
                "title_text": "Prior probe",
                "descr_text": "Prior regression",
                "prior": prior,
            },
        }

    def test_build_returns_400_for_overflowing_prior_and_writes_nothing(self):
        with tempfile.TemporaryDirectory(prefix="r1_prior_") as td:
            root = pathlib.Path(td)
            with contextlib.ExitStack() as stack:
                for p in _patched(root):
                    stack.enter_context(p)
                res = quest_logic_moddb_export.build_moddb_addon_zip(
                    self._payload(1e999))
            self.assertFalse(res.get("ok"), msg=res)
            self.assertEqual(res.get("code"), "INVALID_EXPORT_FIELD")
            self.assertEqual(res.get("http_status"), 400)
            self.assertIn("finite", res.get("error", ""))
            self.assertFalse(list((root / "exports").glob("*.zip")))

    def test_route_returns_400_for_overflowing_prior(self):
        with tempfile.TemporaryDirectory(prefix="r1_prior_route_") as td:
            root = pathlib.Path(td)
            with contextlib.ExitStack() as stack:
                for p in _patched(root):
                    stack.enter_context(p)
                stack.enter_context(patch.object(
                    export_service, "run_preflight_check",
                    return_value={"ok": True, "checks": []}))
                status, res = _post_single_quest(self._payload(1e999))
            self.assertEqual(status, 400, msg=res)
            self.assertEqual(res.get("code"), "INVALID_EXPORT_FIELD")
            self.assertFalse(list((root / "exports").glob("*.zip")))

    def test_finite_prior_still_exports_and_is_preserved(self):
        with tempfile.TemporaryDirectory(prefix="r1_prior_ok_") as td:
            root = pathlib.Path(td)
            with contextlib.ExitStack() as stack:
                for p in _patched(root):
                    stack.enter_context(p)
                res = quest_logic_moddb_export.build_moddb_addon_zip(
                    self._payload(7))
            self.assertTrue(res.get("ok"), msg=res)
            zip_path = pathlib.Path(res["zip_path"])
            with zipfile.ZipFile(zip_path) as zf:
                block = zf.read(
                    "gamedata/configs/misc/task/"
                    "tm_anomaly_studio_custom.ltx").decode("cp1251")
            self.assertIn("prior = 7", block)


if __name__ == "__main__":
    unittest.main()
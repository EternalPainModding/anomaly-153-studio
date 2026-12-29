#!/usr/bin/env python3
"""R1 hardening: the unified export collector must fail closed.

Regression: generated cp1251 files (task LTX, string tables, zone logic,
dialog bundles) were encoded with ``errors="replace"``.  A character the
legacy encoding cannot represent (emoji, CJK, some symbols) was silently
written as ``?`` while the collector still returned ``ok: True``, so a
.db0 / MO2 zip could ship a corrupted mod with a success result.

Before the fix, ``test_unencodable_task_aborts_export`` produced
``ok: True`` and a string table containing ``Meet the ? trader``.
After the fix the collector records a structured error, returns no
``gamedata_files`` (fail closed), and the MO2 zip caller refuses to build
an archive.  cp1251-representable text (Cyrillic, em dash) still exports.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))


def _collect(root: Path, legacy: dict) -> dict:
    import export_collector
    (root / "projects").mkdir(parents=True, exist_ok=True)
    (root / "index").mkdir(parents=True, exist_ok=True)
    return export_collector.collect_project_export_payload(
        project="default",
        state={},
        projects_dir=root / "projects",
        mod_name="EncodingTest",
        level="l01_escape",
        quest_edits_legacy=legacy,
        root_dir=root,
    )


class TestCollectorFailsClosed(unittest.TestCase):
    def test_unencodable_task_aborts_export_without_files(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            legacy = {
                "q_emoji": {
                    "task_id": "q_emoji",
                    "title_id": "q_emoji_title",
                    "descr_id": "q_emoji_descr",
                    "title_en": "Meet the 😀 trader",
                    "descr_en": "Bring the key",
                },
            }
            ep = _collect(root, legacy)
            self.assertFalse(ep.get("ok"))
            self.assertEqual(ep.get("gamedata_files"), {})
            codes = {e.get("code") for e in ep.get("errors", [])}
            self.assertIn("EXPORT_ENCODING_NOT_REPRESENTABLE", codes)
            detail = " ".join(str(e.get("message_en", ""))
                             for e in ep.get("errors", []))
            self.assertIn("U+1F600", detail)
            self.assertIn("st_encodingtest.xml", detail)

    def test_cp1251_representable_text_still_exports(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            legacy = {
                "q_ok": {
                    "task_id": "q_ok",
                    "title_id": "q_ok_title",
                    "descr_id": "q_ok_descr",
                    "title_en": "Meet the trader — привет",
                    "descr_en": "Bring the key",
                },
            }
            ep = _collect(root, legacy)
            self.assertTrue(ep.get("ok"), ep.get("errors"))
            self.assertTrue(ep.get("gamedata_files"))
            xml = ep["gamedata_files"]["configs/text/eng/st_encodingtest.xml"]
            self.assertIn("Meet the trader — привет".encode("cp1251"), xml)


class TestDb0StagingCallerFailsClosed(unittest.TestCase):
    def test_build_staging_returns_collector_failure_on_encoding_error(self):
        import export_db0_context
        import export_db0_staging
        import export_collector
        import project_service

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            projects = root / "projects"
            (projects / "default").mkdir(parents=True)
            ctx = export_db0_context.ExportContext(
                payload={"project": "default"},
                state={},
                projects_dir=projects,
                exports_dir=root / "exports",
                st={},
                project="default",
                project_state={},
                quest_edits_snapshot={},
                active_level="l01_escape",
                validation={"ok": True, "warnings": [], "errors": []},
                staging_gd=root / "stage" / "gamedata",
                gd_dir=projects / "default" / "gamedata",
            )
            error = {
                "ok": False,
                "errors": [{
                    "code": "EXPORT_ENCODING_NOT_REPRESENTABLE",
                    "message_en": "st_encodingtest.xml has U+1F600",
                }],
                "warnings": [],
                "gamedata_files": {},
            }
            with mock.patch.object(project_service, "load_manifest",
                                   return_value={}), \
                 mock.patch.object(
                     export_collector, "collect_project_export_payload",
                     return_value=error):
                _ctx, result = export_db0_staging.build_staging(ctx)
            self.assertIsNotNone(result)
            self.assertEqual(result.get("code"), "EXPORT_COLLECTOR_FAILED")
            self.assertIn("st_encodingtest.xml has U+1F600", result.get("error", ""))


class TestModdbZipCallerFailsClosed(unittest.TestCase):
    def test_moddb_zip_aborts_without_writing_on_encoding_error(self):
        import quest_logic_service as qls

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "projects" / "default" / "autosave").mkdir(parents=True)
            (root / "exports").mkdir(parents=True)
            (root / "index").mkdir(parents=True)
            with mock.patch.object(qls, "ROOT", root), \
                 mock.patch.object(qls, "INDEX_DIR", root / "index"), \
                 mock.patch.object(qls, "CONFIGS",
                                   root / ".studio_cache" / "vfs_mount" / "configs"), \
                 mock.patch("autosave_service.CURRENT_STATE", {
                     "project": "default",
                     "active_level": "l01_escape",
                     "graphs": {
                         "quest:custom": {
                             "_project": "default",
                             "nodes": [
                                 {"id": "custom_quest_1",
                                  "title_id": "st_cq1_title",
                                  "descr_id": "st_cq1_descr",
                                  "title_en": "Meet the 😀 trader",
                                  "descr_en": "Do it",
                                  "prior": 10, "storyline": False},
                             ],
                             "edges": [],
                         },
                     },
                 }), \
                 mock.patch("quest_logic_service.project_scope"
                            ".active_project_id", return_value="default"):
                # Real collector: the emoji must abort the zip build.
                res = qls.build_moddb_addon_zip({
                    "mod_name": "EncodingTest",
                    "version": "1.0.0",
                    "level": "l01_escape",
                    "force": True,
                })
            self.assertFalse(res.get("ok"), res)
            self.assertEqual(res.get("code"),
                             "EXPORT_ENCODING_NOT_REPRESENTABLE")
            self.assertIn("EXPORT_ENCODING_NOT_REPRESENTABLE",
                          res.get("error", ""))
            zips = list((root / "exports").glob("*.zip"))
            self.assertEqual(zips, [], "a zip must not be written on failure")


if __name__ == "__main__":
    unittest.main()
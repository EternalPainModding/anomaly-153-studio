#!/usr/bin/env python3
"""The MO2/ModDB zip builder must fail closed on cp1251-unrepresentable
generated text instead of silently writing "?" and reporting success.

The builder assembles the custom quest LTX archive member itself (it does
not go through the unified export collector for a caller-supplied
``compiled_ltx``).  A character such as an emoji cannot be encoded in
cp1251; the old code encoded with errors="replace", wrote "?" into the
archive and still returned ok=True.  These tests prove the refusal and
that a representable cp1251/Latin payload still exports.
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

import moddb_zip_encoding  # noqa: E402
import export_bundle  # noqa: E402
import project_scope  # noqa: E402
import project_service  # noqa: E402
import quest_logic_service  # noqa: E402
import settings_service  # noqa: E402
import studio_root  # noqa: E402
import autosave_service  # noqa: E402


def _patched_export(root: pathlib.Path, index: pathlib.Path):
    """Keep every artifact (including the zip) inside a temp tree."""
    return (
        patch.object(quest_logic_service, "ROOT", root),
        patch.object(quest_logic_service, "INDEX_DIR", index),
        patch.object(project_scope, "active_project_id", return_value="default"),
        patch.object(settings_service, "load_settings", return_value={}),
        patch.object(project_service, "PROJECTS_DIR", root / "projects"),
        patch.object(studio_root, "get_studio_root", return_value=root),
        patch.object(autosave_service, "CURRENT_STATE", {}),
    )


def _export(root: pathlib.Path, index: pathlib.Path, payload: dict) -> dict:
    index.mkdir(parents=True, exist_ok=True)
    patches = _patched_export(root, index)
    for p in patches:
        p.start()
    try:
        with patch.object(
            export_bundle, "bundle_into_gamedata",
            return_value={"ok": True, "errors": [], "warnings": [],
                         "written_files": [], "spawn_override_count": 0,
                         "quest_item_count": 0},
        ), patch.object(
            export_bundle, "reference_validation",
            return_value={"ok": True, "errors": [], "warnings": []},
        ):
            return quest_logic_service.build_moddb_addon_zip(payload)
    finally:
        for p in patches:
            p.stop()


class TestModdbZipCustomLtxEncoding(unittest.TestCase):
    def _payload(self, block: str) -> dict:
        return {
            "mod_name": "Encoding_Probe",
            "version": "1.0.0",
            "author": "Tester",
            "description": "MO2 encoding probe",
            "compiled_ltx": block,
        }

    def test_unencodable_character_refuses_and_writes_no_archive(self):
        with tempfile.TemporaryDirectory(prefix="anomaly_moddb_enc_") as td:
            tmp = pathlib.Path(td)
            root, index = tmp / "root", tmp / "root" / "index"
            res = _export(root, index, self._payload(
                "[q_emoji]\n"
                "title = st_q_title\n"
                "; comment 😀\n"
                "descr = st_q_descr\n"
            ))
            self.assertFalse(res.get("ok"), msg=res)
            self.assertEqual(
                res.get("code"), "EXPORT_ENCODING_NOT_REPRESENTABLE")
            self.assertIn("cp1251", res.get("error", ""))
            # No archive may be produced (or replaced) on refusal.
            self.assertNotIn("zip_path", res)
            self.assertFalse(list((root / "exports").glob("*.zip")))

    def test_representable_payload_still_exports(self):
        with tempfile.TemporaryDirectory(prefix="anomaly_moddb_ok_") as td:
            tmp = pathlib.Path(td)
            root, index = tmp / "root", tmp / "root" / "index"
            res = _export(root, index, self._payload(
                "[q_ok]\n"
                "title = st_q_title\n"
                "; comment Привет\n"
                "descr = st_q_descr\n"
            ))
            self.assertTrue(res.get("ok"), msg=res)
            with zipfile.ZipFile(res["zip_path"]) as zf:
                member = zf.read(
                    "gamedata/configs/misc/task/"
                    "tm_anomaly_studio_custom.ltx")
                text = member.decode("cp1251")
                self.assertIn("comment Привет", text)
                self.assertNotIn("?", text)

    def test_scoped_string_table_helper_refuses_unencodable(self):
        entries, err = moddb_zip_encoding.build_scoped_string_tables({
            "st_emoji": {"eng": "Hello 😀", "rus": "Привет 😀"},
        })
        self.assertEqual(entries, [])
        self.assertIsNotNone(err)
        self.assertEqual(err["code"], "EXPORT_ENCODING_NOT_REPRESENTABLE")
        self.assertIn("st_anomaly_studio_custom.xml", err["error"])

    def test_full_export_refuses_unencodable_scoped_string_and_writes_no_zip(self):
        # Wiring proof: the real build_moddb_addon_zip path must refuse when
        # a *scoped* string table (read from the overrides store, not the
        # caller-supplied compiled_ltx) contains a cp1251-unrepresentable
        # character, and must not write/replace any archive.  The helper
        # test above only proves the encoding helper; this drives the export.
        with tempfile.TemporaryDirectory(prefix="anomaly_moddb_scoped_") as td:
            tmp = pathlib.Path(td)
            root, index = tmp / "root", tmp / "root" / "index"
            index.mkdir(parents=True)
            (index / "quests_custom_overrides.json").write_text(
                json.dumps({
                    "strings": {
                        "st_ok": {"eng": "Hello", "rus": "Привет"},
                        "st_emoji": {"eng": "Hello",
                                     "rus": "Привет \U0001F600"},
                    },
                    "string_projects": {
                        "st_ok": "default",
                        "st_emoji": "default",
                    },
                    "tasks": {},
                }, ensure_ascii=False),
                encoding="utf-8",
            )
            res = _export(root, index, self._payload(
                "[q_ok]\ntitle = st_q_title\n"))
            self.assertFalse(res.get("ok"), msg=res)
            self.assertEqual(
                res.get("code"), "EXPORT_ENCODING_NOT_REPRESENTABLE")
            self.assertNotIn("zip_path", res)
            self.assertEqual(list((root / "exports").glob("*.zip")), [])

    def test_scoped_string_table_helper_keeps_representable_text(self):
        entries, err = moddb_zip_encoding.build_scoped_string_tables({
            "st_ok": {"eng": "Hello", "rus": "Привет"},
        })
        self.assertIsNone(err)
        self.assertEqual(len(entries), 2)
        by_arc = dict(entries)
        eng = by_arc["gamedata/configs/text/eng/"
                     "st_anomaly_studio_custom.xml"]
        rus = by_arc["gamedata/configs/text/rus/"
                     "st_anomaly_studio_custom.xml"]
        self.assertIn("Hello".encode("cp1251"), eng)
        self.assertIn("Привет".encode("cp1251"), rus)


if __name__ == "__main__":
    unittest.main()
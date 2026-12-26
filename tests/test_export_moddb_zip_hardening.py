#!/usr/bin/env python3
"""
Adversarial export hardening for the ModDB/MO2 `.zip` pipeline:

1. Scoped quest string overrides must never produce empty or
   whitespace-only <text> nodes.  X-Ray 1.5.3 crashes on those; a
   missing translation must fall back to the other language and then to
   the string id, and the override store must normalize whitespace-only
   values on save.
2. Long but valid mod names/versions (the API caps each at 128 chars)
   must not exceed the filesystem's single-path-component limit.  The
   zip name is bounded and keeps a digest suffix; meta/readme keep the
   full readable name/version.

All archives are written inside temp directories (ROOT/INDEX_DIR
patched); the real exports/ tree is never touched.
"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from unittest.mock import patch

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(REPO))

import export_bundle  # noqa: E402
import export_db0  # noqa: E402
import project_scope  # noqa: E402
import project_service  # noqa: E402
import quest_logic_service  # noqa: E402
import settings_service  # noqa: E402
import studio_root  # noqa: E402
import autosave_service  # noqa: E402


def _strings_by_id(xml_bytes: bytes) -> dict[str, str]:
    root = ET.fromstring(xml_bytes)
    return {
        node.get("id"): (node.findtext("text") or "")
        for node in root.findall("string")
    }


def _mock_bundle_and_refs():
    return (
        patch.object(export_bundle, "bundle_into_gamedata",
                     return_value={"ok": True, "errors": [], "warnings": [],
                                   "written_files": [],
                                   "spawn_override_count": 0,
                                   "quest_item_count": 0}),
        patch.object(export_bundle, "reference_validation",
                     return_value={"ok": True, "errors": [], "warnings": []}),
    )


def _patched_export(root: pathlib.Path, index: pathlib.Path):
    """Patch the module globals + settings so all output stays in temp."""
    return (
        patch.object(quest_logic_service, "ROOT", root),
        patch.object(quest_logic_service, "INDEX_DIR", index),
        patch.object(project_scope, "active_project_id", return_value="default"),
        patch.object(settings_service, "load_settings", return_value={}),
        patch.object(project_service, "PROJECTS_DIR", root / "projects"),
        patch.object(studio_root, "get_studio_root", return_value=root),
        patch.object(autosave_service, "CURRENT_STATE", {}),
    )


class TestScopedStringOverridesNoEmptyText(unittest.TestCase):
    def _export_with_overrides(self, root: pathlib.Path, index: pathlib.Path,
                              strings: dict) -> dict:
        index.mkdir(parents=True, exist_ok=True)
        (index / "quests_custom_overrides.json").write_text(
            json.dumps({"tasks": {}, "strings": strings,
                        "string_projects": {sid: "default"
                                            for sid in strings}}),
            encoding="utf-8")
        patches = _patched_export(root, index)
        for p in patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in patches])
        with patch.object(export_bundle, "bundle_into_gamedata",
                          return_value={"ok": True, "errors": [], "warnings": [],
                                        "written_files": [],
                                        "spawn_override_count": 0,
                                        "quest_item_count": 0}), \
             patch.object(export_bundle, "reference_validation",
                          return_value={"ok": True, "errors": [], "warnings": []}):
            return quest_logic_service.build_moddb_addon_zip({
                "mod_name": "String_Hardening",
                "version": "1.0.0",
                "author": "Tester",
                "description": "Scoped string export test",
            })

    def test_missing_and_whitespace_only_translations_fall_back(self):
        with tempfile.TemporaryDirectory(prefix="anomaly_export_str_") as td:
            tmp = pathlib.Path(td)
            root, index = tmp / "root", tmp / "root" / "index"
            res = self._export_with_overrides(root, index, {
                "st_missing_rus": {"eng": "Hello"},
                "st_ws_rus": {"eng": "World", "rus": "   "},
                "st_both_empty": {"eng": "", "rus": ""},
            })
            self.assertTrue(res.get("ok"), msg=res.get("error"))
            zip_path = pathlib.Path(res["zip_path"])
            with zipfile.ZipFile(zip_path) as zf:
                self.assertEqual(zf.testzip(), None)
                eng = _strings_by_id(
                    zf.read("gamedata/configs/text/eng/"
                            "st_anomaly_studio_custom.xml"))
                rus = _strings_by_id(
                    zf.read("gamedata/configs/text/rus/"
                            "st_anomaly_studio_custom.xml"))
                # The generated string tables must not contain a single
                # empty/whitespace-only <text> node (X-Ray 1.5.3 crash).
                for lang, table in (("eng", eng), ("rus", rus)):
                    for sid, text in table.items():
                        self.assertTrue(text.strip(),
                                        f"{lang}:{sid} has empty text")
                # Missing translation -> other language -> string id.
                self.assertEqual(rus["st_missing_rus"], "Hello")
                # Whitespace-only translation is not usable: fall back
                # to the English text rather than emitting "   ".
                self.assertEqual(rus["st_ws_rus"], "World")
                self.assertEqual(eng["st_ws_rus"], "World")
                # Both languages empty: fall back to the string id.
                self.assertEqual(eng["st_both_empty"], "st_both_empty")
                self.assertEqual(rus["st_both_empty"], "st_both_empty")

    def test_scoped_strings_have_no_empty_nodes_in_any_language(self):
        with tempfile.TemporaryDirectory(prefix="anomaly_export_str2_") as td:
            tmp = pathlib.Path(td)
            root, index = tmp / "root", tmp / "root" / "index"
            res = self._export_with_overrides(root, index, {
                "st_only_rus": {"rus": "Только"},
                "st_ws_eng": {"eng": "\n\t ", "rus": "OK"},
            })
            self.assertTrue(res.get("ok"), msg=res.get("error"))
            with zipfile.ZipFile(res["zip_path"]) as zf:
                for lang in ("eng", "rus"):
                    xml = zf.read(
                        f"gamedata/configs/text/{lang}/"
                        "st_anomaly_studio_custom.xml")
                    self.assertFalse(
                        export_db0.string_table_xml_has_empty_text_nodes(
                            xml.decode("cp1251", errors="replace")),
                        f"{lang} table contains an empty <text> node")
                eng = _strings_by_id(
                    zf.read("gamedata/configs/text/eng/"
                            "st_anomaly_studio_custom.xml"))
                rus = _strings_by_id(
                    zf.read("gamedata/configs/text/rus/"
                            "st_anomaly_studio_custom.xml"))
                self.assertEqual(eng["st_only_rus"], "Только")
                self.assertEqual(rus["st_only_rus"], "Только")
                self.assertEqual(eng["st_ws_eng"], "OK")
                self.assertEqual(rus["st_ws_eng"], "OK")

    def test_blank_string_ids_are_skipped_in_collector_and_scoped_tables(self):
        with tempfile.TemporaryDirectory(prefix="anomaly_export_blankid_") as td:
            tmp = pathlib.Path(td)
            root, index = tmp / "root", tmp / "root" / "index"
            res = self._export_with_overrides(root, index, {
                "   ": {"eng": "Blank id", "rus": "Пустой id"},
                "st_bad\x00id": {"eng": "Nul id", "rus": "Нулевой id"},
                "st_valid": {"eng": "Valid", "rus": "Валидный"},
            })
            self.assertTrue(res.get("ok"), msg=res.get("error"))
            with zipfile.ZipFile(res["zip_path"]) as zf:
                for lang in ("eng", "rus"):
                    for arc in (
                            f"gamedata/configs/text/{lang}/"
                            "st_string_hardening.xml",
                            f"gamedata/configs/text/{lang}/"
                            "st_anomaly_studio_custom.xml"):
                        xml = zf.read(arc).decode("cp1251", errors="replace")
                        self.assertFalse(
                            export_db0.string_table_xml_has_empty_text_nodes(
                                xml), f"{arc} has an empty <text> node")
                        ids = {n.get("id") or ""
                               for n in ET.fromstring(xml).findall("string")}
                        self.assertTrue(all(sid.strip() for sid in ids),
                                        msg=f"{arc} has a blank id: {ids!r}")
                        self.assertFalse(any("\x00" in sid for sid in ids),
                                        msg=f"{arc} has a NUL id: {ids!r}")
                        self.assertIn("st_valid", ids)
                        self.assertNotIn("", ids)


class TestOverrideStoreNormalizesBlanks(unittest.TestCase):
    def test_save_quest_and_text_drops_whitespace_only_strings(self):
        with tempfile.TemporaryDirectory(prefix="anomaly_save_str_") as td:
            tmp = pathlib.Path(td)
            root, index = tmp / "root", tmp / "index"
            index.mkdir()
            patches = (
                patch.object(quest_logic_service, "ROOT", root),
                patch.object(quest_logic_service, "INDEX_DIR", index),
                patch.object(project_scope, "active_project_id",
                             return_value="default"),
                patch.object(settings_service, "load_settings",
                             return_value={"active_project": "default"}),
                patch.object(project_service, "PROJECTS_DIR",
                             tmp / "projects"),
            )
            for p in patches:
                p.start()
            self.addCleanup(lambda: [p.stop() for p in patches])

            res = quest_logic_service.save_quest_and_text({
                "task_id": "ws_task",
                "strings_en": {
                    "st_ws_eng": "   \n\t ",
                    "st_ok": "Hello",
                    "st_blank_rus": "",
                    "st_bad\x00id": "Nul id",
                },
                "strings_ru": {
                    "st_ws_eng": None,
                    "st_ok": "Привет",
                    "st_blank_rus": "   ",
                },
            })
            self.assertTrue(res.get("ok"), msg=res)

            overrides = json.loads(
                (index / "quests_custom_overrides.json").read_text(
                    encoding="utf-8"))
            strings = overrides["strings"]
            self.assertNotIn("st_ws_eng", strings,
                             "whitespace-only values must not be stored")
            self.assertNotIn("st_blank_rus", strings,
                             "explicitly empty strings are deletions")
            self.assertNotIn("st_bad\x00id", strings,
                             "ids with control characters are rejected")
            self.assertEqual(strings["st_ok"], {"eng": "Hello",
                                               "rus": "Привет"})

            # The generated project XML must also be free of empty nodes.
            for lang in ("eng", "rus"):
                xml_path = (tmp / "projects" / "default" / "gamedata"
                            / "configs" / "text" / lang
                            / "st_anomaly_studio_custom.xml")
                self.assertTrue(xml_path.is_file(), msg=str(xml_path))
                xml = xml_path.read_text(encoding="cp1251", errors="replace")
                self.assertFalse(
                    export_db0.string_table_xml_has_empty_text_nodes(xml),
                    f"{lang} project string table has an empty <text>")


class TestQuestItemStringIdsNoBlanks(unittest.TestCase):
    def _bundle_item(self, root: pathlib.Path, item: dict) -> dict:
        index = root / "index"
        index.mkdir(parents=True, exist_ok=True)
        (index / "custom_quest_items.json").write_text(
            json.dumps({"items": [item]}), encoding="utf-8")
        gd = root / "gamedata"
        with patch.object(project_scope, "active_project_id",
                          return_value="default"):
            return export_bundle.bundle_into_gamedata(root, "default", gd)

    def _assert_clean_string_table(self, path: pathlib.Path,
                                   required_ids: set[str]) -> None:
        self.assertTrue(path.is_file(), msg=str(path))
        xml = path.read_text(encoding="cp1251", errors="replace")
        self.assertFalse(
            export_db0.string_table_xml_has_empty_text_nodes(xml),
            f"{path} contains an empty <text> node")
        table = ET.fromstring(xml)
        ids = set()
        for node in table.findall("string"):
            sid = node.get("id") or ""
            text = node.findtext("text") or ""
            self.assertTrue(sid.strip(), f"blank string id in {path}: {sid!r}")
            self.assertTrue(text.strip(),
                            f"empty text for {sid!r} in {path}")
            ids.add(sid)
        self.assertTrue(required_ids.issubset(ids),
                        msg=f"{path} missing {required_ids - ids}")

    def test_blank_description_id_is_skipped(self):
        with tempfile.TemporaryDirectory(prefix="anomaly_export_item_") as td:
            tmp = pathlib.Path(td)
            root = tmp / "root"
            item = {
                "section_id": "item_blank_desc",
                "inv_name": "st_item_blank_desc_name",
                "description": "   ",
                "name_en": "Blank Desc Item",
                "name_ru": "Предмет с пустым описанием",
                "descr_en": "",
                "descr_ru": "",
                "ltx_block": "[item_blank_desc]\nclass = ST_Item",
                "dltx_block": "[item_blank_desc]\nclass = ST_Item",
                project_scope.PROJECT_TAG: "default",
            }
            report = self._bundle_item(root, item)
            self.assertFalse(report["errors"], msg=report["errors"])
            for lang in ("eng", "rus"):
                self._assert_clean_string_table(
                    root / "gamedata" / "configs" / "text" / lang
                    / "st_studio_quest_items.xml",
                    {"st_item_blank_desc_name"})

    def test_blank_inv_name_id_is_skipped(self):
        with tempfile.TemporaryDirectory(prefix="anomaly_export_item2_") as td:
            tmp = pathlib.Path(td)
            root = tmp / "root"
            item = {
                "section_id": "item_blank_name",
                "inv_name": "  \n\t ",
                "description": "st_item_blank_name_descr",
                "name_en": "Blank Name Item",
                "name_ru": "Предмет с пустым именем",
                "descr_en": "A blank display name.",
                "descr_ru": "Пустое имя отображения.",
                "ltx_block": "[item_blank_name]\nclass = ST_Item",
                "dltx_block": "[item_blank_name]\nclass = ST_Item",
                project_scope.PROJECT_TAG: "default",
            }
            report = self._bundle_item(root, item)
            self.assertFalse(report["errors"], msg=report["errors"])
            for lang in ("eng", "rus"):
                self._assert_clean_string_table(
                    root / "gamedata" / "configs" / "text" / lang
                    / "st_studio_quest_items.xml",
                    {"st_item_blank_name_descr"})

    def test_nul_inv_name_id_is_skipped(self):
        with tempfile.TemporaryDirectory(prefix="anomaly_export_item3_") as td:
            tmp = pathlib.Path(td)
            root = tmp / "root"
            item = {
                "section_id": "item_nul_name",
                "inv_name": "st_bad\x00name",
                "description": "st_item_nul_name_descr",
                "name_en": "Nul Name Item",
                "name_ru": "Предмет с нулевым именем",
                "descr_en": "A nul in the id.",
                "descr_ru": "Нуль в идентификаторе.",
                "ltx_block": "[item_nul_name]\nclass = ST_Item",
                "dltx_block": "[item_nul_name]\nclass = ST_Item",
                project_scope.PROJECT_TAG: "default",
            }
            report = self._bundle_item(root, item)
            self.assertFalse(report["errors"], msg=report["errors"])
            for lang in ("eng", "rus"):
                self._assert_clean_string_table(
                    root / "gamedata" / "configs" / "text" / lang
                    / "st_studio_quest_items.xml",
                    {"st_item_nul_name_descr"})


class TestBoundedZipFilename(unittest.TestCase):
    def test_short_names_keep_previous_filename(self):
        self.assertEqual(
            quest_logic_service.build_moddb_zip_filename("My_Test_Mod",
                                                        "1.0.0"),
            "My_Test_Mod_v1.0.0.zip")

    def test_max_length_names_are_bounded_and_stable(self):
        name = "M" * 128
        version = "2" * 128
        filename = quest_logic_service.build_moddb_zip_filename(name, version)
        self.assertLessEqual(len(filename), 200)
        self.assertEqual(filename, quest_logic_service.build_moddb_zip_filename(
            name, version))
        # Different inputs must not collide after truncation.
        other = quest_logic_service.build_moddb_zip_filename(
            "N" * 128, version)
        self.assertNotEqual(filename, other)
        self.assertTrue(filename.endswith(".zip"))

    def test_long_mod_name_and_version_export_successfully(self):
        with tempfile.TemporaryDirectory(prefix="anomaly_export_long_") as td:
            tmp = pathlib.Path(td)
            root, index = tmp / "root", tmp / "index"
            index.mkdir()
            patches = _patched_export(root, index)
            for p in patches:
                p.start()
            self.addCleanup(lambda: [p.stop() for p in patches])
            with patch.object(export_bundle, "bundle_into_gamedata",
                              return_value={"ok": True, "errors": [],
                                            "warnings": [], "written_files": [],
                                            "spawn_override_count": 0,
                                            "quest_item_count": 0}), \
                 patch.object(export_bundle, "reference_validation",
                              return_value={"ok": True, "errors": [],
                                            "warnings": []}):
                res = quest_logic_service.build_moddb_addon_zip({
                    "mod_name": "M" * 128,
                    "version": "2" * 128,
                    "author": "Tester",
                    "description": "Long name/version export",
                })
            self.assertTrue(res.get("ok"), msg=res.get("error"))
            zip_path = pathlib.Path(res["zip_path"])
            self.assertEqual(zip_path.name, res["zip_filename"])
            self.assertLessEqual(len(zip_path.name.encode("utf-8")), 255)
            self.assertLessEqual(len(res["zip_filename"]),
                                 quest_logic_service.MAX_MO2_ZIP_FILENAME_LEN)
            with zipfile.ZipFile(zip_path) as zf:
                self.assertEqual(zf.testzip(), None)
                names = set(zf.namelist())
                self.assertIn("meta.ini", names)
                self.assertIn("README_ModDB.txt", names)
                meta = zf.read("meta.ini").decode("utf-8", "replace")
                # The bounded name must not corrupt the metadata.
                self.assertIn(f"version={'2' * 128}", meta)
                readme = zf.read("README_ModDB.txt").decode(
                    "utf-8", "replace")
                self.assertIn("M" * 128, readme)


if __name__ == "__main__":
    unittest.main()
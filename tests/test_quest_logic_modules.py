#!/usr/bin/env python3
"""Unit tests for the extracted quest-logic submodules."""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "backend"))

import quest_logic_moddb_archive as archive  # noqa: E402
import quest_logic_save  # noqa: E402
import quest_logic_service  # noqa: E402
import quest_logic_tasks  # noqa: E402
import project_service  # noqa: E402


class TestModdbArchiveModule(unittest.TestCase):
    def test_filename_is_bounded_and_collision_resistant(self):
        name = "Long_Mod_Name_" * 20
        a = archive.build_moddb_zip_filename(name + "_a", "1.0.0")
        b = archive.build_moddb_zip_filename(name + "_b", "1.0.0")
        self.assertLessEqual(len(a), archive.MAX_MO2_ZIP_FILENAME_LEN)
        self.assertTrue(a.endswith(".zip"))
        self.assertNotEqual(a, b)
        self.assertEqual(archive.build_moddb_zip_filename("Mod", "2.0"),
                         "Mod_v2.0.zip")

    def test_resolve_precedence_and_duplicate_error(self):
        merged, warnings = archive.resolve_archive_entries(
            explicit_pairs=[("gamedata/a.txt", b"explicit")],
            custom_pairs=[("gamedata/a.txt", b"custom")],
            generated_pairs=[("gamedata/a.txt", b"gen"), ("gamedata/b.txt", b"gen")],
        )
        self.assertEqual(merged["gamedata/a.txt"], b"custom")
        self.assertEqual(merged["gamedata/b.txt"], b"gen")
        self.assertTrue(any("overrides explicit" in w for w in warnings))
        self.assertTrue(any("overrides generated" in w for w in warnings))
        with self.assertRaises(archive.ArchiveCollisionError):
            archive.resolve_archive_entries(
                explicit_pairs=[("x", b"1"), ("x", b"2")],
                custom_pairs=[], generated_pairs=[])

    def test_meta_readme_and_archive_write(self):
        meta = archive.build_meta_ini(
            version="1.0", zip_filename="Mod_v1.0.zip",
            description='a "quoted" desc', author="Author")
        self.assertIn("modid=0", meta)
        self.assertIn("version=1.0", meta)
        readme = archive.build_readme(
            mod_name="Mod", version="1.0", author="Author",
            description="desc", zip_filename="Mod_v1.0.zip",
            member_names=["gamedata/a.txt"])
        self.assertIn("Included Files (3):", readme)
        with tempfile.TemporaryDirectory() as td:
            zp = pathlib.Path(td) / "Mod_v1.0.zip"
            names = archive.write_archive(
                zip_path=zp, merged={"gamedata/a.txt": b"data"},
                meta_ini=meta, readme=readme)
            self.assertEqual(
                names, ["gamedata/a.txt", "meta.ini", "README_ModDB.txt"])
            with zipfile.ZipFile(zp) as zf:
                self.assertEqual(zf.read("gamedata/a.txt"), b"data")
                self.assertIn("meta.ini", zf.namelist())

    def test_loadscreen_tip_save_uses_shared_quest_lock(self):
        """Standalone loadscreen save must not raise NameError on its lock."""
        import quest_logic_loadscreen as ls
        with tempfile.TemporaryDirectory() as td:
            td = pathlib.Path(td)
            cfg = td / "configs" / "text" / "eng"
            cfg.mkdir(parents=True)
            (cfg / "ui_st_loadscreen.xml").write_bytes(
                b'<string_table><string id="ls_tip_1">'
                b"<text>old</text></string></string_table>")
            old_idx = quest_logic_service.INDEX_DIR
            old_cfg = quest_logic_service.CONFIGS
            quest_logic_service.INDEX_DIR = td
            quest_logic_service.CONFIGS = td / "configs"
            try:
                res = ls.save_loadscreen_tip(
                    {"id": "ls_tip_1", "eng": "new", "rus": "new"})
            finally:
                quest_logic_service.INDEX_DIR = old_idx
                quest_logic_service.CONFIGS = old_cfg
            self.assertTrue(res.get("ok"), res)
            self.assertIn(b"new", (cfg / "ui_st_loadscreen.xml").read_bytes())

    def test_builder_bad_cost_and_weight_are_logged_not_raised(self):
        """Unparseable cost/inv_weight fall back to 0 instead of NameError."""
        import spawn_catalog_builders as builders
        with tempfile.TemporaryDirectory() as td:
            (pathlib.Path(td) / "stash.ogf").write_bytes(b"x")
            items = builders._build_quest_and_loot_items(
                {"hidden_box": {"cost": "", "inv_weight": "bad",
                                "class": "", "kind": "", "visual": "stash"}},
                {}, {"hidden_box": "items/items/items_container_box.ltx"},
                {}, {}, meshes_dir=pathlib.Path(td))
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["cost"], 0)
        self.assertEqual(items[0]["weight"], 0.0)

    def test_service_reexports_extracted_api(self):
        self.assertIs(quest_logic_service.build_moddb_addon_zip,
                      __import__("quest_logic_moddb_export").build_moddb_addon_zip)
        self.assertIs(quest_logic_service.list_all_dialogs,
                      __import__("quest_logic_dialogs").list_all_dialogs)
        self.assertIs(quest_logic_service.build_moddb_zip_filename,
                      archive.build_moddb_zip_filename)


class TestQuestLogicSplitFacade(unittest.TestCase):
    """R1 split: persistence + tm_*.ltx parsing live in sibling modules.

    The facade must re-export the same objects (so old imports work) and
    must stay the patch target for paths/caches/write helpers that the
    extracted modules resolve through the facade at call time.
    """

    def test_facade_reexports_extracted_persistence_and_tasks(self):
        self.assertIs(quest_logic_service._save_quest_and_text_locked,
                      quest_logic_save._save_quest_and_text_locked)
        self.assertIs(quest_logic_service._clean_override_string_value,
                      quest_logic_save._clean_override_string_value)
        self.assertIs(quest_logic_service._is_blank_override_value,
                      quest_logic_save._is_blank_override_value)
        self.assertIs(quest_logic_service._parse_all_tm_tasks_locked,
                      quest_logic_tasks._parse_all_tm_tasks_locked)

    def test_facade_patch_of_atomic_write_text_reaches_extracted_save(self):
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(
                    quest_logic_service, "INDEX_DIR",
                    pathlib.Path(td) / "index"), \
                    mock.patch.object(
                        quest_logic_service, "atomic_write_text",
                        side_effect=OSError("disk full")), \
                    mock.patch.object(
                        project_service, "PROJECTS_DIR",
                        pathlib.Path(td) / "projects"):
                res = quest_logic_service.save_quest_and_text(
                    {"quest_id": "q_patch",
                     "compiled_ltx": "[q_patch]\n"})
            # The facade write helper is reached: without the patch the save
            # would succeed.  The failure is a typed, closed error (the
            # extracted save no longer lets a disk error escape as a 500).
            self.assertFalse(res["ok"], res)
            self.assertEqual(res.get("code"), "STRING_TABLE_WRITE_FAILED")
            self.assertIn("Could not write the custom quest overrides",
                          res.get("error", ""))

    def test_facade_patch_of_project_scope_reaches_extracted_save(self):
        # The facade owns project_scope (it is imported there), and the
        # commit contract says extracted persistence resolves facade-owned
        # patch targets through the facade at call time.  Patching the
        # facade's project_scope must therefore change where the save
        # tags entries and reports the project.
        class FakeProjectScope:
            PROJECT_TAG = "_project"

            def active_project_id(self):
                return "proj_scope_test"

            def entry_project(self, entry):
                return None

            def backup_before_migration(self, path):
                return None

            def migrate_legacy_entries(self, entries, project):
                return len(entries)

        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            index = root / "index"
            index.mkdir()
            projects = root / "projects"
            projects.mkdir()
            fake = FakeProjectScope()
            with mock.patch.object(
                    quest_logic_service, "INDEX_DIR", index), \
                    mock.patch.object(
                        quest_logic_service, "project_scope", fake), \
                    mock.patch.object(
                        quest_logic_service, "TASKS_CACHE", None), \
                    mock.patch.object(
                        quest_logic_service, "_invalidate_config_index_cache",
                        side_effect=lambda reason: None), \
                    mock.patch.object(
                        project_service, "PROJECTS_DIR", projects):
                result = quest_logic_save._save_quest_and_text_locked(
                    {"quest_id": "q_scope",
                     "compiled_ltx": "[q_scope]\n"})
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["project"], "proj_scope_test")
            overrides = json.loads(
                (index / "quests_custom_overrides.json").read_text(
                    encoding="utf-8"))
            self.assertEqual(
                overrides["tasks"]["q_scope"]["_project"],
                "proj_scope_test")

    def test_extracted_task_parser_builds_campaign(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            configs = root / "configs"
            (configs / "misc" / "task").mkdir(parents=True)
            (configs / "text" / "eng").mkdir(parents=True)
            (configs / "text" / "rus").mkdir(parents=True)
            (configs / "text" / "eng" / "st.xml").write_text(
                '<?xml version="1.0" encoding="windows-1251"?>'
                '<string_table>'
                '<string id="st_title"><text>Hello</text></string>'
                '</string_table>', encoding="cp1251")
            (configs / "misc" / "task" / "tm_test.ltx").write_text(
                "[task_one]\n"
                "title = {=actor_has_item(medkit)} st_title\n"
                "descr = st_title\n"
                "on_complete = give_task(task_two)\n"
                "on_init = +info_one\n"
                "condlist_0 = true\n",
                encoding="cp1251")
            with mock.patch.object(quest_logic_service, "CONFIGS", configs), \
                    mock.patch.object(
                        quest_logic_service, "STRING_CACHE",
                        {"eng": {}, "rus": {}}), \
                    mock.patch.object(
                        quest_logic_service, "TASKS_CACHE", None):
                data = quest_logic_service.parse_all_tm_tasks()
        self.assertIn("tm_test.ltx", data["campaigns"])
        self.assertEqual(data["campaigns"]["tm_test.ltx"]["count"], 1)
        task = data["tasks"]["task_one"]
        self.assertEqual(task["file"], "tm_test.ltx")
        self.assertEqual(task["title_en"], "Hello")
        self.assertEqual(task["next_tasks"], ["task_two"])
        self.assertEqual(task["infos_given"], ["info_one"])
        self.assertEqual(task["condlists"], ["true"])

    def test_extracted_save_writes_override_and_updates_cache(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            index = root / "index"
            index.mkdir()
            cache = {"eng": {"st_existing": "old"}, "rus": {}}
            sentinel_tasks = {"campaigns": {}, "tasks": {}}
            with mock.patch.object(
                    quest_logic_service, "INDEX_DIR", index), \
                    mock.patch.object(
                        quest_logic_service, "STRING_CACHE", cache), \
                    mock.patch.object(
                        quest_logic_service, "TASKS_CACHE", sentinel_tasks), \
                    mock.patch.object(
                        quest_logic_service, "_invalidate_config_index_cache",
                        side_effect=lambda reason: None):
                result = quest_logic_save._save_quest_and_text_locked(
                    {"quest_id": "q_save",
                     "compiled_ltx": "[q_save]\n",
                     "strings_en": {"st_new": "New"}})
                self.assertTrue(result["ok"], result)
                self.assertIsNone(quest_logic_service.TASKS_CACHE)
            overrides = json.loads(
                (index / "quests_custom_overrides.json").read_text(
                    encoding="utf-8"))
            self.assertEqual(
                overrides["tasks"]["q_save"]["compiled_ltx"], "[q_save]\n")
            self.assertEqual(overrides["strings"]["st_new"]["eng"], "New")
            self.assertEqual(cache["eng"]["st_new"], "New")
            self.assertEqual(cache["eng"]["st_existing"], "old")


if __name__ == "__main__":
    unittest.main()

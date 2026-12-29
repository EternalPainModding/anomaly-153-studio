"""Regression tests for the backend data-loss/state audit fixes.

Covers: mod import (no overwrite / no switch / staging rollback /
streamed budget), corrupt autosave quarantine on project switch,
quest zip export + quest save merge/delete/cache, placement and
autosave validation, spawn-catalog caching, the .db0 export gate,
and Lua spawn generation (compact indices, unique ids, snapshots).

All filesystem state is redirected to a temp dir by patching module
globals; no game files or repo state are touched.
"""
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "tests"))
sys.path.insert(0, str(ROOT_DIR / "backend"))

from placed_fixtures import placed_obj  # noqa: E402

import project_service
import quest_logic_service as quest
import settings_service
import spawn_catalog_service as spawn
import v010_core_service as v010

from studio_autosave_testkit import patch_shared_autosave_globals  # noqa: E402


class IsolatedStudioTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

        def patch(module, name, value):
            old = getattr(module, name)
            setattr(module, name, value)
            self.addCleanup(setattr, module, name, old)

        self.patch = patch
        patch(quest, "ROOT", self.root)
        patch(quest, "INDEX_DIR", self.root / "index")
        patch(quest, "CONFIGS", self.root / "configs")
        patch(quest, "STRING_CACHE", {"eng": {}, "rus": {}})
        patch(quest, "TASKS_CACHE", None)

        patch(project_service, "PROJECTS_DIR", self.root / "projects")
        patch_shared_autosave_globals(patch, self.root)

        patch(settings_service, "PROJECTS_DIR", self.root / "projects")
        patch(settings_service, "SETTINGS_FILE",
              self.root / "config" / "studio_settings.local.json")
        patch(settings_service, "SETTINGS_TEMPLATE_FILE",
              self.root / "config" / "studio_settings.json")
        patch(settings_service, "ADDONS_INPUT_DIR", self.root / "addons_input")
        patch(settings_service, "EXPORTS_DIR", self.root / "exports")
        patch(settings_service, "ensure_dirs", lambda: None)
        patch(settings_service, "auto_detect_paths", lambda: {
            "anomaly_path": "", "mo2_path": "",
            "addons_input_path": "", "mods_output_path": "",
        })
        defaults = dict(settings_service.DEFAULT_SETTINGS)
        defaults["addons_input_path"] = str(self.root / "addons_input")
        defaults["mods_output_path"] = str(self.root / "exports")
        patch(settings_service, "DEFAULT_SETTINGS", defaults)

        patch(spawn, "CONFIGS_DIR", self.root / "vfs" / "configs")
        patch(spawn, "MESHES_DIR", self.root / "vfs" / "meshes")
        patch(spawn, "CATALOG_JSON_PATH",
              self.root / "index" / "verified_spawn_catalog.json")
        patch(spawn, "_CATALOG_CACHE", None)

    def write_settings(self, data):
        settings_service.SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        settings_service.SETTINGS_FILE.write_text(json.dumps(data), encoding="utf-8")

    def make_zip(self, name, members):
        path = self.root / name
        with zipfile.ZipFile(path, "w") as zf:
            for arc, data in members.items():
                zf.writestr(arc, data)
        return path


class ImportSafetyTests(IsolatedStudioTestCase):
    """Audit 1: import must not overwrite/switch/partially apply."""

    def test_create_new_existing_project_aborts_without_overwrite(self):
        project_service.create_project(
            {"project_id": "mymod", "title": "Original", "switch_to": False})
        keep = self.root / "projects/mymod/gamedata/keep.txt"
        keep.parent.mkdir(parents=True, exist_ok=True)
        keep.write_text("precious", encoding="utf-8")
        self.write_settings({"active_project": "default"})
        mod_zip = self.make_zip("mymod.zip", {"gamedata/keep.txt": "OVERWRITTEN"})
        res = settings_service.import_mod_into_project(
            {"mod_path": str(mod_zip), "create_new_project": True})
        self.assertFalse(res["ok"], res)
        self.assertEqual(keep.read_text(encoding="utf-8"), "precious")
        manifest = json.loads(
            (self.root / "projects/mymod/project.anomaly").read_text(encoding="utf-8"))
        self.assertEqual(manifest["title"], "Original")
        self.assertEqual(settings_service.load_settings()["active_project"],
                         "default")

    def test_unsupported_format_creates_no_project(self):
        bad = self.root / "notamod.txt"
        bad.write_text("hello", encoding="utf-8")
        res = settings_service.import_mod_into_project(
            {"mod_path": str(bad), "create_new_project": True})
        self.assertFalse(res["ok"])
        self.assertFalse((self.root / "projects/notamod").exists())

    def test_corrupt_zip_creates_no_project_and_no_switch(self):
        self.write_settings({"active_project": "default"})
        bad = self.root / "broken.zip"
        bad.write_bytes(b"this is not a zip at all")
        res = settings_service.import_mod_into_project(
            {"mod_path": str(bad), "create_new_project": True})
        self.assertFalse(res["ok"])
        self.assertFalse((self.root / "projects/broken").exists())
        self.assertEqual(settings_service.load_settings()["active_project"],
                         "default")

    def test_successful_create_new_does_not_switch_active_project(self):
        self.write_settings({"active_project": "default"})
        mod_zip = self.make_zip(
            "freshmod.zip", {"gamedata/configs/a.ltx": "[a]"})
        res = settings_service.import_mod_into_project(
            {"mod_path": str(mod_zip), "create_new_project": True})
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["project_id"], "freshmod")
        self.assertTrue(
            (self.root / "projects/freshmod/gamedata/configs/a.ltx").is_file())
        self.assertEqual(settings_service.load_settings()["active_project"],
                         "default")

    def test_budget_abort_leaves_existing_project_untouched(self):
        keep = self.root / "projects/alpha/gamedata/a.txt"
        keep.parent.mkdir(parents=True, exist_ok=True)
        keep.write_text("original", encoding="utf-8")
        mod_zip = self.make_zip("big.zip", {
            "gamedata/a.txt": "x" * 500,
            "gamedata/b.txt": "y" * 500,
        })
        self.patch(settings_service, "MAX_IMPORT_BYTES", 600)
        res = settings_service.import_mod_into_project(
            {"mod_path": str(mod_zip), "project_id": "alpha"})
        self.assertFalse(res["ok"], res)
        self.assertEqual(keep.read_text(encoding="utf-8"), "original")
        self.assertFalse((self.root / "projects/alpha/gamedata/b.txt").exists())
        # No staging leftovers.
        self.assertEqual(
            [p.name for p in (self.root / "projects").iterdir()
             if p.name.startswith(".import-staging")], [])

    def test_budget_abort_rolls_back_created_project(self):
        mod_zip = self.make_zip("toobig.zip", {"gamedata/a.txt": "x" * 500})
        self.patch(settings_service, "MAX_IMPORT_BYTES", 100)
        res = settings_service.import_mod_into_project(
            {"mod_path": str(mod_zip), "create_new_project": True})
        self.assertFalse(res["ok"], res)
        self.assertFalse((self.root / "projects/toobig").exists())

    def test_commit_failure_rolls_back_overwritten_and_added(self):
        gd = self.root / "projects/alpha/gamedata"
        gd.mkdir(parents=True)
        (gd / "a.txt").write_text("original-a", encoding="utf-8")
        mod_dir = self.root / "modfolder"
        (mod_dir / "gamedata").mkdir(parents=True)
        (mod_dir / "gamedata/a.txt").write_text("new-a", encoding="utf-8")
        (mod_dir / "gamedata/b.txt").write_text("new-b", encoding="utf-8")
        real_copy = settings_service.atomic_copy_file

        def flaky_copy(src, dst, **kwargs):
            if Path(dst).name == "b.txt":
                raise OSError("simulated commit failure")
            return real_copy(src, dst, **kwargs)

        self.patch(settings_service, "atomic_copy_file", flaky_copy)
        res = settings_service.import_mod_into_project(
            {"mod_path": str(mod_dir), "project_id": "alpha"})
        self.assertFalse(res["ok"], res)
        self.assertEqual((gd / "a.txt").read_text(encoding="utf-8"), "original-a")
        self.assertFalse((gd / "b.txt").exists())


class CorruptAutosaveSwitchTests(IsolatedStudioTestCase):
    """Audit 2: corrupt state_latest.json survives a project switch."""

    def test_switch_quarantines_corrupt_state_and_warns(self):
        project_service.create_project(
            {"project_id": "alpha", "switch_to": False})
        project_service.create_project(
            {"project_id": "beta", "switch_to": True})
        state = self.root / "projects/alpha/autosave/state_latest.json"
        state.write_text("{corrupt json!!", encoding="utf-8")
        res = project_service.switch_project({"project_id": "alpha"})
        self.assertTrue(res["ok"], res)
        self.assertTrue(res.get("warnings"), res)
        backups = list(state.parent.glob("state_latest.json.corrupt-*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(encoding="utf-8"), "{corrupt json!!")
        # New state file is valid JSON again.
        json.loads(state.read_text(encoding="utf-8"))

    def test_load_autosave_apply_quarantines_corrupt(self):
        state = self.root / "projects/gamma/autosave/state_latest.json"
        state.parent.mkdir(parents=True)
        state.write_text("[1, 2, 3]", encoding="utf-8")  # not an object
        v010.load_autosave_state("gamma", apply_to_current=True)
        backups = list(state.parent.glob("state_latest.json.corrupt-*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(encoding="utf-8"), "[1, 2, 3]")


class QuestZipExportTests(IsolatedStudioTestCase):
    """Audit 3a: zip export errors never replace a good export."""

    def _good_export(self):
        quest.save_quest_and_text({
            "quest_id": "q1", "compiled_ltx": "[q1]\ntitle = st_q1\n",
            "strings_en": {"st_q1": "Hello"}})
        res = quest.build_moddb_addon_zip(
            {"mod_name": "TestMod", "version": "1.0.0"})
        self.assertTrue(res["ok"], res)
        return Path(res["zip_path"])

    def test_invalid_single_quest_id_keeps_previous_zip(self):
        zip_path = self._good_export()
        before = zip_path.read_bytes()
        res = quest.build_moddb_addon_zip({
            "mod_name": "TestMod", "version": "1.0.0",
            "single_quest_id": "bad]id", "single_quest_node": {}})
        self.assertFalse(res["ok"], res)
        self.assertEqual(zip_path.read_bytes(), before)

    def test_corrupt_overrides_abort_and_keep_previous_zip(self):
        zip_path = self._good_export()
        before = zip_path.read_bytes()
        (quest.INDEX_DIR / "quests_custom_overrides.json").write_text(
            "{corrupt", encoding="utf-8")
        res = quest.build_moddb_addon_zip(
            {"mod_name": "TestMod", "version": "1.0.0"})
        self.assertFalse(res["ok"], res)
        self.assertIn("corrupt", res["error"])
        self.assertEqual(zip_path.read_bytes(), before)

    def test_empty_export_warns_honestly(self):
        res = quest.build_moddb_addon_zip(
            {"mod_name": "EmptyMod", "version": "1.0.0"})
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["quest_blocks_included"], 0)
        self.assertTrue(any("No quest LTX" in w for w in res["warnings"]))


class QuestSaveMergeTests(IsolatedStudioTestCase):
    """Audit 3b: merge, empty-string deletion, cache ordering."""

    def _overrides(self):
        return json.loads(
            (quest.INDEX_DIR / "quests_custom_overrides.json").read_text(encoding="utf-8"))

    def test_second_save_merges_and_keeps_compiled_ltx(self):
        quest.save_quest_and_text({
            "quest_id": "q1", "compiled_ltx": "[q1]\n",
            "strings_en": {"st_q1": "Hello"}})
        quest.save_quest_and_text({
            "task_id": "q1", "title_id": "st_q1", "title_text": "Hello v2"})
        entry = self._overrides()["tasks"]["q1"]
        self.assertEqual(entry["compiled_ltx"], "[q1]\n")
        self.assertEqual(entry["title_text"], "Hello v2")

    def test_empty_strings_delete_task_field_and_string(self):
        quest.STRING_CACHE["eng"]["st_q1"] = "Hello"
        quest.save_quest_and_text({
            "quest_id": "q1", "compiled_ltx": "[q1]\n",
            "strings_en": {"st_q1": "Hello"}, "strings_ru": {"st_q1": "Privet"}})
        res = quest.save_quest_and_text({
            "quest_id": "q1", "compiled_ltx": "",
            "strings_en": {"st_q1": ""}, "strings_ru": {"st_q1": ""}})
        self.assertTrue(res["ok"], res)
        ov = self._overrides()
        self.assertNotIn("compiled_ltx", ov["tasks"]["q1"])
        self.assertNotIn("st_q1", ov["strings"])
        self.assertEqual(res["deleted_string_ids"], ["st_q1"])
        self.assertNotIn("st_q1", quest.STRING_CACHE["eng"])

    def test_tasks_cache_invalidated_on_save(self):
        quest.TASKS_CACHE = {"campaigns": {}, "tasks": {}}
        quest.save_quest_and_text({
            "quest_id": "q1", "compiled_ltx": "[q1]\n"})
        self.assertIsNone(quest.TASKS_CACHE)

    def test_cache_not_updated_and_no_partial_write_when_disk_write_fails(self):
        first = quest.save_quest_and_text(
            {"quest_id": "q1", "strings_en": {"st_q1": "Old"}})
        self.assertTrue(first["ok"], first)
        before_json = (quest.INDEX_DIR / "quests_custom_overrides.json").read_bytes()
        xml_path = (project_service.PROJECTS_DIR / "default" / "gamedata" / "configs"
                    / "text" / "eng" / "st_anomaly_studio_custom.xml")
        before_xml = xml_path.read_bytes()
        # Simulate a loaded string cache, then fail the JSON write.
        quest.STRING_CACHE["eng"]["st_q1"] = "Old"
        with mock.patch.object(quest, "atomic_write_text",
                               side_effect=OSError("disk full")):
            res = quest.save_quest_and_text({
                "quest_id": "q1",
                "strings_en": {"st_q1": "New"}})
        self.assertFalse(res["ok"], res)
        self.assertEqual(res.get("code"), "STRING_TABLE_WRITE_FAILED")
        # The cache is only updated after both disk writes succeed.
        self.assertEqual(quest.STRING_CACHE["eng"]["st_q1"], "Old")
        # The override JSON and the XML must be byte-identical: no
        # half-written save when the JSON write fails.
        self.assertEqual((quest.INDEX_DIR / "quests_custom_overrides.json").read_bytes(),
                         before_json)
        self.assertEqual(xml_path.read_bytes(), before_xml)


class PlacementAutosaveTests(IsolatedStudioTestCase):
    """Audit 4: validate-then-mutate placement + autosave rules."""

    def _place(self, **kw):
        body = {"op": "place", "section": "stalker_sim_ecolog",
                "x": 1.0, "y": 2.0, "z": 3.0}
        body.update(kw)
        return v010.handle_placement_action(body)

    def test_move_with_bad_y_does_not_half_move_or_consume_undo(self):
        placed = self._place()
        self.assertTrue(placed["ok"], placed)
        v010.UNDO_STACK.clear()
        res = v010.handle_placement_action({
            "op": "move", "id": placed["object"]["id"],
            "x": 99.0, "y": "not-a-number", "level": "l02_garbage"})
        self.assertFalse(res["ok"], res)
        obj = v010.CURRENT_STATE["placed_objects"][0]
        self.assertEqual((obj["x"], obj["y"]), (1.0, 2.0))
        self.assertEqual(v010.UNDO_STACK, [])
        self.assertEqual(v010.CURRENT_STATE["active_level"], "l01_escape")

    def test_invalid_op_does_not_mutate_active_level(self):
        res = v010.handle_placement_action(
            {"op": "explode", "level": "l02_garbage"})
        self.assertFalse(res["ok"])
        self.assertEqual(v010.CURRENT_STATE["active_level"], "l01_escape")

    def test_place_type_errors_are_errors_not_exceptions(self):
        for body in ({"op": "place", "x": "bad"},
                     {"op": "place", "section": 123},
                     {"op": "place", "x": float("inf")},
                     {"op": "move", "id": 42, "x": 1},
                     "not-a-dict"):
            res = v010.handle_placement_action(body)
            self.assertFalse(res["ok"], body)
        self.assertEqual(v010.CURRENT_STATE["placed_objects"], [])
        self.assertEqual(v010.UNDO_STACK, [])

    def test_object_ids_never_collide(self):
        ids = []
        for _ in range(5):
            ids.append(self._place()["object"]["id"])
        v010.handle_placement_action({"op": "delete", "id": ids[-1]})
        ids.append(self._place()["object"]["id"])
        self.assertEqual(len(set(ids)), len(ids))

    def test_autosave_without_change_consumes_no_undo(self):
        v010.CURRENT_STATE["placed_objects"] = [placed_obj("o1")]
        res = v010.save_autosave_payload(
            {"placed_objects": [placed_obj("o1")], "active_level": "l01_escape"})
        self.assertTrue(res["ok"], res)
        self.assertFalse(res["changed"])
        self.assertEqual(v010.UNDO_STACK, [])
        res = v010.save_autosave_payload(
            {"placed_objects": [placed_obj("o2")]})
        self.assertTrue(res["changed"])
        self.assertEqual(len(v010.UNDO_STACK), 1)

    def test_autosave_project_mismatch_rejected(self):
        res = v010.save_autosave_payload(
            {"project": "someone_else", "placed_objects": [{"id": "x"}]})
        self.assertFalse(res["ok"], res)
        self.assertEqual(res["code"], "AUTOSAVE_PROJECT_MISMATCH")
        self.assertEqual(v010.CURRENT_STATE["placed_objects"], [])

    def test_undo_restores_in_place(self):
        ref = v010.CURRENT_STATE
        self._place()
        self.assertEqual(len(ref["placed_objects"]), 1)
        res = v010.perform_undo()
        self.assertTrue(res["ok"], res)
        self.assertIs(v010.CURRENT_STATE, ref)
        self.assertEqual(ref["placed_objects"], [])


class SpawnCatalogCacheTests(IsolatedStudioTestCase):
    """Audit 5: empty catalog is an error and is never cached."""

    def _make_game_data(self, sections=("medkit",)):
        cfg = spawn.CONFIGS_DIR / "items" / "items"
        cfg.mkdir(parents=True, exist_ok=True)
        (spawn.MESHES_DIR / "items").mkdir(parents=True, exist_ok=True)
        (spawn.MESHES_DIR / "items" / "medkit.ogf").write_bytes(b"x")
        body = "".join(
            f"[{s}]\nvisual = items\\medkit\nkind = i_medical\n"
            for s in sections)
        (cfg / "items_medical.ltx").write_text(body, encoding="utf-8")

    def test_empty_catalog_not_cached_and_not_verified(self):
        res = spawn.get_verified_spawn_catalog()
        self.assertFalse(res["ok"], res)
        self.assertFalse(res["all_meshes_verified"])
        self.assertIn("error", res)
        self.assertIsNone(spawn._CATALOG_CACHE)
        self.assertFalse(spawn.CATALOG_JSON_PATH.exists())
        # Once game data appears, the very next call rebuilds.
        self._make_game_data()
        res = spawn.get_verified_spawn_catalog()
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["counts"]["total"], 1)

    def test_stale_disk_cache_without_signature_is_ignored(self):
        spawn.CATALOG_JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
        spawn.CATALOG_JSON_PATH.write_text(json.dumps({
            "stalker_sections": [], "mutant_sections": [],
            "quest_and_loot_items": [], "all_meshes_verified": True,
            "counts": {"total": 0}}), encoding="utf-8")
        self._make_game_data()
        res = spawn.get_verified_spawn_catalog()
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["counts"]["total"], 1)

    def test_signature_change_and_force_rebuild(self):
        self._make_game_data(("medkit",))
        self.assertEqual(
            spawn.get_verified_spawn_catalog()["counts"]["total"], 1)
        self._make_game_data(("medkit", "bandage"))
        # Source signature changed -> rebuilt without manual invalidation.
        self.assertEqual(
            spawn.get_verified_spawn_catalog()["counts"]["total"], 2)
        res = spawn.invalidate_spawn_catalog_cache(remove_disk_cache=True)
        self.assertTrue(res["ok"])
        self.assertIsNone(spawn._CATALOG_CACHE)
        self.assertFalse(spawn.CATALOG_JSON_PATH.exists())
        res = spawn.get_verified_spawn_catalog(force_rebuild=True)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["counts"]["total"], 2)


class ExportGateTests(IsolatedStudioTestCase):
    """Audit 6: quest-graph gate + honest deploy errors."""

    def test_invalid_condlist_blocks_export_until_force(self):
        v010.CURRENT_STATE["quest_edits"] = {
            "q1": {"title_text": "T", "on_complete": "%=reward_money(100)"}}
        res = v010.export_project_to_db0({"mod_name": "GateMod"})
        self.assertFalse(res["ok"], res)
        self.assertEqual(res["code"], "EXPORT_VALIDATION_FAILED")
        self.assertFalse((self.root / "exports").exists()
                         and list((self.root / "exports").glob("*.db0")))
        res = v010.export_project_to_db0(
            {"mod_name": "GateMod", "force": True})
        self.assertTrue(res["ok"], res)
        self.assertTrue(res["validation"]["error_count"] >= 1)

    def test_self_loop_quest_blocks_export(self):
        v010.CURRENT_STATE["quest_edits"] = {
            "q1": {"on_complete": "%=give_task(q1)%"}}
        res = v010.export_project_to_db0({"mod_name": "LoopMod"})
        self.assertFalse(res["ok"], res)
        self.assertEqual(res["code"], "EXPORT_VALIDATION_FAILED")

    def test_valid_export_runs_and_warns_about_skipped_ids(self):
        v010.CURRENT_STATE["quest_edits"] = {
            "bad]id": {"title_text": "x"},
            "good_quest": {"title_text": "Hi",
                           "on_complete": "%=give_task(vanilla_quest)%"}}
        res = v010.export_project_to_db0({"mod_name": "OkMod"})
        self.assertTrue(res["ok"], res)
        self.assertTrue(any(w["code"] == "INVALID_QUEST_ID"
                            for w in res["validation_warnings"]))

    def test_deploy_without_valid_path_is_not_silent_ok(self):
        self.write_settings({"active_project": "default",
                             "anomaly_path": "", "mo2_path": ""})
        for target in ("anomaly_mods", "mo2_mod", "both", "nonsense"):
            res = v010.export_project_to_db0(
                {"mod_name": "DeployMod", "deploy_target": target})
            self.assertFalse(res["ok"], (target, res))


class LuaGenerationTests(IsolatedStudioTestCase):
    """Audit 7: compact indices, unique ids, snapshot uniqueness."""

    def test_junk_entries_and_duplicate_ids(self):
        v010.CURRENT_STATE["placed_objects"] = [
            {"id": "dup", "name": "A", "section": "s", "level": "l01_escape",
             "x": 1, "y": 2, "z": 3},
            "junk-entry",
            {"id": "dup", "name": "B", "section": "s", "level": "l01_escape",
             "x": 4, "y": 5, "z": 6},
            None,
            {"name": "C", "section": "s", "level": "l01_escape"},
        ]
        res = project_service.generate_lua_spawn_script(
            "default", write_to_disk=False)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["entity_count"], 3)
        lua = res["lua_code"]
        self.assertIn("[1] =", lua)
        self.assertIn("[2] =", lua)
        self.assertIn("[3] =", lua)
        self.assertNotIn("[4] =", lua)
        self.assertIn('id = "dup"', lua)
        self.assertIn('id = "dup__2"', lua)
        self.assertIn("Total Placed 3D Entities: 3", lua)
        self.assertTrue(res["warnings"])

    def test_two_snapshots_same_label_do_not_collide(self):
        project_service.create_project(
            {"project_id": "beta", "switch_to": True})
        names = set()
        for _ in range(3):
            res = project_service.save_project_and_snapshot({
                "project_id": "beta", "create_snapshot": True,
                "snapshot_label": "snap"})
            self.assertTrue(res["ok"], res)
            names.add(res["snapshot_created"])
        self.assertEqual(len(names), 3)
        snap_dir = self.root / "projects/beta/snapshots"
        self.assertEqual(len(list(snap_dir.glob("*.json"))), 3)


if __name__ == "__main__":
    unittest.main()

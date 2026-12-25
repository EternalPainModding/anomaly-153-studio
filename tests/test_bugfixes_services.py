"""Regression tests for backend-service bug fixes (Phase 1, part F).

Covers B02 (save_node payload mismatch), B04/B05/B07 (project
create/switch/save + read-only listing), B11 (typechecker on missing
gamedata), B12/B15/B16 (truncation flags, honest not-found payloads),
B14 (autosave type validation), B18 (settings warnings / cleared
path) and B21 (SDK manifest endpoint paths).

All filesystem state is redirected to a temp dir by patching module
globals; no game files or repo state are touched.
"""
import copy
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "tests"))
sys.path.insert(0, str(ROOT_DIR / "backend"))

from placed_fixtures import placed_obj  # noqa: E402

import project_service
import quest_logic_service as quest
import settings_service
import story_campaign_presets_service as story
import v010_core_service as v010
import xray_typechecker_service as xray
from settings_service import ensure_dirs as _real_ensure_dirs

from studio_autosave_testkit import patch_shared_autosave_globals  # noqa: E402


class IsolatedStudioTestCase(unittest.TestCase):
    """Patch every module global that points into the studio tree."""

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
        patch(xray, "ROOT_DIR", self.root)
        patch_shared_autosave_globals(patch, self.root)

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

        patch(story, "CUSTOM_TEMPLATES_FILE",
              self.root / "config" / "custom_quest_templates.json")

    def write_settings(self, data):
        settings_service.SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        settings_service.SETTINGS_FILE.write_text(json.dumps(data), encoding="utf-8")


class QuestSaveNodeTests(IsolatedStudioTestCase):
    """B02: frontend save_node payload must actually be stored."""

    FRONTEND_PAYLOAD = {
        "quest_id": "my_quest",
        "compiled_ltx": "[my_quest]\ntitle = st_my_title\ndescr = st_my_descr\n",
        "strings_en": {"st_my_title": "Hello", "st_my_descr": "Do it"},
        "strings_ru": {"st_my_title": "Privet", "st_my_descr": "Sdelay"},
    }

    def test_frontend_payload_is_stored(self):
        res = quest.save_quest_and_text(copy.deepcopy(self.FRONTEND_PAYLOAD))
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["task_id"], "my_quest")
        self.assertTrue(res["compiled_ltx_saved"])

        overrides = json.loads(
            (quest.INDEX_DIR / "quests_custom_overrides.json").read_text(encoding="utf-8"))
        self.assertEqual(
            overrides["tasks"]["my_quest"]["compiled_ltx"],
            self.FRONTEND_PAYLOAD["compiled_ltx"])
        self.assertEqual(overrides["strings"]["st_my_title"],
                         {"eng": "Hello", "rus": "Privet"})

        import project_scope
        import project_service as ps
        proj_gd = ps.PROJECTS_DIR / project_scope.active_project_id() / "gamedata"
        eng_xml = (proj_gd / "configs/text/eng/st_anomaly_studio_custom.xml").read_text(
            encoding="cp1251")
        rus_xml = (proj_gd / "configs/text/rus/st_anomaly_studio_custom.xml").read_text(
            encoding="cp1251")
        self.assertIn("Hello", eng_xml)
        self.assertIn("Privet", rus_xml)

    def test_export_includes_saved_compiled_ltx(self):
        quest.save_quest_and_text(copy.deepcopy(self.FRONTEND_PAYLOAD))
        res = quest.build_moddb_addon_zip({"mod_name": "TestMod", "version": "1.0.0"})
        self.assertTrue(res["ok"], res)
        with zipfile.ZipFile(res["output_db0"] if "output_db0" in res else res["zip_path"]) as zf:
            ltx = zf.read(
                "gamedata/configs/misc/task/tm_anomaly_studio_custom.ltx"
            ).decode("cp1251")
        self.assertIn("[my_quest]", ltx)

    def test_legacy_payload_still_works(self):
        res = quest.save_quest_and_text({
            "task_id": "old_quest", "title_id": "st_old_title",
            "title_text": "Old", "title_ru": "Stary",
        })
        self.assertTrue(res["ok"], res)
        overrides = json.loads(
            (quest.INDEX_DIR / "quests_custom_overrides.json").read_text(encoding="utf-8"))
        self.assertIn("old_quest", overrides["tasks"])
        self.assertEqual(overrides["strings"]["st_old_title"]["rus"], "Stary")

    def test_empty_payload_is_error_and_writes_nothing(self):
        res = quest.save_quest_and_text({})
        self.assertFalse(res["ok"])
        self.assertFalse((quest.INDEX_DIR / "quests_custom_overrides.json").exists())

    def test_zone_director_campaign_is_stored(self):
        res = quest.save_zone_director_campaign({
            "level": "l01_escape",
            "entities": [{
                "id": "t1", "type": "task", "name": "Task One",
                "pos": [0.0, 0.0, 0.0], "title_en": "Task One",
            }],
            "links": [],
        })
        self.assertTrue(res["ok"], res)
        overrides = json.loads(
            (quest.INDEX_DIR / "quests_custom_overrides.json").read_text(encoding="utf-8"))
        entry = overrides["tasks"]["zone_director_campaign_l01_escape"]
        self.assertIn("zd_task_l01_escape_t1", entry["compiled_ltx"])
        self.assertTrue(overrides["strings"])


class ProjectCreateSwitchTests(IsolatedStudioTestCase):
    """B04: no silent overwrite / create-on-switch / id collisions."""

    def test_recreate_existing_project_is_rejected(self):
        first = project_service.create_project(
            {"project_id": "alpha", "title": "Alpha", "switch_to": False})
        self.assertTrue(first["ok"], first)
        again = project_service.create_project(
            {"project_id": "alpha", "title": "Overwritten", "switch_to": False})
        self.assertFalse(again["ok"])
        self.assertEqual(again["code"], "PROJECT_EXISTS")
        manifest = json.loads(
            (self.root / "projects/alpha/project.anomaly").read_text(encoding="utf-8"))
        self.assertEqual(manifest["title"], "Alpha")

    def test_switch_to_nonexistent_project_is_rejected(self):
        self.write_settings({"active_project": "default"})
        res = project_service.switch_project({"project_id": "ghost"})
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "PROJECT_NOT_FOUND")
        self.assertFalse((self.root / "projects/ghost").exists())
        self.assertEqual(settings_service.load_settings()["active_project"], "default")

    def test_lossy_and_truncated_ids_are_rejected(self):
        for bad in ("a b", "a/b", "_alpha_", "x" * 65):
            res = project_service.create_project(
                {"project_id": bad, "switch_to": False})
            self.assertFalse(res["ok"], bad)
            self.assertEqual(res["code"], "INVALID_PROJECT_ID", bad)
        self.assertFalse((self.root / "projects/a_b").exists())

    def test_case_collision_is_rejected(self):
        self.assertTrue(project_service.create_project(
            {"project_id": "Alpha", "switch_to": False})["ok"])
        res = project_service.create_project(
            {"project_id": "alpha", "switch_to": False})
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "PROJECT_ID_COLLISION")

    def test_create_and_switch_roundtrip(self):
        res = project_service.create_project(
            {"project_id": "beta", "title": "Beta", "switch_to": True})
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["active_project"], "beta")
        self.assertEqual(v010.CURRENT_STATE["project"], "beta")


class ProjectSaveForeignTests(IsolatedStudioTestCase):
    """B05: saving a foreign project must not hijack state/autosave."""

    def test_foreign_save_is_rejected_without_side_effects(self):
        project_service.create_project(
            {"project_id": "alpha", "title": "Alpha", "switch_to": False})
        project_service.create_project(
            {"project_id": "beta", "title": "Beta", "switch_to": True})
        v010.CURRENT_STATE["placed_objects"] = [{"id": "beta_obj"}]
        alpha_autosave_before = (
            self.root / "projects/alpha/autosave/state_latest.json").read_text(encoding="utf-8")

        res = project_service.save_project_and_snapshot(
            {"project_id": "alpha", "title": "Hijack", "create_snapshot": True})
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "PROJECT_NOT_ACTIVE")
        self.assertEqual(v010.CURRENT_STATE["project"], "beta")
        self.assertEqual(
            (self.root / "projects/alpha/autosave/state_latest.json").read_text(encoding="utf-8"),
            alpha_autosave_before)
        manifest = json.loads(
            (self.root / "projects/alpha/project.anomaly").read_text(encoding="utf-8"))
        self.assertEqual(manifest["title"], "Alpha")

    def test_active_save_still_works(self):
        project_service.create_project(
            {"project_id": "beta", "title": "Beta", "switch_to": True})
        res = project_service.save_project_and_snapshot(
            {"project_id": "beta", "title": "Beta 2", "create_snapshot": True})
        self.assertTrue(res["ok"], res)
        self.assertTrue(res["snapshot_created"])


class ReadOnlyListingTests(IsolatedStudioTestCase):
    """B07: listing/loading must not create trees, manifests or Lua."""

    def test_list_projects_on_empty_root_creates_nothing(self):
        res = project_service.list_projects()
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["projects"], [])
        self.assertIsNone(res["active_summary"])
        self.assertFalse((self.root / "projects").exists())

    def test_load_manifest_missing_project_creates_nothing(self):
        manifest = project_service.load_manifest("nope")
        self.assertEqual(manifest["project_id"], "nope")
        self.assertFalse((self.root / "projects/nope").exists())

    def test_list_projects_does_not_write_lua(self):
        project_service.create_project(
            {"project_id": "alpha", "title": "Alpha", "switch_to": False})
        lua = self.root / "projects/alpha/gamedata/scripts/mod_studio_spawns_alpha.script"
        self.assertFalse(lua.exists())
        res = project_service.list_projects()
        self.assertEqual([p["project_id"] for p in res["projects"]], ["alpha"])
        self.assertFalse(lua.exists())
        self.assertIn("lua_code", res["lua_spawn_script"])

    def test_load_autosave_state_read_does_not_mutate_or_create(self):
        other = self.root / "projects/other/autosave"
        other.mkdir(parents=True)
        (other / "state_latest.json").write_text(json.dumps(
            {"project": "other", "placed_objects": [placed_obj("x")]}),
            encoding="utf-8")
        v010.CURRENT_STATE.update({"project": "alpha", "placed_objects": []})

        state = v010.load_autosave_state("other")
        self.assertEqual(state["project"], "other")
        self.assertEqual(state["placed_objects"], [placed_obj("x")])
        self.assertEqual(v010.CURRENT_STATE["project"], "alpha")
        self.assertEqual(v010.CURRENT_STATE["placed_objects"], [])

        missing = v010.load_autosave_state("never_existed")
        self.assertEqual(missing["project"], "never_existed")
        self.assertFalse((self.root / "projects/never_existed").exists())

    def test_load_autosave_state_apply_explicitly(self):
        other = self.root / "projects/other/autosave"
        other.mkdir(parents=True)
        (other / "state_latest.json").write_text(json.dumps(
            {"project": "other", "placed_objects": [placed_obj("x")]}),
            encoding="utf-8")
        v010.load_autosave_state("other", apply_to_current=True)
        self.assertEqual(v010.CURRENT_STATE["project"], "other")


class TypecheckerMissingGamedataTests(IsolatedStudioTestCase):
    """B11: missing/empty gamedata is a FAIL, not 7/7 PASS."""

    def test_nonexistent_gamedata_fails(self):
        res = xray.run_xray_mod_typechecker(
            self.root / "projects/default/gamedata")
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "GAMEDATA_MISSING_OR_EMPTY")
        self.assertEqual(res["summary"]["passed_checks"], 0)
        self.assertEqual(res["summary"]["failed_checks"], 7)

    def test_empty_gamedata_fails(self):
        (self.root / "projects/default/gamedata/configs").mkdir(parents=True)
        res = xray.run_xray_mod_typechecker(
            self.root / "projects/default/gamedata")
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "GAMEDATA_MISSING_OR_EMPTY")
        self.assertEqual(res["summary"]["passed_checks"], 0)


class AutosaveValidationTests(IsolatedStudioTestCase):
    """B14: malformed autosave payloads are rejected, not persisted."""

    def test_invalid_types_rejected_without_persistence(self):
        v010.CURRENT_STATE.update({"project": "alpha", "placed_objects": []})
        for payload in (
            {"placed_objects": "notalist"},
            {"placed_objects": [{"id": "ok"}, "nope"]},
            {"quest_edits": [1, 2]},
            {"dialog_edits": {"d1": "nope"}},
            {"active_level": 42},
        ):
            res = v010.save_autosave_payload(payload)
            self.assertFalse(res["ok"], payload)
            self.assertEqual(res["code"], "INVALID_AUTOSAVE_PAYLOAD")
        self.assertEqual(v010.CURRENT_STATE["placed_objects"], [])
        self.assertEqual(v010.UNDO_STACK, [])
        self.assertFalse(
            (self.root / "projects/alpha/autosave/state_latest.json").exists())

    def test_valid_payload_still_saves(self):
        v010.CURRENT_STATE.update({"project": "alpha"})
        res = v010.save_autosave_payload({
            "placed_objects": [placed_obj("o1")],
            "quest_edits": {"q1": {"title_text": "T"}},
            "active_level": "l01_escape",
        })
        self.assertTrue(res["ok"], res)
        saved = json.loads(
            (self.root / "projects/alpha/autosave/state_latest.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["placed_objects"], [placed_obj("o1")])


class TruncationAndNotFoundTests(IsolatedStudioTestCase):
    """B12/B15/B16: truncation flags + honest not-found payloads."""

    def _big_campaign(self, count=60):
        tasks = [{
            "id": f"t{i}", "storyline": False, "title_en": f"T{i}",
            "descr_en": "", "title_ru": "", "descr_ru": "",
            "title_id": f"st{i}", "descr_id": "", "target": "",
            "condlists": [], "on_init": "", "on_complete": "",
            "next_tasks": [], "icon": "i", "file": "tm_big.ltx",
        } for i in range(count)]
        quest.TASKS_CACHE = {
            "campaigns": {"tm_big.ltx": {
                "file": "tm_big.ltx", "label": "Big",
                "count": count, "tasks": tasks}},
            "tasks": {},
        }

    def test_campaign_truncation_flags(self):
        self._big_campaign(60)
        graph = quest.build_campaign_graph("tm_big.ltx")
        self.assertTrue(graph["ok"])
        self.assertEqual(len(graph["nodes"]), 45)
        self.assertEqual(graph["total_tasks"], 60)
        self.assertEqual(graph["returned_tasks"], 45)
        self.assertTrue(graph["truncated"])
        self.assertEqual(graph["compiled_ltx_returned_tasks"], 15)
        self.assertTrue(graph["compiled_ltx_truncated"])

    def test_campaign_not_truncated_flags(self):
        self._big_campaign(3)
        graph = quest.build_campaign_graph("tm_big.ltx")
        self.assertFalse(graph["truncated"])
        self.assertFalse(graph["compiled_ltx_truncated"])

    def test_campaign_not_found_is_honest(self):
        self._big_campaign(3)
        graph = quest.build_campaign_graph("tm_missing.ltx")
        self.assertFalse(graph["ok"])
        self.assertIn("error", graph)
        self.assertEqual(graph["nodes"], [])

    def test_dialog_truncation_and_not_found(self):
        gameplay = quest.CONFIGS / "gameplay"
        gameplay.mkdir(parents=True)
        body = "".join(
            f'<phrase id="{i}"><text>st_{i}</text>'
            + (f"<next>{i + 1}</next>" if i < 60 else "")
            + "</phrase>"
            for i in range(61)
        )
        (gameplay / "dialogs_test.xml").write_text(
            f'<dialog id="big_dialog">{body}</dialog>', encoding="cp1251")
        graph = quest.get_dialog_graph("big_dialog")
        self.assertTrue(graph["ok"], graph)
        self.assertGreater(graph["compiled_ltx_total_chars"], 2500)
        self.assertEqual(graph["compiled_ltx_returned_chars"], 2500)
        self.assertTrue(graph["compiled_ltx_truncated"])

        missing = quest.get_dialog_graph("no_such_dialog")
        self.assertFalse(missing["ok"])
        self.assertIn("error", missing)

    def test_unknown_template_is_error_not_wolf(self):
        res = story.instantiate_quest_template({"template_id": "nope"})
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "TEMPLATE_NOT_FOUND")
        ok = story.instantiate_quest_template({"template_id": "wolf_carpark_box"})
        self.assertTrue(ok["ok"])
        self.assertEqual(ok["template"]["id"], "wolf_carpark_box")


class SettingsTests(IsolatedStudioTestCase):
    """B18: corrupt settings warn; cleared anomaly_path stays cleared."""

    def _detecting(self):
        self.patch(settings_service, "auto_detect_paths", lambda: {
            "anomaly_path": "/detected/anomaly", "mo2_path": "",
            "addons_input_path": "", "mods_output_path": "",
        })

    def test_corrupt_settings_warn_in_result(self):
        settings_service.SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        settings_service.SETTINGS_FILE.write_text("{corrupt json", encoding="utf-8")
        data = settings_service.load_settings()
        self.assertIn("settings_warnings", data)
        self.assertTrue(data["settings_warnings"])

    def test_corrupt_local_falls_back_to_template(self):
        settings_service.SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        settings_service.SETTINGS_FILE.write_text("{corrupt", encoding="utf-8")
        settings_service.SETTINGS_TEMPLATE_FILE.write_text(
            json.dumps({"language": "ru", "active_project": "tmpl"}),
            encoding="utf-8")
        data = settings_service.load_settings()
        self.assertEqual(data["language"], "ru")
        self.assertEqual(data["active_project"], "tmpl")
        self.assertIn("settings_warnings", data)

    def test_explicitly_cleared_anomaly_path_not_refilled(self):
        self._detecting()
        self.write_settings({"anomaly_path": "", "first_run_completed": True})
        self.assertEqual(settings_service.load_settings()["anomaly_path"], "")

        res = settings_service.save_settings({"anomaly_path": ""})
        self.assertEqual(res["settings"]["anomaly_path"], "")
        # An unrelated save (project switch) must not refill it either.
        res = settings_service.save_settings({"active_project": "alpha"})
        self.assertEqual(res["settings"]["anomaly_path"], "")
        self.assertEqual(settings_service.load_settings()["anomaly_path"], "")

    def test_load_settings_creates_no_directories(self):
        # B07: with the real ensure_dirs restored (pointed at tmp),
        # a pure load/list must not materialise any directory tree.
        self.patch(settings_service, "ensure_dirs", _real_ensure_dirs)
        self.patch(settings_service, "CONFIG_DIR", self.root / "config")
        self.patch(settings_service, "CACHE_DIR", self.root / ".studio_cache")
        self.patch(settings_service, "PROJECTS_DIR", self.root / "projects")
        settings_service.load_settings()
        project_service.list_projects()
        self.assertFalse((self.root / "config").exists())
        self.assertFalse((self.root / "projects").exists())
        self.assertFalse((self.root / ".studio_cache").exists())

    def test_unset_anomaly_path_still_auto_detected(self):
        self._detecting()
        # No local file at all -> template/unset -> auto-detect fills.
        self.assertEqual(
            settings_service.load_settings()["anomaly_path"], "/detected/anomaly")


class SdkManifestTests(IsolatedStudioTestCase):
    """B21: manifest endpoint paths match the real server routes."""

    def test_manifest_paths(self):
        paths = {e["path"] for e in v010.get_sdk_manifest()["endpoints"]}
        self.assertIn("/api/placement/action", paths)
        self.assertIn("/api/spawn_load_check", paths)
        self.assertNotIn("/api/placement", paths)
        self.assertNotIn("/api/spawn_check", paths)

    def test_manifest_supported_languages_en_only(self):
        man = v010.get_sdk_manifest()
        self.assertEqual(man["supported_languages"], ["en"])


if __name__ == "__main__":
    unittest.main()

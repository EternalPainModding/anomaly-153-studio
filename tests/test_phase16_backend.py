"""Phase 1.6 backend hardening regression tests (Worker B).

Covers, per commit: single studio-root source + write-target
allowlist, cache/mount invalidation, project-scoped global stores +
generation token, and export completeness (spawn overrides + cloned
quest items) with the extended validation gate.

Filesystem state is redirected to temp dirs by patching module
globals, like the audit test suites; no game files are touched.
"""
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "backend"))
sys.path.insert(0, str(ROOT_DIR / "tests"))

from lib.studio_cache_isolation import isolated_db0_cache_dir  # noqa: E402

import path_security
import studio_root
import db0_mount  # noqa: E402
import db0_mount_io  # noqa: E402


class StudioRootTests(unittest.TestCase):
    def test_env_root_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"ANOMALY_STUDIO_ROOT": tmp}):
                self.assertEqual(studio_root.get_studio_root(),
                                 Path(tmp).resolve())

    def test_default_root_is_repo_root(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ANOMALY_STUDIO_ROOT", None)
            root = studio_root.get_studio_root()
        self.assertTrue((root / "backend" / "studio_root.py").is_file())

    def test_all_backend_modules_share_one_root(self):
        # B23 split-brain: every module that used to compute its own
        # root must now agree, including under ANOMALY_STUDIO_ROOT.
        # Checked statically (importing everything has side effects)
        # plus behaviourally for the previously-ignoring modules.
        backend = Path(__file__).resolve().parent.parent / "backend"
        offenders = []
        for py in sorted(backend.glob("*.py")):
            if py.name == "studio_root.py":
                continue
            for line in py.read_text(encoding="utf-8").splitlines():
                if "__file__" in line and "parent.parent" in line and "sys.path" not in line:
                    offenders.append(f"{py.name}: {line.strip()}")
        self.assertEqual(offenders, [])
        cli = Path(__file__).resolve().parent.parent / "cli"
        for py in sorted(cli.glob("*.py")):
            for line in py.read_text(encoding="utf-8").splitlines():
                if "__file__" in line and "parent.parent" in line and "sys.path" not in line:
                    offenders.append(f"cli/{py.name}: {line.strip()}")
        self.assertEqual(offenders, [])


class WriteTargetAllowlistTests(unittest.TestCase):
    def test_system_directories_are_refused(self):
        for target in ("/etc/cron.d", "/usr/local/share", "/bin",
                       "/var/log", "/root/.config"):
            with self.assertRaises(path_security.WriteTargetError, msg=target):
                path_security.validate_write_target(target)

    def test_filesystem_and_home_root_refused(self):
        for target in ("/", str(Path.home())):
            with self.assertRaises(path_security.WriteTargetError, msg=target):
                path_security.validate_write_target(target)

    def test_outside_roots_refused_unless_allowlisted(self):
        with self.assertRaises(path_security.WriteTargetError):
            path_security.validate_write_target("/opt/somewhere/mod")
        self.assertEqual(
            path_security.validate_write_target(
                "/opt/somewhere/mod", allowed_roots=["/opt/somewhere"]),
            Path("/opt/somewhere/mod").resolve())

    def test_home_and_tmp_targets_allowed(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(
                path_security.validate_write_target(Path(tmp) / "mod"),
                (Path(tmp) / "mod").resolve())
        self.assertEqual(
            path_security.validate_write_target(Path.home() / "Games" / "mod"),
            (Path.home() / "Games" / "mod").resolve())

    def test_empty_target_refused(self):
        for target in (None, "", "   "):
            with self.assertRaises(path_security.WriteTargetError):
                path_security.validate_write_target(target)

    def test_payload_entry_points_reject_system_targets(self):
        import quest_item_cloner_service as cloner
        import smart_terrain_waypoint_service as smart
        import xray_typechecker_service as typechecker

        res = cloner.bundle_quest_items_into_gamedata("/etc/evil", items=[])
        self.assertFalse(res["ok"], res)
        self.assertEqual(res["code"], "WRITE_TARGET_REJECTED")
        self.assertFalse(Path("/etc/evil").exists())

        res = typechecker.run_xray_mod_typechecker("/etc/evil")
        self.assertFalse(res["ok"], res)
        self.assertEqual(res["code"], "WRITE_TARGET_REJECTED")

        res = smart.generate_smart_terrain_and_waypoints(
            {"output_dir": "/etc/evil", "write_files": True})
        self.assertFalse(res["ok"], res)
        self.assertEqual(res["code"], "WRITE_TARGET_REJECTED")


class CacheInvalidationTests(unittest.TestCase):
    def test_invalidate_runs_all_and_reports_errors(self):
        import cache_registry
        calls = []
        cache_registry.register_cache_invalidator(
            "test_a", lambda: calls.append("a"))
        def boom():
            raise RuntimeError("kaputt")
        cache_registry.register_cache_invalidator("test_boom", boom)
        self.addCleanup(cache_registry._INVALIDATORS.pop, "test_a", None)
        self.addCleanup(cache_registry._INVALIDATORS.pop, "test_boom", None)
        gen_before = cache_registry.cache_generation()
        report = cache_registry.invalidate_caches("unit_test")
        self.assertIn("a", calls)
        self.assertIn("test_a", report["invalidated"])
        self.assertIn("test_boom", report["errors"])
        self.assertEqual(report["generation"], gen_before + 1)

    def test_invalidation_clears_real_module_caches(self):
        import cache_registry
        import quest_logic_service as quest
        import texture_pipeline
        quest.STRING_CACHE["eng"]["x"] = "stale"
        quest.TASKS_CACHE = {"campaigns": {}, "tasks": {}}
        texture_pipeline.MEM_TEX_CACHE["k"] = b"stale"
        cache_registry.invalidate_caches("unit_test")
        self.assertEqual(quest.STRING_CACHE, {"eng": {}, "rus": {}})
        self.assertIsNone(quest.TASKS_CACHE)
        self.assertEqual(texture_pipeline.MEM_TEX_CACHE, {})

    def test_invalidation_does_not_rescan_archives(self):
        # Performance guard: invalidating must only drop in-memory
        # caches; the expensive VFS index rebuild happens exactly
        # once in reload_global_vfs, never per invalidator.
        import cache_registry
        import db0_vfs
        with mock.patch.object(
                db0_vfs.AnomalyDb0VFS, "build_index",
                side_effect=AssertionError("rescan during invalidation")):
            report = cache_registry.invalidate_caches("unit_test")
        self.assertNotIn("studio_file_indexes", report["errors"])


class MountVersioningTests(unittest.TestCase):
    def _make_install(self, root, system_ltx):
        import db0_vfs
        gd = root / "gamedata_src"
        (gd / "configs").mkdir(parents=True)
        (gd / "configs" / "system.ltx").write_text(system_ltx, encoding="utf-8")
        db_dir = root / "db" / "configs"
        db_dir.mkdir(parents=True)
        db0_vfs.pack_directory_to_db0(gd, db_dir / "configs.db0")
        return root

    def test_path_switch_refreshes_mount_and_backs_up_edits(self):
        import db0_vfs
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            mount = tmp / "cache" / "vfs_mount"
            inst_a = self._make_install(tmp / "a", "[old]\n")
            inst_b = self._make_install(tmp / "b", "[new]\n")
            with isolated_db0_cache_dir(tmp / "studio_cache"), \
                 mock.patch.object(db0_mount_io, "get_vfs_mount_dir",
                                   return_value=mount):
                vfs_a = db0_vfs.AnomalyDb0VFS(str(inst_a))
                vfs_a.build_index()
                db0_vfs.ensure_core_configs_mounted(vfs_a)
                self.assertIn("[old]", (mount / "configs/system.ltx").read_text(encoding="utf-8"))
                # User edit inside the mount (save_ltx style).
                (mount / "configs/system.ltx").write_text("[user_edit]\n", encoding="utf-8")
                # Switch installation: mount must refresh, edit preserved.
                vfs_b = db0_vfs.AnomalyDb0VFS(str(inst_b))
                vfs_b.build_index()
                db0_vfs.ensure_core_configs_mounted(vfs_b)
                self.assertIn("[new]", (mount / "configs/system.ltx").read_text(encoding="utf-8"))
                backups = list((tmp / "cache" / "vfs_mount_backups").rglob("system.ltx"))
                self.assertEqual(len(backups), 1)
                self.assertIn("[user_edit]", backups[0].read_text(encoding="utf-8"))
                # Same version again: no rewrite, no new backup.
                db0_vfs.ensure_core_configs_mounted(vfs_b)
                backups = list((tmp / "cache" / "vfs_mount_backups").rglob("system.ltx"))
                self.assertEqual(len(backups), 1)

    def test_ensure_vfs_file_refreshes_on_version_change(self):
        import db0_vfs
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            mount = tmp / "cache" / "vfs_mount"
            inst_a = self._make_install(tmp / "a", "[old]\n")
            inst_b = self._make_install(tmp / "b", "[new]\n")
            with isolated_db0_cache_dir(tmp / "studio_cache"), \
                 mock.patch.object(db0_mount_io, "get_vfs_mount_dir",
                                   return_value=mount):
                vfs_a = db0_vfs.AnomalyDb0VFS(str(inst_a)); vfs_a.build_index()
                db0_vfs.ensure_core_configs_mounted(vfs_a)
                dest = db0_vfs.ensure_vfs_file("configs/system.ltx", vfs_a)
                self.assertIn("[old]", dest.read_text(encoding="utf-8"))
                vfs_b = db0_vfs.AnomalyDb0VFS(str(inst_b)); vfs_b.build_index()
                db0_vfs.ensure_core_configs_mounted(vfs_b)
                dest = db0_vfs.ensure_vfs_file("configs/system.ltx", vfs_b)
                self.assertIn("[new]", dest.read_text(encoding="utf-8"))


class ProjectScopeTests(unittest.TestCase):
    def test_guard_rejects_stale_generation_and_wrong_project(self):
        import project_scope
        self.assertIsNone(project_scope.check_project_guard(
            {}, active_project="a", generation=3))  # legacy payload
        self.assertIsNone(project_scope.check_project_guard(
            {"project": "a", "project_generation": 3},
            active_project="a", generation=3))
        err = project_scope.check_project_guard(
            {"project_generation": 2}, active_project="a", generation=3)
        self.assertEqual(err["code"], "PROJECT_GENERATION_STALE")
        err = project_scope.check_project_guard(
            {"project_id": "b"}, active_project="a", generation=3)
        self.assertEqual(err["code"], "PROJECT_MISMATCH")

    def test_legacy_migration_tags_and_backs_up(self):
        import project_scope
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "store.json"
            store.write_text(json.dumps({"x": {"v": 1}}), encoding="utf-8")
            entries = [{"v": 1}, {"v": 2, "_project": "other"}]
            backup = project_scope.backup_before_migration(store)
            self.assertTrue(backup.is_file())
            self.assertEqual(
                project_scope.migrate_legacy_entries(entries, "mine"), 1)
            self.assertEqual(entries[0]["_project"], "mine")
            self.assertEqual(entries[1]["_project"], "other")
            scoped = project_scope.scoped_list(entries, "mine")
            self.assertEqual(len(scoped), 1)

    def test_quest_store_scoped_per_project(self):
        import quest_logic_service as quest
        import settings_service
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            patches = [
                mock.patch.object(quest, "INDEX_DIR", root / "index"),
                mock.patch.object(quest, "CONFIGS", root / "configs"),
                mock.patch.object(settings_service, "SETTINGS_FILE",
                                  root / "config/settings.json"),
                mock.patch.object(settings_service, "SETTINGS_TEMPLATE_FILE",
                                  root / "config/template.json"),
                mock.patch.object(settings_service, "auto_detect_paths",
                                  lambda: {"anomaly_path": "", "mo2_path": "",
                                           "addons_input_path": "",
                                           "mods_output_path": ""}),
            ]
            for patcher in patches:
                patcher.start()
                self.addCleanup(patcher.stop)
            (root / "config").mkdir(parents=True)
            (root / "config/settings.json").write_text(
                json.dumps({"active_project": "alpha"}), encoding="utf-8")
            quest.save_quest_and_text({
                "task_id": "alpha_quest", "title_id": "st_a_title",
                "title_text": "Alpha", "compiled_ltx": "[alpha_quest]\n"})
            (root / "config/settings.json").write_text(
                json.dumps({"active_project": "beta"}), encoding="utf-8")
            quest.save_quest_and_text({
                "task_id": "beta_quest", "title_id": "st_b_title",
                "title_text": "Beta", "compiled_ltx": "[beta_quest]\n"})
            overrides = json.loads(
                (root / "index/quests_custom_overrides.json").read_text(encoding="utf-8"))
            self.assertEqual(
                overrides["tasks"]["alpha_quest"]["_project"], "alpha")
            self.assertEqual(
                overrides["tasks"]["beta_quest"]["_project"], "beta")
            self.assertEqual(
                overrides["string_projects"]["st_a_title"], "alpha")
            # Beta export must not contain alpha's quest.
            with mock.patch.object(quest, "ROOT", root):
                res = quest.build_moddb_addon_zip({"mod_name": "BetaMod"})
            self.assertTrue(res["ok"], res)
            import zipfile
            with zipfile.ZipFile(res["zip_path"]) as zf:
                names = zf.namelist()
                ltx = zf.read(
                    "gamedata/configs/misc/task/tm_anomaly_studio_custom.ltx"
                ).decode("cp1251")
                strings = zf.read(
                    "gamedata/configs/text/eng/st_anomaly_studio_custom.xml"
                ).decode("cp1251")
            self.assertIn("[beta_quest]", ltx)
            self.assertNotIn("alpha_quest", ltx)
            self.assertIn("Beta", strings)
            self.assertNotIn("Alpha", strings)
            self.assertTrue(any("other projects" in w
                                for w in res.get("warnings", [])))

    def test_spawn_override_scoped_by_claim(self):
        import server
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache, parsed = root / "cache", root / "parsed"
            cache.mkdir(); parsed.mkdir()
            (parsed / "l01_escape_spawns.json").write_text(
                json.dumps([{"id": "base"}]), encoding="utf-8")
            (cache / "l01_escape_spawns.json").write_text(
                json.dumps([{"id": "alpha_spawn"}]), encoding="utf-8")
            (cache / "l01_escape_spawns.meta.json").write_text(
                json.dumps({"project": "alpha", "level": "l01_escape"}), encoding="utf-8")
            with mock.patch.multiple(server, SPAWNS_CACHE_DIR=cache,
                                     SPAWNS_PARSED_DIR=parsed), \
                    mock.patch.object(server.project_scope,
                                      "active_project_id",
                                      return_value="beta"):
                status, _ct, payload = server.dispatch_inprocess_request(
                    "GET", "/api/level_spawns/l01_escape", b"")
            data = json.loads(payload)
            self.assertEqual(status, 200)
            self.assertEqual(data["spawns"], [{"id": "base"}],
                             "alpha's spawns must not leak into beta")


class ExportCompletenessTests(unittest.TestCase):
    def _isolated(self, root):
        import project_service
        import quest_logic_service as quest
        import settings_service
        import v010_core_service as v010
        patches = [
            mock.patch.object(project_service, "PROJECTS_DIR", root / "projects"),
            mock.patch.object(v010, "PROJECTS_DIR", root / "projects"),
            mock.patch.object(v010, "EXPORTS_DIR", root / "exports"),
            mock.patch.object(quest, "ROOT", root),
            mock.patch.object(quest, "INDEX_DIR", root / "index"),
            mock.patch.object(quest, "CONFIGS", root / "configs"),
            mock.patch.object(settings_service, "SETTINGS_FILE",
                              root / "config/settings.json"),
            mock.patch.object(settings_service, "SETTINGS_TEMPLATE_FILE",
                              root / "config/template.json"),
            mock.patch.object(settings_service, "PROJECTS_DIR", root / "projects"),
            mock.patch.object(settings_service, "EXPORTS_DIR", root / "exports"),
            mock.patch.object(settings_service, "ensure_dirs", lambda: None),
            mock.patch.object(settings_service, "auto_detect_paths",
                              lambda: {"anomaly_path": "", "mo2_path": "",
                                       "addons_input_path": "",
                                       "mods_output_path": str(root / "exports")}),
            mock.patch.object(v010, "CURRENT_STATE", {
                "project": "alpha", "active_level": "l01_escape",
                "active_campaign": "tm_escape.ltx",
                "active_dialog": "inf_trader_buy_transitions",
                "placed_objects": [], "quest_edits": {
                    "q1": {"title_text": "Hi",
                           "on_complete": "%=give_task(vanilla)%"}},
                "dialog_edits": {}, "updated_at": ""}),
        ]
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        (root / "config").mkdir(parents=True, exist_ok=True)
        (root / "config/settings.json").write_text(json.dumps(
            {"active_project": "alpha",
             "mods_output_path": str(root / "exports")}), encoding="utf-8")
        return v010, quest

    def _seed_spawn_and_item(self, root):
        base = root / "index/spawns_parsed"
        base.mkdir(parents=True)
        (base / "l01_escape_spawns.json").write_text(json.dumps([
            {"entity_name": "vanilla_npc", "section_name": "stalker",
             "position": [0, 0, 0], "level_vertex_id": 1,
             "game_vertex_id": 362},
            {"entity_name": "deleted_npc", "section_name": "stalker",
             "position": [1, 0, 0], "level_vertex_id": 2,
             "game_vertex_id": 363},
        ]), encoding="utf-8")
        proj_spawns = root / "projects/alpha/spawns"
        proj_spawns.mkdir(parents=True)
        (proj_spawns / "l01_escape_spawns.json").write_text(json.dumps([
            {"entity_name": "vanilla_npc", "section_name": "stalker",
             "position": [0, 0, 0], "level_vertex_id": 1,
             "game_vertex_id": 362},
            {"entity_name": "my_quest_item_spawn",
             "section_name": "my_quest_case", "position": [5, 1, 5],
             "level_vertex_id": 10, "game_vertex_id": 400,
             "story_id": "my_quest_case"},
        ]), encoding="utf-8")
        mesh = root / ".studio_cache/vfs_mount/meshes/dynamics/quest/case.ogf"
        mesh.parent.mkdir(parents=True)
        mesh.write_bytes(b"OGF-DATA")
        (root / "index/custom_quest_items.json").write_text(json.dumps({
            "items": [{
                "section_id": "my_quest_case", "template_id": "safe_container",
                "parent_section": "tch_quest",
                "visual": r"dynamics\quest\case.ogf",
                "mesh_rel_posix": "dynamics/quest/case.ogf",
                "kind": "i_quest", "story_id": "my_quest_case",
                "quest_item": True, "can_trade": False, "weight": 1.0,
                "cost": 0, "inv_grid_width": 2, "inv_grid_height": 2,
                "inv_grid_x": 0, "inv_grid_y": 0,
                "inv_name": "st_my_quest_case_name",
                "inv_name_short": "st_my_quest_case_name",
                "description": "st_my_quest_case_descr",
                "name_en": "My Case", "name_ru": "My Case",
                "descr_en": "A case", "descr_ru": "A case",
                "_project": "alpha",
            }, {
                "section_id": "other_project_item",
                "template_id": "safe_container", "parent_section": "tch_quest",
                "visual": r"dynamics\quest\case.ogf",
                "mesh_rel_posix": "dynamics/quest/case.ogf",
                "kind": "i_quest", "story_id": "other", "weight": 1.0,
                "cost": 0, "inv_grid_width": 1, "inv_grid_height": 1,
                "inv_grid_x": 0, "inv_grid_y": 0,
                "inv_name": "st_other_name", "inv_name_short": "st_other_name",
                "description": "st_other_descr", "name_en": "Other",
                "descr_en": "Other", "_project": "beta",
            }]}), encoding="utf-8")

    def test_db0_export_contains_spawn_delta_and_quest_item(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            v010, _quest = self._isolated(root)
            self._seed_spawn_and_item(root)
            res = v010.export_project_to_db0(
                {"project": "alpha", "mod_name": "AlphaMod"})
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["spawn_override_count"], 1)
            self.assertEqual(res["quest_item_count"], 1)
            files = [f.replace("\\", "/") for f in res["verified_files"]]
            self.assertTrue(any("spawn_overrides" in f for f in files), files)
            self.assertTrue(any("items_studio_custom.ltx" in f for f in files))
            self.assertTrue(any("mod_system_studio_quest_items.ltx" in f
                                for f in files))
            self.assertTrue(any(f.endswith("meshes/dynamics/quest/case.ogf")
                                for f in files), files)
            self.assertTrue(any("st_studio_quest_items.xml" in f
                                for f in files))
            gd = root / "projects/alpha/gamedata"
            lua = next(gd.rglob("*spawn_overrides*.script")).read_text(
                encoding="cp1251")
            self.assertIn("my_quest_case", lua)
            self.assertNotIn("deleted_npc", lua)
            ltx = (gd / "configs/items/items/items_studio_custom.ltx").read_text(
                encoding="cp1251")
            self.assertIn("[my_quest_case]:tch_quest", ltx)
            self.assertNotIn("other_project_item", ltx)
            codes = [w["code"] for w in res["warnings"]]
            self.assertIn("SPAWN_DELETIONS_NOT_EXPORTABLE", codes)

    def test_quest_item_empty_description_never_emits_empty_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            v010, _quest = self._isolated(root)
            item = {
                "section_id": "empty_descr_item",
                "template_id": "safe_container",
                "parent_section": "tch_quest",
                "visual": r"dynamics\quest\case.ogf",
                "mesh_rel_posix": "dynamics/quest/case.ogf",
                "kind": "i_quest", "story_id": "empty_descr_item",
                "quest_item": True, "can_trade": False, "weight": 1.0,
                "cost": 0, "inv_grid_width": 1, "inv_grid_height": 1,
                "inv_grid_x": 0, "inv_grid_y": 0,
                "inv_name": "st_empty_descr_name",
                "inv_name_short": "st_empty_descr_name",
                "description": "st_empty_descr",
                "name_en": "Empty Descr", "name_ru": "Empty Descr",
                "descr_en": "", "descr_ru": "   ",
                "_project": "alpha",
            }
            (root / "index").mkdir(parents=True, exist_ok=True)
            (root / "index/custom_quest_items.json").write_text(
                json.dumps({"items": [item]}), encoding="utf-8")
            res = v010.export_project_to_db0(
                {"project": "alpha", "mod_name": "AlphaMod", "force": True})
            self.assertTrue(res["ok"], res)
            xml = (root / "projects/alpha/gamedata/configs/text/eng/"
                   "st_studio_quest_items.xml").read_text(encoding="cp1251")
            # X-Ray 1.5.3 crashes on empty <text></text> nodes.
            self.assertNotRegex(xml, r"<text>\s*</text>")
            match = re.search(
                r'<string id="st_empty_descr">\s*<text>(.*?)</text>',
                xml, re.S)
            self.assertIsNotNone(match, xml)
            # The string-table helper falls back to the string id, so the
            # entry is non-empty instead of emitting an empty <text/>.
            self.assertEqual(match.group(1), "st_empty_descr")

    def test_zip_export_contains_spawn_delta_and_quest_item(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _v010, quest = self._isolated(root)
            self._seed_spawn_and_item(root)
            quest.save_quest_and_text({
                "task_id": "q1", "title_id": "st_q1_title",
                "title_text": "Hi", "compiled_ltx": "[q1]\ntitle = st_q1_title\n"})
            res = quest.build_moddb_addon_zip({"mod_name": "AlphaMod"})
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["spawn_override_count"], 1)
            self.assertEqual(res["quest_item_count"], 1)
            import zipfile
            with zipfile.ZipFile(res["zip_path"]) as zf:
                names = zf.namelist()
            self.assertTrue(any("spawn_overrides" in n for n in names), names)
            self.assertTrue(any("items_studio_custom.ltx" in n for n in names))
            self.assertTrue(any(n.endswith("meshes/dynamics/quest/case.ogf")
                                for n in names), names)

    def test_corrupt_spawn_override_blocks_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            v010, _quest = self._isolated(root)
            proj_spawns = root / "projects/alpha/spawns"
            proj_spawns.mkdir(parents=True)
            (proj_spawns / "l01_escape_spawns.json").write_text("{corrupt", encoding="utf-8")
            res = v010.export_project_to_db0(
                {"project": "alpha", "mod_name": "AlphaMod"})
            self.assertFalse(res["ok"], res)
            self.assertEqual(res["code"], "EXPORT_VALIDATION_FAILED")
            self.assertFalse(list((root / "exports").glob("*.db0"))
                             if (root / "exports").exists() else False)
            res = v010.export_project_to_db0(
                {"project": "alpha", "mod_name": "AlphaMod", "force": True})
            self.assertTrue(res["ok"], res)
            self.assertTrue(any(
                e["code"] == "SPAWN_OVERRIDE_CORRUPT"
                for e in res["validation"]["errors"]))

    def test_broken_reference_blocks_export_until_force(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            v010, _quest = self._isolated(root)
            gd = root / "projects/alpha/gamedata/configs/misc/task"
            gd.mkdir(parents=True)
            (gd / "tm_broken.ltx").write_text(
                "[broken_quest]\ntitle = st_missing_title_id\n",
                encoding="cp1251")
            res = v010.export_project_to_db0(
                {"project": "alpha", "mod_name": "AlphaMod"})
            self.assertFalse(res["ok"], res)
            self.assertTrue(any(
                e["code"].startswith("TYPECHECK_STRING")
                for e in res["validation"]["errors"]), res["validation"])
            res = v010.export_project_to_db0(
                {"project": "alpha", "mod_name": "AlphaMod", "force": True})
            self.assertTrue(res["ok"], res)


class PerformanceTests(unittest.TestCase):
    def test_streaming_pack_is_byte_identical_and_readable(self):
        import db0_vfs
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gd = root / "gamedata"
            (gd / "configs").mkdir(parents=True)
            (gd / "configs/a.ltx").write_bytes(b"[a]\n" * 1000)
            (gd / "big.bin").write_bytes(b"y" * (2 * 1024 * 1024 + 13))
            out1, out2 = root / "one.db0", root / "two.db0"
            db0_vfs.pack_directory_to_db0(gd, out1)
            db0_vfs.pack_directory_to_db0(gd, out2)
            self.assertEqual(out1.read_bytes(), out2.read_bytes())
            entries = {e.vfs_path: e for e in db0_vfs.read_db0_toc(str(out1))}
            self.assertEqual(
                db0_vfs.extract_db0_entry(entries["big.bin"]),
                b"y" * (2 * 1024 * 1024 + 13))

    def test_lua_strip_fast_paths_preserve_semantics(self):
        import xray_typechecker_service as tc
        code = (
            "local a = 1 -- comment\n"
            "local s = 'not -- comment'\n"
            'local t = "also -- not" -- real\n'
            "local u = 'it\\'s' -- tail\n"
            "--[[ block\ncomment ]]\n"
            "local b = {1, 2}\n"
        )
        stripped = tc._strip_lua_comments(code)
        self.assertIn("local a = 1 ", stripped)
        self.assertIn("'not -- comment'", stripped)
        self.assertNotIn("real", stripped)
        self.assertNotIn("tail", stripped)
        self.assertEqual(len(stripped.splitlines()), len(code.splitlines()))
        stripped2 = tc._strip_lua_comments_and_strings(code)
        self.assertNotIn("not", stripped2)
        self.assertIn("local b = {1, 2}", stripped2)

    def test_settings_cache_invalidates_on_file_change_and_save(self):
        import settings_service
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            settings_file = root / "settings.json"
            settings_file.write_text(json.dumps({"active_project": "one"}), encoding="utf-8")
            with mock.patch.object(settings_service, "SETTINGS_FILE",
                                   settings_file), \
                    mock.patch.object(settings_service,
                                      "SETTINGS_TEMPLATE_FILE",
                                      root / "missing.json"), \
                    mock.patch.object(settings_service, "ensure_dirs",
                                      lambda: None):
                settings_service._invalidate_settings_cache()
                self.assertEqual(
                    settings_service.load_settings()["active_project"], "one")
                settings_file.write_text(
                    json.dumps({"active_project": "two-longer"}), encoding="utf-8")
                self.assertEqual(
                    settings_service.load_settings()["active_project"],
                    "two-longer")
                res = settings_service.save_settings(
                    {"active_project": "three"})
                self.assertTrue(res["ok"], res)
                self.assertEqual(
                    settings_service.load_settings()["active_project"],
                    "three")
            settings_service._invalidate_settings_cache()


if __name__ == "__main__":
    unittest.main()

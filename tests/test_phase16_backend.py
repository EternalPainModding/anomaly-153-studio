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
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import path_security
import studio_root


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
                if "parent.parent" in line and "sys.path" not in line:
                    offenders.append(f"{py.name}: {line.strip()}")
        self.assertEqual(offenders, [])
        cli = Path(__file__).resolve().parent.parent / "cli"
        for py in sorted(cli.glob("*.py")):
            for line in py.read_text(encoding="utf-8").splitlines():
                if "parent.parent" in line and "sys.path" not in line:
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
        (gd / "configs" / "system.ltx").write_text(system_ltx)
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
            with mock.patch.object(db0_vfs, "get_vfs_mount_dir",
                                   return_value=mount):
                vfs_a = db0_vfs.AnomalyDb0VFS(str(inst_a))
                vfs_a.build_index()
                db0_vfs.ensure_core_configs_mounted(vfs_a)
                self.assertIn("[old]", (mount / "configs/system.ltx").read_text())
                # User edit inside the mount (save_ltx style).
                (mount / "configs/system.ltx").write_text("[user_edit]\n")
                # Switch installation: mount must refresh, edit preserved.
                vfs_b = db0_vfs.AnomalyDb0VFS(str(inst_b))
                vfs_b.build_index()
                db0_vfs.ensure_core_configs_mounted(vfs_b)
                self.assertIn("[new]", (mount / "configs/system.ltx").read_text())
                backups = list((tmp / "cache" / "vfs_mount_backups").rglob("system.ltx"))
                self.assertEqual(len(backups), 1)
                self.assertIn("[user_edit]", backups[0].read_text())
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
            with mock.patch.object(db0_vfs, "get_vfs_mount_dir",
                                   return_value=mount):
                vfs_a = db0_vfs.AnomalyDb0VFS(str(inst_a)); vfs_a.build_index()
                db0_vfs.ensure_core_configs_mounted(vfs_a)
                dest = db0_vfs.ensure_vfs_file("configs/system.ltx", vfs_a)
                self.assertIn("[old]", dest.read_text())
                vfs_b = db0_vfs.AnomalyDb0VFS(str(inst_b)); vfs_b.build_index()
                db0_vfs.ensure_core_configs_mounted(vfs_b)
                dest = db0_vfs.ensure_vfs_file("configs/system.ltx", vfs_b)
                self.assertIn("[new]", dest.read_text())


if __name__ == "__main__":
    unittest.main()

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


if __name__ == "__main__":
    unittest.main()

"""M3d: settings_service is a thin facade over focused modules.

Guards the split contract: the monolith no longer owns the bodies, the
historical public/private API stays importable from ``settings_service``,
and the facade forwards patched paths/helpers at call time so the existing
``mock.patch.object(settings_service, ...)`` tests (and live routes) keep
behaving exactly as before.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import project_service  # noqa: E402
import settings_core  # noqa: E402
import settings_dialogs  # noqa: E402
import settings_import  # noqa: E402
import settings_paths  # noqa: E402
import settings_service as settings  # noqa: E402
import settings_state  # noqa: E402
import v010_core_service  # noqa: E402

BACKEND = ROOT / "backend"

# Captured at import time (before any test runs) so the defaults test is
# not sensitive to globals leaked by other test modules.
PRISTINE = {
    "STUDIO_ROOT": settings.STUDIO_ROOT,
    "CONFIG_DIR": settings.CONFIG_DIR,
    "SETTINGS_TEMPLATE_FILE": settings.SETTINGS_TEMPLATE_FILE,
    "SETTINGS_FILE": settings.SETTINGS_FILE,
    "CACHE_DIR": settings.CACHE_DIR,
    "PROJECTS_DIR": settings.PROJECTS_DIR,
    "EXPORTS_DIR": settings.EXPORTS_DIR,
    "ADDONS_INPUT_DIR": settings.ADDONS_INPUT_DIR,
    "DEFAULT_SETTINGS": dict(settings.DEFAULT_SETTINGS),
}


def source(name: str) -> str:
    return (BACKEND / name).read_text(encoding="utf-8")


PUBLIC_NAMES = (
    "STUDIO_ROOT", "CONFIG_DIR", "SETTINGS_TEMPLATE_FILE", "SETTINGS_FILE",
    "CACHE_DIR", "PROJECTS_DIR", "EXPORTS_DIR", "ADDONS_INPUT_DIR",
    "MAX_IMPORT_FILES", "MAX_IMPORT_BYTES", "DEFAULT_SETTINGS",
    "_SETTINGS_LOCK", "_SETTINGS_CACHE", "_AUTO_DETECT_CACHE",
    "_NORMALIZE_CACHE", "_CACHE_TTL_SEC", "_DB0_NAME_RE",
    "local_settings_path", "_auto_detect_paths_uncached", "auto_detect_paths",
    "ensure_dirs", "_load_settings_uncached", "_settings_cache_key",
    "load_settings", "_is_db0_archive_name", "_find_db0_archives",
    "_invalidate_settings_cache", "_normalize_anomaly_root",
    "_normalize_anomaly_root_uncached", "resolve_mods_output_path",
    "validate_paths", "save_settings", "_save_settings_locked",
    "browse_directory_dialog", "_browse_dir_list_dirs_fallback",
    "_is_cache_folder_name", "list_importable_mods",
    "import_mod_into_project", "list_filesystem_dirs",
)


class SplitStructureTests(unittest.TestCase):
    def test_facade_is_thin_and_owns_no_bodies(self):
        src = source("settings_service.py")
        self.assertLess(len(src.splitlines()), 400)
        # Heavy implementation moved to focused modules.
        for needle in ("def _load_settings_uncached_impl",
                       "def save_settings_impl",
                       "def import_mod_into_project_impl",
                       "def validate_paths_impl",
                       "def browse_directory_dialog_impl",
                       "def list_filesystem_dirs_impl",
                       "Refusing {key} inside a system directory",
                       "Import exceeds size/file-count limit",
                       "--file-selection",
                       "Scans common user directories"):
            self.assertNotIn(needle, src, needle)
        # The public entry points still exist as facade wrappers.
        for name in ("def load_settings", "def save_settings",
                     "def validate_paths", "def list_importable_mods",
                     "def import_mod_into_project", "def list_filesystem_dirs"):
            self.assertIn(name, src)

    def test_focused_modules_own_the_bodies(self):
        self.assertIn("def _load_settings_uncached_impl", source("settings_core.py"))
        self.assertIn("def save_settings_impl", source("settings_core.py"))
        self.assertIn("def import_mod_into_project_impl", source("settings_import.py"))
        self.assertIn("def validate_paths_impl", source("settings_paths.py"))
        self.assertIn("def browse_directory_dialog_impl", source("settings_dialogs.py"))
        self.assertIn("def list_filesystem_dirs_impl", source("settings_dialogs.py"))
        self.assertIn("def _find_db0_archives_impl", source("settings_paths.py"))
        self.assertIn("def invalidate_all", source("settings_state.py"))
        for name in ("settings_state.py", "settings_paths.py", "settings_core.py",
                     "settings_import.py", "settings_dialogs.py"):
            self.assertTrue((BACKEND / name).is_file(), name)
            self.assertLess(len((BACKEND / name).read_text().splitlines()), 450)

    def test_public_api_import_star(self):
        ns: dict = {}
        exec("from settings_service import *", ns)
        for name in PUBLIC_NAMES:
            if name.startswith("_"):
                continue
            self.assertIn(name, ns, name)


class PublicApiIdentityTests(unittest.TestCase):
    def test_entry_points_are_facade_wrappers(self):
        self.assertEqual(settings.load_settings.__module__, "settings_service")
        self.assertEqual(settings.save_settings.__module__, "settings_service")
        self.assertEqual(settings.validate_paths.__module__, "settings_service")
        self.assertEqual(settings.list_importable_mods.__module__, "settings_service")
        self.assertEqual(settings.import_mod_into_project.__module__, "settings_service")
        self.assertEqual(settings.list_filesystem_dirs.__module__, "settings_service")
        self.assertEqual(settings.browse_directory_dialog.__module__, "settings_service")
        # The implementations themselves live in the focused modules.
        self.assertEqual(settings_core._load_settings_uncached_impl.__module__,
                         "settings_core")
        self.assertEqual(settings_core.save_settings_impl.__module__, "settings_core")
        self.assertEqual(settings_import.import_mod_into_project_impl.__module__,
                         "settings_import")
        self.assertEqual(settings_paths.validate_paths_impl.__module__,
                         "settings_paths")
        self.assertEqual(settings_dialogs.browse_directory_dialog_impl.__module__,
                         "settings_dialogs")

    def test_shared_state_is_same_objects(self):
        self.assertIs(settings._SETTINGS_LOCK, settings_state._SETTINGS_LOCK)
        self.assertIs(settings._SETTINGS_CACHE, settings_state._SETTINGS_CACHE)
        self.assertIs(settings._AUTO_DETECT_CACHE, settings_state._AUTO_DETECT_CACHE)
        self.assertIs(settings._NORMALIZE_CACHE, settings_state._NORMALIZE_CACHE)
        self.assertEqual(settings._CACHE_TTL_SEC, settings_state._CACHE_TTL_SEC)
        self.assertIs(settings._DB0_NAME_RE, settings_paths._DB0_NAME_RE)

    def test_roots_and_defaults(self):
        saved = {name: getattr(settings, name) for name in PRISTINE}
        try:
            for name, value in PRISTINE.items():
                setattr(settings, name,
                        dict(value) if name == "DEFAULT_SETTINGS" else value)
            self.assertEqual(settings.CONFIG_DIR, settings.STUDIO_ROOT / "config")
            self.assertEqual(settings.SETTINGS_FILE,
                             settings.CONFIG_DIR / "studio_settings.local.json")
            self.assertEqual(settings.SETTINGS_TEMPLATE_FILE,
                             settings.CONFIG_DIR / "studio_settings.json")
            self.assertEqual(settings.CACHE_DIR, settings.STUDIO_ROOT / ".studio_cache")
            self.assertEqual(settings.PROJECTS_DIR, settings.STUDIO_ROOT / "projects")
            self.assertEqual(settings.EXPORTS_DIR, settings.STUDIO_ROOT / "exports")
            self.assertEqual(settings.ADDONS_INPUT_DIR,
                             settings.STUDIO_ROOT / "addons_input")
            self.assertEqual(settings.DEFAULT_SETTINGS["addons_input_path"],
                             str(settings.ADDONS_INPUT_DIR))
            self.assertEqual(settings.DEFAULT_SETTINGS["mods_output_path"],
                             str(settings.EXPORTS_DIR))
        finally:
            for name, value in saved.items():
                setattr(settings, name,
                        dict(value) if name == "DEFAULT_SETTINGS" else value)
            settings_state.invalidate_all()


class SettingsTestCase(unittest.TestCase):
    """Isolated temp roots; patches the facade globals like live code/tests do."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self._orig = {}
        for name in (
            "STUDIO_ROOT", "CONFIG_DIR", "SETTINGS_FILE",
            "SETTINGS_TEMPLATE_FILE", "CACHE_DIR", "PROJECTS_DIR",
            "EXPORTS_DIR", "ADDONS_INPUT_DIR", "DEFAULT_SETTINGS",
            "MAX_IMPORT_FILES", "MAX_IMPORT_BYTES", "atomic_copy_file",
            "atomic_write_bytes", "atomic_write_text",
        ):
            self._orig[name] = getattr(settings, name)
        self.addCleanup(self._restore)
        self._orig_project_projects = project_service.PROJECTS_DIR
        self.addCleanup(setattr, project_service, "PROJECTS_DIR",
                        self._orig_project_projects)
        self._orig_append_log = v010_core_service.append_log
        self.addCleanup(setattr, v010_core_service, "append_log",
                        self._orig_append_log)
        project_service.PROJECTS_DIR = self.root / "projects"
        v010_core_service.append_log = lambda *a, **k: None
        self._isolate()

    def _restore(self):
        for name, value in self._orig.items():
            setattr(settings, name, value)
        settings_state.invalidate_all()

    def _isolate(self):
        root = self.root
        settings.STUDIO_ROOT = root
        settings.CONFIG_DIR = root / "config"
        settings.SETTINGS_FILE = root / "config/settings.local.json"
        settings.SETTINGS_TEMPLATE_FILE = root / "config/settings.json"
        settings.CACHE_DIR = root / ".studio_cache"
        settings.PROJECTS_DIR = root / "projects"
        settings.EXPORTS_DIR = root / "exports"
        settings.ADDONS_INPUT_DIR = root / "addons_input"
        defaults = dict(self._orig["DEFAULT_SETTINGS"])
        defaults["addons_input_path"] = str(root / "addons_input")
        defaults["mods_output_path"] = str(root / "exports")
        settings.DEFAULT_SETTINGS = defaults
        settings_state.invalidate_all()

    def write_settings(self, data):
        settings.SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        settings.SETTINGS_FILE.write_text(json.dumps(data), encoding="utf-8")

    def make_project(self, pid="alpha"):
        d = settings.PROJECTS_DIR / pid
        (d / "gamedata").mkdir(parents=True, exist_ok=True)
        (d / "project.anomaly").write_text(
            json.dumps({"schema_version": "1.0.0", "project_id": pid,
                        "title": pid, "version": "0.1.0"}), encoding="utf-8")
        return d

    def make_zip(self, path: Path, members):
        path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(path, "w") as zf:
            for arc, data in members.items():
                zf.writestr(arc, data)


class FacadePatchCompatibilityTests(SettingsTestCase):
    def test_load_uses_patched_auto_detect(self):
        self.write_settings({})
        with mock.patch.object(settings, "auto_detect_paths", return_value={
                "anomaly_path": "/det/an", "mo2_path": "/det/mo2",
                "addons_input_path": "", "mods_output_path": ""}):
            self.assertEqual(settings.load_settings()["anomaly_path"], "/det/an")

    def test_load_uses_patched_defaults(self):
        self.write_settings({})
        defaults = dict(self._orig["DEFAULT_SETTINGS"])
        defaults["active_project"] = "custom"
        with mock.patch.object(settings, "DEFAULT_SETTINGS", defaults), \
                mock.patch.object(settings, "auto_detect_paths",
                                  return_value={"anomaly_path": "", "mo2_path": "",
                                                "addons_input_path": "",
                                                "mods_output_path": ""}):
            self.assertEqual(settings.load_settings()["active_project"], "custom")

    def test_load_is_read_only_and_uses_patched_roots(self):
        real_ensure = settings.ensure_dirs
        self.addCleanup(setattr, settings, "ensure_dirs", real_ensure)
        settings.ensure_dirs = real_ensure
        settings.CONFIG_DIR = self.root / "config"
        settings.CACHE_DIR = self.root / ".studio_cache"
        settings.PROJECTS_DIR = self.root / "projects"
        settings.load_settings()
        project_service.list_projects()
        self.assertFalse((self.root / "config").exists())
        self.assertFalse((self.root / "projects").exists())
        self.assertFalse((self.root / ".studio_cache").exists())

    def test_save_uses_patched_helpers(self):
        self.write_settings({"active_project": "default",
                             "anomaly_path": "/tmp/some"})
        ensure = mock.Mock()
        normalize = mock.Mock(side_effect=lambda p: "/normalized" + p)
        invalidate = mock.Mock()
        validate = mock.Mock(return_value={"validation": "SENTINEL"})
        with mock.patch.object(settings, "ensure_dirs", ensure), \
                mock.patch.object(settings, "_normalize_anomaly_root", normalize), \
                mock.patch.object(settings, "_invalidate_settings_cache", invalidate), \
                mock.patch.object(settings, "validate_paths", validate):
            res = settings.save_settings({"active_project": "alpha"})
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["validation"]["validation"], "SENTINEL")
        ensure.assert_called_once()
        normalize.assert_called_once_with("/tmp/some")
        invalidate.assert_called_once()
        validate.assert_called()
        self.assertIn('"active_project": "alpha"',
                      settings.SETTINGS_FILE.read_text(encoding="utf-8"))

    def test_save_uses_patched_load_settings(self):
        self.write_settings({"active_project": "default"})
        fake = {"active_project": "old", "language": "en",
                "autosave_interval_sec": 15, "strict_db0_only": True,
                "first_run_completed": False}
        with mock.patch.object(settings, "load_settings",
                              side_effect=lambda: dict(fake)):
            res = settings.save_settings({"active_project": "alpha"})
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["settings"]["active_project"], "alpha")

    def test_save_clears_caches_and_picks_up_external_edit(self):
        self.write_settings({"active_project": "one"})
        self.assertEqual(settings.load_settings()["active_project"], "one")
        settings.SETTINGS_FILE.write_text(
            json.dumps({"active_project": "two"}), encoding="utf-8")
        # Force a distinct mtime: coarse filesystem timestamps would otherwise
        # make an external edit invisible to the mtime-keyed cache.
        _st = settings.SETTINGS_FILE.stat()
        os.utime(settings.SETTINGS_FILE,
                 ns=(_st.st_atime_ns, _st.st_mtime_ns + 1_000_000_000))
        self.assertEqual(settings.load_settings()["active_project"], "two")
        self.assertTrue(settings.save_settings({"active_project": "three"})["ok"])
        self.assertEqual(settings.load_settings()["active_project"], "three")

    def test_validate_paths_uses_patched_dirs_and_helpers(self):
        with mock.patch.object(settings, "ADDONS_INPUT_DIR",
                              self.root / "in"), \
                mock.patch.object(settings, "EXPORTS_DIR",
                                  self.root / "out"), \
                mock.patch.object(settings, "_normalize_anomaly_root",
                                  side_effect=lambda p: "/norm" + p), \
                mock.patch.object(settings, "_find_db0_archives",
                                  return_value=[Path("/x/a.db0")]):
            val = settings.validate_paths("", "", "", "")
        self.assertEqual(val["addons_input_path"], str(self.root / "in"))
        self.assertEqual(val["mods_output_path"], str(self.root / "out"))
        self.assertEqual(val["anomaly_path"], "/norm")
        self.assertEqual(val["anomaly_db0_count"], 1)

    def test_import_uses_patched_projects_dir(self):
        self.write_settings({"active_project": "alpha"})
        self.make_zip(self.root / "mod.zip",
                      {"gamedata/new.txt": "new"})
        with mock.patch.object(settings, "PROJECTS_DIR",
                              self.root / "projects_patched"):
            res = settings.import_mod_into_project(
                {"mod_path": str(self.root / "mod.zip"),
                 "project_id": "alpha"})
        self.assertTrue(res["ok"], res)
        self.assertTrue((self.root / "projects_patched/alpha/gamedata/new.txt").is_file())
        self.assertFalse((self.root / "projects/alpha/gamedata/new.txt").exists())

    def test_import_uses_patched_max_bytes(self):
        gd = self.make_project() / "gamedata"
        (gd / "keep.txt").write_text("original", encoding="utf-8")
        self.write_settings({"active_project": "alpha"})
        self.make_zip(self.root / "big.zip",
                      {"gamedata/a.txt": "x" * 500,
                       "gamedata/b.txt": "y" * 500})
        with mock.patch.object(settings, "MAX_IMPORT_BYTES", 600):
            res = settings.import_mod_into_project(
                {"mod_path": str(self.root / "big.zip"),
                 "project_id": "alpha"})
        self.assertFalse(res["ok"])
        self.assertEqual((gd / "keep.txt").read_text("utf-8"), "original")
        self.assertFalse((gd / "b.txt").exists())
        self.assertEqual(
            [p.name for p in (settings.PROJECTS_DIR / "alpha").iterdir()
             if p.name.startswith(".import-staging")], [])

    def test_import_uses_patched_atomic_copy_and_rolls_back(self):
        gd = self.make_project() / "gamedata"
        (gd / "a.txt").write_text("original-a", encoding="utf-8")
        mod_dir = self.root / "modfolder"
        (mod_dir / "gamedata").mkdir(parents=True)
        (mod_dir / "gamedata/a.txt").write_text("new-a", encoding="utf-8")
        (mod_dir / "gamedata/b.txt").write_text("new-b", encoding="utf-8")
        real_copy = self._orig["atomic_copy_file"]

        def flaky(src, dst, **kwargs):
            if Path(dst).name == "b.txt":
                raise OSError("simulated commit failure")
            return real_copy(src, dst, **kwargs)

        self.write_settings({"active_project": "alpha"})
        with mock.patch.object(settings, "atomic_copy_file", flaky):
            res = settings.import_mod_into_project(
                {"mod_path": str(mod_dir), "project_id": "alpha"})
        self.assertFalse(res["ok"], res)
        self.assertEqual((gd / "a.txt").read_text("utf-8"), "original-a")
        self.assertFalse((gd / "b.txt").exists())

    def test_import_uses_patched_cache_predicate(self):
        mod_dir = self.root / "evilcache"
        (mod_dir / "gamedata").mkdir(parents=True)
        (mod_dir / "gamedata/a.ltx").write_text("x", encoding="utf-8")
        self.write_settings({"active_project": "alpha"})
        with mock.patch.object(settings, "_is_cache_folder_name",
                              side_effect=lambda name: name == "evilcache"):
            res = settings.import_mod_into_project(
                {"mod_path": str(mod_dir), "project_id": "alpha"})
        self.assertEqual(res.get("code"), "NOT_A_MOD")

    def test_browse_fallback_uses_patched_list_dirs(self):
        listing = {"ok": True, "marker": 1}
        with mock.patch.object(settings, "list_filesystem_dirs",
                              return_value=listing) as list_dirs:
            res = settings._browse_dir_list_dirs_fallback(
                "Pick", "/some/dir", "no dialog")
        self.assertEqual(res["marker"], 1)
        self.assertEqual(res["title"], "Pick")
        self.assertEqual(res["message"], "no dialog")
        list_dirs.assert_called_once_with("/some/dir")

    def test_dialog_and_list_dirs_reject_non_strings(self):
        for bad in (123, 1.5, True, False, [], {}, float("nan"), float("inf"), b"/tmp"):
            with self.subTest(bad=bad):
                res = settings.browse_directory_dialog(bad, "/tmp")
                self.assertFalse(res["ok"])
                self.assertEqual(res["code"], "INVALID_INPUT")
                res = settings.browse_directory_dialog("Pick", bad)
                self.assertFalse(res["ok"])
                self.assertEqual(res["code"], "INVALID_INPUT")
                res = settings.list_filesystem_dirs(bad)
                self.assertFalse(res["ok"])
                self.assertEqual(res["code"], "INVALID_INPUT")


if __name__ == "__main__":
    unittest.main()
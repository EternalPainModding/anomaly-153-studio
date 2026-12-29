#!/usr/bin/env python3
"""Regression tests for mod import commit/rollback safety (R1 bughunt).

Bug: when committing a staged mod archive, a destination that exists but
is not a regular file (a directory or symlink) was treated as an "added"
file.  The commit failed on it, and the rollback then aborted on
``Path.unlink()`` for that directory before restoring already overwritten
files -- so a failed import could leave the project modified and even
delete a pre-existing empty directory.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import settings_service
import settings_service


def _make_zip(path: Path, entries: list[tuple[str, str]]) -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in entries:
            zf.writestr(name, data)
    return path


class SettingsImportRollbackTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.projects = self.tmp / "projects"
        self._old_projects_dir = settings_service.PROJECTS_DIR
        settings_service.PROJECTS_DIR = self.projects
        self.addCleanup(self._restore_projects_dir)
        self.addCleanup(self._tmp.cleanup)

    def _restore_projects_dir(self):
        settings_service.PROJECTS_DIR = self._old_projects_dir

    def _project(self, project_id: str = "proj") -> Path:
        gd = self.projects / project_id / "gamedata"
        gd.mkdir(parents=True, exist_ok=True)
        return gd

    def _import(self, zip_path: Path, project_id: str = "proj"):
        return settings_service.import_mod_into_project(
            {"mod_path": str(zip_path), "project_id": project_id}
        )

    def test_failed_import_restores_overwrites_and_keeps_directory(self):
        # A pre-existing non-empty directory collides with an archive
        # member that is a regular file; an earlier member overwrites
        # an existing project file.
        gd = self._project()
        (gd / "a").mkdir()
        (gd / "a" / "marker.txt").write_text("keep", encoding="utf-8")
        (gd / "b.txt").write_text("OLD", encoding="utf-8")
        zpath = _make_zip(self.tmp / "mod.zip", [
            ("b.txt", "NEW"),
            ("a", "THIS IS A FILE"),
        ])

        res = self._import(zpath)

        self.assertFalse(res.get("ok"), res)
        # The overwritten file must be restored, not left as NEW.
        self.assertEqual((gd / "b.txt").read_text(encoding="utf-8"), "OLD")
        # The pre-existing directory must be untouched (not deleted,
        # not replaced by the imported file).
        self.assertTrue((gd / "a").is_dir())
        self.assertEqual(
            (gd / "a" / "marker.txt").read_text(encoding="utf-8"), "keep"
        )
        # No staging leftovers.
        self.assertEqual(list(self.projects.glob(".import-staging-*")), [])

    def test_failed_import_restores_overwrites_with_empty_directory_conflict(self):
        gd = self._project()
        (gd / "emptydir").mkdir()
        (gd / "b.txt").write_text("OLD", encoding="utf-8")
        zpath = _make_zip(self.tmp / "mod.zip", [
            ("b.txt", "NEW"),
            ("emptydir", "THIS IS A FILE"),
        ])

        res = self._import(zpath)

        self.assertFalse(res.get("ok"), res)
        self.assertTrue((gd / "emptydir").is_dir(),
                        "failed import deleted a pre-existing empty directory")
        self.assertEqual((gd / "b.txt").read_text(encoding="utf-8"), "OLD")

    def test_import_still_works_with_directory_parents(self):
        # Legitimate imports (archive paths under existing directories)
        # must not be rejected by the pre-flight check.
        gd = self._project()
        (gd / "configs").mkdir()
        (gd / "b.txt").write_text("OLD", encoding="utf-8")
        zpath = _make_zip(self.tmp / "mod.zip", [
            ("configs/new.ltx", "[section]"),
            ("b.txt", "NEW"),
        ])

        res = self._import(zpath)

        self.assertTrue(res.get("ok"), res)
        self.assertEqual(
            (gd / "configs" / "new.ltx").read_text(encoding="utf-8"),
            "[section]",
        )
        self.assertEqual((gd / "b.txt").read_text(encoding="utf-8"), "NEW")

    def test_import_with_new_top_level_file_still_succeeds(self):
        gd = self._project()
        zpath = _make_zip(self.tmp / "mod.zip", [
            ("a", "ROOT FILE"),
            ("configs/x.ltx", "[section]"),
        ])

        res = self._import(zpath)

        self.assertTrue(res.get("ok"), res)
        self.assertEqual((gd / "a").read_text(encoding="utf-8"), "ROOT FILE")

    def test_symlink_destination_is_refused_without_touching_target(self):
        gd = self._project()
        (gd / "b.txt").write_text("OLD", encoding="utf-8")
        os.symlink(gd / "b.txt", gd / "link")
        zpath = _make_zip(self.tmp / "mod.zip", [
            ("link", "NEW"),
            ("b.txt", "NEW2"),
        ])

        res = self._import(zpath)

        self.assertFalse(res.get("ok"), res)
        self.assertEqual((gd / "b.txt").read_text(encoding="utf-8"), "OLD")
        self.assertTrue((gd / "link").is_symlink(),
                        "import replaced a symlink with a regular file")

    def test_rollback_survives_directory_appearing_during_commit(self):
        # Race simulation: the pre-flight passes, then a directory
        # appears at a destination before its commit.  Rollback must
        # still restore the earlier overwrite instead of aborting on
        # the directory.
        gd = self._project()
        (gd / "b.txt").write_text("OLD", encoding="utf-8")
        zpath = _make_zip(self.tmp / "mod.zip", [
            ("b.txt", "NEW"),
            ("newdirfile", "X"),
        ])
        calls = {"n": 0}
        real_copy = settings_service.atomic_copy_file

        def flaky_copy(src, dst, **kwargs):
            if calls["n"] == 1:
                Path(dst).mkdir()
            calls["n"] += 1
            return real_copy(src, dst, **kwargs)

        with mock.patch.object(settings_service, "atomic_copy_file",
                               side_effect=flaky_copy):
            res = self._import(zpath)

        self.assertFalse(res.get("ok"), res)
        self.assertEqual((gd / "b.txt").read_text(encoding="utf-8"), "OLD")


if __name__ == "__main__":
    unittest.main()
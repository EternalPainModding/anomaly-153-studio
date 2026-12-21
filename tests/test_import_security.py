"""Regression tests: mod import must not write outside the project."""
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import settings_service


class ZipImportTraversalTests(unittest.TestCase):
    def test_zip_slip_entries_are_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            evil_zip = tmp_p / "evil.zip"
            with zipfile.ZipFile(evil_zip, "w") as zf:
                zf.writestr("../escape.txt", "pwned")
                zf.writestr("gamedata/../../escape2.txt", "pwned")
                zf.writestr("gamedata/configs/ok.ltx", "[section]")
            orig_projects = settings_service.PROJECTS_DIR
            settings_service.PROJECTS_DIR = tmp_p / "projects"
            try:
                res = settings_service.import_mod_into_project(
                    {"mod_path": str(evil_zip), "project_id": "testproj"}
                )
            finally:
                settings_service.PROJECTS_DIR = orig_projects
            self.assertTrue(res["ok"], res)
            self.assertFalse((tmp_p / "escape.txt").exists())
            self.assertFalse((tmp_p / "projects" / "escape.txt").exists())
            self.assertFalse((tmp_p / "projects" / "testproj" / "escape2.txt").exists())
            ok_file = tmp_p / "projects" / "testproj" / "gamedata" / "configs" / "ok.ltx"
            self.assertTrue(ok_file.is_file())


if __name__ == "__main__":
    unittest.main()

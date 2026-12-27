#!/usr/bin/env python3
"""Unit tests for the extracted quest-logic submodules."""
from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest
import zipfile

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "backend"))

import quest_logic_moddb_archive as archive  # noqa: E402
import quest_logic_service  # noqa: E402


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

    def test_service_reexports_extracted_api(self):
        self.assertIs(quest_logic_service.build_moddb_addon_zip,
                      __import__("quest_logic_moddb_export").build_moddb_addon_zip)
        self.assertIs(quest_logic_service.list_all_dialogs,
                      __import__("quest_logic_dialogs").list_all_dialogs)
        self.assertIs(quest_logic_service.build_moddb_zip_filename,
                      archive.build_moddb_zip_filename)


if __name__ == "__main__":
    unittest.main()

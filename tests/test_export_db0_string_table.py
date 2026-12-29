"""Regression: export_db0 string tables must never emit empty <text></text>."""
from __future__ import annotations

import copy
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import autosave_service as asvc  # noqa: E402
import db0_vfs  # noqa: E402
import export_bundle  # noqa: E402
import export_db0  # noqa: E402
import export_service as es  # noqa: E402
import settings_service  # noqa: E402


def _reset_state() -> None:
    asvc.CURRENT_STATE.clear()
    asvc.CURRENT_STATE.update(copy.deepcopy(asvc._default_state("default")))


class TestExportDb0QuestStringFields(unittest.TestCase):
    def test_title_en_descr_en_used_for_eng(self):
        entries = dict(export_db0.quest_string_table_entries(
            "q1",
            {
                "title_en": "English title",
                "descr_en": "English description",
                "title_text": "Legacy title",
                "descr_text": "",
            },
            "eng",
        ))
        self.assertEqual(entries["q1_title"], "English title")
        self.assertEqual(entries["q1_descr"], "English description")

    def test_empty_descr_falls_back_not_blank_eng(self):
        _, descr = export_db0.quest_string_table_entries(
            "studio_live_smoke_quest",
            {"title_en": "Marker", "descr_en": "", "descr_text": "   "},
            "eng",
        )[1]
        self.assertTrue(descr.strip())
        self.assertEqual(descr, "Marker")

    def test_empty_descr_falls_back_not_blank_rus(self):
        entries = dict(export_db0.quest_string_table_entries(
            "q1",
            {"title_ru": "Заголовок", "descr_ru": "", "title_en": "Title"},
            "rus",
        ))
        self.assertTrue(entries["q1_descr"].strip())
        self.assertEqual(entries["q1_descr"], "Заголовок")

    def test_rus_descr_uses_en_fallback_before_title(self):
        entries = dict(export_db0.quest_string_table_entries(
            "q1",
            {
                "title_ru": "RU",
                "descr_ru": "",
                "descr_en": "EN descr",
                "title_en": "EN title",
            },
            "rus",
        ))
        self.assertEqual(entries["q1_descr"], "EN descr")


class TestExportDb0StringTableExport(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.proj_dir = self.root / "projects"
        self.exp_dir = self.root / "exports"
        self.proj_dir.mkdir()
        self.exp_dir.mkdir()
        (self.proj_dir / "default").mkdir()
        (self.proj_dir / "default" / "project.anomaly").write_text(
            "{}", encoding="utf-8")
        _reset_state()

        self._patches = [
            mock.patch.object(es, "PROJECTS_DIR", self.proj_dir),
            mock.patch.object(es, "EXPORTS_DIR", self.exp_dir),
            mock.patch.object(
                settings_service, "load_settings",
                return_value={
                    "anomaly_path": "", "mo2_path": "",
                    "mods_output_path": str(self.exp_dir),
                }),
            mock.patch.object(
                es, "validate_write_target",
                lambda p, **kw: self.exp_dir),
            mock.patch.object(es, "_validate_quest_edits_for_export",
                              return_value={"ok": True, "errors": [], "warnings": [],
                                            "error_count": 0, "warn_count": 0}),
            mock.patch.object(
                export_bundle, "bundle_into_gamedata",
                return_value={
                    "errors": [], "warnings": [], "written_files": [],
                    "spawn_override_levels": [], "spawn_override_count": 0,
                    "quest_item_count": 0, "quest_item_sections": [],
                    "missing_meshes": [], "ltx_override_count": 0,
                    "ltx_override_files": [],
                }),
            mock.patch.object(
                export_bundle, "reference_validation",
                return_value={
                    "errors": [], "warnings": [],
                    "typechecker": {"ok": True, "checked": 0, "unresolved": []},
                }),
            mock.patch.object(
                db0_vfs, "get_global_vfs",
                return_value=type("V", (), {"total_archives": 0, "entries": {}})()),
            mock.patch.object(
                db0_vfs, "pack_directory_to_db0",
                side_effect=lambda src, out: (
                    Path(out).write_bytes(b"DB0"),
                    {"ok": True, "size_bytes": 3, "elapsed_ms": 1},
                )[1],
            ),
            mock.patch.object(db0_vfs, "read_db0_toc", return_value=[]),
            mock.patch.object(es, "run_spawn_and_load_check", return_value=None),
            mock.patch("project_service.load_manifest", return_value={}),
            mock.patch("project_service.save_manifest"),
            mock.patch("project_service.generate_lua_spawn_script",
                       return_value={"ok": True, "lua_code": "", "script_rel": ""}),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in reversed(self._patches):
            p.stop()
        self._tmp.cleanup()

    def _export_xml(self, quest_edits: dict) -> tuple[str, str]:
        asvc.CURRENT_STATE["quest_edits"] = quest_edits
        res = es.export_project_to_db0({
            "project": "default", "mod_name": "Mod", "deploy_target": "exports",
            "force": True,
        })
        self.assertTrue(res.get("ok"), res)
        eng = (self.proj_dir / "default" / "gamedata"
               / "configs" / "text" / "eng" / "st_mod.xml")
        rus = (self.proj_dir / "default" / "gamedata"
               / "configs" / "text" / "rus" / "st_mod.xml")
        return (
            eng.read_bytes().decode("cp1251", errors="replace"),
            rus.read_bytes().decode("cp1251", errors="replace"),
        )

    def test_export_uses_title_en_and_never_empty_text_nodes(self):
        eng, rus = self._export_xml({
            "only_en": {
                "title_en": "EN-only title",
                "descr_en": "EN-only descr",
            },
            "no_descr": {
                "title_en": "Title only",
            },
        })
        self.assertIn("EN-only title", eng)
        self.assertIn("EN-only descr", eng)
        for blob in (eng, rus):
            self.assertFalse(export_db0.string_table_xml_has_empty_text_nodes(blob))
            for m in re.finditer(r"<text>([^<]*)</text>", blob):
                self.assertTrue(m.group(1).strip(), f"empty text in: {blob[:200]!r}...")

    def test_whitespace_only_descr_not_exported_as_empty_tag(self):
        eng, _rus = self._export_xml({
            "q": {"title_en": "T", "descr_en": "   \t"},
        })
        self.assertNotIn("<text></text>", eng)
        self.assertIn("<text>T</text>", eng)


if __name__ == "__main__":
    unittest.main()
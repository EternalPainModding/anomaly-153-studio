#!/usr/bin/env python3
"""Regression tests for safe MO2/ZIP loadscreen exports.

The P1 bug: exporting custom loadscreen tips wrote a partial
``gamedata/configs/text/<lang>/ui_st_loadscreen.xml`` containing only
``ls_tip_1``.  X-Ray merges every ``text/<lang>/*.xml`` into one table and
later files win, so that partial file shadowed all 103 vanilla strings and
raw ids (``ls_header``, ``ls_tip_number20:``, ``ls_tip_20``) appeared on
the loading screen.

These tests exercise the real ``build_moddb_addon_zip`` archive (in a temp
root) and assert both languages:

* a full vanilla base is merged, never replaced by a partial table;
* a partial base is never shipped as ``ui_st_loadscreen.xml`` (a separate
  non-shadowing override is used instead, or a full fallback base is
  merged when available);
* the archive has no duplicate members and exactly one loadscreen payload
  per language.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(REPO))

import export_bundle  # noqa: E402
import export_collector  # noqa: E402
import loadscreen_export  # noqa: E402
import project_scope  # noqa: E402
import quest_logic_service  # noqa: E402
import settings_service  # noqa: E402

VANILLA_IDS = [f"ls_tip_{i}" for i in range(1, 102)]
ALL_VANILLA_IDS = ["ls_header", "ls_tip_number", *VANILLA_IDS]
assert len(ALL_VANILLA_IDS) == 103


def _build_base_bytes(lang: str) -> bytes:
    """Build a realistic 103-entry vanilla-style loadscreen table."""
    entries = {
        "ls_header": "S.T.A.L.K.E.R. Anomaly 1.5.3",
        "ls_tip_number": "Text #" if lang == "eng" else "Текст #",
    }
    for i in range(1, 102):
        entries[f"ls_tip_{i}"] = (
            f"Vanilla tip {i}" if lang == "eng"
            else f"Ванильный совет {i}")
    root = ET.Element("string_table")
    for string_id in ALL_VANILLA_IDS:
        node = ET.SubElement(root, "string", {"id": string_id})
        ET.SubElement(node, "text").text = entries[string_id]
    return ET.tostring(root, encoding="cp1251", xml_declaration=True)


def _custom_tips() -> dict:
    return {
        "ls_tip_1": {"eng": "CUSTOM ENG", "rus": "CUSTOM RUS"},
        "ls_tip_200": {"eng": "BRAND NEW ENG", "rus": "BRAND NEW RUS"},
    }


def _parse_entries(raw: bytes) -> dict:
    root = ET.fromstring(raw)
    return {
        node.get("id"): node.findtext("text") or ""
        for node in root.findall("string")
    }


class LoadscreenExportUnitTests(unittest.TestCase):
    def test_full_base_is_recognized_and_partial_is_rejected(self):
        full = loadscreen_export.parse_string_table(_build_base_bytes("eng"))
        self.assertTrue(loadscreen_export.is_full_loadscreen_base(full))
        partial = {"ls_tip_1": "Only one tip"}
        self.assertFalse(loadscreen_export.is_full_loadscreen_base(partial))
        short_full = dict(full)
        short_full.pop("ls_tip_101")
        self.assertFalse(loadscreen_export.is_full_loadscreen_base(short_full))
        short_full = dict(full)
        short_full.pop("ls_tip_50")
        self.assertFalse(loadscreen_export.is_full_loadscreen_base(short_full))

    def test_merge_preserves_every_base_string_and_applies_overrides(self):
        base = loadscreen_export.parse_string_table(_build_base_bytes("eng"))
        merged = loadscreen_export.merge_loadscreen_entries(
            base, _custom_tips(), "eng")
        self.assertEqual(len(merged), len(ALL_VANILLA_IDS) + 1)
        for string_id in ALL_VANILLA_IDS:
            self.assertIn(string_id, merged)
        self.assertEqual(merged["ls_tip_1"], "CUSTOM ENG")
        self.assertEqual(merged["ls_tip_200"], "BRAND NEW ENG")
        # Untouched vanilla tips keep their original values.
        self.assertEqual(merged["ls_tip_2"], "Vanilla tip 2")
        self.assertEqual(merged["ls_tip_101"], "Vanilla tip 101")

    def test_build_export_uses_merged_or_non_shadowing_override(self):
        full_bytes = _build_base_bytes("rus")
        merged_bytes, mode = loadscreen_export.build_loadscreen_export(
            full_bytes, _custom_tips(), "rus")
        self.assertEqual(mode, "merged")
        merged = _parse_entries(merged_bytes)
        self.assertEqual(len(merged), 104)
        self.assertEqual(merged["ls_tip_1"], "CUSTOM RUS")
        self.assertEqual(merged["ls_tip_200"], "BRAND NEW RUS")
        for string_id in ALL_VANILLA_IDS:
            self.assertIn(string_id, merged)

        partial_root = ET.Element("string_table")
        ET.SubElement(partial_root, "string", {"id": "ls_tip_1"}).text = "only"
        partial_bytes = ET.tostring(partial_root, encoding="cp1251",
                                   xml_declaration=True)
        fallback_bytes, fallback_mode = \
            loadscreen_export.build_loadscreen_export(
                partial_bytes, _custom_tips(), "rus")
        self.assertEqual(fallback_mode, "override")
        fallback = _parse_entries(fallback_bytes)
        self.assertEqual(set(fallback), {"ls_tip_1", "ls_tip_200"})
        self.assertNotIn("ls_header", fallback)
        self.assertNotIn("ls_tip_101", fallback)

    def test_serialize_roundtrip_russian_and_utf8_fallback(self):
        entries = {
            "ls_header": "S.T.A.L.K.E.R. Anomaly 1.5.3",
            "ls_tip_1": "Избегайте перегруза — это верная смерть в Зоне.",
            "ls_tip_200": "Emoji 😀 must survive",
        }
        raw = loadscreen_export.serialize_string_table(entries)
        self.assertEqual(loadscreen_export.parse_string_table(raw), entries)

    def test_xml_special_characters_roundtrip(self):
        entries = {
            "ls_header": "A & B < C > D \"quoted\" 'single'",
            "ls_tip_1": "1 < 2 && 3 > 2 — line\nbreak\ttab",
        }
        raw = loadscreen_export.serialize_string_table(entries)
        self.assertEqual(loadscreen_export.parse_string_table(raw), entries)


class ExportLoadscreenShadowingTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="anomaly_ls_export_")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "root"
        self.index = self.root / "index"
        self.configs = self.root / ".studio_cache" / "vfs_mount" / "configs"
        self.root.mkdir()
        self.index.mkdir()

        self._patches = [
            mock.patch.object(quest_logic_service, "ROOT", self.root),
            mock.patch.object(quest_logic_service, "INDEX_DIR", self.index),
            mock.patch.object(quest_logic_service, "CONFIGS", self.configs),
            mock.patch.object(project_scope, "active_project_id",
                              return_value="default"),
            mock.patch.object(
                export_collector, "collect_project_export_payload",
                return_value={
                    "ok": True, "errors": [], "warnings": [],
                    "gamedata_files": {},
                    "tasks_ltx_rel": "configs/misc/task/tm_custom.ltx",
                }),
            mock.patch.object(
                export_bundle, "bundle_into_gamedata",
                return_value={
                    "ok": True, "errors": [], "warnings": [],
                    "written_files": [],
                    "spawn_override_count": 0, "quest_item_count": 0,
                }),
            mock.patch.object(
                export_bundle, "reference_validation",
                return_value={"ok": True, "errors": [], "warnings": []}),
            mock.patch.object(
                settings_service, "load_settings",
                return_value={"anomaly_path": "", "mods_output_path": ""}),
        ]
        for patch in self._patches:
            patch.start()
        self.addCleanup(lambda: [p.stop() for p in reversed(self._patches)])

    def _write_configs(self, lang: str, raw: bytes) -> None:
        target = self.configs / "text" / lang / "ui_st_loadscreen.xml"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)

    def _write_game_base(self, game_root: Path, lang: str, raw: bytes) -> None:
        target = (game_root / "gamedata" / "configs" / "text" / lang
                  / "ui_st_loadscreen.xml")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)

    def _export(self, tips: dict, *, include_loadscreen: bool = True):
        (self.index / "loadscreen_custom.json").write_text(
            json.dumps(tips), encoding="utf-8")
        payload = {
            "mod_name": "Loadscreen_Regression",
            "version": "1.0.0",
            "author": "Tester",
            "description": "loadscreen shadowing regression",
            "include_loadscreen": include_loadscreen,
        }
        return quest_logic_service.build_moddb_addon_zip(payload)

    def _zip_members(self, res: dict) -> dict:
        self.assertTrue(res.get("ok"), msg=res)
        zip_path = Path(res["zip_path"])
        with zipfile.ZipFile(zip_path) as zf:
            names = zf.namelist()
            self.assertEqual(len(names), len(set(names)),
                             f"duplicate zip entries: {names}")
            self.assertEqual(res["included_files"], names)
            return {name: zf.read(name) for name in names
                    if "loadscreen" in name.lower()}

    def _assert_single_full_loadscreen_per_language(self, members: dict,
                                                   custom: dict):
        for lang in ("eng", "rus"):
            merged_arc = (f"gamedata/configs/text/{lang}/ui_st_loadscreen.xml")
            override_arc = (
                "gamedata/configs/text/"
                f"{lang}/zz_anomaly_studio_loadscreen_overrides.xml")
            self.assertIn(merged_arc, members,
                          f"{lang}: expected merged loadscreen table")
            self.assertNotIn(override_arc, members,
                             f"{lang}: unexpected separate override file")
            entries = _parse_entries(members[merged_arc])
            self.assertEqual(len(entries), len(ALL_VANILLA_IDS) + 1)
            self.assertEqual(len(entries), len(set(entries)))
            for string_id in ALL_VANILLA_IDS:
                self.assertIn(string_id, entries,
                              f"{lang}: vanilla {string_id} was lost")
            self.assertEqual(entries["ls_tip_1"], custom["ls_tip_1"][lang])
            self.assertEqual(entries["ls_tip_200"],
                             custom["ls_tip_200"][lang])

    def test_full_base_merged_for_eng_and_rus_without_shadowing(self):
        for lang in ("eng", "rus"):
            self._write_configs(lang, _build_base_bytes(lang))
        res = self._export(_custom_tips())
        members = self._zip_members(res)
        self._assert_single_full_loadscreen_per_language(
            members, _custom_tips())

    def test_partial_base_is_never_shipped_as_ui_st_loadscreen(self):
        root = ET.Element("string_table")
        ET.SubElement(root, "string", {"id": "ls_tip_1"}).text = "only one"
        partial = ET.tostring(root, encoding="cp1251", xml_declaration=True)
        for lang in ("eng", "rus"):
            self._write_configs(lang, partial)
        res = self._export(_custom_tips())
        members = self._zip_members(res)
        for lang in ("eng", "rus"):
            self.assertNotIn(
                f"gamedata/configs/text/{lang}/ui_st_loadscreen.xml",
                members,
                f"{lang}: partial ui_st_loadscreen.xml would shadow vanilla")
            override_arc = (
                "gamedata/configs/text/"
                f"{lang}/zz_anomaly_studio_loadscreen_overrides.xml")
            self.assertIn(override_arc, members)
            entries = _parse_entries(members[override_arc])
            self.assertEqual(set(entries), {"ls_tip_1", "ls_tip_200"})
            self.assertNotIn("ls_header", entries)
            self.assertNotIn("ls_tip_number", entries)
            self.assertNotIn("ls_tip_101", entries)

    def test_partial_configs_falls_back_to_full_game_base(self):
        game_root = self.root / "game_install"
        for lang in ("eng", "rus"):
            self._write_configs(lang, b"<string_table></string_table>")
            self._write_game_base(game_root, lang, _build_base_bytes(lang))
        with mock.patch.object(
                settings_service, "load_settings",
                return_value={"anomaly_path": str(game_root),
                              "mods_output_path": ""}):
            res = self._export(_custom_tips())
        members = self._zip_members(res)
        self._assert_single_full_loadscreen_per_language(
            members, _custom_tips())

    def test_include_loadscreen_without_tips_adds_no_partial_shadow(self):
        for lang in ("eng", "rus"):
            self._write_configs(lang, _build_base_bytes(lang))
        res = self._export({}, include_loadscreen=True)
        members = self._zip_members(res)
        loadscreen_members = [
            name for name in members if "loadscreen" in name.lower()
        ]
        self.assertEqual(loadscreen_members, [],
                         "no tips means no loadscreen override should ship")
        # The vanilla table is untouched by the export.
        for lang in ("eng", "rus"):
            self.assertNotIn(
                f"gamedata/configs/text/{lang}/ui_st_loadscreen.xml",
                members)

    def test_custom_text_with_xml_specials_is_preserved(self):
        tips = {
            "ls_tip_1": {
                "eng": 'A & B < C > D "quoted"',
                "rus": "1 < 2 && 3 > 2 — строка\nbreak",
            }
        }
        for lang in ("eng", "rus"):
            self._write_configs(lang, _build_base_bytes(lang))
        res = self._export(tips)
        members = self._zip_members(res)
        for lang in ("eng", "rus"):
            entries = _parse_entries(
                members[f"gamedata/configs/text/{lang}/ui_st_loadscreen.xml"])
            self.assertEqual(entries["ls_tip_1"], tips["ls_tip_1"][lang])

    def test_invalid_control_char_fails_closed_before_zip_write(self):
        tips = {"ls_tip_1": {"eng": "bad\u0000text", "rus": "ok"}}
        for lang in ("eng", "rus"):
            self._write_configs(lang, _build_base_bytes(lang))
        res = self._export(tips)
        self.assertFalse(res.get("ok"))
        self.assertEqual(res.get("code"), "LOADSCREEN_EXPORT_FAILED")
        self.assertIn("loadscreen", res.get("error", "").lower())


if __name__ == "__main__":
    unittest.main()
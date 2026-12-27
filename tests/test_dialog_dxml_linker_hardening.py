"""Adversarial hardening tests for dialog XML/string-table export."""
import pathlib
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import dialog_dxml_linker_service as linker  # noqa: E402
import export_collector  # noqa: E402
import path_security as ps  # noqa: E402


def _parse_st(xml_text):
    return ET.fromstring(
        xml_text.replace('encoding="windows-1251"', 'encoding="utf-8"'))


class TestDialogBundleHardening(unittest.TestCase):
    def test_whitespace_and_control_text_never_emits_empty_text(self):
        res = linker.build_safe_dialog_bundle({
            "mod_slug": "hard",
            "write_files": False,
            "strings": {
                "st_blanks": {"eng": "   ", "rus": "\n\t"},
                "st_ctrl": {"eng": "a\x01b\x0bc", "rus": "ok"},
            },
            "dialogs": [{
                "id": "dlg_hard",
                "phrases": [
                    {"id": "0", "text_en": "   ", "text_ru": "\x02",
                     "next": ["1"]},
                    {"id": "1", "text_en": "Done\x00 now", "text_ru": "  "},
                ],
            }],
        })
        self.assertTrue(res["ok"], res["verification"])
        for key in ("string_table_eng_xml", "string_table_rus_xml"):
            xml = res[key]
            self.assertNotIn("\x00", xml)
            self.assertNotIn("\x01", xml)
            root = _parse_st(xml)
            for s_el in root.findall("string"):
                text = (s_el.find("text").text or "").strip()
                self.assertTrue(text, f"empty <text> for {s_el.attrib}")

    def test_weird_phrase_ids_yield_valid_string_ids(self):
        long_pid = "phr " + ("x" * 150)
        res = linker.build_safe_dialog_bundle({
            "mod_slug": "weird",
            "write_files": False,
            "dialogs": [{
                "id": "dlg weird!",
                "phrases": [
                    {"id": "0", "text_en": "Hello", "next": [long_pid]},
                    {"id": long_pid, "text_en": "Bye"},
                ],
            }],
        })
        self.assertTrue(res["ok"], res["verification"])
        for tid in res["text_ids"]:
            self.assertRegex(tid, r"^[A-Za-z0-9_.\-]{1,96}$")
            self.assertIn(tid, res["strings"]["eng"])
            self.assertIn(tid, res["strings"]["rus"])

    def test_verify_rejects_empty_and_duplicate_string_rows(self):
        empty_st = (
            '<?xml version="1.0" encoding="windows-1251" ?>\n'
            '<string_table><string id="st_x"><text>  </text></string>'
            '</string_table>')
        dup_st = (
            '<?xml version="1.0" encoding="windows-1251" ?>\n'
            '<string_table>'
            '<string id="st_x"><text>A</text></string>'
            '<string id="st_x"><text>B</text></string>'
            '</string_table>')
        ok_st = (
            '<?xml version="1.0" encoding="windows-1251" ?>\n'
            '<string_table><string id="st_x"><text>A</text></string>'
            '</string_table>')
        frag = (
            '<!-- frag -->\n<dialog id="d"><phrase_list>'
            '<phrase id="0"><text>st_x</text></phrase>'
            '</phrase_list></dialog>\n')
        lvl = ('<?xml version="1.0" encoding="windows-1251" ?>\n'
               '<game_dialogs>\n</game_dialogs>\n')
        bad = linker.verify_dialog_bundle(frag, lvl, empty_st, ok_st, "mod")
        self.assertFalse(bad["verified"])
        self.assertTrue(any("empty <text>" in e for e in bad["errors"]))
        dup = linker.verify_dialog_bundle(frag, lvl, ok_st, dup_st, "mod")
        self.assertFalse(dup["verified"])
        self.assertTrue(any("duplicate id" in e for e in dup["errors"]))

    def test_unverified_bundle_writes_nothing(self):
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(
                    linker, "verify_dialog_bundle",
                    return_value={"verified": False, "errors": ["bad"]}):
                res = linker.build_safe_dialog_bundle({
                    "mod_slug": "broken",
                    "root_dir": td,
                    "output_dir": str(pathlib.Path(td) / "out"),
                    "write_files": True,
                })
            self.assertFalse(res["ok"])
            self.assertEqual(res["code"], "DIALOG_BUNDLE_UNVERIFIED")
            self.assertEqual(res["written_files"], [])
            out = pathlib.Path(td) / "out"
            self.assertFalse(out.exists() and any(out.rglob("*")))


class TestExportCollectorDialogFlow(unittest.TestCase):
    def test_phrases_only_entry_keeps_dialog_store_key_as_id(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            state = {"dialog_edits": {"dlg_store_key": {
                "project": "proj",
                "phrases": [
                    {"id": "1", "text_en": "   ", "text_ru": "\x01text",
                     "next": []},
                ],
            }}}
            payload = export_collector.collect_project_export_payload(
                project="proj", state=state,
                projects_dir=root / "projects", mod_name="mod",
                level="l01_escape", root_dir=root)
            self.assertTrue(payload["ok"], payload["errors"])
            frag = payload["gamedata_files"][
                "configs/gameplay/dialogs_mod.xml"].decode("cp1251")
            self.assertIn('id="dlg_store_key"', frag)
            self.assertNotIn("dlg_mod_1", frag)
            for lang in ("eng", "rus"):
                xml = payload["gamedata_files"][
                    f"configs/text/{lang}/st_dialogs_mod.xml"].decode("cp1251")
                self.assertNotIn("\x01", xml)
                parsed = _parse_st(xml)
                for s_el in parsed.findall("string"):
                    self.assertTrue(
                        (s_el.find("text").text or "").strip())


class TestXmlSafeEscaping(unittest.TestCase):
    def test_control_chars_removed_but_whitespace_kept(self):
        self.assertEqual(ps.xml_safe_text("a\x00b\x1fc\t\r\n"),
                         "abc\t\r\n")
        self.assertEqual(ps.escape_xml_text("a\x02<&>"),
                         "a&lt;&amp;&gt;")
        self.assertEqual(ps.escape_xml_attr('a"\x00b'),
                         "a&quot;b")


if __name__ == "__main__":
    unittest.main()

"""R1 regression: renaming a loadscreen tip must not leave a ghost entry.

Genuine bug probed before the fix: the save payload only carried the new id,
so the writer added the new override/XML entry but left the old one in
loadscreen_custom.json and in both ui_st_loadscreen.xml files.  The tip list
then showed two entries with the same text (the old id plus the new id), and
re-saving under the old id could resurrect it.

The regression tests prove the fix:
  * renaming with ``previousId`` removes the old id from both XMLs and the
    override index in one atomic commit; the list shows only the new id;
  * renaming back works and leaves exactly one entry;
  * renaming onto a different tip's id (override or base XML) is refused with
    409 and writes nothing (old files byte-identical);
  * a text-only edit that keeps the id (with previousId == id) still saves and
    does not remove anything.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import quest_logic_loadscreen as ls  # noqa: E402
import quest_logic_service as svc  # noqa: E402

XML_TEMPLATE = (
    '<?xml version="1.0" encoding="windows-1251"?>\n'
    '<string_table>{body}</string_table>\n'
)


def _write_xml(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(XML_TEMPLATE.format(body=body).encode("cp1251"))


class _RenameSetup:
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.index = self.root / "index"
        self.configs = self.root / "configs"
        self.index.mkdir()
        self.xml_en = self.configs / "text" / "eng" / "ui_st_loadscreen.xml"
        self.xml_ru = self.configs / "text" / "rus" / "ui_st_loadscreen.xml"
        _write_xml(self.xml_en, '<string id="ls_tip_1"><text>old eng</text></string>')
        _write_xml(self.xml_ru, '<string id="ls_tip_1"><text>old rus</text></string>')
        self.custom = self.index / "loadscreen_custom.json"
        self.custom.write_text("{}", encoding="utf-8")

        self.old_index = svc.INDEX_DIR
        self.old_configs = svc.CONFIGS
        svc.INDEX_DIR = self.index
        svc.CONFIGS = self.configs
        self.addCleanup(setattr, svc, "INDEX_DIR", self.old_index)
        self.addCleanup(setattr, svc, "CONFIGS", self.old_configs)

    def snapshot(self):
        return {
            "custom": self.custom.read_bytes(),
            "eng": self.xml_en.read_bytes(),
            "rus": self.xml_ru.read_bytes(),
        }

    def ids(self):
        return [t["id"] for t in ls.get_loadscreen_tips()]

    def save(self, payload):
        return ls.save_loadscreen_tip(payload)


class LoadscreenTipRenameTests(_RenameSetup, unittest.TestCase):
    def test_rename_removes_old_id_from_override_and_both_xmls(self):
        self.assertTrue(self.save({"id": "ls_tip_1", "eng": "One", "rus": "Uno"})["ok"])
        self.assertIn("ls_tip_1", self.ids())

        before = self.snapshot()
        result = self.save({
            "id": "ls_tip_2", "eng": "Two", "rus": "Dos", "previousId": "ls_tip_1",
        })
        self.assertTrue(result.get("ok"), result)

        ids = self.ids()
        self.assertIn("ls_tip_2", ids)
        self.assertNotIn("ls_tip_1", ids, "old id must not survive as a ghost entry")
        tip2 = next(t for t in ls.get_loadscreen_tips() if t["id"] == "ls_tip_2")
        self.assertEqual(tip2["eng"], "Two")
        self.assertEqual(tip2["rus"], "Dos")

        ov = json.loads(self.custom.read_text(encoding="utf-8"))
        self.assertNotIn("ls_tip_1", ov)
        self.assertIn("ls_tip_2", ov)
        self.assertNotIn(b'id="ls_tip_1"', self.xml_en.read_bytes())
        self.assertNotIn(b'id="ls_tip_1"', self.xml_ru.read_bytes())
        self.assertIn(b'id="ls_tip_2"', self.xml_en.read_bytes())
        self.assertNotEqual(before["eng"], self.xml_en.read_bytes())

    def test_rename_back_leaves_exactly_one_entry(self):
        self.assertTrue(self.save({"id": "ls_tip_1", "eng": "One", "rus": "Uno"})["ok"])
        self.assertTrue(self.save({
            "id": "ls_tip_2", "eng": "Two", "rus": "Dos", "previousId": "ls_tip_1",
        })["ok"])
        self.assertTrue(self.save({
            "id": "ls_tip_1", "eng": "One again", "rus": "Uno again",
            "previousId": "ls_tip_2",
        })["ok"])

        tips = [t for t in ls.get_loadscreen_tips() if t["id"] in ("ls_tip_1", "ls_tip_2")]
        self.assertEqual([t["id"] for t in tips], ["ls_tip_1"])
        self.assertEqual(tips[0]["eng"], "One again")
        ov = json.loads(self.custom.read_text(encoding="utf-8"))
        self.assertEqual(set(ov), {"ls_tip_1"})

    def test_rename_onto_another_tip_id_is_refused_without_partial_write(self):
        self.assertTrue(self.save({"id": "ls_tip_1", "eng": "One", "rus": "Uno"})["ok"])
        self.assertTrue(self.save({"id": "ls_tip_2", "eng": "Two", "rus": "Dos"})["ok"])
        before = self.snapshot()

        result = self.save({
            "id": "ls_tip_2", "eng": "Hijack", "rus": "Hi",
            "previousId": "ls_tip_1",
        })
        self.assertFalse(result.get("ok"))
        self.assertEqual(result.get("code"), "LOADSCREEN_DUPLICATE_ID")
        self.assertEqual(result.get("http_status"), 409)
        self.assertEqual(self.snapshot(), before, "refused rename must write nothing")

        tips = {t["id"]: t for t in ls.get_loadscreen_tips()}
        self.assertEqual(tips["ls_tip_1"]["eng"], "One")
        self.assertEqual(tips["ls_tip_2"]["eng"], "Two")

    def test_rename_onto_a_base_xml_id_not_in_overrides_is_refused(self):
        # ls_tip_1 exists in the XML but is not in the override index; it is
        # still a real tip in the list, so it must not be hijacked by a rename.
        self.assertTrue(self.save({"id": "ls_tip_2", "eng": "Two", "rus": "Dos"})["ok"])
        before = self.snapshot()

        result = self.save({
            "id": "ls_tip_1", "eng": "Hijack", "rus": "Hi",
            "previousId": "ls_tip_2",
        })
        self.assertFalse(result.get("ok"))
        self.assertEqual(result.get("code"), "LOADSCREEN_DUPLICATE_ID")
        self.assertEqual(result.get("http_status"), 409)
        self.assertEqual(self.snapshot(), before, "refused rename must write nothing")

    def test_text_only_edit_with_same_id_still_saves_and_removes_nothing(self):
        self.assertTrue(self.save({"id": "ls_tip_1", "eng": "One", "rus": "Uno"})["ok"])
        before_ids = self.ids()
        before_ov_keys = set(json.loads(self.custom.read_text(encoding="utf-8")))

        result = self.save({
            "id": "ls_tip_1", "eng": "One edited", "rus": "Uno edited",
            "previousId": "ls_tip_1",
        })
        self.assertTrue(result.get("ok"), result)
        self.assertEqual(self.ids(), before_ids, "same-id edit must not add/remove ids")
        self.assertEqual(
            set(json.loads(self.custom.read_text(encoding="utf-8"))), before_ov_keys)
        tips = [t for t in ls.get_loadscreen_tips() if t["id"] == "ls_tip_1"]
        self.assertEqual(len(tips), 1)
        self.assertEqual(tips[0]["eng"], "One edited")


if __name__ == "__main__":
    unittest.main()

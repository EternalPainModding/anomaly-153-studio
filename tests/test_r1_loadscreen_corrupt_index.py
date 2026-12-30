#!/usr/bin/env python3
"""R1 bug hunt: corrupt loading-screen override indexes must fail closed.

Commit ee6179f added a strict writer and claimed a corrupt override index is
refused instead of silently reset.  The existing test covered a valid-JSON
non-object root, but an index with invalid JSON syntax (or invalid UTF-8)
still escaped ``prepare_tip`` as an unhandled ``JSONDecodeError`` /
``UnicodeDecodeError`` instead of the structured ``LOADSCREEN_CORRUPT``
refusal.  These tests pin the fail-closed behaviour, the HTTP mapping and
the fact that nothing is written, and confirm a valid index still saves.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import quest_logic_loadscreen as ls  # noqa: E402
import quest_logic_service as svc  # noqa: E402
import server  # noqa: E402

XML_TEMPLATE = (
    '<?xml version="1.0" encoding="windows-1251"?>\n'
    '<string_table><string id="ls_tip_1"><text>old</text></string></string_table>\n'
)


class CorruptLoadscreenIndexTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.index = self.root / "index"
        self.configs = self.root / "configs"
        self.index.mkdir()
        self.xml_en = self.configs / "text" / "eng" / "ui_st_loadscreen.xml"
        self.xml_ru = self.configs / "text" / "rus" / "ui_st_loadscreen.xml"
        for path in (self.xml_en, self.xml_ru):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(XML_TEMPLATE.encode("cp1251"))
        self.custom = self.index / "loadscreen_custom.json"
        self.before_en = self.xml_en.read_bytes()
        self.before_ru = self.xml_ru.read_bytes()
        self._patches = [
            mock.patch.object(svc, "INDEX_DIR", self.index),
            mock.patch.object(svc, "CONFIGS", self.configs),
        ]
        for patcher in self._patches:
            patcher.start()
        self.addCleanup(lambda: [p.stop() for p in self._patches])

    def _corrupt(self, raw: bytes) -> None:
        self.custom.write_bytes(raw)
        self.corrupt_bytes = raw

    def _assert_nothing_written(self):
        self.assertEqual(self.xml_en.read_bytes(), self.before_en)
        self.assertEqual(self.xml_ru.read_bytes(), self.before_ru)
        self.assertEqual(self.custom.read_bytes(), self.corrupt_bytes)

    def _save(self):
        return ls.save_loadscreen_tip(
            {"id": "ls_tip_1", "eng": "New eng", "rus": "New rus"})

    def test_invalid_json_syntax_is_refused_structured(self):
        self._corrupt(b'{not valid json')
        res = self._save()
        self.assertFalse(res["ok"], res)
        self.assertEqual(res["code"], "LOADSCREEN_CORRUPT")
        self.assertEqual(res["http_status"], 500)
        self.assertIn("corrupt", res["error"].lower())
        self._assert_nothing_written()

    def test_invalid_utf8_is_refused_structured(self):
        self._corrupt(b'\xff\xfe{not json')
        res = self._save()
        self.assertFalse(res["ok"], res)
        self.assertEqual(res["code"], "LOADSCREEN_CORRUPT")
        self.assertEqual(res["http_status"], 500)
        self._assert_nothing_written()

    def test_route_maps_corrupt_index_to_500(self):
        self._corrupt(b'{not valid json')
        raw = json.dumps(
            {"id": "ls_tip_1", "eng": "New eng", "rus": "New rus"}).encode()
        status, _ctype, body = server.dispatch_inprocess_request(
            "POST", "/api/save_loadscreen_tip", raw)
        self.assertEqual(status, 500)
        data = json.loads(body)
        self.assertFalse(data["ok"])
        self.assertEqual(data["code"], "LOADSCREEN_CORRUPT")
        self._assert_nothing_written()

    def test_valid_index_still_saves(self):
        self.custom.write_text(
            json.dumps({"keep": {"eng": "keep", "rus": "keep",
                                 "project": "default"}}, ensure_ascii=False),
            encoding="utf-8")
        res = self._save()
        self.assertTrue(res["ok"], res)
        stored = json.loads(self.custom.read_text(encoding="utf-8"))
        self.assertEqual(stored["ls_tip_1"]["eng"], "New eng")
        self.assertEqual(stored["ls_tip_1"]["rus"], "New rus")
        self.assertIn("keep", stored)
        self.assertIn("New eng",
                      self.xml_en.read_text(encoding="cp1251"))


if __name__ == "__main__":
    unittest.main()
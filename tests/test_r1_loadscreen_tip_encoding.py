"""R1 bug hunt: loading-screen tip save encoding / atomicity.

Subsystem: backend/quest_logic_loadscreen.py (POST /api/save_loadscreen_tip,
also reachable from quest_logic_service.save_loadscreen_tip), with the new
strict/transaction helper backend/quest_logic_loadscreen_write.py.

Genuine bug probed before the fix:
The writer read ui_st_loadscreen.xml, substituted the new text and wrote it
back with ``cp1251`` + ``errors="replace"`` while the override JSON was
already updated.  A character the X-Ray code page cannot represent (emoji,
CJK, some symbols) was silently rewritten as "?" in the XML the game reads,
yet the API returned ``ok: true`` -- silent data loss with a success
response.  A failure writing the second XML also left the override index
already updated.

The regression tests prove the fix:
  * an unencodable tip is refused with a typed 400 and writes nothing
    (both XMLs and the override index byte-identical);
  * a bad Russian tip does not partially update the English XML;
  * cp1251-representable text (Cyrillic) still saves and round-trips;
  * a brand-new id is still appended before </string_table>;
  * non-string text/id and empty text are rejected without writes;
  * a corrupt override index is refused instead of silently reset;
  * a failure mid-commit rolls the override index and both XMLs back.

All cp1251-representable data behaves exactly as before.
"""
from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import quest_logic_loadscreen as ls  # noqa: E402
import quest_logic_loadscreen_write as lw  # noqa: E402
import quest_logic_service as svc  # noqa: E402

XML_TEMPLATE = (
    '<?xml version="1.0" encoding="windows-1251"?>\n'
    '<string_table>{body}</string_table>\n'
)


def _write_xml(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(XML_TEMPLATE.format(body=body).encode("cp1251"))


class _LoadscreenTipSetup:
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
        self.custom.write_text(
            json.dumps({"keep": {"eng": "keep", "rus": "keep",
                                 "project": "default"}}, ensure_ascii=False),
            encoding="utf-8",
        )

        self.old_index = svc.INDEX_DIR
        self.old_configs = svc.CONFIGS
        svc.INDEX_DIR = self.index
        svc.CONFIGS = self.configs
        self.addCleanup(setattr, svc, "INDEX_DIR", self.old_index)
        self.addCleanup(setattr, svc, "CONFIGS", self.old_configs)

        self.before_en = self.xml_en.read_bytes()
        self.before_ru = self.xml_ru.read_bytes()
        self.before_custom = self.custom.read_bytes()


class LoadscreenTipEncodingTests(_LoadscreenTipSetup, unittest.TestCase):
    def _save(self, payload):
        return ls.save_loadscreen_tip(payload)

    def test_unencodable_tip_is_refused_and_writes_nothing(self):
        res = self._save({"id": "ls_tip_1",
                          "eng": "Smiley \U0001F600 tip",
                          "rus": "Smiley \U0001F600 tip"})
        self.assertFalse(res["ok"], res)
        self.assertEqual(res["code"], "STRING_ENCODING_NOT_REPRESENTABLE")
        self.assertEqual(res["http_status"], 400)
        self.assertEqual(self.xml_en.read_bytes(), self.before_en)
        self.assertEqual(self.xml_ru.read_bytes(), self.before_ru)
        self.assertEqual(self.custom.read_bytes(), self.before_custom)
        # The old text survives untouched (no silent "?" substitution).
        self.assertIn("old eng", self.xml_en.read_text(encoding="cp1251"))
        self.assertIn("old rus", self.xml_ru.read_text(encoding="cp1251"))

    def test_bad_russian_does_not_partially_update_english(self):
        # Before the fix the English XML was already rewritten with "fine"
        # (and a "?" in Russian) while ok=True.  Now neither file moves.
        res = self._save({"id": "ls_tip_1", "eng": "fine",
                          "rus": "bad \U0001F600"})
        self.assertEqual(res["code"], "STRING_ENCODING_NOT_REPRESENTABLE")
        self.assertEqual(self.xml_en.read_bytes(), self.before_en)
        self.assertEqual(self.xml_ru.read_bytes(), self.before_ru)
        self.assertEqual(self.custom.read_bytes(), self.before_custom)

    def test_cp1251_representable_text_still_saves_and_round_trips(self):
        res = self._save({"id": "ls_tip_1",
                          "eng": "New tip",
                          "rus": "Новая подсказка"})
        self.assertTrue(res, res)
        self.assertEqual(res["id"], "ls_tip_1")
        self.assertEqual(res["eng"], "New tip")
        self.assertEqual(res["rus"], "Новая подсказка")
        self.assertIn("New tip", self.xml_en.read_text(encoding="cp1251"))
        self.assertIn("Новая подсказка",
                      self.xml_ru.read_text(encoding="cp1251"))
        stored = json.loads(self.custom.read_text(encoding="utf-8"))
        self.assertEqual(stored["ls_tip_1"]["eng"], "New tip")
        self.assertEqual(stored["ls_tip_1"]["rus"], "Новая подсказка")
        self.assertIn("keep", stored)

    def test_new_id_is_appended_before_string_table_close(self):
        res = self._save({"id": "ls_tip_9",
                          "eng": "Brand new",
                          "rus": "Новое"})
        self.assertTrue(res, res)
        en = self.xml_en.read_text(encoding="cp1251")
        self.assertIn('id="ls_tip_9"', en)
        self.assertIn("Brand new", en)
        self.assertTrue(en.rstrip().endswith("</string_table>"))

    def test_non_string_and_empty_inputs_are_rejected_without_writes(self):
        cases = [
            {"id": "ls_tip_1", "eng": 123, "rus": "ok"},
            {"id": "ls_tip_1", "eng": "ok", "rus": None},
            {"id": 42, "eng": "ok", "rus": "ok"},
            {"id": "ls_tip_1", "eng": "   ", "rus": ""},
            {"id": "", "eng": "ok", "rus": "ok"},
        ]
        for payload in cases:
            with self.subTest(payload=payload):
                res = self._save(payload)
                self.assertFalse(res["ok"], res)
                self.assertEqual(res["code"], "INVALID_TIP_INPUT")
                self.assertEqual(res["http_status"], 400)
                self.assertEqual(self.xml_en.read_bytes(), self.before_en)
                self.assertEqual(self.xml_ru.read_bytes(), self.before_ru)
                self.assertEqual(self.custom.read_bytes(), self.before_custom)

    def test_corrupt_override_index_is_refused_not_reset(self):
        self.custom.write_text('["not", "an", "object"]', encoding="utf-8")
        res = self._save({"id": "ls_tip_1",
                          "eng": "New",
                          "rus": "Новый"})
        self.assertFalse(res["ok"], res)
        self.assertEqual(res["code"], "LOADSCREEN_CORRUPT")
        self.assertEqual(res["http_status"], 500)
        self.assertEqual(self.custom.read_text(encoding="utf-8"),
                         '["not", "an", "object"]')
        self.assertEqual(self.xml_en.read_bytes(), self.before_en)

    def test_commit_failure_rolls_back_index_and_xmls(self):
        calls = {"n": 0}
        real_write_bytes = lw.atomic_write_bytes

        def flaky_write_bytes(path, data, **kwargs):
            calls["n"] += 1
            if calls["n"] == 2:  # second XML write fails mid-commit
                raise OSError("disk full")
            return real_write_bytes(path, data, **kwargs)

        with patch.object(lw, "atomic_write_bytes", flaky_write_bytes):
            res = self._save({"id": "ls_tip_1",
                              "eng": "New eng",
                              "rus": "New rus"})
        self.assertFalse(res["ok"], res)
        self.assertEqual(res["code"], "LOADSCREEN_WRITE_FAILED")
        self.assertEqual(res["http_status"], 500)
        self.assertEqual(self.xml_en.read_bytes(), self.before_en)
        self.assertEqual(self.xml_ru.read_bytes(), self.before_ru)
        self.assertEqual(self.custom.read_bytes(), self.before_custom)


class LoadscreenTipRouteTests(_LoadscreenTipSetup, unittest.TestCase):
    """The service error must reach the HTTP client as 400, not 200."""

    def test_route_maps_encoding_failure_to_400(self):
        import routes.quest_dialog as quest_dialog  # noqa: E402
        import server  # noqa: E402

        class FakeHandler:
            def __init__(self):
                self.sent = []

            def send_json(self, payload, status=200):
                self.sent.append((payload, status))

            def send_service_json(self, payload):
                self.send_json(payload, 200 if payload.get("ok") else 400)

        handler = FakeHandler()
        with patch.object(server.quest_logic_service,
                          "save_loadscreen_tip",
                          side_effect=ls.save_loadscreen_tip):
            handled = quest_dialog.handle_post(
                handler, "/api/save_loadscreen_tip",
                {"id": "ls_tip_1", "eng": "Smiley \U0001F600", "rus": "ok"})
        self.assertTrue(handled)
        self.assertEqual(len(handler.sent), 1)
        payload, status = handler.sent[0]
        self.assertEqual(status, 400)
        self.assertEqual(payload["code"], "STRING_ENCODING_NOT_REPRESENTABLE")
        self.assertFalse(payload["ok"])


if __name__ == "__main__":
    unittest.main()
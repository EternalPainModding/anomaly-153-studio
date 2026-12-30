#!/usr/bin/env python3
"""R1 bug hunt: dialog bundle writes must be strict and all-or-nothing.

``build_safe_dialog_bundle(..., write_files=True)`` used to encode each
file with ``errors="replace"`` and then write it immediately.  A cp1251
unrepresentable character (emoji/CJK) therefore shipped as "?" while the
caller still got ``ok=True``; if the failure came late, earlier files
had already been written.  The builder now pre-encodes the whole bundle
with the strict, rollback-safe dialog writer before touching disk.

These tests execute the real linker/writer (no source greps, no mocks of
the encoding itself) and pin the contract:

* unrepresentable text in either language -> typed refusal, ok=False,
  zero files written (no partial bundle);
* representable cp1251 text still writes real cp1251 bytes (positive
  control, so strictness is not implemented by refusing everything);
* the in-memory bundle still carries the original text when
  write_files=False (generation is not the broken part).
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import dialog_dxml_service  # noqa: E402


class TestDialogBundleStrictWriteEncoding(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="r1_dialog_write_enc_")
        self.root = Path(self._tmp.name)
        self._old_default_root = dialog_dxml_service.DEFAULT_ROOT
        dialog_dxml_service.DEFAULT_ROOT = str(self.root)
        self.addCleanup(self._restore)
        self.addCleanup(self._tmp.cleanup)

    def _restore(self):
        dialog_dxml_service.DEFAULT_ROOT = self._old_default_root

    def _build(self, text_en, text_ru, *, write_files):
        return dialog_dxml_service.build_safe_dialog_bundle({
            "root_dir": str(self.root),
            "level_name": "l01_escape",
            "mod_slug": "strict_write_enc",
            "output_dir": str(self.root / "out"),
            "write_files": write_files,
            "dialogs": [{
                "id": "dlg_strict",
                "phrases": [
                    {"id": "0", "text_en": text_en, "text_ru": text_ru,
                     "next": []},
                    {"id": "1", "text_en": "done", "text_ru": "готово",
                     "next": []},
                ],
            }],
        })

    def _files_written(self):
        out = self.root / "out"
        if not out.exists():
            return []
        return sorted(p for p in out.rglob("*") if p.is_file())

    def test_unrepresentable_english_text_fails_closed_and_writes_nothing(self):
        # Emoji is XML-legal but not representable in cp1251.
        res = self._build("Hello \U0001F600 world", "Привет мир",
                          write_files=True)
        self.assertFalse(res.get("ok"), res)
        self.assertEqual(res.get("code"),
                         "DIALOG_ENCODING_NOT_REPRESENTABLE", res)
        self.assertEqual(res.get("written_files"), [], res)
        self.assertEqual(self._files_written(), [],
                         "partial bundle was written before the encoding failure")

    def test_unrepresentable_russian_text_fails_closed_and_writes_nothing(self):
        res = self._build("Hello world", "Привет \U0001F600 мир",
                          write_files=True)
        self.assertFalse(res.get("ok"), res)
        self.assertEqual(res.get("code"),
                         "DIALOG_ENCODING_NOT_REPRESENTABLE", res)
        self.assertEqual(res.get("written_files"), [], res)
        self.assertEqual(self._files_written(), [],
                         "partial bundle was written before the encoding failure")

    def test_representable_text_still_writes_real_cp1251_bytes(self):
        res = self._build("Hello world", "Привет мир", write_files=True)
        self.assertTrue(res.get("ok"), res)
        written = [Path(p) for p in res.get("written_files") or []]
        self.assertEqual(len(written), 5, written)
        eng = next(p for p in written
                   if p.name == "st_dialogs_strict_write_enc.xml"
                   and "/eng/" in str(p))
        rus = next(p for p in written
                   if p.name == "st_dialogs_strict_write_enc.xml"
                   and "/rus/" in str(p))
        self.assertIn("Hello world".encode("cp1251"), eng.read_bytes())
        self.assertIn("Привет мир".encode("cp1251"), rus.read_bytes())
        # The on-disk bytes must be the exact generated XML, decoded with
        # the declared encoding: any "?" replacement would change it.
        self.assertEqual(eng.read_bytes().decode("cp1251"),
                         res["string_table_eng_xml"])
        self.assertEqual(rus.read_bytes().decode("cp1251"),
                         res["string_table_rus_xml"])

    def test_encoding_failure_leaves_existing_bundle_untouched(self):
        # Pre-existing targets must not be partially replaced: the whole
        # bundle is pre-encoded before the first write.
        out = self.root / "out"
        target = (out / "gamedata" / "configs" / "text" / "eng"
                  / "st_dialogs_strict_write_enc.xml")
        target.parent.mkdir(parents=True)
        target.write_bytes(b"OLD CONTENT")
        res = self._build("Hello \U0001F600 world", "Привет мир",
                          write_files=True)
        self.assertFalse(res.get("ok"), res)
        self.assertEqual(res.get("code"),
                         "DIALOG_ENCODING_NOT_REPRESENTABLE", res)
        self.assertEqual(res.get("written_files"), [], res)
        self.assertEqual(target.read_bytes(), b"OLD CONTENT")

    def test_in_memory_bundle_preserves_unrepresentable_text_when_not_writing(self):
        res = self._build("Hello \U0001F600 world", "Привет мир",
                          write_files=False)
        self.assertTrue(res.get("ok"), res)
        self.assertIn("\U0001F600", res["string_table_eng_xml"])
        self.assertEqual(self._files_written(), [])


if __name__ == "__main__":
    unittest.main()
#!/usr/bin/env python3
"""R1: /api/save_ltx must not silently corrupt content it cannot represent.

The live save handler encodes the editor text as cp1251 (the encoding the
X-Ray/LTX pipeline expects) but used to do it with errors="replace".  A
character outside cp1251 (emoji, CJK, some math symbols) was written as
"?" and the endpoint still returned ok=True -- silent data loss.

These tests pin the honest behaviour: an unrepresentable character must
produce a typed error, change nothing on disk, and never claim success.
"""
from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

import export_bundle  # noqa: E402
import server  # noqa: E402
from routes import ltx_override_routes as ltx_routes  # noqa: E402


class _Handler:
    def __init__(self):
        self.payload = None

    def send_json(self, data, status=200):
        self.payload = data


class TestSaveLtxEncodingIsNotSilent(unittest.TestCase):
    REL = "misc/simulation.ltx"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name)
        self.unpacked = self.root / "unpacked"
        (self.unpacked / "configs" / "misc").mkdir(parents=True)
        # A pre-existing mount file that must stay byte-identical when a
        # save is rejected.
        self.mount = self.unpacked / "configs" / self.REL
        self.mount.write_bytes(b"[logic]\nx = 0\n")

    def _save(self, content: str) -> dict:
        handler = _Handler()
        with mock.patch.multiple(server, ROOT=self.root,
                                UNPACKED_DIR=self.unpacked), \
                mock.patch.object(server.project_scope,
                                  "active_project_id",
                                  return_value="alpha"):
            handled = ltx_routes.handle_post(
                handler, "/api/save_ltx",
                {"path": self.REL, "content": content},
            )
        self.assertTrue(handled)
        return handler.payload

    def _override(self):
        return export_bundle.load_ltx_override(
            self.root, "alpha", self.REL)

    def _mount_bytes(self):
        return self.mount.read_bytes()

    def test_non_cp1251_character_is_rejected_and_nothing_is_written(self):
        content = "[logic]\ntitle = Hello \U0001F600 world\nx = 1\n"
        before = self._mount_bytes()
        res = self._save(content)
        self.assertFalse(res.get("ok"), msg=res)
        self.assertEqual(res.get("code"), "LTX_ENCODING_NOT_REPRESENTABLE")
        self.assertIn("U+1F600", res.get("error", ""))
        # No override and no mount write: the old bytes survive untouched.
        self.assertIsNone(self._override())
        self.assertEqual(self._mount_bytes(), before)

    def test_cjk_character_is_rejected_and_nothing_is_written(self):
        content = "[logic]\ntitle = Заголовок \u6f22\u5b57\nx = 1\n"
        before = self._mount_bytes()
        res = self._save(content)
        self.assertFalse(res.get("ok"), msg=res)
        self.assertEqual(res.get("code"), "LTX_ENCODING_NOT_REPRESENTABLE")
        self.assertIsNone(self._override())
        self.assertEqual(self._mount_bytes(), before)

    def test_cp1251_text_round_trips_byte_for_byte(self):
        # Positive control: ordinary cp1251 content (Cyrillic + Windows
        # punctuation) must still save and round-trip exactly.
        content = "[logic]\ntitle = Привет, мир \u2014 ok\nx = 1\n"
        res = self._save(content)
        self.assertTrue(res.get("ok"), msg=res)
        self.assertEqual(self._override(), content.encode("cp1251"))
        self.assertEqual(self._mount_bytes(), content.encode("cp1251"))


if __name__ == "__main__":
    unittest.main()
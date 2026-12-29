#!/usr/bin/env python3
"""R1 regression: project-dialog saves must fail closed on encoding/write errors.

The dialog save path used to write the generated bundle with
``errors="replace"`` and always return ``ok=True``, so emoji/CJK text was
silently rewritten as "?" and a failed bundle write was swallowed.  These
tests pin the new contract: unrepresentable text refuses with a typed code
and writes nothing; a mid-way disk failure rolls back the files already
written; traversal/malformed entries are rejected before any write; valid
cp1251 text and UTF-8 .script text still save correctly.
"""
from __future__ import annotations

import copy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

import autosave_service as asvc  # noqa: E402
import dialog_dxml_linker_service  # noqa: E402
import dialog_save_write  # noqa: E402
import project_scope  # noqa: E402
import quest_logic_service as qls  # noqa: E402
import quest_logic_dialogs as qld  # noqa: E402


class TestDialogSaveEncoding(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="r1_dialog_save_")
        self.root = Path(self._tmp.name)
        self.proj_gamedata = self.root / "projects" / "default" / "gamedata"
        self.proj_gamedata.mkdir(parents=True)
        # Isolate every write path: the bundle root and the autosave
        # directory both point into the temp tree (save_project_dialog
        # persists dialog_edits through autosave_service.PROJECTS_DIR and
        # resolves the active project from settings).
        self._patches = [
            patch.object(qls, "ROOT", self.root),
            patch.object(asvc, "PROJECTS_DIR", self.root / "projects"),
            patch.object(project_scope, "active_project_id", return_value="default"),
        ]
        for p in self._patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self._patches])
        asvc.CURRENT_STATE.clear()
        asvc.CURRENT_STATE.update(copy.deepcopy(asvc._default_state("default")))
        asvc.CURRENT_STATE["project"] = "default"
        self.addCleanup(self._cleanup)

    def _cleanup(self):
        asvc.CURRENT_STATE.clear()
        self._tmp.cleanup()

    def _save(self, nodes, edges=None):
        return qld.save_project_dialog({
            "dialog_id": "dlg_strict",
            "nodes": nodes,
            "edges": edges or [],
        })

    def test_unencodable_text_fails_closed_and_writes_nothing(self):
        res = self._save([
            {"id": "phr_0", "phrase_id": "0",
             "descr_text": "Hello \U0001F600", "descr_ru": "Privet \U0001F600",
             "next": []},
        ])
        self.assertFalse(res.get("ok"), res)
        self.assertEqual(res.get("code"), "DIALOG_ENCODING_NOT_REPRESENTABLE")
        self.assertIn("not representable in cp1251", res.get("error", ""))
        files = [p for p in self.proj_gamedata.rglob("*") if p.is_file()]
        self.assertEqual(files, [], f"partial bundle written: {files}")

    def test_midway_write_failure_rolls_back_already_written_files(self):
        # Fail the third real write (after the fragment/level files exist)
        # and pin that the helper restores/removes everything it touched.
        real_write = dialog_save_write.atomic_write_bytes
        forward = []
        failed = {"value": False}

        def flaky(path, data, **kwargs):
            if not failed["value"] and len(forward) < 2:
                forward.append(Path(path))
                return real_write(path, data, **kwargs)
            if not failed["value"]:
                failed["value"] = True
                raise OSError("simulated disk full")
            return real_write(path, data, **kwargs)

        with patch.object(dialog_save_write, "atomic_write_bytes",
                          side_effect=flaky):
            res = self._save([
                {"id": "phr_0", "phrase_id": "0",
                 "descr_text": "Hello world", "descr_ru": "Privet mir", "next": []},
            ])
        self.assertFalse(res.get("ok"), res)
        self.assertEqual(res.get("code"), "DIALOG_WRITE_FAILED")
        self.assertEqual(len(forward), 2, "expected two writes before the injected failure")
        for path in forward:
            self.assertFalse(path.exists(), f"rolled back file still exists: {path}")

    def test_cp1251_text_still_saves_and_writes_real_bytes(self):
        res = self._save([
            {"id": "phr_0", "phrase_id": "0",
             "descr_text": "Hello world", "descr_ru": "Privet mir", "next": []},
        ])
        self.assertTrue(res.get("ok"), res)
        eng = self.proj_gamedata / "configs" / "text" / "eng" / "st_dialogs_dlg_strict.xml"
        rus = self.proj_gamedata / "configs" / "text" / "rus" / "st_dialogs_dlg_strict.xml"
        self.assertTrue(eng.is_file())
        self.assertTrue(rus.is_file())
        self.assertIn("Hello world".encode("cp1251"), eng.read_bytes())
        self.assertIn("Privet mir".encode("cp1251"), rus.read_bytes())
        scripts = list(self.proj_gamedata.rglob("*.script"))
        self.assertEqual(len(scripts), 1, f"expected one .script target, got {scripts}")
        scripts[0].read_bytes().decode("utf-8")  # valid UTF-8

    def test_script_targets_use_utf8_while_xml_targets_use_cp1251(self):
        root = self.root / "enc_split"
        files = {
            "gamedata/configs/gameplay/dialogs_enc_test.script": "Hello \U0001F600",
            "gamedata/configs/text/eng/st_enc_test.xml": "Hello world",
        }
        res = dialog_save_write.write_dialog_bundle(files, root)
        self.assertIsNone(res, res)
        script = root / "configs" / "gameplay" / "dialogs_enc_test.script"
        xml = root / "configs" / "text" / "eng" / "st_enc_test.xml"
        self.assertIn("Hello \U0001F600".encode("utf-8"), script.read_bytes())
        self.assertIn("Hello world".encode("cp1251"), xml.read_bytes())
        self.assertNotIn("\U0001F600".encode("utf-8"), xml.read_bytes())

    def test_traversal_entry_is_rejected_without_writing(self):
        root = self.root / "traversal"
        for bad in ("../r1_traversal_evil.xml",
                    "..\\r1_traversal_evil.xml",
                    "gamedata/../../r1_traversal_evil.xml",
                    "/tmp/r1_traversal_evil.xml"):
            with self.subTest(entry=bad):
                res = dialog_save_write.write_dialog_bundle({bad: "x"}, root)
                self.assertEqual(res.get("code"), "DIALOG_PATH_REJECTED", res)
        self.assertFalse((self.root / "r1_traversal_evil.xml").exists())
        self.assertFalse((self.root.parent / "r1_traversal_evil.xml").exists())
        self.assertFalse(Path("/tmp/r1_traversal_evil.xml").exists())

    def test_malformed_entries_are_rejected_without_writing(self):
        root = self.root / "malformed"
        cases = [
            ({"" : "x"}, "DIALOG_BUNDLE_INVALID"),
            ({5: "x"}, "DIALOG_BUNDLE_INVALID"),
            ({"configs/a.xml": 123}, "DIALOG_BUNDLE_INVALID"),
            ({"configs/a.xml": "1", "gamedata/configs/a.xml": "2"},
             "DIALOG_BUNDLE_INVALID"),
        ]
        for files, code in cases:
            with self.subTest(files=files):
                res = dialog_save_write.write_dialog_bundle(files, root)
                self.assertEqual(res.get("code"), code, res)
        self.assertEqual(list(root.rglob("*")), [], "malformed input wrote files")

    def test_unverified_bundle_fails_closed_and_writes_nothing(self):
        # The linker contract allows an unverified bundle that still carries
        # its file map (ok=False).  save_project_dialog must refuse it and
        # leave the project gamedata untouched instead of writing an
        # incomplete bundle and reporting ok=True.
        target_rel = "gamedata/configs/text/eng/st_dialogs_unverified.xml"
        unverified = {
            "ok": False,
            "verified": False,
            "code": "DIALOG_BUNDLE_UNVERIFIED",
            "error": "Generated dialog bundle failed verification; nothing was written.",
            "files": {target_rel: "<dialog>broken</dialog>"},
        }
        with patch.object(dialog_dxml_linker_service,
                          "build_safe_dialog_bundle",
                          return_value=unverified):
            res = self._save([
                {"id": "phr_0", "phrase_id": "0",
                 "descr_text": "Hello", "descr_ru": "Privet", "next": []},
            ])
        self.assertFalse(res.get("ok"), res)
        self.assertEqual(res.get("code"), "DIALOG_BUNDLE_UNVERIFIED", res)
        self.assertFalse(res.get("dialog_bundle_ok"), res)
        self.assertFalse((self.proj_gamedata / "configs/text/eng"
                          / "st_dialogs_unverified.xml").exists())
        files = [p for p in self.proj_gamedata.rglob("*") if p.is_file()]
        self.assertEqual(files, [], f"unverified bundle written: {files}")

    def test_bundle_without_file_map_fails_closed_and_writes_nothing(self):
        # A bundle that claims ok but carries no file map is incomplete too;
        # it must be refused without writing anything.
        with patch.object(dialog_dxml_linker_service,
                          "build_safe_dialog_bundle",
                          return_value={"ok": True, "verified": True, "files": {}}):
            res = self._save([
                {"id": "phr_0", "phrase_id": "0",
                 "descr_text": "Hello", "descr_ru": "Privet", "next": []},
            ])
        self.assertFalse(res.get("ok"), res)
        self.assertEqual(res.get("code"), "DIALOG_BUNDLE_INVALID", res)
        files = [p for p in self.proj_gamedata.rglob("*") if p.is_file()]
        self.assertEqual(files, [], f"empty bundle wrote files: {files}")


if __name__ == "__main__":
    unittest.main()
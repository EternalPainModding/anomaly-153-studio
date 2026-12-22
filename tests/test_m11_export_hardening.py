"""M1.1 regression tests: Export Path Traversal & Gate Hardening.

C-1: ``export_bundle._ltx_file_path`` blocks ``..``-traversal, absolute
   and drive-letter paths and symlink components for every LTX entry
   point (load/diff/delete/restore); no file is ever read, moved or
   written outside the project override tree.
H-2: the export validation gate runs strictly *before* any output file
   is written; a blocked export leaves ``projects/<p>/gamedata``, the
   manifest and any previously packed ``.db0`` untouched and produces
   no new archive; the temp staging tree is always cleaned up.
M-1: non-dict ``quest_edits`` values (string, null, list) are
   normalised to defaults and exported gracefully — never an HTTP 500.

All filesystem state is redirected to temp dirs; no repo or user state
is touched.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import export_bundle  # noqa: E402
import project_service  # noqa: E402
import settings_service  # noqa: E402
import v010_core_service as v010  # noqa: E402


def _patch(module, name, value, test_case):
    old = getattr(module, name)
    setattr(module, name, value)
    test_case.addCleanup(setattr, module, name, old)


class M11LtxTraversalTests(unittest.TestCase):
    """C-1: path traversal in LTX overrides is contained."""

    def test_ltx_file_path_rejects_traversal_and_absolutes(self):
        base = Path(tempfile.mkdtemp(prefix="m11c1_base_"))
        (base / "real.ltx").write_bytes(b"[x]\n")
        for bad in ("../../../../etc/passwd.ltx", "..\\..\\evil.ltx",
                    "/abs.ltx", "C:\\Windows\\win.ini.ltx",
                    "a/../../../outside.ltx", "", "./x.ltx", "x//y.ltx"):
            with self.assertRaises(
                    (export_bundle.PathTraversalError, ValueError)):
                export_bundle._ltx_file_path(base, bad)
        # symlink component below the base is refused, not followed
        outside = Path(tempfile.mkdtemp(prefix="m11c1_out_")) / "target.ltx"
        outside.write_bytes(b"SECRET")
        (base / "link.ltx").symlink_to(outside)
        with self.assertRaises((export_bundle.PathTraversalError,
                                export_bundle.LtxOverrideNotFound)):
            export_bundle._ltx_file_path(base, "link.ltx")
        # a normal relative path still resolves inside the base.
        # Compare normalized forms: on Windows temp dirs can surface as
        # 8.3 short names (e.g. RUNNER~1) while resolve() yields the long
        # path; normcase(realpath(...)) puts both sides on the same footing.
        got = export_bundle._ltx_file_path(base, "real.ltx")
        self.assertEqual(
            os.path.normcase(os.path.realpath(str(got))),
            os.path.normcase(os.path.realpath(str(base / "real.ltx"))),
        )

    def test_entry_points_do_not_escape(self):
        root = Path(tempfile.mkdtemp(prefix="m11c1_root_"))
        (root / "projects" / "p" / "ltx_overrides" / "configs").mkdir(
            parents=True)
        override_dir = root / "projects" / "p" / "ltx_overrides" / "configs"
        (override_dir / "real.ltx").write_bytes(b"[real]\n")
        outside = root / "outside.ltx"
        outside.write_bytes(b"SECRET")

        # load/load_original: traversal reads nothing, real file works
        self.assertIsNone(
            export_bundle.load_ltx_override(root, "p", "../../../outside.ltx"))
        self.assertIsNone(
            export_bundle.load_ltx_original(root, "p", "../../../outside.ltx"))
        self.assertEqual(
            export_bundle.load_ltx_override(root, "p", "real.ltx"), b"[real]\n")

        # diff/delete/restore with traversal rel: refused
        with self.assertRaises(Exception):
            export_bundle.ltx_override_diff(root, "p", "../../../outside.ltx")
        with self.assertRaises(Exception):
            export_bundle.delete_ltx_override(root, "p", "../../../evil.ltx")

        # save is contained
        export_bundle.save_ltx_override(root, "p", "round.ltx", b"edited",
                                        original=b"original")
        diff = export_bundle.ltx_override_diff(root, "p", "round.ltx")
        self.assertTrue(diff["diff_available"])
        self.assertIn("original", diff["diff"])
        tok = export_bundle.delete_ltx_override(root, "p", "round.ltx")[
            "trash_token"]
        self.assertIsNone(
            export_bundle.load_ltx_override(root, "p", "round.ltx"))
        export_bundle.restore_ltx_override(root, "p", "round.ltx", tok)
        self.assertEqual(
            export_bundle.load_ltx_override(root, "p", "round.ltx"),
            b"edited")

        # restore with traversal rel or token: refused, nothing moves
        with self.assertRaises(Exception):
            export_bundle.restore_ltx_override(root, "p", "../../evil.ltx", tok)
        with self.assertRaises(ValueError):
            export_bundle.restore_ltx_override(root, "p", "round.ltx",
                                               "../../../evil")
        # outside.ltx was never touched
        self.assertEqual(outside.read_bytes(), b"SECRET")
        self.assertFalse((root / "outside.moved.ltx").exists())


class M11ExportGateTests(unittest.TestCase):
    """H-2 + M-1: gate-before-write, staging cleanup, non-dict quest_edits."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "projects" / "default").mkdir(parents=True)
        (self.root / "projects" / "default" / "project.anomaly").write_text(
            json.dumps({"project_id": "default"}), encoding="utf-8")

        old_state = v010.CURRENT_STATE
        v010.CURRENT_STATE = {
            "project": "default", "active_level": "l01_escape",
            "active_campaign": "tm_escape.ltx",
            "active_dialog": "inf_trader_buy_transitions",
            "placed_objects": [], "quest_edits": {}, "dialog_edits": {},
            "updated_at": "",
        }
        self.addCleanup(setattr, v010, "CURRENT_STATE", old_state)

        _patch(v010, "PROJECTS_DIR", self.root / "projects", self)
        _patch(project_service, "PROJECTS_DIR", self.root / "projects", self)
        _patch(v010, "EXPORTS_DIR", self.root / "exports", self)
        _patch(settings_service, "load_settings",
               lambda: {"anomaly_path": "", "mo2_path": "",
                        "addons_input_path": "", "mods_output_path": ""},
               self)

    def _export(self, quest_edits, archive_name, mod_name="Mod",
                force=False):
        v010.CURRENT_STATE["quest_edits"] = dict(quest_edits)
        return v010.export_project_to_db0({
            "project": "default", "archive_name": archive_name,
            "mod_name": mod_name, "deploy_target": "exports", "force": force,
        })

    def test_non_dict_quest_edits_export_gracefully_no_500(self):
        # M-1: string / null / list values must not crash the export.
        res = self._export(
            {"q1": "kaputt", "q2": None, "q3": [1, 2],
             "q4": {"title_text": "Okay", "title_id": "q4_title",
                    "descr_id": "q4_descr"}},
            "zzz_nondict.db0", mod_name="Nondict")
        self.assertTrue(res.get("ok") is True or res.get("http_status") != 500,
                        f"export failed: {res}")
        if not res.get("ok"):
            self.assertNotEqual(res.get("http_status"), 500, res)

        # Unit level: the gate itself reports WARNs, never crashes.
        gate = v010._validate_quest_edits_for_export(
            {"q1": "kaputt", "q2": 42, "q3": {"title_text": "t"}})
        self.assertTrue(gate["ok"])
        self.assertGreaterEqual(gate["warn_count"], 2)
        self.assertEqual(gate["error_count"], 0)
        self.assertEqual(
            sum(1 for i in gate["warnings"] if i.get("code")
                == "INVALID_QUEST_EDIT"), 2)
        self.assertTrue(all(i["severity"] != "ERROR"
                            for i in gate["warnings"]))

    def test_blocked_export_changes_nothing(self):
        # H-2: gate runs strictly before writes; a blocked export leaves
        # gamedata, manifest and previous .db0 untouched, no new archive.
        good = {"gq": {"title_text": "Good", "title_id": "gq_title",
                       "descr_id": "gq_descr", "on_complete": ""}}
        res_ok = self._export(good, "zzz_base.db0", mod_name="BaseMod")
        self.assertTrue(res_ok.get("ok") is True, f"baseline: {res_ok}")

        gd_dir = self.root / "projects" / "default" / "gamedata"
        manifest_file = self.root / "projects" / "default" / "project.anomaly"
        base_db0 = self.root / "exports" / "zzz_base.db0"

        gd_mtime_before = gd_dir.stat().st_mtime if gd_dir.is_dir() else None
        manifest_before = manifest_file.read_bytes() if manifest_file.is_file() else None
        db0_before = base_db0.read_bytes() if base_db0.is_file() else None

        # Invalid condlist syntax -> real graph ERROR -> gate blocks.
        bad = {"bq": {"title_text": "Bad", "title_id": "bq_title",
                      "descr_id": "bq_descr",
                      "condlist_0": "{unbalanced_cond"}}
        res_blocked = self._export(bad, "zzz_blocked.db0", mod_name="Blocked")
        self.assertFalse(res_blocked.get("ok"))
        self.assertEqual(res_blocked.get("code"), "EXPORT_VALIDATION_FAILED")
        self.assertTrue(any(
            i.get("code") == "INVALID_CONDLIST_SYNTAX"
            for i in res_blocked["validation"]["errors"]))

        self.assertFalse((self.root / "exports" / "zzz_blocked.db0").exists())
        if gd_mtime_before is not None:
            self.assertEqual(gd_dir.stat().st_mtime, gd_mtime_before)
        if manifest_before is not None:
            self.assertEqual(manifest_file.read_bytes(), manifest_before)
        if db0_before is not None:
            self.assertEqual(base_db0.read_bytes(), db0_before)

    def test_staging_tree_is_cleaned_up(self):
        # H-2: tempfile.TemporaryDirectory staging leaves no leftovers.
        self._export(
            {"gq": {"title_text": "G", "title_id": "gq_title",
                    "descr_id": "gq_descr"}},
            "zzz_stage.db0", mod_name="Stage")
        leftovers = list(Path(tempfile.gettempdir()).glob(
            "anomaly_export_stage_*"))
        self.assertEqual(leftovers, [],
                         f"staging dirs left behind: {leftovers}")

    def test_mod_name_change_removes_stale_generated_files(self):
        # H-2: old generated task LTX is replaced, not left to be repacked.
        res1 = self._export({"gq": {"title_text": "G", "title_id": "t1",
                                    "descr_id": "d1"}},
                            "zzz_v1.db0", mod_name="ModA")
        self.assertTrue(res1.get("ok") is True, f"v1: {res1}")
        task_a = (self.root / "projects" / "default" / "gamedata"
                  / "configs" / "misc" / "task" / "tm_moda.ltx")
        self.assertTrue(task_a.is_file())

        res2 = self._export({"gq": {"title_text": "G2", "title_id": "t2",
                                    "descr_id": "d2"}},
                            "zzz_v2.db0", mod_name="ModB")
        self.assertTrue(res2.get("ok") is True, f"v2: {res2}")
        self.assertFalse(task_a.exists(), "old generated task LTX must be removed")
        task_b = (self.root / "projects" / "default" / "gamedata"
                  / "configs" / "misc" / "task" / "tm_modb.ltx")
        self.assertTrue(task_b.is_file(), "new generated task LTX must exist")


if __name__ == "__main__":
    unittest.main()

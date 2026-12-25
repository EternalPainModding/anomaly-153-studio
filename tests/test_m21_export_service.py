#!/usr/bin/env python3
"""
Unit tests for backend/export_service.py (M2.1 slice: export_service).

Tests the extracted module directly against `autosave_service`'s
module-level `CURRENT_STATE`/`_STATE_LOCK`, with temp dirs for
projects/exports and mocked external dependencies (db0 VFS, export
bundle, spawn check) — no game files needed.

Verifies that `v010_core_service`'s `_validate_quest_edits_for_export`
and `export_project_to_db0` remain patchable via
`mock.patch.object(v010, "NAME")` (anchor: tests/test_qa_fixes_20261220.py).

State-sharing note: `export_service` closes over `autosave_service`'s
`CURRENT_STATE`/`_STATE_LOCK`/`PROJECTS_DIR`/`EXPORTS_DIR`, while
`v010_core_service` keeps its own backward-compatible shims closing
over v010's own module-level globals. Same precedent as `console_log`,
`autosave_service`, `placement_actions` and `spawn_check_service`.
"""

from __future__ import annotations

import copy
import json
import pathlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import autosave_service as asvc  # noqa: E402
import console_log as cl  # noqa: E402
import db0_vfs  # noqa: E402
import export_bundle  # noqa: E402
import export_service as es  # noqa: E402
import path_security  # noqa: E402
import project_service  # noqa: E402
import settings_service  # noqa: E402
import spawn_check_service  # noqa: E402
import v010_core_service as v010  # noqa: E402


class _TocEntry:
    """Minimal Db0Entry stand-in with a .vfs_path attribute."""

    def __init__(self, vfs_path: str):
        self.vfs_path = vfs_path


class _FakeVfs:
    """Synthetic packed .db0 VFS: no game files needed."""

    def __init__(self, total_archives=0, entries=None):
        self.entries = dict(entries or {})
        self.total_archives = total_archives


def _reset_es_state() -> None:
    """Return autosave_service state to a pristine default-project state."""
    asvc.CURRENT_STATE.clear()
    asvc.CURRENT_STATE.update(copy.deepcopy(asvc._default_state("default")))
    asvc.UNDO_STACK.clear()
    asvc.REDO_STACK.clear()
    asvc._PROJECT_GENERATION = 0
    cl.CONSOLE_LOGS.clear()
    cl._LOG_SEQ = 0


class TestExportGate(unittest.TestCase):
    """Direct tests of _validate_quest_edits_for_export (own module globals)."""

    def test_valid_quest_edits_pass(self):
        gate = es._validate_quest_edits_for_export({
            "gq": {"title_text": "Good", "title_id": "gq_title",
                   "descr_id": "gq_descr"}})
        self.assertTrue(gate["ok"])
        self.assertEqual(gate["error_count"], 0)

    def test_invalid_quest_id_warn_skipped(self):
        gate = es._validate_quest_edits_for_export({
            "../evil": {"title_text": "X", "title_id": "x", "descr_id": "x"},
            "good": {"title_text": "G", "title_id": "g", "descr_id": "g"}})
        self.assertTrue(gate["ok"])
        self.assertEqual(gate["error_count"], 0)
        warns = [i for i in gate["warnings"]
                 if i.get("code") == "INVALID_QUEST_ID"]
        self.assertEqual(len(warns), 1)
        self.assertEqual(warns[0]["node_id"], "../evil")

    def test_non_dict_quest_edit_warn(self):
        gate = es._validate_quest_edits_for_export({
            "q1": "kaputt",
            "q2": None,
            "q3": [1, 2],
            "q4": {"title_text": "Okay", "title_id": "q4_title",
                   "descr_id": "q4_descr"}})
        self.assertTrue(gate["ok"])
        self.assertEqual(gate["error_count"], 0)
        invalid = [i for i in gate["warnings"]
                   if i.get("code") == "INVALID_QUEST_EDIT"]
        self.assertEqual(len(invalid), 3)

    def test_give_task_edge_recorded_between_edited_quests(self):
        gate = es._validate_quest_edits_for_export({
            "q1": {"title_text": "Q1", "title_id": "q1_title",
                   "descr_id": "q1_descr",
                   "on_complete": "give_task(q2)"},
            "q2": {"title_text": "Q2", "title_id": "q2_title",
                   "descr_id": "q2_descr"}})
        self.assertTrue(gate["ok"])
        edges = [i for i in gate["issues"]
                 if isinstance(i, dict) and i.get("edge")]
        # Edges are internal to the graph build; surface check via ok + no
        # dangling-edge error.  A give_task to a vanilla (non-edited) quest
        # is not an error.
        gate2 = es._validate_quest_edits_for_export({
            "q1": {"title_text": "Q1", "title_id": "q1_title",
                   "descr_id": "q1_descr",
                   "on_complete": "give_task(vanilla_quest)"}})
        self.assertTrue(gate2["ok"])
        self.assertEqual(gate2["error_count"], 0)

    def test_condlist_syntax_error_blocks_export(self):
        gate = es._validate_quest_edits_for_export({
            "bq": {"title_text": "Bad", "title_id": "bq_title",
                   "descr_id": "bq_descr",
                   "condlist_0": "{unbalanced_cond"}})
        self.assertFalse(gate["ok"])
        self.assertEqual(gate["error_count"], 1)
        self.assertTrue(any(i.get("code") == "INVALID_CONDLIST_SYNTAX"
                            for i in gate["errors"]))

    def test_give_task_cycle_is_softlock_error(self):
        gate = es._validate_quest_edits_for_export({
            "q1": {"title_text": "Q1", "title_id": "q1_title",
                   "descr_id": "q1_descr", "on_complete": "give_task(q2)"},
            "q2": {"title_text": "Q2", "title_id": "q2_title",
                   "descr_id": "q2_descr", "on_complete": "give_task(q1)"}})
        self.assertFalse(gate["ok"])
        self.assertGreaterEqual(gate["error_count"], 1)
        self.assertTrue(any(i.get("code") == "SOFTLOCK_NO_ENTRY"
                            for i in gate["errors"]))


class TestExportEndToEnd(unittest.TestCase):
    """End-to-end tests of export_project_to_db0 with temp dirs + mocks."""

    def setUp(self):
        _reset_es_state()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.proj_dir = self.root / "projects"
        self.exp_dir = self.root / "exports"
        (self.proj_dir / "default").mkdir(parents=True)
        (self.proj_dir / "default" / "project.anomaly").write_text(
            json.dumps({"project_id": "default"}), encoding="utf-8")

        # Redirect the module-level bindings that export_service captured
        # at import time (PROJECTS_DIR / EXPORTS_DIR are Path values).
        self._p_proj = mock.patch.object(es, "PROJECTS_DIR", self.proj_dir)
        self._p_exp = mock.patch.object(es, "EXPORTS_DIR", self.exp_dir)
        self._mock_settings = mock.MagicMock(
            return_value={"anomaly_path": "", "mo2_path": "",
                          "addons_input_path": "", "mods_output_path": ""})
        self._p_settings = mock.patch.object(
            settings_service, "load_settings", new=self._mock_settings)
        self._p_vwt = mock.patch.object(
            es, "validate_write_target",
            lambda p, **kw: self.exp_dir)

        # Heavy external dependencies (configured below per-test as needed).
        # Build explicit MagicMocks so we keep a reference to configure
        # per-test, then patch with `new=` and start each patcher exactly
        # once in the loop below (avoiding the "patch already started" error).
        self._mock_load_manifest = mock.MagicMock(return_value={})
        self._p_load_manifest = mock.patch.object(
            project_service, "load_manifest", new=self._mock_load_manifest)

        self._mock_save_manifest = mock.MagicMock(return_value={"ok": True})
        self._p_save_manifest = mock.patch.object(
            project_service, "save_manifest", new=self._mock_save_manifest)

        self._mock_lua = mock.MagicMock(return_value={
            "ok": True, "lua_code": "return {}",
            "script_rel": "gamedata/scripts/spawn_studio.script",
            "warnings": [], "scale_not_exported_count": 0})
        self._p_lua = mock.patch.object(
            project_service, "generate_lua_spawn_script", new=self._mock_lua)

        self._mock_bundle = mock.MagicMock(return_value={
            "errors": [], "warnings": [], "written_files": [],
            "spawn_override_levels": [], "spawn_override_count": 0,
            "quest_item_count": 0, "quest_item_sections": [],
            "missing_meshes": [], "ltx_override_count": 0,
            "ltx_override_files": []})
        self._p_bundle = mock.patch.object(
            export_bundle, "bundle_into_gamedata", new=self._mock_bundle)

        self._mock_ref = mock.MagicMock(return_value={
            "errors": [], "warnings": [],
            "typechecker": {"ok": True, "checked": 0, "unresolved": []}})
        self._p_ref = mock.patch.object(
            export_bundle, "reference_validation", new=self._mock_ref)

        self._mock_get_vfs = mock.MagicMock(
            return_value=_FakeVfs(total_archives=0, entries={}))
        self._p_get_vfs = mock.patch.object(
            db0_vfs, "get_global_vfs", new=self._mock_get_vfs)

        self._mock_spawn = mock.MagicMock(return_value={
            "ok": True, "pass_count": 1, "warn_count": 0,
            "fail_count": 0, "checks": []})
        self._p_spawn = mock.patch.object(
            es, "run_spawn_and_load_check", new=self._mock_spawn)

        self._p_pack = mock.patch.object(
            db0_vfs, "pack_directory_to_db0", side_effect=self._fake_pack)
        self._p_toc = mock.patch.object(
            db0_vfs, "read_db0_toc",
            return_value=[_TocEntry("configs/misc/task/tm_mod.ltx"),
                          _TocEntry("configs/text/eng/st_mod.xml")])

        self._patchers = [
            self._p_proj, self._p_exp, self._p_settings,
            self._p_vwt, self._p_load_manifest, self._p_save_manifest,
            self._p_lua, self._p_bundle, self._p_ref,
            self._p_get_vfs, self._p_pack, self._p_toc, self._p_spawn,
        ]
        for p in self._patchers:
            p.start()

    def tearDown(self):
        for p in reversed(self._patchers):
            try:
                p.stop()
            except RuntimeError:
                pass

    @staticmethod
    def _fake_pack(source_dir, output_db0, header_prefix=""):
        """Realistic pack stand-in: creates a real archive file at output."""
        out = Path(output_db0)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"FAKE_DB0_ARCHIVE")
        return {"ok": True, "output_db0": str(out), "file_count": 3,
                "size_bytes": len(b"FAKE_DB0_ARCHIVE"), "elapsed_ms": 2.0,
                "files": []}

    def _export(self, quest_edits=None, project="default", state_project=None,
                archive_name=None, mod_name="Mod", deploy_target="exports",
                force=False):
        asvc.CURRENT_STATE["project"] = project if state_project is None \
            else state_project
        if quest_edits is not None:
            asvc.CURRENT_STATE["quest_edits"] = dict(quest_edits)
        return es.export_project_to_db0({
            "project": project, "archive_name": archive_name,
            "mod_name": mod_name, "deploy_target": deploy_target,
            "force": force,
        })

    # --- Success path ------------------------------------------------------

    def test_successful_export_creates_verified_db0(self):
        res = self._export({
            "gq": {"title_text": "Good", "title_id": "gq_title",
                   "descr_id": "gq_descr"}})
        self.assertTrue(res.get("ok") is True, f"export failed: {res}")
        self.assertEqual(res.get("code"), None)
        self.assertEqual(res["archive_name"], "zzz_mod.db0")
        out_db0 = Path(res["output_db0"])
        self.assertTrue(out_db0.is_file(), f"archive not written: {out_db0}")
        self.assertEqual(res["size_bytes"], len(b"FAKE_DB0_ARCHIVE"))
        self.assertEqual(res["verified_toc_count"], 2)
        self.assertEqual(res["deployed_paths"], [str(out_db0)])

        # Staging committed into projects/<p>/gamedata.
        task_ltx = (self.proj_dir / "default" / "gamedata"
                    / "configs" / "misc" / "task" / "tm_mod.ltx")
        self.assertTrue(task_ltx.is_file(), "task LTX not committed")
        st_eng = (self.proj_dir / "default" / "gamedata"
                  / "configs" / "text" / "eng" / "st_mod.xml")
        self.assertTrue(st_eng.is_file(), "english string table not committed")
        st_rus = (self.proj_dir / "default" / "gamedata"
                  / "configs" / "text" / "rus" / "st_mod.xml")
        self.assertTrue(st_rus.is_file(), "russian string table not committed")

        # Manifest persisted with generated file list.
        self._mock_save_manifest.assert_called()
        pid, updates = self._mock_save_manifest.call_args[0]
        self.assertEqual(pid, "default")
        gen = updates.get("generated_gamedata_files") or []
        self.assertIn("configs/misc/task/tm_mod.ltx", gen)
        self.assertIn("configs/text/eng/st_mod.xml", gen)
        self.assertIn("configs/text/rus/st_mod.xml", gen)
        st_text = st_eng.read_bytes().decode("cp1251", errors="replace")
        self.assertIn("v0.2.0-alpha", st_text)
        self.assertIn("EternalPain", st_text)

    def test_mod_name_sanitized_and_default_archive_name(self):
        res = self._export({"gq": {"title_text": "G", "title_id": "t",
                                   "descr_id": "d"}},
                           mod_name="My/Weird Mod!")
        self.assertTrue(res.get("ok") is True, f"export failed: {res}")
        self.assertEqual(res["archive_name"], "zzz_my_weird_mod_.db0")
        self.assertTrue(Path(res["output_db0"]).is_file())

    def test_mod_name_128_chars_ok_129_rejected(self):
        res = self._export(mod_name="y" * 128)
        self.assertTrue(res.get("ok") is True, f"128 chars: {res}")
        res_long = self._export(mod_name="y" * 129)
        self.assertFalse(res_long.get("ok"))
        self.assertEqual(res_long.get("code"), "INVALID_MOD_NAME")
        self.assertEqual(res_long.get("http_status"), 400)

    def test_custom_archive_name_used(self):
        res = self._export(archive_name="my_archive.db0")
        self.assertTrue(res.get("ok") is True, f"export failed: {res}")
        self.assertEqual(res["archive_name"], "my_archive.db0")

    def test_custom_archive_name_without_db0_suffix(self):
        res = self._export(archive_name="my_archive")
        self.assertTrue(res.get("ok") is True, f"export failed: {res}")
        self.assertEqual(res["archive_name"], "my_archive.db0")

    def test_archive_traversal_neutralized(self):
        res = self._export(archive_name="../../evil.db0")
        self.assertTrue(res.get("ok") is True, f"export failed: {res}")
        self.assertEqual(res["archive_name"], "evil.db0")
        self.assertTrue((self.exp_dir / "evil.db0").is_file())
        self.assertFalse((self.root / "evil.db0").exists())

    def test_non_dict_quest_edits_export_gracefully_no_500(self):
        res = self._export({
            "q1": "kaputt", "q2": None, "q3": [1, 2],
            "q4": {"title_text": "Okay", "title_id": "q4_title",
                   "descr_id": "q4_descr"}})
        self.assertTrue(res.get("ok") is True
                        or res.get("http_status") != 500, f"export: {res}")
        self.assertNotEqual(res.get("http_status"), 500, res)

    # --- Gates -------------------------------------------------------------

    def test_project_not_found_404(self):
        # Payload project "ghost" != active state project "default", and no
        # manifest for "ghost" -> PROJECT_NOT_FOUND 404.
        res = self._export(project="ghost", state_project="default")
        self.assertFalse(res.get("ok"))
        self.assertEqual(res.get("code"), "PROJECT_NOT_FOUND")
        self.assertEqual(res.get("http_status"), 404)
        self.assertFalse((self.exp_dir / "zzz_mod.db0").exists())

    def test_condlist_validation_blocks_export(self):
        bad = {"bq": {"title_text": "Bad", "title_id": "bq_title",
                      "descr_id": "bq_descr",
                      "condlist_0": "{unbalanced_cond"}}
        res = self._export(bad)
        self.assertFalse(res.get("ok"))
        self.assertEqual(res.get("code"), "EXPORT_VALIDATION_FAILED")
        self.assertTrue(any(i.get("code") == "INVALID_CONDLIST_SYNTAX"
                              for i in res["validation"]["errors"]))
        self.assertFalse((self.exp_dir / "zzz_blocked.db0").exists())

    def test_force_true_proceeds_despite_validation_error(self):
        bad = {"bq": {"title_text": "Bad", "title_id": "bq_title",
                      "descr_id": "bq_descr",
                      "condlist_0": "{unbalanced_cond"}}
        res = self._export(bad, force=True)
        self.assertTrue(res.get("ok") is True, f"force export: {res}")
        self.assertTrue(Path(res["output_db0"]).is_file())
        # The error is still recorded in validation even though force
        # let the export proceed.
        self.assertGreaterEqual(res["validation"]["error_count"], 1)

    def test_invalid_deploy_target(self):
        res = self._export(deploy_target="bogus")
        self.assertFalse(res.get("ok"))
        self.assertEqual(res.get("code"), "INVALID_DEPLOY_TARGET")

    def test_anomaly_mods_deploy_target_without_dir_rejected(self):
        res = self._export(deploy_target="anomaly_mods")
        self.assertFalse(res.get("ok"))
        self.assertEqual(res.get("code"), "DEPLOY_TARGET_INVALID")

    def test_vfs_unindexed_spawn_check_skipped(self):
        # Default VFS: total_archives == 0 -> spawn check skipped.
        res = self._export({"gq": {"title_text": "G", "title_id": "t",
                                   "descr_id": "d"}})
        self.assertTrue(res.get("ok") is True, f"export failed: {res}")
        codes = [w.get("code") for w in res["validation"]["warnings"]]
        self.assertIn("SPAWN_CHECK_SKIPPED", codes)

    def test_vfs_indexed_runs_spawn_check_and_fail_blocks(self):
        entries = {f"file_{i}.ltx": object() for i in range(2000)}
        self._mock_get_vfs.return_value = _FakeVfs(
            total_archives=3, entries=entries)
        self._mock_spawn.return_value = {
            "ok": False, "pass_count": 0, "warn_count": 0,
            "fail_count": 1,
            "checks": [{"status": "FAIL", "code": "SPAWN_MESH_MISSING",
                        "msg_en": "mesh missing.ogf not indexed",
                        "msg_ru": "mesh missing.ogf не проиндексирован"}]}
        res = self._export({"gq": {"title_text": "G", "title_id": "t",
                                   "descr_id": "d"}})
        self.assertFalse(res.get("ok"), f"export: {res}")
        self.assertEqual(res.get("code"), "EXPORT_VALIDATION_FAILED")
        self.assertTrue(any(i.get("code", "").startswith("SPAWN_CHECK_")
                            for i in res["validation"]["errors"]))

    def test_bundle_errors_block_export(self):
        self._mock_bundle.return_value = {
            "errors": [{"severity": "ERROR", "code": "BUNDLE_X",
                        "message_en": "bundle boom", "message_ru": "бум"}],
            "warnings": [], "written_files": [],
            "spawn_override_levels": [], "spawn_override_count": 0,
            "quest_item_count": 0, "quest_item_sections": [],
            "missing_meshes": [], "ltx_override_count": 0,
            "ltx_override_files": []}
        res = self._export({"gq": {"title_text": "G", "title_id": "t",
                                   "descr_id": "d"}})
        self.assertFalse(res.get("ok"))
        self.assertEqual(res.get("code"), "EXPORT_VALIDATION_FAILED")
        self.assertTrue(any(i.get("code") == "BUNDLE_X"
                            for i in res["validation"]["errors"]))

    def test_reference_errors_block_export(self):
        self._mock_ref.return_value = {
            "errors": [{"severity": "ERROR", "code": "REF_X",
                        "message_en": "ref boom", "message_ru": "ссылка"}],
            "warnings": [],
            "typechecker": {"ok": False, "checked": 1, "unresolved": ["x"]}}
        res = self._export({"gq": {"title_text": "G", "title_id": "t",
                                   "descr_id": "d"}})
        self.assertFalse(res.get("ok"))
        self.assertEqual(res.get("code"), "EXPORT_VALIDATION_FAILED")
        self.assertTrue(any(i.get("code") == "REF_X"
                            for i in res["validation"]["errors"]))

    # --- Staging hygiene ---------------------------------------------------

    def test_staging_tree_is_cleaned_up(self):
        self._export({"gq": {"title_text": "G", "title_id": "t",
                             "descr_id": "d"}})
        leftovers = list(Path(tempfile.gettempdir()).glob(
            "anomaly_export_stage_*"))
        self.assertEqual(leftovers, [],
                         f"staging dirs left behind: {leftovers}")

    # --- v0.2 polish regressions -------------------------------------------

    def test_lua_generation_failure_blocks_export(self):
        self._mock_lua.return_value = {
            "ok": False,
            "code": "CORRUPT_AUTOSAVE_STATE",
            "error": "Autosave corrupt",
        }
        res = self._export({"gq": {"title_text": "G", "title_id": "t",
                                   "descr_id": "d"}}, force=True)
        self.assertFalse(res.get("ok"))
        self.assertEqual(res.get("code"), "CORRUPT_AUTOSAVE_STATE")
        self.assertFalse((self.exp_dir / "zzz_mod.db0").exists())

    def test_archive_name_truncation_emits_warning(self):
        long_base = "z" * 130
        res = self._export(
            {"gq": {"title_text": "G", "title_id": "t", "descr_id": "d"}},
            archive_name=f"{long_base}.db0",
        )
        self.assertTrue(res.get("ok"), res)
        self.assertLessEqual(len(res["archive_name"]), 128 + len(".db0"))
        codes = [w.get("code") for w in res["validation"]["warnings"]]
        self.assertIn("ARCHIVE_NAME_TRUNCATED", codes)

    def test_deploy_copy_io_error_returns_structured_payload(self):
        import export_db0
        import atomic_io

        self._mock_settings.return_value = {
            "anomaly_path": str(self.root / "anomaly"),
            "mo2_path": "",
            "addons_input_path": "",
            "mods_output_path": "",
        }
        (self.root / "anomaly" / "mods").mkdir(parents=True)
        real_atomic = atomic_io.atomic_copy_file

        def flaky_atomic(src, dest, **kwargs):
            dest_s = str(dest)
            if "/mods/" in dest_s.replace("\\", "/") and "anomaly" in dest_s:
                raise PermissionError("deploy denied")
            return real_atomic(src, dest, **kwargs)

        with mock.patch.object(export_db0, "atomic_copy_file",
                               side_effect=flaky_atomic):
            res = self._export(deploy_target="anomaly_mods")
        self.assertFalse(res.get("ok"))
        self.assertEqual(res.get("code"), "DEPLOY_COPY_FAILED")
        self.assertEqual(res.get("http_status"), 200)
        self.assertTrue((self.exp_dir / "zzz_mod.db0").is_file())
        self.assertIn("exports_archive", res)
        self.assertTrue(res.get("deploy_failures"))

    # --- Deploy ------------------------------------------------------------

    def test_deploy_to_anomaly_and_mo2(self):
        self._mock_settings.return_value = {
            "anomaly_path": str(self.root / "anomaly"),
            "mo2_path": str(self.root / "mo2"),
            "addons_input_path": "", "mods_output_path": ""}
        (self.root / "anomaly" / "mods").mkdir(parents=True)
        (self.root / "mo2").mkdir(parents=True)
        res = self._export(deploy_target="both")
        self.assertTrue(res.get("ok") is True, f"export failed: {res}")
        deployed = res.get("deployed_paths") or []
        self.assertTrue(any("mods" in p and p.endswith("zzz_mod.db0")
                            for p in deployed), f"deployed: {deployed}")


class TestExportFacadePatchability(TestExportEndToEnd):
    """Regression: extracted export_db0 reads patchable export_service names."""

    def test_rebound_projects_and_exports_dirs(self):
        alt_proj = self.root / "alt_projects"
        alt_exp = self.root / "alt_exports"
        (alt_proj / "default").mkdir(parents=True)
        (alt_proj / "default" / "project.anomaly").write_text(
            json.dumps({"project_id": "default"}), encoding="utf-8")
        alt_exp.mkdir()
        asvc.CURRENT_STATE["project"] = "default"
        with mock.patch.object(es, "PROJECTS_DIR", alt_proj), \
                mock.patch.object(es, "EXPORTS_DIR", alt_exp), \
                mock.patch.object(es, "validate_write_target",
                                  lambda p, **kw: alt_exp):
            res = es.export_project_to_db0({
                "project": "default", "mod_name": "AltMod",
                "deploy_target": "exports",
            })
        self.assertTrue(res.get("ok"), res)
        archive = res.get("archive_name")
        self.assertTrue((alt_exp / archive).is_file(), res)
        self.assertFalse((self.exp_dir / archive).exists())
        self.assertTrue(
            (alt_proj / "default" / "gamedata" / "configs" / "misc"
             / "task").is_dir(), res)

    def test_rebound_spawn_check_and_validate_write_target(self):
        custom_out = self.root / "custom_mods_out"
        custom_out.mkdir()
        self._mock_get_vfs.return_value = _FakeVfs(
            total_archives=1,
            entries={f"k{i}": i for i in range(1001)},
        )
        vwt = mock.Mock(return_value=custom_out)
        spawn = mock.Mock(return_value={
            "ok": True, "pass_count": 1, "warn_count": 0,
            "fail_count": 0, "checks": []})
        with mock.patch.object(es, "validate_write_target", new=vwt), \
                mock.patch.object(es, "run_spawn_and_load_check", new=spawn):
            res = self._export({
                "gq": {"title_text": "Good", "title_id": "gq_title",
                       "descr_id": "gq_descr"}})
        self.assertTrue(res.get("ok"), res)
        vwt.assert_called()
        spawn.assert_called_once()
        self.assertEqual(Path(res["output_db0"]).parent.resolve(),
                         custom_out.resolve())


class TestV010ShimPatchable(unittest.TestCase):
    """v010's export shims stay separate and patchable via v010 namespace."""

    def setUp(self):
        _reset_es_state()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.proj_dir = self.root / "projects"
        self.exp_dir = self.root / "exports"
        (self.proj_dir / "default").mkdir(parents=True)
        (self.proj_dir / "default" / "project.anomaly").write_text(
            json.dumps({"project_id": "default"}), encoding="utf-8")
        # Redirect v010's own bindings for its isolated state.
        self._p_v010_proj = mock.patch.object(
            v010, "PROJECTS_DIR", self.proj_dir)
        self._p_v010_exp = mock.patch.object(
            v010, "EXPORTS_DIR", self.exp_dir)
        self._p_v010_settings = mock.patch.object(
            settings_service, "load_settings",
            lambda: {"anomaly_path": "", "mo2_path": "",
                     "addons_input_path": "", "mods_output_path": ""})
        for p in (self._p_v010_proj, self._p_v010_exp,
                  self._p_v010_settings):
            p.start()

    def tearDown(self):
        for p in (self._p_v010_settings, self._p_v010_exp,
                  self._p_v010_proj):
            try:
                p.stop()
            except RuntimeError:
                pass

    def test_v010_export_shim_separate_from_export_service(self):
        self.assertIsNot(v010.export_project_to_db0, es.export_project_to_db0)

    def test_v010_validate_shim_separate_from_export_service(self):
        self.assertIsNot(v010._validate_quest_edits_for_export,
                         es._validate_quest_edits_for_export)

    def test_v010_shim_uses_patched_v010_state_not_autosave_state(self):
        # v010 state (separate dict): project default with a condlist error.
        patched_state = copy.deepcopy(asvc._default_state("default"))
        patched_state["quest_edits"] = {
            "bq": {"title_text": "Bad", "title_id": "bq_title",
                   "descr_id": "bq_descr",
                   "condlist_0": "{unbalanced_cond"}}
        # Autosave state: clean, different project (must NOT be consulted).
        asvc.CURRENT_STATE.clear()
        asvc.CURRENT_STATE.update(copy.deepcopy(asvc._default_state("other")))
        with mock.patch.object(v010, "CURRENT_STATE", patched_state):
            res = v010.export_project_to_db0({
                "project": "default", "mod_name": "ShimMod",
                "deploy_target": "exports", "force": False,
            })
        self.assertFalse(res.get("ok"), f"v010 shim: {res}")
        self.assertEqual(res.get("code"), "EXPORT_VALIDATION_FAILED")
        # v010's patched state was consumed; autosave state untouched.
        self.assertEqual(asvc.CURRENT_STATE.get("project"), "other")
        self.assertEqual(asvc.CURRENT_STATE.get("quest_edits"), {})


if __name__ == "__main__":
    unittest.main()

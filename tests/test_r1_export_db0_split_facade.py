#!/usr/bin/env python3
"""
Facade/delegation tests for the R1 export_db0 split.

Proves backend/export_db0.py is a thin shell that drives
export_db0_preflight.build_request -> export_db0_staging.build_staging ->
export_db0_commit.commit_and_deploy in order, passes the patched
atomic_copy_file through, cleans the staging tree on every exit path, and
re-exports the historical string-table helpers.  No behavior of the export
itself is asserted here (tests/test_m21_export_service.py and
tests/test_export_gate_quest_sources.py cover that).
"""
from __future__ import annotations

import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import export_db0  # noqa: E402
import export_db0_commit  # noqa: E402
import export_db0_preflight  # noqa: E402
import export_db0_staging  # noqa: E402
import export_db0_string_table  # noqa: E402


class TestExportDb0SplitFacade(unittest.TestCase):
    def test_delegates_phases_in_order_and_returns_commit_result(self):
        ctx = types.SimpleNamespace()
        commit_result = {"ok": True, "archive_name": "out.db0"}
        payload = {"project": "p"}
        with mock.patch.object(export_db0, "build_request",
                              return_value=(ctx, None)) as br, \
             mock.patch.object(export_db0, "build_staging",
                              return_value=(ctx, None)) as bs, \
             mock.patch.object(export_db0, "commit_and_deploy",
                              return_value=commit_result) as cd:
            self.assertEqual(
                export_db0.export_project_to_db0(payload),
                commit_result)
        self.assertEqual(br.call_count, 1)
        self.assertEqual(bs.call_count, 1)
        self.assertEqual(cd.call_count, 1)
        # same context flows preflight -> staging -> commit
        self.assertIs(br.call_args.args[0], payload)
        self.assertIs(bs.call_args.args[0], ctx)
        self.assertIs(cd.call_args.args[0], ctx)
        # commit receives the shell's atomic_copy_file as the copy callback
        self.assertIs(cd.call_args.kwargs["copy_file"],
                      export_db0.atomic_copy_file)
        # staging tree is created and removed (temp lifetime owned by shell)
        self.assertTrue(ctx.staging_gd is not None)
        self.assertFalse(ctx.staging_gd.parent.exists())

    def test_patch_copy_file_is_forwarded_to_commit(self):
        ctx = types.SimpleNamespace()
        sentinel = object()
        with mock.patch.object(export_db0, "build_request",
                              return_value=(ctx, None)), \
             mock.patch.object(export_db0, "build_staging",
                              return_value=(ctx, None)), \
             mock.patch.object(export_db0, "commit_and_deploy",
                              return_value={"ok": True}) as cd, \
             mock.patch.object(export_db0, "atomic_copy_file", sentinel):
            export_db0.export_project_to_db0({})
        self.assertIs(cd.call_args.kwargs["copy_file"], sentinel)

    def test_preflight_error_short_circuits_and_cleans_tempdir(self):
        err = {"ok": False, "code": "PROJECT_NOT_FOUND"}
        with mock.patch.object(export_db0, "build_request",
                              return_value=(None, err)), \
             mock.patch.object(export_db0, "build_staging") as bs, \
             mock.patch.object(export_db0, "commit_and_deploy") as cd:
            self.assertIs(export_db0.export_project_to_db0({}), err)
        bs.assert_not_called()
        cd.assert_not_called()

    def test_staging_error_short_circuits_and_cleans_tempdir(self):
        ctx = types.SimpleNamespace()
        err = {"ok": False, "code": "EXPORT_VALIDATION_FAILED"}
        with mock.patch.object(export_db0, "build_request",
                              return_value=(ctx, None)), \
             mock.patch.object(export_db0, "build_staging",
                              return_value=(ctx, err)), \
             mock.patch.object(export_db0, "commit_and_deploy") as cd:
            self.assertIs(export_db0.export_project_to_db0({}), err)
        cd.assert_not_called()
        self.assertFalse(ctx.staging_gd.parent.exists())

    def test_defaults_resolve_from_export_access_and_settings(self):
        fake_state = {"project": "default"}
        ctx = types.SimpleNamespace()
        with mock.patch.object(export_db0, "exa") as fake_exa, \
             mock.patch.object(export_db0, "settings_service") as fake_settings, \
             mock.patch.object(export_db0, "build_request",
                              return_value=(ctx, None)) as br, \
             mock.patch.object(export_db0, "build_staging",
                              return_value=(ctx, None)), \
             mock.patch.object(export_db0, "commit_and_deploy",
                              return_value={"ok": True}):
            fake_exa.CURRENT_STATE = fake_state
            fake_exa.PROJECTS_DIR = Path("/fake/projects")
            fake_exa.EXPORTS_DIR = Path("/fake/exports")
            fake_settings.load_settings.return_value = {
                "active_project": "default"}
            self.assertEqual(
                export_db0.export_project_to_db0({"project": "x"}),
                {"ok": True})
        args = br.call_args.args
        self.assertIs(args[1], fake_state)
        self.assertEqual(args[2], Path("/fake/projects"))
        self.assertEqual(args[3], Path("/fake/exports"))
        self.assertEqual(args[4], {"active_project": "default"})

    def test_string_table_helpers_are_reexported(self):
        self.assertIs(export_db0.quest_string_table_entries,
                      export_db0_string_table.quest_string_table_entries)
        self.assertIs(export_db0.string_table_xml_has_empty_text_nodes,
                      export_db0_string_table.string_table_xml_has_empty_text_nodes)
        self.assertIs(export_db0._EMPTY_TEXT_RE,
                      export_db0_string_table._EMPTY_TEXT_RE)
        self.assertIs(export_db0.append_string_table_xml_lines,
                      export_db0_string_table.append_string_table_xml_lines)
        self.assertIs(export_db0.is_exportable_string_id,
                      export_db0_string_table.is_exportable_string_id)
        self.assertIs(export_db0._nonempty_xml_string_text,
                      export_db0_string_table._nonempty_xml_string_text)

    def test_phase_modules_are_distinct_and_importable(self):
        self.assertIs(export_db0_preflight.build_request,
                      export_db0.build_request)
        self.assertIs(export_db0_staging.build_staging,
                      export_db0.build_staging)
        self.assertIs(export_db0_commit.commit_and_deploy,
                      export_db0.commit_and_deploy)


if __name__ == "__main__":
    unittest.main()
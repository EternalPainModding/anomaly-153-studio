#!/usr/bin/env python3
"""R1 refactor guard: export_bundle.py is a thin delegating facade.

The 1044-line monolith was split into focused spawn-override,
LTX-override, quest-item, builder and reference-validation modules.
This test locks the public surface (historical names importable from
the facade), proves the facade owns no implementation, and proves
facade outputs equal their owning modules.
"""

from __future__ import annotations

import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

import export_bundle  # noqa: E402
import export_bundle_builder as builder  # noqa: E402
import export_diagnostics as diagnostics  # noqa: E402
import ltx_overrides as ltx  # noqa: E402
import project_scope  # noqa: E402
import quest_items as quest_items  # noqa: E402
import reference_validation as reference_validation  # noqa: E402
import spawn_overrides as spawn  # noqa: E402


def _write_project_fixture(root: Path) -> None:
    """One level with one added and one changed spawn override."""
    spawn_file = root / "projects" / "p" / "spawns" / "l01_escape_spawns.json"
    spawn_file.parent.mkdir(parents=True)
    spawn_file.write_text(
        '[{"entity_name": "m_stalker", "section_name": "stalker_temp", '
        '"position": [1, 2, 3], "rotation": [0, 1.57, 0], '
        '"level_vertex_id": 10, "game_vertex_id": 20, "story_id": ""}, '
        '{"entity_name": "m_dummy", "section_name": "dummy_temp", '
        '"position": [4, 5, 6], "rotation": [0, 0, 0], '
        "\"level_vertex_id\": 11, \"game_vertex_id\": 21, \"story_id\": \"\"}]",
        encoding="utf-8",
    )
    base_file = root / "index" / "spawns_parsed" / "l01_escape_spawns.json"
    base_file.parent.mkdir(parents=True)
    base_file.write_text(
        '[{"entity_name": "m_stalker", "section_name": "stalker_temp", '
        '"position": [1, 2, 3], "rotation": [0, 0, 0], '
        '"level_vertex_id": 10, "game_vertex_id": 20, "story_id": ""}]',
        encoding="utf-8",
    )


class TestExportBundleSplitFacade(unittest.TestCase):
    def test_historical_names_are_owned_by_focused_modules(self):
        pairs = [
            (export_bundle._warn, diagnostics._warn),
            (export_bundle._error, diagnostics._error),
            (export_bundle._level_from_file_key, spawn._level_from_file_key),
            (export_bundle._spawn_identity, spawn._spawn_identity),
            (export_bundle._spawn_signature, spawn._spawn_signature),
            (export_bundle.collect_spawn_overrides,
             spawn.collect_spawn_overrides),
            (export_bundle.render_spawn_override_lua,
             spawn.render_spawn_override_lua),
            (export_bundle.collect_quest_items,
             quest_items.collect_quest_items),
            (export_bundle.save_ltx_override, ltx.save_ltx_override),
            (export_bundle.load_ltx_original, ltx.load_ltx_original),
            (export_bundle.load_ltx_override, ltx.load_ltx_override),
            (export_bundle.collect_ltx_overrides,
             ltx.collect_ltx_overrides),
            (export_bundle.ltx_override_diff, ltx.ltx_override_diff),
            (export_bundle.ltx_override_storage, ltx.ltx_override_storage),
            (export_bundle.delete_ltx_override, ltx.delete_ltx_override),
            (export_bundle.restore_ltx_override, ltx.restore_ltx_override),
            (export_bundle.ltx_override_dir, ltx.ltx_override_dir),
            (export_bundle.ltx_original_dir, ltx.ltx_original_dir),
            (export_bundle.ltx_trash_dir, ltx.ltx_trash_dir),
            (export_bundle._ltx_file_path, ltx._ltx_file_path),
            (export_bundle._ltx_project_dir, ltx._ltx_project_dir),
            (export_bundle._ltx_tree_stats, ltx._ltx_tree_stats),
            (export_bundle._validate_ltx_rel, ltx._validate_ltx_rel),
            (export_bundle.LTX_OVERRIDE_MAX_FILE_BYTES,
             ltx.LTX_OVERRIDE_MAX_FILE_BYTES),
            (export_bundle.LTX_OVERRIDE_MAX_FILES,
             ltx.LTX_OVERRIDE_MAX_FILES),
            (export_bundle.LTX_OVERRIDE_MAX_TOTAL_BYTES,
             ltx.LTX_OVERRIDE_MAX_TOTAL_BYTES),
            (export_bundle.LTX_DIFF_MAX_LINES, ltx.LTX_DIFF_MAX_LINES),
            (export_bundle.LTX_DIFF_MAX_INPUT_LINES,
             ltx.LTX_DIFF_MAX_INPUT_LINES),
            (export_bundle._LTX_TRASH_TOKEN_RE, ltx._LTX_TRASH_TOKEN_RE),
            (export_bundle.LtxOverrideNotFound, ltx.LtxOverrideNotFound),
            (export_bundle.LtxOverrideConflict, ltx.LtxOverrideConflict),
            (export_bundle.bundle_into_gamedata, builder.bundle_into_gamedata),
            (export_bundle.reference_validation,
             reference_validation.reference_validation),
            (export_bundle._BLOCKING_TYPECHECKS,
             reference_validation._BLOCKING_TYPECHECKS),
            (export_bundle.project_scope, project_scope),
        ]
        for got, expected in pairs:
            self.assertIs(got, expected)

    def test_facade_is_a_pure_re_export_shell(self):
        src = (BACKEND / "export_bundle.py").read_text(encoding="utf-8")
        self.assertIsNone(
            re.search(r"^def ", src, re.M),
            "facade must not define functions",
        )
        self.assertLess(len(src.splitlines()), 250)
        for marker in (
            "def collect_spawn_overrides(",
            "def render_spawn_override_lua(",
            "def save_ltx_override(",
            "def bundle_into_gamedata(",
            "def reference_validation(",
            "def collect_quest_items(",
            "LTX_OVERRIDE_MAX_FILE_BYTES = ",
            "_BLOCKING_TYPECHECKS = {",
        ):
            self.assertNotIn(marker, src)
        impl = (BACKEND / "spawn_overrides.py").read_text(encoding="utf-8")
        self.assertIn("def collect_spawn_overrides(", impl)
        self.assertIn("def render_spawn_override_lua(", impl)
        ltx_src = (BACKEND / "ltx_overrides.py").read_text(encoding="utf-8")
        self.assertIn("def save_ltx_override(", ltx_src)
        self.assertIn("LTX_OVERRIDE_MAX_FILE_BYTES = ", ltx_src)
        builder_src = (BACKEND / "export_bundle_builder.py").read_text(
            encoding="utf-8")
        self.assertIn("def bundle_into_gamedata(", builder_src)
        ref_src = (BACKEND / "reference_validation.py").read_text(
            encoding="utf-8")
        self.assertIn("def reference_validation(", ref_src)
        self.assertIn("_BLOCKING_TYPECHECKS = {", ref_src)

    def test_facade_outputs_match_owning_modules(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_project_fixture(root)

            spawns_facade = export_bundle.collect_spawn_overrides(root, "p")
            spawns_direct = spawn.collect_spawn_overrides(root, "p")
            self.assertEqual(spawns_facade, spawns_direct)
            self.assertEqual(
                export_bundle.render_spawn_override_lua(
                    spawns_facade["levels"], "p"),
                spawn.render_spawn_override_lua(spawns_direct["levels"], "p"),
            )
            self.assertEqual(
                spawns_facade["levels"]["l01_escape"]["added"],
                spawns_direct["levels"]["l01_escape"]["added"],
            )
            self.assertEqual(
                len(spawns_facade["levels"]["l01_escape"]["changed"]), 1)

            items_facade = export_bundle.collect_quest_items(root, "p")
            items_direct = quest_items.collect_quest_items(root, "p")
            self.assertEqual(items_facade, items_direct)

            ltx_facade = export_bundle.collect_ltx_overrides(root, "p")
            ltx_direct = ltx.collect_ltx_overrides(root, "p")
            self.assertEqual(ltx_facade, ltx_direct)

            report_facade = export_bundle.bundle_into_gamedata(
                root, "p", root / "out_gamedata")
            report_direct = builder.bundle_into_gamedata(
                root, "p", root / "out_gamedata_direct")
            self.assertEqual(report_facade, report_direct)
            self.assertEqual(report_facade["spawn_override_count"], 2)
            self.assertEqual(report_facade["quest_item_count"], 0)

            empty = root / "empty_gamedata"
            empty.mkdir()
            self.assertEqual(
                export_bundle.reference_validation(empty),
                reference_validation.reference_validation(empty),
            )


if __name__ == "__main__":
    unittest.main()

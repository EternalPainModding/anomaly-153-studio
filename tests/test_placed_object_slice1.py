"""Slice 1: placed Studio objects place-then-move and gizmo commit wiring.

The gizmo/placement CRUD behaviour is executed for real under Node against
the shipped ES modules (see r1_placed_object_gizmo_node_test.js): transform
read/sync (including the force/drag guard), commit success/failure rollback
and the "no full rebuild on success" rule, stay-in-place placement, and the
dragging-changed commit/flag ordering in the real map viewport listener.

The only static assertion left is the shift-click pass-through that feeds
stayInPlaceMode into placement_crud.js; the branch it controls is executed.
"""
from __future__ import annotations

import pathlib
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
NODE_TEST = pathlib.Path(__file__).resolve().parent / "r1_placed_object_gizmo_node_test.js"


def run_harness(*only: str) -> subprocess.CompletedProcess:
    cmd = ["node", str(NODE_TEST)]
    if only:
        cmd.append("--only=" + ",".join(only))
    return subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=60,
    )


def assert_harness_passes(self, stdout: str, expected: int) -> None:
    self.assertIn(f"PLACED_OBJECT_GIZMO_NODE_TESTS_PASS {expected}", stdout)


class TestPlacedObjectSlice1Executed(unittest.TestCase):
    def test_read_transform_and_force_drag_sync_execute_real_modules(self):
        proc = run_harness("readStudioObjectTransformFromGroup",
                           "syncStudioObjectGizmoLive")
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        assert_harness_passes(self, proc.stdout, 3)
        self.assertIn("rounds position/rotation", proc.stdout)
        self.assertIn("collapses non-uniform scale", proc.stdout)
        self.assertIn("requires force or an active drag", proc.stdout)

    def test_commit_success_avoids_full_rebuild_and_failure_rolls_back(self):
        proc = run_harness("commit success", "commit failure")
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        assert_harness_passes(self, proc.stdout, 2)
        self.assertIn("without a full rebuild", proc.stdout)
        self.assertIn("restores the drag-start snapshot", proc.stdout)

    def test_place_stay_in_place_mode_executes_real_crud(self):
        proc = run_harness("placeStudio3DObject")
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        assert_harness_passes(self, proc.stdout, 3)
        self.assertIn("stayInPlaceMode leaves gizmo mode/attach alone", proc.stdout)
        self.assertIn("without stayInPlaceMode leaves place mode / attaches", proc.stdout)
        self.assertIn("without stayInPlaceMode leaves place mode via setGizmoMode", proc.stdout)

    def test_drag_changed_commit_order_executes_real_listener(self):
        proc = run_harness("dragging-changed")
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        assert_harness_passes(self, proc.stdout, 2)
        self.assertIn("commits while the drag flag is still set", proc.stdout)
        self.assertIn("failed begin re-enables", proc.stdout)

    def test_shift_click_pass_stay_in_place_mode_to_crud(self):
        # Wiring contract only: the pointer handler must forward the shift
        # modifier; the CRUD branch it controls is executed above.
        interaction = (ROOT / "frontend" / "modules" / "map_viewport_interaction.js").read_text(
            encoding="utf-8")
        crud = (ROOT / "frontend" / "modules" / "placement_crud.js").read_text(
            encoding="utf-8")
        self.assertIn("stayInPlaceMode: e.shiftKey", interaction)
        self.assertIn("const stayInPlaceMode = Boolean(customParams?.stayInPlaceMode);", crud)
        self.assertIn("if (!stayInPlaceMode) {", crud)

    def test_full_harness_runs_all_ten_checks(self):
        proc = run_harness()
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        assert_harness_passes(self, proc.stdout, 10)
        self.assertEqual(proc.stdout.count("ok - "), 10)


if __name__ == "__main__":
    unittest.main()

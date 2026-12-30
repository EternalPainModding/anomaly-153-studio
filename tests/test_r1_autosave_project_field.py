#!/usr/bin/env python3
"""R1 bug hunt: autosave project-field isolation.

The autosave file stores a redundant ``project`` field.  The loader trusted
that field over the directory it was read from, so a mismatched/corrupt
state file could re-activate a different project; the next autosave then
persisted into that other project's ``autosave/state_latest.json``.  The
same loader backs backend startup, ``vfs.reload`` hot reload and the
``/api/autosave`` read, so all of them were exposed.

These tests prove the fix: the requested project directory is the authority,
and a mismatched field is normalized (the rest of the state is still used).
The ``project_switch`` path already re-set the field explicitly; startup and
hot reload relied on the loader, which is what this pins.
"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import autosave_service as asvc  # noqa: E402


def _reset_state(project: str = "orig") -> None:
    asvc.CURRENT_STATE.clear()
    asvc.CURRENT_STATE.update(asvc._default_state(project))
    asvc.UNDO_STACK.clear()
    asvc.REDO_STACK.clear()


def _write_state(project_dir: pathlib.Path, **overrides) -> None:
    state = {
        "project": project_dir.name,
        "active_level": "l01_escape",
        "placed_objects": [],
        "quest_edits": {},
        "dialog_edits": {},
        "graphs": {},
    }
    state.update(overrides)
    (project_dir / "autosave").mkdir(parents=True, exist_ok=True)
    (project_dir / "autosave" / "state_latest.json").write_text(
        json.dumps(state), encoding="utf-8")


class TestAutosaveProjectFieldIsolation(unittest.TestCase):
    def setUp(self):
        _reset_state("orig")
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.projects = pathlib.Path(self._tmpdir.name)
        self._patch = mock.patch.object(
            asvc, "PROJECTS_DIR", self.projects)
        self._patch.start()
        self.addCleanup(self._patch.stop)

        self.proj_a = self.projects / "projA"
        self.proj_b = self.projects / "projB"
        # projA's on-disk state claims to belong to projB.
        _write_state(
            self.proj_a,
            project="projB",
            active_level="l02_b",
            placed_objects=[{"id": "b1", "level": "l02_b",
                             "name": "from-b", "x": 1, "y": 2, "z": 3}],
        )
        _write_state(
            self.proj_b,
            project="projB",
            active_level="l01_escape",
            placed_objects=[{"id": "a1", "level": "l01_escape",
                             "name": "from-a", "x": 4, "y": 5, "z": 6}],
        )

    def test_apply_load_forces_requested_project_and_keeps_content(self):
        asvc.load_autosave_state("projA", apply_to_current=True)
        # The directory, not the redundant file field, is authoritative.
        self.assertEqual(asvc.CURRENT_STATE["project"], "projA")
        # The actual content of projA's file is still loaded (no quarantine
        # of a merely-mismatched metadata field).
        self.assertEqual(asvc.CURRENT_STATE["active_level"], "l02_b")
        self.assertEqual(
            [o["id"] for o in asvc.CURRENT_STATE["placed_objects"]], ["b1"])

    def test_persist_after_mismatched_state_stays_in_requested_project(self):
        asvc.load_autosave_state("projA", apply_to_current=True)
        asvc._persist_autosave("r1 project isolation")
        a = json.loads(
            (self.proj_a / "autosave" / "state_latest.json").read_text(
                encoding="utf-8"))
        b = json.loads(
            (self.proj_b / "autosave" / "state_latest.json").read_text(
                encoding="utf-8"))
        # projA was updated, projB was not touched by the switch/autosave.
        self.assertEqual(a["project"], "projA")
        self.assertEqual(a["active_level"], "l02_b")
        self.assertEqual(b["project"], "projB")
        self.assertEqual(b["active_level"], "l01_escape")
        self.assertEqual(b["placed_objects"],
                         [{"id": "a1", "level": "l01_escape",
                           "name": "from-a", "x": 4, "y": 5, "z": 6}])

    def test_read_only_load_never_reports_another_project(self):
        _reset_state("orig")
        loaded = asvc.load_autosave_state("projA")
        self.assertEqual(loaded["project"], "projA")
        self.assertEqual(loaded["active_level"], "l02_b")
        # Read-only must not mutate the live project either.
        self.assertEqual(asvc.CURRENT_STATE["project"], "orig")

    def test_matching_project_field_still_loads_normally(self):
        _write_state(self.proj_a, project="projA",
                     active_level="l03_c",
                     placed_objects=[{"id": "c1", "level": "l03_c",
                                      "name": "from-c", "x": 0, "y": 0,
                                      "z": 0}])
        asvc.load_autosave_state("projA", apply_to_current=True)
        self.assertEqual(asvc.CURRENT_STATE["project"], "projA")
        self.assertEqual(asvc.CURRENT_STATE["active_level"], "l03_c")
        self.assertEqual(
            [o["id"] for o in asvc.CURRENT_STATE["placed_objects"]], ["c1"])

    def test_missing_null_and_nonstring_project_fields_are_normalized(self):
        # Edge metadata: absent, null and non-string project fields must
        # not be trusted as a project selector either.
        cases = (
            ("absent", None, False),
            ("null", None, True),
            ("int", 123, True),
            ("list", ["projB"], True),
        )
        for label, bad, include in cases:
            with self.subTest(case=label):
                state = {
                    "active_level": "l02_b",
                    "placed_objects": [{"id": "b1", "level": "l02_b",
                                        "name": "from-b", "x": 1, "y": 2,
                                        "z": 3}],
                }
                if include:
                    state["project"] = bad
                (self.proj_a / "autosave" / "state_latest.json").write_text(
                    json.dumps(state), encoding="utf-8")
                asvc.load_autosave_state("projA", apply_to_current=True)
                self.assertEqual(asvc.CURRENT_STATE["project"], "projA")
                self.assertEqual(asvc.CURRENT_STATE["active_level"], "l02_b")


if __name__ == "__main__":
    unittest.main()
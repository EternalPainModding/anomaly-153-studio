"""Regression test for REVIEW_INBOX.md item: Split CURRENT_STATE between
v010_core_service.py and autosave_service.py.

Verifies that v010_core_service no longer rebinds a separate CURRENT_STATE
dict, so v010 shims, the extracted services (export_service,
spawn_check_service, quest_validation_service, placement_actions,
debug_console_service) and live routes all operate on the single shared
autosave_service.CURRENT_STATE instance -- no drift between project state,
undo/redo, and exports -- while remaining patchable via
mock.patch.object(v010, "CURRENT_STATE").
"""
import copy
import pathlib
import sys
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import autosave_service
import v010_core_service as v010


class TestCurrentStateUnification(unittest.TestCase):
    def setUp(self):
        self._snapshot = copy.deepcopy(v010.CURRENT_STATE)

    def tearDown(self):
        v010.CURRENT_STATE.clear()
        v010.CURRENT_STATE.update(copy.deepcopy(self._snapshot))

    def test_single_shared_current_state_owner(self):
        # v010 must not rebind its own dict: one shared owner (autosave_service).
        self.assertIs(v010.CURRENT_STATE, autosave_service.CURRENT_STATE)

    def test_no_drift_between_v010_and_autosave_service(self):
        v010.CURRENT_STATE["project"] = "unified-project"
        self.assertEqual(autosave_service.CURRENT_STATE["project"], "unified-project")

        autosave_service.CURRENT_STATE["active_level"] = "l02_garbage"
        self.assertEqual(v010.CURRENT_STATE["active_level"], "l02_garbage")

    def test_patch_object_isolates_v010_state(self):
        with mock.patch.object(v010, "CURRENT_STATE", {"project": "patched"}):
            self.assertEqual(v010.CURRENT_STATE["project"], "patched")
            # autosave_service's instance must not be affected by the patch.
            self.assertEqual(autosave_service.CURRENT_STATE["project"], "default")
        # After the patch, v010 is back on the shared instance.
        self.assertIs(v010.CURRENT_STATE, autosave_service.CURRENT_STATE)
        self.assertEqual(v010.CURRENT_STATE["project"], "default")


if __name__ == "__main__":
    unittest.main()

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

    def test_patch_object_updates_shared_state_when_both_bound(self):
        # M2.4 live routes call autosave_service; tests patch both names to the
        # same dict (see tests/studio_autosave_testkit.py).
        patched = copy.deepcopy(autosave_service.CURRENT_STATE)
        patched["project"] = "patched"
        with mock.patch.object(autosave_service, "CURRENT_STATE", patched), \
                mock.patch.object(v010, "CURRENT_STATE", patched):
            self.assertEqual(autosave_service.CURRENT_STATE["project"], "patched")
            self.assertEqual(v010.CURRENT_STATE["project"], "patched")
        self.assertIs(v010.CURRENT_STATE, autosave_service.CURRENT_STATE)


if __name__ == "__main__":
    unittest.main()

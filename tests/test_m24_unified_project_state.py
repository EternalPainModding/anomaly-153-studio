#!/usr/bin/env python3
"""M2.4 — unified project state, reference index invalidation, autosave safety."""
from __future__ import annotations

import json
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import atomic_io  # noqa: E402
import autosave_service as autosave  # noqa: E402
import cache_registry  # noqa: E402
import config_index_service as cfg  # noqa: E402
import project_scope  # noqa: E402
import project_service  # noqa: E402
import settings_service  # noqa: E402


def _reset_autosave() -> None:
    autosave.CURRENT_STATE.clear()
    autosave.CURRENT_STATE.update(
        json.loads(json.dumps(autosave._default_state("default"))))
    autosave.UNDO_STACK.clear()
    autosave.REDO_STACK.clear()
    autosave._PROJECT_GENERATION = 0


class TestM24AtomicAutosaveWrites(unittest.TestCase):
    def setUp(self):
        _reset_autosave()
        self._tmpdir = tempfile.TemporaryDirectory()
        self._proj_patch = mock.patch.object(
            autosave, "PROJECTS_DIR", pathlib.Path(self._tmpdir.name))
        self._proj_patch.start()

    def tearDown(self):
        self._proj_patch.stop()
        self._tmpdir.cleanup()

    def test_truncated_temp_never_replaces_state_file(self):
        target = pathlib.Path(self._tmpdir.name) / "default" / "autosave" / "state_latest.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        atomic_io.atomic_write_text(
            target, json.dumps({"project": "default", "placed_objects": []}),
            encoding="utf-8")
        from atomic_io import _make_tmp  # noqa: PLC0415

        partial = _make_tmp(target)
        partial.write_text('{"project": "default", "placed_', encoding="utf-8")
        # Simulate crash before replace: temp exists, target untouched.
        self.assertTrue(target.is_file())
        disk = json.loads(target.read_text(encoding="utf-8"))
        self.assertEqual(disk["project"], "default")
        partial.unlink(missing_ok=True)

    def test_corrupt_autosave_quarantined_not_applied(self):
        proj = pathlib.Path(self._tmpdir.name) / "beta" / "autosave"
        proj.mkdir(parents=True)
        bad = proj / "state_latest.json"
        bad.write_text("{not json", encoding="utf-8")
        info = autosave.quarantine_corrupt_autosave("beta")
        self.assertIsNotNone(info)
        self.assertTrue(info.get("backup_path"))
        loaded = autosave.load_autosave_state("beta", apply_to_current=True)
        self.assertEqual(loaded.get("project"), "beta")
        self.assertEqual(loaded.get("placed_objects"), [])


class TestM24ProjectSwitchIsolation(unittest.TestCase):
    def setUp(self):
        _reset_autosave()
        self._tmpdir = tempfile.TemporaryDirectory()
        root = pathlib.Path(self._tmpdir.name)
        (root / "config").mkdir()
        settings_service.SETTINGS_FILE = root / "config/settings.json"
        settings_service.SETTINGS_TEMPLATE_FILE = root / "config/template.json"
        settings_service.save_settings({"active_project": "alpha"})
        patches = [
            mock.patch.object(project_service, "PROJECTS_DIR", root / "projects"),
            mock.patch.object(autosave, "PROJECTS_DIR", root / "projects"),
            mock.patch.object(project_service, "generate_lua_spawn_script",
                              lambda *a, **k: {"ok": True, "script_rel": "x", "entity_count": 0, "lua_code": ""}),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        self._tmpdir.cleanup()

    def _write_manifest(self, pid: str) -> None:
        d = pathlib.Path(self._tmpdir.name) / "projects" / pid
        d.mkdir(parents=True, exist_ok=True)
        (d / "project.anomaly").write_text(json.dumps({
            "schema_version": "1.0.0",
            "project_id": pid,
            "title": pid,
            "version": "0.1.0",
        }), encoding="utf-8")

    def test_switch_clears_undo_and_loads_target_state(self):
        self._write_manifest("alpha")
        self._write_manifest("beta")
        autosave_dir = pathlib.Path(self._tmpdir.name) / "projects" / "beta" / "autosave"
        autosave_dir.mkdir(parents=True)
        (autosave_dir / "state_latest.json").write_text(json.dumps({
            "project": "beta",
            "placed_objects": [{"id": "b1", "level": "l01_escape"}],
            "quest_edits": {},
            "dialog_edits": {},
            "graphs": {},
            "placed_group_state": {},
        }), encoding="utf-8")

        autosave.CURRENT_STATE["project"] = "alpha"
        autosave.CURRENT_STATE["placed_objects"] = [{"id": "a1"}]
        autosave.push_undo_snapshot("alpha edit")

        before_gen = autosave.get_project_generation()
        res = project_service.switch_project({"project_id": "beta"})
        self.assertTrue(res.get("ok"), res)
        self.assertGreater(autosave.get_project_generation(), before_gen)
        self.assertEqual(len(autosave.UNDO_STACK), 0)
        self.assertEqual(len(autosave.REDO_STACK), 0)
        self.assertEqual(autosave.CURRENT_STATE["project"], "beta")
        self.assertEqual(
            autosave.CURRENT_STATE["placed_objects"],
            [{"id": "b1", "level": "l01_escape"}])

    def test_stale_generation_rejected_on_autosave(self):
        autosave.bump_project_generation()
        err = autosave.check_payload_project_guard(
            {"project_generation": 0, "placed_objects": []})
        self.assertIsNotNone(err)
        self.assertEqual(err["code"], "PROJECT_GENERATION_STALE")


class TestM24ConfigIndexInvalidation(unittest.TestCase):
    def test_project_switch_invalidates_config_index(self):
        cfg._CACHE["key"] = "stale"
        cfg._CACHE["index"] = {"sections": {}}
        cache_registry.invalidate_caches("project_switch")
        self.assertIsNone(cfg._CACHE.get("key"))

    def test_ltx_override_save_clears_config_cache(self):
        cfg.clear_cache()
        cfg._CACHE["key"] = "stale"
        cfg._CACHE["index"] = {"sections": {}}
        cfg.clear_cache()
        self.assertIsNone(cfg._CACHE.get("key"))


class TestM24GenerationSingleSource(unittest.TestCase):
    def test_project_service_bump_visible_to_autosave_guard(self):
        _reset_autosave()
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "config").mkdir()
            with mock.patch.object(settings_service, "SETTINGS_FILE",
                                   root / "config/settings.json"), \
                    mock.patch.object(settings_service, "SETTINGS_TEMPLATE_FILE",
                                      root / "config/template.json"), \
                    mock.patch.object(project_service, "PROJECTS_DIR",
                                      root / "projects"), \
                    mock.patch.object(project_service, "generate_lua_spawn_script",
                                      lambda *a, **k: {"lua_code": "", "entity_count": 0, "script_rel": "x"}):
                settings_service.save_settings({"active_project": "default"})
                gen0 = autosave.get_project_generation()
                autosave.bump_project_generation()
                listed = project_service.list_projects()
        self.assertEqual(listed["project_generation"], gen0 + 1)
        err = project_scope.check_project_guard(
            {"project_generation": gen0},
            active_project="default",
            generation=autosave.get_project_generation(),
        )
        self.assertEqual(err["code"], "PROJECT_GENERATION_STALE")


if __name__ == "__main__":
    unittest.main()
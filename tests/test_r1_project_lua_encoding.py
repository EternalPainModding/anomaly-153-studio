#!/usr/bin/env python3
"""R1 bughunt: generated Lua spawn scripts must not be silently cp1251-corrupted.

The spawn script written to ``gamedata/scripts/mod_studio_spawns_<slug>.script``
is a cp1251 file.  A project/object name containing a character the legacy
encoding cannot represent (emoji, CJK, some symbols) used to be rewritten as
"?" with ``errors="replace"`` while the API still returned ok=True, so the
game shipped/launched a script whose object names were corrupted and the
caller had no way to tell.  The same hole existed for the write_to_disk=False
preview, which the export staging re-encodes and writes.

These tests assert the honest behaviour: refuse the operation with a typed
code, leave any existing script untouched, and never report ok=True.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import project_service  # noqa: E402
import settings_service  # noqa: E402
import v010_core_service as v010  # noqa: E402
from test_bugfixes_services import IsolatedStudioTestCase  # noqa: E402


def _write_project(projects: Path, pid: str, *, object_name: str) -> Path:
    pdir = projects / pid
    (pdir / "autosave").mkdir(parents=True, exist_ok=True)
    state = {
        "project": pid,
        "active_level": "l01_escape",
        "placed_objects": [{
            "id": "obj_1",
            "story_id": "story_1",
            "name": object_name,
            "section": "stalker_sim_ecolog",
            "level": "l01_escape",
            "x": 0.0, "y": 0.0, "z": 0.0, "rot_y": 0.0,
            "lvid": 0, "gvid": 0,
        }],
    }
    (pdir / "autosave" / "state_latest.json").write_text(
        json.dumps(state, ensure_ascii=False), encoding="utf-8")
    script = pdir / "gamedata" / "scripts" / f"mod_studio_spawns_{pid}.script"
    script.parent.mkdir(parents=True, exist_ok=True)
    # Sentinel: a refused generation must not clobber an existing script.
    script.write_bytes(b"// pre-existing script\n")
    return pdir, script


class ProjectLuaEncodingTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.projects = Path(self._tmp.name)
        self._orig_projects = project_service.PROJECTS_DIR
        self._orig_manifest = project_service.load_manifest
        self.addCleanup(setattr, project_service, "PROJECTS_DIR", self._orig_projects)
        self.addCleanup(setattr, project_service, "load_manifest", self._orig_manifest)
        project_service.PROJECTS_DIR = self.projects

    def _run(self, *, title, object_name, write_to_disk):
        pid = "emoji_proj"
        _write_project(self.projects, pid, object_name=object_name)
        project_service.load_manifest = lambda p: {"title": title, "version": "1.0"}
        return project_service.generate_lua_spawn_script(
            pid, write_to_disk=write_to_disk)

    def test_write_refuses_uncp1251_object_name_and_keeps_old_script(self):
        res = self._run(
            title="Emoji Project",
            object_name="st_emoji_\U0001F600_name",
            write_to_disk=True,
        )
        self.assertFalse(
            res.get("ok"),
            msg=f"expected refusal, got ok=True: {res!r}")
        self.assertEqual(res.get("code"), "LUA_ENCODING_NOT_REPRESENTABLE")
        self.assertEqual(res.get("http_status"), 400)
        script = (self.projects / "emoji_proj" / "gamedata" / "scripts"
                  / "mod_studio_spawns_emoji_proj.script")
        self.assertEqual(script.read_bytes(), b"// pre-existing script\n")

    def test_preview_refuses_uncp1251_text_before_export_writes_it(self):
        # export_db0_staging uses write_to_disk=False and then writes the
        # returned code; the preview must refuse so the export aborts
        # instead of shipping a corrupted script.
        res = self._run(
            title="Emoji Project",
            object_name="st_emoji_\U0001F600_name",
            write_to_disk=False,
        )
        self.assertFalse(
            res.get("ok"),
            msg=f"expected preview refusal, got ok=True: {res!r}")
        self.assertEqual(res.get("code"), "LUA_ENCODING_NOT_REPRESENTABLE")

    def test_cp1251_representable_text_still_generates_and_writes(self):
        # Regression guard: refusing unencodable characters must not break
        # normal Russian/latin project content.
        res = self._run(
            title="Проект",
            object_name="st_лук_01",
            write_to_disk=True,
        )
        self.assertTrue(res.get("ok"), msg=f"unexpected failure: {res!r}")
        script = (self.projects / "emoji_proj" / "gamedata" / "scripts"
                  / "mod_studio_spawns_emoji_proj.script")
        self.assertNotEqual(script.read_bytes(), b"// pre-existing script\n")
        self.assertIn("st_\u043b\u0443\u043a_01".encode("cp1251"), script.read_bytes())


class ProjectSaveLuaEncodingTests(IsolatedStudioTestCase):
    def test_save_propagates_lua_encoding_failure_without_clobbering_script(self):
        self.assertTrue(project_service.create_project(
            {"project_id": "emo", "title": "Emoji", "switch_to": True})["ok"])
        script = (self.root / "projects" / "emo" / "gamedata" / "scripts"
                  / "mod_studio_spawns_emo.script")
        before = script.read_bytes() if script.is_file() else None
        v010.CURRENT_STATE["placed_objects"] = [{
            "id": "o1",
            "story_id": "s1",
            "name": "st_\U0001F600_x",
            "section": "stalker_sim_ecolog",
            "level": "l01_escape",
            "x": 0.0, "y": 0.0, "z": 0.0, "rot_y": 0.0,
            "lvid": 0, "gvid": 0,
        }]
        res = project_service.save_project_and_snapshot(
            {"project_id": "emo", "title": "Emoji 2"})
        self.assertFalse(res.get("ok"), msg=f"expected refusal, got {res!r}")
        self.assertEqual(res.get("code"), "LUA_ENCODING_NOT_REPRESENTABLE")
        self.assertEqual(res.get("http_status"), 400)
        # The refused save must not replace the script with a cp1251-"?" copy.
        after = script.read_bytes() if script.is_file() else None
        self.assertEqual(after, before)


class ProjectSwitchLuaEncodingTests(IsolatedStudioTestCase):
    def _write_project_state(self, pid, object_name):
        autosave_dir = (self.root / "projects" / pid / "autosave")
        autosave_dir.mkdir(parents=True, exist_ok=True)
        state = {
            "project": pid,
            "active_level": "l01_escape",
            "placed_objects": [{
                "id": "o1",
                "story_id": "s1",
                "name": object_name,
                "section": "stalker_sim_ecolog",
                "level": "l01_escape",
                "x": 0.0, "y": 0.0, "z": 0.0, "rot_y": 0.0,
                "lvid": 0, "gvid": 0,
            }],
            "quest_edits": {},
            "dialog_edits": {},
            "graphs": {},
        }
        (autosave_dir / "state_latest.json").write_text(
            json.dumps(state, ensure_ascii=False), encoding="utf-8")

    def _script_path(self, pid):
        return (self.root / "projects" / pid / "gamedata" / "scripts"
                / f"mod_studio_spawns_{pid}.script")

    def test_switch_to_project_with_uncp1251_spawns_aborts_without_commit(self):
        self.assertTrue(project_service.create_project(
            {"project_id": "src", "title": "Src", "switch_to": False})["ok"])
        self.assertTrue(project_service.switch_project(
            {"project_id": "src"})["ok"])
        self.assertEqual(v010.CURRENT_STATE["project"], "src")
        self.assertTrue(project_service.create_project(
            {"project_id": "dst", "title": "Dst", "switch_to": False})["ok"])
        self._write_project_state("dst", "st_\U0001F600_x")
        script = self._script_path("dst")
        before_script = script.read_bytes() if script.is_file() else None

        res = project_service.switch_project({"project_id": "dst"})

        self.assertFalse(res.get("ok"), msg=f"switch reported success: {res!r}")
        self.assertEqual(res.get("code"), "LUA_ENCODING_NOT_REPRESENTABLE")
        self.assertEqual(res.get("http_status"), 400)
        # No commit: the active project and in-memory state stay on src.
        self.assertEqual(settings_service.load_settings()["active_project"], "src")
        self.assertEqual(v010.CURRENT_STATE["project"], "src")
        self.assertNotIn("st_\U0001F600_x",
                         json.dumps(v010.CURRENT_STATE.get("placed_objects", []),
                                    ensure_ascii=False))
        # The target's spawn script was not replaced with a corrupted copy.
        after_script = script.read_bytes() if script.is_file() else None
        self.assertEqual(after_script, before_script)


if __name__ == "__main__":
    unittest.main()

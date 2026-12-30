#!/usr/bin/env python3
"""R1 bug hunt: project Lua generation must survive JSON integers that are
too large for a float (OverflowError) in autosave data.

Bug (proved before the fix): ``project_lua.generate_lua_script_impl``
converts placed-object coordinates and scales with ``float()``/``int()``,
but ``_num()`` only catches ``TypeError``/``ValueError`` and the scale
branch catches neither.  A project autosave (or in-memory state restored
from one) containing a JSON integer such as ``10**400`` is valid JSON but
cannot be converted to float, so generation crashed with
``OverflowError``.  ``/api/projects/generate_lua_spawns`` and
``/api/projects`` (which previews the active project's Lua) answered
HTTP 500 BACKEND_POST_ERROR/BACKEND_GET_ERROR instead of generating the
script using the same fallback already used for NaN/inf coordinates.

Fix: ``_num()`` and the scale conversion catch ``OverflowError`` too; an
out-of-float-range integer falls back to the same 0.0 / "not exported"
path as NaN/inf, so a corrupt coordinate can no longer take the endpoint
down.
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
sys.path.insert(0, str(ROOT))

import autosave_service  # noqa: E402
import project_service  # noqa: E402
import server  # noqa: E402
import settings_service  # noqa: E402

HUGE = 10 ** 400

HUGE_OBJECTS = [
    # JSON integer literal: valid JSON, not representable as float.
    {"id": "huge_coord", "section": "s", "level": "l01_escape",
     "x": HUGE, "y": 1, "z": 2, "lvid": 1, "gvid": 1},
    {"id": "huge_scale", "section": "s", "level": "l01_escape",
     "x": 3, "y": 4, "z": 5, "lvid": 2, "gvid": 2, "scale": HUGE},
]


def _install_project_isolation(testcase):
    """Point project/settings/autosave writes at a temp tree and add a
    project whose autosave carries out-of-float-range integers."""
    tmp = tempfile.TemporaryDirectory()
    testcase.addCleanup(tmp.cleanup)
    root = pathlib.Path(tmp.name)
    projects = root / "projects"
    projects.mkdir()
    settings = {
        "active_project": "p",
        "anomaly_path": "",
        "mo2_path": "",
        "addons_input_path": "",
        "mods_output_path": "",
    }
    pdir = projects / "p"
    (pdir / "autosave").mkdir(parents=True)
    (pdir / "project.anomaly").write_text(
        json.dumps({"project_id": "p", "title": "P"}), encoding="utf-8")
    state = {
        "project": "p",
        "placed_objects": HUGE_OBJECTS,
        "quest_edits": {},
        "dialog_edits": {},
        "graphs": {},
    }
    (pdir / "autosave" / "state_latest.json").write_text(
        json.dumps(state), encoding="utf-8")

    def fake_load_settings():
        return dict(settings)

    def fake_save_settings(updates=None, **kwargs):
        if updates:
            settings.update(updates)
        return {"ok": True, "settings": dict(settings)}

    patchers = [
        mock.patch.object(project_service, "PROJECTS_DIR", projects),
        mock.patch.object(autosave_service, "PROJECTS_DIR", projects),
        mock.patch.object(settings_service, "load_settings",
                          side_effect=fake_load_settings),
        mock.patch.object(settings_service, "save_settings",
                          side_effect=fake_save_settings),
    ]
    for patcher in patchers:
        patcher.start()
    testcase.addCleanup(lambda: [p.stop() for p in patchers])
    return projects, settings


def _post(path: str, payload: dict):
    raw = json.dumps(payload).encode("utf-8")
    return server.dispatch_inprocess_request("POST", path, raw)


def _get(path: str):
    return server.dispatch_inprocess_request("GET", path)


class ProjectLuaHugeIntegerTests(unittest.TestCase):
    def setUp(self):
        _install_project_isolation(self)

    def test_generate_lua_spawns_survives_huge_integer_memory_state(self):
        with mock.patch.object(autosave_service, "CURRENT_STATE",
                               {"project": "p",
                                "placed_objects": HUGE_OBJECTS,
                                "quest_edits": {}, "dialog_edits": {},
                                "graphs": {}}):
            status, _ctype, body = _post(
                "/api/projects/generate_lua_spawns", {"project_id": "p"})
        self.assertEqual(status, 200, body)
        data = json.loads(body)
        self.assertTrue(data.get("ok"), data)
        self.assertEqual(data.get("entity_count"), 2, data)
        # The huge coordinate falls back like NaN/inf (0.0), not a crash.
        self.assertIn("x = 0.0", data["lua_code"])
        # The huge scale is reported as not exported, like NaN/inf.
        self.assertGreaterEqual(data.get("scale_not_exported_count", 0), 1)
        self.assertTrue(any("scale != 1" in w for w in data.get("warnings", [])),
                        data.get("warnings"))

    def test_project_list_survives_huge_integer_in_active_autosave(self):
        # The active project lives only on disk; /api/projects previews its
        # Lua, which used to 500 on the out-of-float-range integer.
        with mock.patch.object(autosave_service, "CURRENT_STATE",
                               {"project": "other"}):
            status, _ctype, body = _get("/api/projects")
        self.assertEqual(status, 200, body)
        data = json.loads(body)
        self.assertTrue(data.get("ok"), data)
        lua = data.get("lua_spawn_script") or {}
        self.assertTrue(lua.get("ok"), lua)
        self.assertEqual(lua.get("entity_count"), 2, lua)
        self.assertIn("x = 0.0", lua["lua_code"])


if __name__ == "__main__":
    unittest.main()
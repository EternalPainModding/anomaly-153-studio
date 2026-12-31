#!/usr/bin/env python3
"""R1 bug hunt: project ids must be strings.

Bug (proven before the fix): a truthy non-string ``project_id``
(``123``, ``1.5``, ``True``, ``[]``, ``{}``, ...) passed the explicit-id
check (which stringified it) and then crashed in
``sanitize_project_id`` with AttributeError/TypeError because a
non-string has no ``.strip()``.  The HTTP routes answered 500
BACKEND_POST_ERROR instead of a 400, and
``/api/projects/generate_lua_spawns``/``.../simulate_lua_spawns``
crashed the same way.  ``/api/projects/save`` also silently fell back
to the active project for falsy non-strings (``[]``, ``{}``).

Fix: ``_resolve_project_id`` rejects every non-string id with 400
INVALID_PROJECT_ID; ``generate_lua_spawn_script`` refuses non-strings
honestly; ``simulate_lua_spawn_script`` never runs an empty script when
generation fails; ``import_mod_into_project`` rejects non-string ids.
Valid string ids (including numeric-looking ones) and omitted ids keep
their previous behaviour.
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


def _install_project_isolation(testcase):
    """Point project/settings/autosave writes at a temp tree.

    Returns the mutable settings dict that the patched
    ``load_settings``/``save_settings`` share, so a project switch is
    visible to ``list_projects`` exactly as in production.
    """
    tmp = tempfile.TemporaryDirectory()
    testcase.addCleanup(tmp.cleanup)
    root = pathlib.Path(tmp.name)
    projects = root / "projects"
    projects.mkdir()
    settings = {
        "active_project": "default",
        "anomaly_path": "",
        "mo2_path": "",
        "addons_input_path": "",
        "mods_output_path": "",
    }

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
    return settings


def _post(path: str, payload: dict):
    raw = json.dumps(payload).encode("utf-8")
    return server.dispatch_inprocess_request("POST", path, raw)


NON_STRING_IDS = (123, 1.5, True, False, 0, [], {}, ["alpha"], {"x": 1})


class ProjectIdInputTests(unittest.TestCase):
    def setUp(self):
        _install_project_isolation(self)

    def _create(self, project_id="alpha", title="Alpha"):
        status, _ctype, body = _post(
            "/api/projects/create",
            {"project_id": project_id, "title": title})
        return status, json.loads(body)

    def test_create_rejects_every_non_string_project_id_with_400(self):
        for bad in NON_STRING_IDS:
            with self.subTest(project_id=bad):
                status, payload = self._create(bad, "T")
                self.assertEqual(status, 400)
                self.assertFalse(payload["ok"])
                self.assertEqual(payload["code"], "INVALID_PROJECT_ID")
                self.assertIn("string", payload["error"].lower())
        # Nothing was created by the rejected requests.
        self.assertEqual(list(project_service.PROJECTS_DIR.iterdir()), [])

    def test_switch_rejects_every_non_string_project_id_with_400(self):
        with mock.patch.object(
                settings_service, "save_settings",
                side_effect=lambda *a, **k: (_ for _ in ()).throw(
                    AssertionError("save_settings must not be called"))) as save:
            for bad in NON_STRING_IDS:
                with self.subTest(project_id=bad):
                    status, _ctype, body = _post(
                        "/api/projects/switch", {"project_id": bad})
                    self.assertEqual(status, 400)
                    payload = json.loads(body)
                    self.assertFalse(payload["ok"])
                    self.assertEqual(payload["code"], "INVALID_PROJECT_ID")
            save.assert_not_called()

    def test_save_rejects_every_non_string_project_id_with_400(self):
        for bad in NON_STRING_IDS:
            with self.subTest(project_id=bad):
                status, _ctype, body = _post(
                    "/api/projects/save",
                    {"project_id": bad, "create_snapshot": False})
                self.assertEqual(status, 400)
                payload = json.loads(body)
                self.assertFalse(payload["ok"])
                self.assertEqual(payload["code"], "INVALID_PROJECT_ID")

    def test_lua_generation_endpoints_reject_non_string_ids(self):
        for path in ("/api/projects/generate_lua_spawns",
                     "/api/projects/simulate_lua_spawns"):
            for bad in NON_STRING_IDS:
                with self.subTest(path=path, project_id=bad):
                    status, _ctype, body = _post(path, {"project_id": bad})
                    self.assertEqual(status, 400)
                    payload = json.loads(body)
                    self.assertFalse(payload["ok"])
                    self.assertEqual(payload["code"], "INVALID_PROJECT_ID")
                    self.assertEqual(payload.get("http_status"), 400)
                    # Never an empty script executed as success.
                    self.assertNotEqual(payload.get("entity_count"), 1)

    def test_import_mod_rejects_non_string_project_id(self):
        with tempfile.TemporaryDirectory() as mod_dir:
            pathlib.Path(mod_dir, "gamedata").mkdir()
            status, _ctype, body = _post(
                "/api/settings/import_mod",
                {"mod_path": mod_dir, "project_id": 123})
            self.assertEqual(status, 400)
            payload = json.loads(body)
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["code"], "INVALID_PROJECT_ID")


class ProjectCreateSwitchFailureTests(unittest.TestCase):
    def setUp(self):
        self.settings = _install_project_isolation(self)
        # server import can leave the in-memory state pointing at another
        # project; align it with the isolated settings before the switch.
        autosave_service.CURRENT_STATE["project"] = self.settings["active_project"]

    def test_unencodable_title_fails_create_switch_and_leaves_old_project_active(self):
        # The Project Workspace Manager always creates with switch_to:true
        # and must not report success when the backend refuses the switch
        # (e.g. the generated cp1251 Lua script cannot encode the title).
        status, _ctype, body = _post("/api/projects/create", {
            "project_id": "emoji_mod",
            "title": "Cordon \U0001F600 Story",
            "switch_to": True,
        })
        # The route reports the typed 400 from the aborted switch; the
        # frontend must treat any ok:false as failure, not as success.
        self.assertEqual(status, 400, body)
        created = json.loads(body)
        self.assertFalse(created["ok"])
        self.assertEqual(created["code"], "LUA_ENCODING_NOT_REPRESENTABLE")
        self.assertEqual(created["http_status"], 400)
        self.assertIn("not representable in cp1251", created["error"])
        self.assertEqual(created["project_id"], "emoji_mod")
        # The manifest was written, but the switch was rolled back/aborted:
        # the old project is still active and the new one is not switched.
        self.assertEqual(created["active_project"], "default")
        self.assertEqual(self.settings["active_project"], "default")
        manifest = project_service.PROJECTS_DIR / "emoji_mod" / "project.anomaly"
        self.assertTrue(manifest.is_file(), "create writes the manifest before switching")

        # Switching directly to the same project must also fail honestly.
        status, _ctype, body = _post("/api/projects/switch", {"project_id": "emoji_mod"})
        self.assertEqual(status, 400, body)
        switched = json.loads(body)
        self.assertFalse(switched["ok"])
        self.assertEqual(switched["active_project"], "default")
        self.assertEqual(self.settings["active_project"], "default")


class ProjectIdValidInputTests(unittest.TestCase):
    def setUp(self):
        self.settings = _install_project_isolation(self)

    def _create(self, project_id, title=None):
        status, _ctype, body = _post(
            "/api/projects/create",
            {"project_id": project_id,
             "title": title or project_id})
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def test_valid_string_ids_create_switch_save_and_generate(self):
        created = self._create("alpha", "Alpha")
        self.assertTrue(created["ok"])
        self.assertEqual(created["active_project"], "alpha")

        status, _ctype, body = _post(
            "/api/projects/switch", {"project_id": "alpha"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["active_project"], "alpha")

        status, _ctype, body = _post(
            "/api/projects/save", {"project_id": "alpha"})
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["ok"])

        status, _ctype, body = _post(
            "/api/projects/generate_lua_spawns", {"project_id": "alpha"})
        self.assertEqual(status, 200)
        generated = json.loads(body)
        self.assertTrue(generated["ok"])
        self.assertEqual(generated["project_id"], "alpha")

    def test_numeric_string_id_is_a_valid_id(self):
        created = self._create("123", "Numeric")
        self.assertTrue(created["ok"])
        self.assertEqual(created["active_project"], "123")

    def test_omitted_or_empty_id_keeps_previous_fallback_behaviour(self):
        # create with no id falls back to the title; save with no id
        # targets the active project (here alpha).
        self._create("alpha", "Alpha")

        status, _ctype, body = _post("/api/projects/save", {})
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["ok"])

        status, _ctype, body = _post("/api/projects/save", {"project_id": ""})
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["ok"])

        status, _ctype, body = _post("/api/projects/create", {"title": "NoId"})
        self.assertEqual(status, 200)
        created = json.loads(body)
        self.assertTrue(created["ok"])
        self.assertEqual(created["active_project"], "NoId")

    def test_service_level_non_string_project_id_is_a_400_result(self):
        result = project_service.create_project(
            {"project_id": 123, "title": "T"})
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], "INVALID_PROJECT_ID")
        self.assertEqual(result["http_status"], 400)

        generated = project_service.generate_lua_spawn_script(123)
        self.assertFalse(generated["ok"])
        self.assertEqual(generated["code"], "INVALID_PROJECT_ID")
        self.assertEqual(generated["http_status"], 400)
        self.assertEqual(generated["lua_code"], "")
        self.assertEqual(generated["entity_count"], 0)

        simulated = project_service.simulate_lua_spawn_script(123)
        self.assertFalse(simulated["ok"])
        self.assertEqual(simulated["code"], "INVALID_PROJECT_ID")
        self.assertEqual(simulated["http_status"], 400)

        # sanitize_project_id itself must not crash on non-strings
        # (legacy/internal callers), it coerces them deterministically.
        self.assertEqual(project_service.sanitize_project_id(123), "123")
        self.assertEqual(project_service.sanitize_project_id(None), "default")


if __name__ == "__main__":
    unittest.main()
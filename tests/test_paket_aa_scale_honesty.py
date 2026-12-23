"""Paket AA: scale honesty (no fake engine scale) + hardening.

Checked, not guessed: the engine spawn record carries
position+angle only (backend/spawn_parser.py), the Lua spawn
pattern is alife_create(section, pos, lvid, gvid) + se_obj.angle,
and neither the addon test data nor this repo contains a
set_scale/visual_scale/scale_factor pattern.  So scale cannot
land in Export/Lua honestly and multi-scale is not built.
Instead the silent loss is closed: scale bounds are enforced,
Lua generation names every scale != 1 (warning + script header),
the .db0/MO2 export gate carries that warning instead of
dropping it, and the UI warns where the objects are.
"""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import project_service  # noqa: E402
import v010_core_service as v010  # noqa: E402


class Case(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = pathlib.Path(self._tmp.name)

        def patch(mod, name, value):
            old = getattr(mod, name)
            setattr(mod, name, value)
            self.addCleanup(setattr, mod, name, old)

        patch(v010, "PROJECTS_DIR", root / "projects")
        patch(v010, "EXPORTS_DIR", root / "exports")
        patch(project_service, "PROJECTS_DIR", root / "projects")
        patch(v010, "CURRENT_STATE", {
            "project": "default", "active_level": "promzona",
            "active_campaign": "tm_escape.ltx",
            "active_dialog": "inf_trader_buy_transitions",
            "placed_objects": [], "placed_group_state": {},
            "quest_edits": {}, "dialog_edits": {}, "graphs": {},
            "updated_at": "",
        })
        patch(v010, "UNDO_STACK", [])
        patch(v010, "REDO_STACK", [])

    def place(self, **kw):
        body = {"op": "place", "section": "quest_case_01",
                "x": 0.0, "y": 2.0, "z": 0.0, "level": "promzona"}
        body.update(kw)
        return v010.handle_placement_action(body)

    def objs(self):
        return v010.CURRENT_STATE["placed_objects"]


class TestScaleBounds(Case):
    def test_place_refuses_out_of_bounds_scale_without_undo(self):
        for bad in (0, -1, 0.01, 20.5, 1000):
            res = self.place(scale=bad)
            self.assertFalse(res["ok"], (bad, res))
            self.assertIn("scale", res["error"])
            self.assertIn("editor-only", res["error"])
        self.assertEqual(self.objs(), [])
        self.assertEqual(len(v010.UNDO_STACK), 0)

    def test_place_accepts_bounds_and_default(self):
        for good in (None, 0.05, 1.0, 1.15, 20.0):
            kw = {} if good is None else {"scale": good}
            res = self.place(**kw)
            self.assertTrue(res["ok"], (good, res))
            self.assertEqual(res["object"]["scale"],
                             1.0 if good is None else good)

    def test_update_refuses_bad_scale_atomically(self):
        oid = self.place(scale=1.5)["object"]["id"]
        v010.UNDO_STACK.clear()
        for bad in (0, -2, 21):
            res = v010.handle_placement_action({
                "op": "rotate_scale", "id": oid, "level": "promzona",
                "rot_y": 90.0, "scale": bad})
            self.assertFalse(res["ok"], (bad, res))
            # Rotation must not half-apply with the refused scale.
            self.assertEqual(self.objs()[0]["rot_y"], 0.0)
            self.assertEqual(self.objs()[0]["scale"], 1.5)
        self.assertEqual(len(v010.UNDO_STACK), 0)
        res = v010.handle_placement_action({
            "op": "rotate_scale", "id": oid, "level": "promzona",
            "rot_y": 90.0, "scale": 2.0})
        self.assertTrue(res["ok"] and res["changed"], res)
        self.assertEqual(len(v010.UNDO_STACK), 1)
        self.assertTrue(v010.perform_undo()["ok"])
        self.assertEqual(self.objs()[0]["scale"], 1.5)


class TestLuaScaleWarning(Case):
    def seed(self):
        self.objs().extend([
            {"id": "a", "name": "big_case", "section": "quest_case_01",
             "level": "promzona", "x": 1, "y": 2, "z": 3,
             "rot_y": 45, "scale": 2.0, "lvid": 1, "gvid": 2,
             "story_id": "", "group": ""},
            {"id": "b", "name": "normal_case",
             "section": "quest_case_01", "level": "promzona",
             "x": 4, "y": 2, "z": 3, "rot_y": 0, "scale": 1.0,
             "lvid": 1, "gvid": 2, "story_id": "", "group": ""},
            {"id": "c", "name": "legacy_bad",
             "section": "quest_case_01", "level": "promzona",
             "x": 5, "y": 2, "z": 3, "rot_y": 0, "scale": "huge",
             "lvid": 1, "gvid": 2, "story_id": "", "group": ""},
        ])

    def test_lua_names_scaled_objects_and_invents_no_scale(self):
        self.seed()
        res = project_service.generate_lua_spawn_script(
            "default", write_to_disk=False)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["scale_not_exported_count"], 2)
        names = [e["name"] for e in res["scale_not_exported"]]
        self.assertEqual(names, ["big_case", "legacy_bad"])
        self.assertEqual(res["scale_not_exported"][0]["scale"], 2.0)
        self.assertIsNone(res["scale_not_exported"][1]["scale"])
        warn = " ".join(res["warnings"])
        self.assertIn("big_case (scale 2.0)", warn)
        self.assertIn("legacy_bad (scale invalid)", warn)
        self.assertIn("spawn at scale 1 in-game", warn)
        lua = res["lua_code"]
        self.assertIn("WARNING: 2 placed object(s) have editor "
                      "scale != 1", lua)
        # No fake engine scale anywhere in the spawn table/script.
        self.assertNotIn("scale =", lua)
        self.assertNotIn("set_scale", lua)
        self.assertIn("alife_create(entry.section, pos, "
                      "entry.lvid, entry.gvid)", lua)

    def test_lua_scale_one_is_quiet(self):
        self.place(scale=1.0)
        res = project_service.generate_lua_spawn_script(
            "default", write_to_disk=False)
        self.assertEqual(res["scale_not_exported_count"], 0)
        self.assertNotIn("scale", " ".join(res.get("warnings") or []))
        self.assertNotIn("WARNING", res["lua_code"])


class TestExportGateCarriesScaleWarning(unittest.TestCase):
    def test_db0_export_warns_instead_of_silent_scale_loss(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            script = (
                "import json, sys\n"
                "sys.path.insert(0, 'backend')\n"
                "import v010_core_service as v\n"
                "v.CURRENT_STATE['placed_objects'] = [{\n"
                "  'id': 'a', 'name': 'big_case',\n"
                "  'section': 'quest_case_01', 'level': 'l01_escape',\n"
                "  'x': 1, 'y': 2, 'z': 3, 'rot_y': 0, 'scale': 2.0,\n"
                "  'lvid': 1, 'gvid': 2, 'story_id': '', 'group': ''}]\n"
                "res = v.export_project_to_db0({\n"
                "  'archive_name': 'scale_test.db0',\n"
                "  'mod_name': 'Scale Test'})\n"
                "print(json.dumps({'ok': res['ok'], 'codes': [\n"
                "  w.get('code') for w in res.get('warnings') or []],\n"
                "  'msgs': [w.get('message_en', '')\n"
                "           for w in res.get('warnings') or []]}))\n"
            )
            env = dict(os.environ, ANOMALY_STUDIO_ROOT=str(root))
            proc = subprocess.run(
                [sys.executable, "-c", script], cwd=ROOT, env=env,
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
            self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
            out = json.loads(proc.stdout.strip().splitlines()[-1])
            self.assertTrue(out["ok"], out)
            self.assertIn("PLACED_SCALE_NOT_EXPORTABLE", out["codes"])
            self.assertTrue(any("big_case" in m and "scale 1" in m
                                for m in out["msgs"]), out)


class TestFrontendWiring(unittest.TestCase):
    def test_ui_warns_about_editor_only_scale(self):
        alpha = (ROOT / "frontend/studio_v010_alpha.js").read_text(
            encoding="utf-8")
        pa = (ROOT / "frontend/modules/project_actions.js").read_text(
            encoding="utf-8")
        self.assertIn("lblPlacedScaleWarning", alpha)
        self.assertIn("Scale is editor-only", alpha)
        self.assertIn("they spawn at scale 1 in-game", alpha)
        # M2.3 slice 18: "res.warnings" moved with
        # window.runLuaPlacerSimulation to frontend/modules/project_actions.js;
        # v010 keeps only the thin call-time delegate.
        self.assertIn("res.warnings", pa)
        self.assertNotIn("res.warnings", alpha)
        index = (ROOT / "frontend/index.html").read_text(
            encoding="utf-8")
        self.assertIn("editor-only for placed objects", index)
        # Handbook prose removed 2026-12-21 (shortcuts only); the
        # editor-only warning above stays in the UI itself.
        # No multi-scale op was invented.
        self.assertNotIn("group_scale", alpha)
        backend = (ROOT / "backend/v010_core_service.py").read_text(
            encoding="utf-8")
        self.assertNotIn('"group_scale"', backend)


if __name__ == "__main__":
    unittest.main()

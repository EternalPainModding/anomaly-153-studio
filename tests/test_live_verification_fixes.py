"""Regression tests for live verification fixes on experimental (5e124f9)."""
from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
sys.path.insert(0, str(ROOT / "backend"))


def read_frontend(rel: str) -> str:
    return (FE / rel).read_text(encoding="utf-8")


class TestGeomEarlyFunctionScope(unittest.TestCase):
    def test_geom_early_declared_in_load_level_inner_function_scope(self):
        src = read_frontend("modules/map_viewport_level.js")
        fn = re.search(r"async function loadLevel3DInner\b", src)
        self.assertIsNotNone(fn, "loadLevel3DInner missing")
        body = src[fn.start():]
        cform_if = body.index("if (cformBuf && cformBuf.byteLength > 60)")
        geom_decl = body.index("let _geomEarly = null;")
        hud_use = body.index("groupsMeta: _geomEarly && _geomEarly.groupsMeta")
        self.assertLess(geom_decl, cform_if,
                        "_geomEarly must be declared before the CFORM block")
        self.assertGreater(hud_use, body.index("// 2. Build AI NavMesh"),
                           "_geomEarly HUD use must sit after the CFORM block")
        self.assertEqual(body.count("let _geomEarly"), 1,
                         "single function-scoped _geomEarly declaration")


class TestDefaultAk74LtxPath(unittest.TestCase):
    def test_startup_prefers_items_weapons_w_ak74(self):
        src = read_frontend("modules/map_viewport_bootstrap.js")
        self.assertIn("items/weapons/w_ak74.ltx", src)
        self.assertNotIn("const defaultLtx = 'weapons/w_ak74.ltx'", src)
        html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
        self.assertIn("items/weapons/w_ak74.ltx", html)


class TestCameraBookmarksEnsure(unittest.TestCase):
    def test_ensure_imports_module_factory_without_window_guard_bug(self):
        src = read_frontend("modules/map_viewport_ui.js")
        self.assertIn('from "./camera_bookmarks.js"', src)
        self.assertIn("if (window.studioCameraBookmarks)", src)
        self.assertNotRegex(
            src,
            r"if \(window\.studioCameraBookmarks \|\| typeof window\.createStudioCameraBookmarks",
        )


class TestGlobalShortcutsModal(unittest.TestCase):
    def test_question_mark_shortcut_before_map_tab_gate(self):
        src = read_frontend("modules/map_viewport_init.js")
        handler = src[src.index("window.addEventListener('keydown'"):]
        global_shortcut = handler.index("keyLowerGlobal === 'h'")
        map_gate = handler.index("if (!mapTabActive) return", global_shortcut)
        self.assertGreater(map_gate, global_shortcut)
        self.assertIn("isEditableTarget", handler[:global_shortcut])


class TestMo2ZipNoDuplicateEntries(unittest.TestCase):
    def test_zone_mission_logic_written_once_without_userwarning(self):
        import export_bundle
        import project_scope
        import quest_logic_service as qls

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            index = root / "index"
            index.mkdir(parents=True)
            (root / "exports").mkdir(parents=True)
            zd = {
                "l01_escape": {
                    "level": "l01_escape",
                    "_project": "default",
                    "entities": [{"id": "t1", "type": "trigger", "pos": [0, 0, 0]}],
                    "links": [],
                }
            }
            (index / "zone_director_campaigns.json").write_text(
                json.dumps(zd), encoding="utf-8")
            script_dir = index / "zone_director_scripts" / "l01_escape"
            script_dir.mkdir(parents=True)
            (script_dir / "zone_mission_logic.ltx").write_bytes(b"[logic]\n")

            bundle_patch = mock.patch(
                "export_bundle.bundle_into_gamedata",
                return_value={"ok": True, "errors": [], "warnings": [],
                              "written_files": [],
                              "spawn_override_count": 0, "quest_item_count": 0},
            )
            refs_patch = mock.patch(
                "export_bundle.reference_validation",
                return_value={"ok": True, "errors": [], "warnings": []},
            )
            collector_patch = mock.patch(
                "export_collector.collect_project_export_payload",
                return_value={
                    "ok": True,
                    "warnings": [],
                    "tasks_ltx_rel": "configs/misc/task/tm_test.ltx",
                    "gamedata_files": {
                        "configs/scripts/l01_escape/zone_mission_logic.ltx": b"[collector]\n",
                    },
                },
            )
            autosave_state = {"active_level": "l01_escape"}
            lock_cm = mock.MagicMock()
            lock_cm.__enter__.return_value = None
            lock_cm.__exit__.return_value = None

            with mock.patch.object(qls, "ROOT", root), \
                 mock.patch.object(qls, "INDEX_DIR", index), \
                 mock.patch.object(project_scope, "active_project_id",
                                   return_value="default"), \
                 bundle_patch, refs_patch, collector_patch, \
                 mock.patch("autosave_service.CURRENT_STATE", autosave_state), \
                 mock.patch("autosave_service._STATE_LOCK", lock_cm):
                with warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter("always")
                    res = qls.build_moddb_addon_zip({
                        "mod_name": "DupTest", "version": "1.0.0",
                        "force": True,
                    })
            self.assertTrue(res.get("ok"), res.get("error"))
            arc = "gamedata/configs/scripts/l01_escape/zone_mission_logic.ltx"
            with zipfile.ZipFile(res["zip_path"]) as zf:
                names = zf.namelist()
            self.assertEqual(names.count(arc), 1)
            self.assertFalse(
                any("Duplicate name" in str(w.message) for w in caught),
                [str(w.message) for w in caught],
            )
            with zipfile.ZipFile(res["zip_path"]) as zf:
                self.assertEqual(
                    zf.read(arc).decode("cp1251", "replace").strip(),
                    "[collector]",
                )


if __name__ == "__main__":
    unittest.main()
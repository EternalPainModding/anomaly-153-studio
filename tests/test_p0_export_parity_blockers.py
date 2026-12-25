"""P0 export parity, zone director LTX, catalog, and dialog regressions."""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))


class TestZoneDirectorCompiledLtx(unittest.TestCase):
    def test_valid_sr_idle_and_walker_never_nil_or_nextwaypoint(self):
        import quest_logic_service as qls

        lvl = {
            "level": "l01_escape",
            "entities": [
                {"id": "t1", "type": "trigger", "pos": [1, 0, 2], "radius": 5},
                {"id": "w1", "type": "waypoint", "pos": [3, 0, 4]},
                {"id": "q1", "type": "task", "title_en": "T", "descr_en": "D"},
            ],
            "links": [{"from": "t1", "to": "q1"}],
        }
        out = qls.compile_zone_director_to_anomaly_files(lvl)
        logic = out["logic_ltx"]
        self.assertIn("on_actor_inside = {=actor_alive}", logic)
        self.assertNotIn("nil {", logic)
        self.assertNotIn("NextWaypoint", logic)
        self.assertIn("[walker@zone_w1]", logic)
        self.assertIn("path_walk = zone_l01_escape_w1_walk", logic)


class TestExportCollectorParity(unittest.TestCase):
    def test_db0_and_zip_share_quest_dialog_and_zone_files(self):
        import autosave_service as asvc
        import db0_vfs
        import export_collector
        import quest_logic_service as qls
        import v010_core_service as v010

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "projects" / "default" / "autosave").mkdir(parents=True)
            (root / "exports").mkdir(parents=True)
            (root / "index").mkdir(parents=True)
            state = {
                "project": "default",
                "active_level": "l01_escape",
                "quest_edits": {},
                "dialog_edits": {
                    "dlg_parity_test": {
                        "dialog_id": "dlg_parity_test",
                        "_project": "default",
                        "nodes": [
                            {"id": "phr_0", "phrase_id": "0",
                             "descr_text": "Hello parity", "title_text": "Hello parity"},
                        ],
                        "edges": [],
                    }
                },
                "graphs": {
                    "quest:custom": {
                        "_project": "default",
                        "nodes": [
                            {"id": "custom_quest_1", "title_id": "st_cq1_title",
                             "descr_id": "st_cq1_descr", "title_en": "Q1", "descr_en": "Do it",
                             "prior": 10, "storyline": False},
                            {"id": "custom_quest_2", "title_id": "st_cq2_title",
                             "descr_id": "st_cq2_descr", "title_en": "Q2", "descr_en": "Done",
                             "prior": 11, "storyline": True},
                        ],
                        "edges": [],
                    }
                },
            }
            zd = {
                "l01_escape": {
                    "level": "l01_escape",
                    "_project": "default",
                    "entities": [{"id": "zd_t", "type": "trigger", "pos": [0, 0, 0]}],
                    "links": [],
                }
            }
            (root / "index" / "zone_director_campaigns.json").write_text(
                json.dumps(zd), encoding="utf-8")
            (root / "index" / "quests_custom_overrides.json").write_text(
                json.dumps({
                    "tasks": {
                        "custom_quest_1": {
                            "compiled_ltx": "[custom_quest_1]\ntitle = st_cq1_title\n",
                            "_project": "default",
                        },
                    },
                    "strings": {},
                }),
                encoding="utf-8",
            )

            payload = export_collector.collect_project_export_payload(
                project="default",
                state=state,
                projects_dir=root / "projects",
                mod_name="ParityMod",
                level="l01_escape",
                root_dir=root,
            )
            self.assertTrue(payload.get("ok"), payload.get("errors"))
            files = payload["gamedata_files"]
            tasks = files[payload["tasks_ltx_rel"]].decode("cp1251", errors="replace")
            self.assertIn("[custom_quest_1]", tasks)
            self.assertIn("st_cq1_title", files["configs/text/eng/st_paritymod.xml"].decode("cp1251", errors="replace"))
            dialog_xml = b""
            for rel, data in files.items():
                if "dialogs_" in rel and rel.endswith(".xml") and "gameplay" in rel:
                    dialog_xml += data
            self.assertIn(b"dlg_parity_test", dialog_xml)
            self.assertIn("zone_mission_logic.ltx", " ".join(files.keys()))

            staging = root / "stage"
            staging.mkdir()
            export_collector.apply_export_payload_to_gamedata(staging, payload)
            db0_out = root / "exports" / "parity.db0"
            db0_vfs.pack_directory_to_db0(staging, db0_out)
            toc = {e.vfs_path for e in db0_vfs.read_db0_toc(str(db0_out))}
            self.assertTrue(any("tm_paritymod.ltx" in p for p in toc))
            self.assertTrue(any("zone_mission_logic.ltx" in p for p in toc))

            with mock.patch.object(qls, "ROOT", root), mock.patch.object(qls, "INDEX_DIR", root / "index"), \
                 mock.patch.object(qls, "CONFIGS", root / ".studio_cache" / "vfs_mount" / "configs"), \
                 mock.patch.object(qls.project_scope, "active_project_id", return_value="default"):
                zip_res = qls.build_moddb_addon_zip({
                    "mod_name": "ParityMod", "version": "1.0.0", "level": "l01_escape",
                    "force": True,
                })
            self.assertTrue(zip_res.get("ok"), zip_res)
            zpath = Path(zip_res["zip_path"])
            with zipfile.ZipFile(zpath) as zf:
                names = zf.namelist()
            self.assertTrue(any("tm_paritymod.ltx" in n for n in names))
            self.assertTrue(any("zone_mission_logic.ltx" in n for n in names))
            self.assertTrue(
                any("st_paritymod.xml" in n for n in names)
                or any("dialogs_" in n for n in names))


class TestSpawnCatalogVfsGuard(unittest.TestCase):
    def test_catalog_api_does_not_mutate_tracked_index_json(self):
        import spawn_catalog_service as scs

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tracked = root / "index" / "verified_spawn_catalog.json"
            tracked.parent.mkdir(parents=True)
            tracked.write_text(json.dumps({
                "ok": True,
                "stalker_sections": [{"section": "s1", "visual": "a/x.ogf", "mesh_exists": True}],
                "mutant_sections": [],
                "quest_and_loot_items": [],
                "counts": {"total": 1},
                "source_signature": "deadbeef",
            }), encoding="utf-8")
            before = tracked.read_text(encoding="utf-8")

            with mock.patch.object(scs, "ROOT", root), \
                 mock.patch.object(scs, "STUDIO_INDEX_DIR", root / "index"), \
                 mock.patch.object(scs, "CATALOG_JSON_PATH", tracked), \
                 mock.patch.object(scs, "RUNTIME_CATALOG_JSON_PATH", root / ".studio_cache" / "verified_spawn_catalog.json"), \
                 mock.patch.object(scs, "CONFIGS_DIR", root / "empty_configs"), \
                 mock.patch.object(scs, "MESHES_DIR", root / "empty_meshes"), \
                 mock.patch.object(scs, "_catalog_source_signature", return_value="deadbeef"), \
                 mock.patch.object(scs, "build_verified_spawn_catalog", side_effect=lambda **kw: {
                     "ok": True,
                     "stalker_sections": [],
                     "mutant_sections": [],
                     "quest_and_loot_items": [],
                     "counts": {"total": 0},
                     "source_signature": "deadbeef",
                 }):
                out = scs.get_verified_spawn_catalog()
            self.assertEqual(tracked.read_text(encoding="utf-8"), before)
            self.assertEqual(tracked.read_text(encoding="utf-8"), before)


if __name__ == "__main__":
    unittest.main()
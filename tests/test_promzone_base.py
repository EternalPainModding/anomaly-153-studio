"""Paket C: Promzone Yuzhniy station base definition, analysis,
validation and gated export.  No game files needed: the parsed
all.spawn fixture is synthetic, in the Paket B parser's shape."""
import pathlib
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import promzone_base_service as base  # noqa: E402
import xray_typechecker_service as typechecker  # noqa: E402

DUMMY_LUA = (
    'local SPAWN_TABLE = {\n'
    '    [1] = { id = "x", section = "campfire", level = "promzona", '
    'x = -145, y = -28.5, z = -16, lvid = 172427, gvid = 5402, '
    'yaw_rad = 0, story_id = "prom_station_campfire_east" },\n}\n'
    'local se_obj = alife_create("campfire", vector():set(-145, -28.5, 16),'
    ' 172427, 5402)\n'
)


def synthetic_parsed():
    def ent(section, name, pos, gvid=5401, lvid=165511, **kw):
        return {"section": section, "name": name, "position": pos,
                "game_vertex_id": gvid, "level_vertex_id": lvid,
                "level": "promzona", **kw}
    entities = [
        ent("smart_terrain", "prom_9", [-154.1, -28.5, 22.1]),
        ent("campfire", "prom_9_campfire_1", [-169.7, -28.1, 28.7],
            gvid=5401, lvid=153952),
        ent("campfire", "prom_9_campfire_2", [-182.2, -28.1, 36.5],
            gvid=5397, lvid=143512),
        ent("campfire", "prom_9_campfire_3", [-166.7, -28.0, -23.5],
            gvid=5403, lvid=155563),
        ent("smart_cover", "prom_9_animpoint_1", [-171.4, -28.5, 28.0]),
        ent("camp_zone", "prom_9_camp_zone_1", [-169.7, -28.2, 28.9]),
        ent("space_restrictor", "prom_9_surge_hide", [-168.8, -27.1, 28.9]),
        ent("inventory_box", "promzona_inventory_box_19",
            [-160.7, -28.0, -22.6]),
        # nearest hazard, > 35 m from every placement
        ent("zone_mine_gravitational_weak", "hz", [-104.7, -28.5, 3.4],
            gvid=5398, lvid=204112),
        ent("level_changer", "prom_level_changer_to_military",
            [-449.9, -28.7, 70.9], gvid=5415, lvid=1758,
            level_changer={"dest_level": "l07_military"}),
    ]
    return {
        "entities": entities,
        "patrols": [{"name": n, "points": []} for n in (
            "prom_9_guard_1_walk", "prom_9_guard_2_walk",
            "prom_9_guard_3_walk", "prom_9_surge_1_walk")],
        "graph": {"vertices": [
            {"game_vertex_id": g, "level": "promzona",
             "level_vertex_id": 1000 + g,
             "local_position": [-154.0, -28.5, 22.0]}
            for g in (5345, 5401, 5559)]},
    }


class TestDefinition(unittest.TestCase):
    def test_definition_valid_without_game_data(self):
        res = base.validate_definition()
        self.assertTrue(res["ok"], res["errors"])
        self.assertEqual(res["placements"], 15)
        self.assertEqual(res["npcs"], 8)
        self.assertEqual(res["objects"], 7)
        self.assertEqual(res["repeatable_quests"], 4)
        self.assertEqual(res["main_quests"], 1)

    def test_roles_present(self):
        roles = {p["role"] for p in base.PLACEMENTS}
        for role in ("campfire", "personal_box", "sleeping_place",
                     "workbench", "trader", "mechanic", "camp_stalker",
                     "guard", "patrol"):
            self.assertIn(role, roles)
        self.assertEqual(
            sum(1 for p in base.PLACEMENTS
                if p["role"] == "sleeping_place"), 3)

    def test_quest_graph_no_softlock(self):
        res = base.validate_quests_and_dialogs()
        self.assertTrue(res["ok"], res["issues"])
        self.assertEqual(res["error_count"], 0)

    def test_dialog_bundles_verify(self):
        for npc, bundle in base.build_dialog_bundles().items():
            self.assertTrue(bundle["verified"], (npc, bundle["verification"]))

    def test_smart_design_jobs(self):
        smart = base.build_smart_terrain_design()
        self.assertTrue(smart["ok"], smart)
        self.assertEqual(len(smart["waypoint_chains"]), 4)
        self.assertGreaterEqual(len(smart["jobs"]), 3)


class TestStationAnalysis(unittest.TestCase):
    def test_analyse_station(self):
        analysis = base.analyse_station(synthetic_parsed())
        self.assertEqual(analysis["smart_terrain"], "prom_9")
        self.assertEqual(analysis["center_gvid"], 5401)
        self.assertEqual(analysis["gvid_range"], [5345, 5559])
        self.assertEqual(len(analysis["campfires"]), 3)
        self.assertIn("prom_9_surge_hide", analysis["surge_hides"])
        self.assertEqual(analysis["level_changers"][0]["dest_level"],
                         "l07_military")
        for hz in analysis["placement_hazards"]:
            self.assertGreaterEqual(hz["distance_m"], 25.0, hz)

    def test_analyse_station_missing_smart_is_honest_error(self):
        with self.assertRaises(ValueError):
            base.analyse_station({"entities": [], "patrols": [],
                                  "graph": {"vertices": []}})

    def test_validate_against_parsed(self):
        res = base.validate_definition(synthetic_parsed())
        self.assertTrue(res["ok"], res["errors"])

    def test_validate_rejects_gvid_outside_graph(self):
        parsed = synthetic_parsed()
        parsed["graph"]["vertices"] = [
            v for v in parsed["graph"]["vertices"]
            if v["game_vertex_id"] < 5400]
        res = base.validate_definition(parsed)
        self.assertFalse(res["ok"])
        self.assertTrue(any("GVID" in e for e in res["errors"]))


class TestExport(unittest.TestCase):
    def test_build_files_refuses_empty_lua(self):
        with self.assertRaises(ValueError):
            base.build_files("")
        with self.assertRaises(ValueError):
            base.build_files("-- no spawns here")

    def test_export_tree_and_gate(self):
        with tempfile.TemporaryDirectory() as td:
            out = pathlib.Path(td) / "export"
            res = base.export_base(out, DUMMY_LUA,
                                   parsed=synthetic_parsed())
            self.assertTrue(res["ok"], res["gate_errors"])
            self.assertEqual(len(res["written_files"]), 17)
            gd = out / "gamedata"
            tm = (gd / "configs/misc/task/tm_prom_station.ltx") \
                .read_text(encoding="cp1251")
            for q in base.QUESTS:
                self.assertIn(f"[{q['id']}]", tm)
            self.assertIn("repeat_timeout", tm)
            dialogs = (gd / "configs/gameplay/dialogs_prom_station.xml") \
                .read_text(encoding="cp1251")
            root = ET.fromstring(dialogs.replace(
                'encoding="windows-1251"', 'encoding="utf-8"'))
            dialog_ids = {d.get("id") for d in root.findall("dialog")}
            self.assertEqual(dialog_ids, {
                "prom_station_trader_intro", "prom_station_trader_about",
                "prom_station_mechanic_intro",
                "prom_station_mechanic_supply"})
            for lang in ("eng", "rus"):
                st = (gd / f"configs/text/{lang}/st_prom_station.xml") \
                    .read_text(encoding="cp1251")
                self.assertIn("prom_station_trader_task_3_name", st)
                self.assertIn("st_prom_station_trader_intro_0", st)
            mod_system = (gd / "configs/mod_system_prom_station.ltx") \
                .read_text(encoding="cp1251")
            self.assertIn("![dialogs]", mod_system)
            self.assertIn("[prom_station_trader]:sim_default_stalker_trader",
                          mod_system)
            logic = (gd / "configs/scripts/promzona/"
                     "prom_station_patrol_logic.ltx") \
                .read_text(encoding="cp1251")
            self.assertIn("pt4 =", logic)
            sim = (gd / "configs/misc/mod_simulation_prom_station.ltx") \
                .read_text(encoding="cp1251")
            # prom_9 exists in simulation.ltx (New Levels): DLTX
            # override form is mandatory, plain duplicate crashes.
            self.assertIn("![prom_9]", sim)
            self.assertNotIn("\n[prom_9]", sim)
            self.assertIn("stalker_sim_squad_novice = 1", sim)
            # No all.spawn / game data in the export.
            self.assertFalse(any(p.suffix in (".spawn", ".db0", ".ogf")
                                 for p in out.rglob("*") if p.is_file()))

    def test_export_gate_blocks_without_lua(self):
        with tempfile.TemporaryDirectory() as td:
            out = pathlib.Path(td) / "export"
            res = base.export_base(out, "")
            self.assertFalse(res["ok"])
            self.assertTrue(res["gate_errors"])
            self.assertEqual(res["written_files"], [])


class TestStableSpawnIds(unittest.TestCase):
    def test_story_id_is_spawn_storage_id(self):
        # Re-placing mints fresh UUIDs; the generated Lua must key
        # spawns by story_id or a rebuild duplicates the base in an
        # existing savegame.
        import project_service
        import v010_core_service
        old_state = dict(v010_core_service.CURRENT_STATE)
        try:
            v010_core_service.CURRENT_STATE["project"] = "default"
            v010_core_service.CURRENT_STATE["placed_objects"] = [{
                "id": "obj_fresh_uuid", "name": "prom_station_trader",
                "section": "prom_station_trader", "level": "promzona",
                "x": -136.0, "y": -28.5, "z": 24.0,
                "lvid": 179409, "gvid": 5402,
                "story_id": "prom_station_trader",
            }]
            res = project_service.generate_lua_spawn_script(
                "default", write_to_disk=False)
        finally:
            v010_core_service.CURRENT_STATE.clear()
            v010_core_service.CURRENT_STATE.update(old_state)
        self.assertIn('id = "prom_station_trader"', res["lua_code"])
        self.assertNotIn("obj_fresh_uuid", res["lua_code"])


class TestGvidCheckUnknownLevel(unittest.TestCase):
    """Paket C gate fix: promzona is not in the bundled GVID index."""

    def _gd(self, td, gvid):
        gd = pathlib.Path(td) / "gamedata"
        (gd / "scripts").mkdir(parents=True, exist_ok=True)
        (gd / "scripts" / "mod_test.script").write_text(
            f'local t = {{ gvid = {gvid} }}\n', encoding="utf-8")
        return gd

    def test_unknown_level_gvid_is_warning_not_fake_pass(self):
        with tempfile.TemporaryDirectory() as td:
            res = typechecker.gvid_check(self._gd(td, 5402),
                                         level_name="promzona")
            self.assertTrue(res["ok"], res["errors"])
            self.assertFalse(res["level_known"])
            self.assertIsNone(res["valid_gvid_range"])
            self.assertTrue(any("could not be verified" in w
                                for w in res["warnings"]))

    def test_unknown_level_with_known_other_level_gvid_errors(self):
        with tempfile.TemporaryDirectory() as td:
            # 362 is the first l01_escape GVID in the bundled index.
            res = typechecker.gvid_check(self._gd(td, 362),
                                         level_name="promzona")
            self.assertFalse(res["ok"])
            self.assertTrue(res["errors"])

    def test_known_level_still_validates_range(self):
        with tempfile.TemporaryDirectory() as td:
            ok = typechecker.gvid_check(self._gd(td, 362),
                                        level_name="l01_escape")
            self.assertTrue(ok["ok"], ok["errors"])
            self.assertTrue(ok["level_known"])
            bad = typechecker.gvid_check(self._gd(td, 5402),
                                         level_name="l01_escape")
            self.assertFalse(bad["ok"])


if __name__ == "__main__":
    unittest.main()

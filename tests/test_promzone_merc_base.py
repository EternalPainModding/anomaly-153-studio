"""Promzone mercenary base + living ecosystem tests."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
import promzone_merc_service as merc  # noqa: E402


class MercDefinitionTests(unittest.TestCase):
    def test_definition_valid(self):
        res = merc.validate_definition()
        self.assertTrue(res["ok"], res["errors"])
        self.assertEqual(res["npcs"], 8)
        self.assertEqual(res["quests"], 4)

    def test_roles_present(self):
        roles = {p["role"] for p in merc.PLACEMENTS}
        for role in ("commander", "medic", "trader", "guard", "patrol"):
            self.assertIn(role, roles)

    def test_far_from_station(self):
        self.assertGreater(
            merc._dist(merc.BASE_CENTER, merc.STATION_CENTER), 250)

    def test_patrol_crosses_centre_to_station_outskirts(self):
        zs = [pt[2][2] for pt in merc.PATROL_ROUTE]
        self.assertLess(min(zs), -300)   # gas station
        self.assertGreater(max(zs), 0)   # station outskirts


class CollisionTests(unittest.TestCase):
    def test_namespace_and_no_redemption_smarts(self):
        res = merc.collision_check(
            ["redemption_task_1", "prom_station_trader", "prom_9"])
        self.assertTrue(res["ok"], res)

    def test_collision_detected(self):
        res = merc.collision_check(["prom_merc_commander"])
        self.assertFalse(res["ok"])
        self.assertEqual(res["collisions"], ["prom_merc_commander"])

    def test_ecosystem_avoids_redemption_smarts(self):
        touched = set(merc.ECOSYSTEM_SIMULATION) | set(merc.ECOSYSTEM_PROPS)
        self.assertFalse(touched & merc.REDEMPTION_SMARTS)


class EcosystemTests(unittest.TestCase):
    def test_simulation_density(self):
        # Garbage-like: several contested bases, respawn squads.
        self.assertGreaterEqual(len(merc.ECOSYSTEM_SIMULATION), 4)
        squads = [e for v in merc.ECOSYSTEM_SIMULATION.values() for e in v]
        self.assertGreaterEqual(len(squads), 8)
        self.assertIn("merc_sim_squad_advanced = 1",
                      merc.ECOSYSTEM_SIMULATION["prom_12"])

    def test_quest_graph_no_softlock(self):
        res = merc.validate_quests_and_dialogs()
        self.assertTrue(res["ok"], res.get("issues"))


class ExportTests(unittest.TestCase):
    def test_build_files_namespace(self):
        files = merc.build_files(
            "-- spawn\nalife_create('prom_merc_commander')\n")
        for rel in files:
            self.assertTrue(
                "prom_merc" in rel or "promzona/prom_merc" in rel, rel)
        sim = files["gamedata/configs/misc/mod_simulation_prom_merc.ltx"]
        for smart in merc.REDEMPTION_SMARTS:
            self.assertNotIn(f"[{smart}]", sim)

    def test_build_files_refuses_empty_lua(self):
        with self.assertRaises(ValueError):
            merc.build_files("")


if __name__ == "__main__":
    unittest.main()

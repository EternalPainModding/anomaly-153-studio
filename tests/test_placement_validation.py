"""Unit tests for backend/placement_validation.py (slice 1 extraction).

All helpers here are pure functions: no global state, no locks, no
console side effects.  Error results are plain dicts, and callers in
v010_core_service return them unchanged.
"""
import sys
import unittest

ROOT = __import__("pathlib").Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import placement_validation as pv  # noqa: E402


class TestNormalizePlacementCategory(unittest.TestCase):
    def test_section_based_mapping(self):
        self.assertEqual(pv.normalize_placement_category("wpn_ak74", "npc"), "weapon")
        self.assertEqual(pv.normalize_placement_category("wpn_ak74", "weapon"), "weapon")
        self.assertEqual(pv.normalize_placement_category("ammo_545x39_ap", "npc"), "item")
        self.assertEqual(pv.normalize_placement_category("grenade_f1", "weapon"), "item")
        self.assertEqual(pv.normalize_placement_category("af_medusa", "npc"), "artefact")

    def test_explicit_category_wins(self):
        self.assertEqual(pv.normalize_placement_category("foo", "mutant"), "mutant")
        self.assertEqual(pv.normalize_placement_category("foo", "logic"), "logic")
        self.assertEqual(pv.normalize_placement_category("foo", "quest_target"), "quest_target")
        self.assertEqual(pv.normalize_placement_category("foo", "clone"), "clone")
        self.assertEqual(pv.normalize_placement_category("foo", "stash"), "stash")
        # section prefix overrides a mismatched explicit category
        self.assertEqual(pv.normalize_placement_category("wpn_ak74", "npc"), "weapon")

    def test_prefix_based_mapping(self):
        self.assertEqual(pv.normalize_placement_category("dev_smart_terrain", ""), "item")
        self.assertEqual(pv.normalize_placement_category("medkit", ""), "item")
        self.assertEqual(pv.normalize_placement_category("bandage", ""), "item")
        self.assertEqual(pv.normalize_placement_category("quest_item", ""), "item")
        self.assertEqual(pv.normalize_placement_category("device_torch", ""), "item")
        self.assertEqual(pv.normalize_placement_category("box_wooden", ""), "item")
        self.assertEqual(pv.normalize_placement_category("inv_item", ""), "item")
        self.assertEqual(pv.normalize_placement_category("stalker_sim_ecolog", ""), "npc")
        self.assertEqual(pv.normalize_placement_category("sim_ecolog", ""), "npc")

    def test_mutant_prefixes(self):
        for section in ("boar_", "dog_", "cat_", "tushkano_", "rat_", "crow_"):
            self.assertEqual(pv.normalize_placement_category(section, ""), "mutant")

    def test_fallback(self):
        self.assertEqual(pv.normalize_placement_category("weird_thing", ""), "item")
        self.assertEqual(pv.normalize_placement_category("", ""), "item")
        self.assertEqual(pv.normalize_placement_category("foo", "weird"), "weird")


class TestPlacementScalars(unittest.TestCase):
    def test_number(self):
        problems = []
        self.assertEqual(pv._placement_number({"x": 1.5}, "x", 0.0, problems), 1.5)
        self.assertEqual(pv._placement_number({"x": "3"}, "x", 0.0, problems), 3.0)
        self.assertEqual(problems, [])
        problems = []
        self.assertEqual(pv._placement_number({"x": True}, "x", 7.0, problems), 7.0)
        self.assertEqual(pv._placement_number({"x": None}, "x", 7.0, problems), 7.0)
        self.assertEqual(pv._placement_number({"x": "nope"}, "x", 7.0, problems), 7.0)
        self.assertEqual(pv._placement_number({"x": float("inf")}, "x", 7.0, problems), 7.0)
        self.assertEqual(pv._placement_number({"x": float("nan")}, "x", 7.0, problems), 7.0)
        # a missing key returns the valid default: no problem recorded
        self.assertEqual(len(problems), 5)

    def test_int(self):
        problems = []
        self.assertEqual(pv._placement_int({"lvid": 5}, "lvid", 0, problems), 5)
        self.assertEqual(pv._placement_int({"lvid": "9"}, "lvid", 0, problems), 9)
        self.assertEqual(problems, [])
        problems = []
        self.assertEqual(pv._placement_int({"lvid": True}, "lvid", 3, problems), 3)
        self.assertEqual(pv._placement_int({"lvid": None}, "lvid", 3, problems), 3)
        self.assertEqual(pv._placement_int({"lvid": "nope"}, "lvid", 3, problems), 3)
        # a missing key returns the valid default: no problem recorded
        self.assertEqual(len(problems), 3)

    def test_str(self):
        problems = []
        self.assertEqual(pv._placement_str({"name": "  stalker  "}, "name", "npc", problems), "stalker")
        self.assertEqual(problems, [])
        problems = []
        self.assertEqual(pv._placement_str({}, "name", "npc", problems), "npc")
        self.assertEqual(pv._placement_str({"name": None}, "name", "npc", problems), "npc")
        self.assertEqual(pv._placement_str({"name": 5}, "name", "npc", problems), "npc")
        self.assertEqual(pv._placement_str({"name": ""}, "name", "npc", problems), "npc")
        self.assertEqual(pv._placement_str({"name": "   "}, "name", "npc", problems), "npc")
        self.assertEqual(len(problems), 1)


class TestPlacementIds(unittest.TestCase):
    def test_valid(self):
        ids, err = pv._placement_ids({"ids": ["b", "a", "b"]}, "group_move")
        self.assertIsNone(err)
        self.assertEqual(ids, ["b", "a"])

    def test_errors(self):
        cases = [
            ({"ids": []}, True),
            ({}, True),
            ({"ids": "not-a-list"}, True),
            ({"ids": [42]}, True),
            ({"ids": [""]}, True),
            ({"ids": ["x" * 257]}, True),
            ({"ids": ["x"] * (pv.MAX_GROUP_ASSIGN_IDS + 1)}, True),
        ]
        for body, expect_error in cases:
            ids, err = pv._placement_ids(body, "group_delete")
            if expect_error:
                self.assertIsNotNone(err, body)
                self.assertEqual(err["ok"], False)
                self.assertEqual(err["code"], "INVALID_PLACEMENT_PAYLOAD")
                self.assertEqual(err["error"], err["message_en"])
                self.assertEqual(err["hint_en"], "")
                self.assertEqual(err["hint_ru"], err["message_ru"])
            else:
                self.assertIsNone(err, body)
                self.assertEqual(ids, ["x"] * pv.MAX_GROUP_ASSIGN_IDS)


class TestPlacementTargets(unittest.TestCase):
    OBJS = [
        {"id": "o1", "level": "l01_escape", "name": "one"},
        {"id": "o2", "level": "l01_escape", "name": "two"},
        {"id": "o3", "level": "l02_garbage", "name": "three"},
    ]

    def test_resolves(self):
        targets, err = pv._placement_targets(self.OBJS, ["o2", "o1"], "l01_escape", "group_move")
        self.assertIsNone(err)
        self.assertEqual([t["id"] for t in targets], ["o2", "o1"])

    def test_missing(self):
        targets, err = pv._placement_targets(self.OBJS, ["o1", "nope"], "l01_escape", "group_move")
        self.assertIsNone(targets)
        self.assertEqual(err["code"], "OBJ_NOT_FOUND")
        self.assertEqual(err["ok"], False)

    def test_wrong_level(self):
        targets, err = pv._placement_targets(self.OBJS, ["o3"], "l01_escape", "group_move")
        self.assertIsNone(targets)
        self.assertEqual(err["code"], "INVALID_PLACEMENT_PAYLOAD")
        self.assertIn("level l01_escape", err["error"])


if __name__ == "__main__":
    unittest.main()

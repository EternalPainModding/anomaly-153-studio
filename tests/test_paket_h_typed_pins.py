from pro_tabs_sources import read_pro_tabs_js
"""Paket H: typed quest pins (schema/migration/validation),
info-portion producers, all.spawn reference registry."""
import copy
import pathlib
import sys
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
import quest_pin_schema as pins  # noqa: E402
import config_index_service  # noqa: E402
import spawn_data_service  # noqa: E402
import v010_core_service as v010  # noqa: E402


def codes(result):
    return [i["code"] for i in result["issues"]]


class TestPinSchema(unittest.TestCase):
    def test_three_types_six_pins_colors(self):
        self.assertEqual(set(pins.PIN_TYPES),
                         {"event", "condition", "action"})
        node_pins = pins.pins_for_node({})
        self.assertEqual(len(node_pins), 6)
        self.assertEqual({p["type"] for p in node_pins},
                         {"event", "condition", "action"})
        for p in node_pins:
            self.assertEqual(p["color"],
                             pins.PIN_TYPES[p["type"]]["color"])

    def test_compatibility_same_type_only(self):
        for t in ("event", "condition", "action"):
            self.assertTrue(pins.pins_compatible(f"{t}_out", f"{t}_in"))
            for other in ("event", "condition", "action"):
                if other != t:
                    self.assertFalse(
                        pins.pins_compatible(f"{t}_out", f"{other}_in"))
        self.assertFalse(pins.pins_compatible("event_in", "event_in"))
        self.assertFalse(pins.pins_compatible("nope_out", "event_in"))

    def test_active_pins_reflect_fields(self):
        by_id = {p["id"]: p["active"] for p in pins.pins_for_node({
            "cond_0": "{+intro_done =actor_has_item(case)} complete",
            "on_complete": "%=reward_random_money(1:2)% +q_done"})}
        self.assertTrue(by_id["event_in"])
        self.assertTrue(by_id["condition_in"])
        self.assertTrue(by_id["condition_out"])
        self.assertTrue(by_id["event_out"])
        self.assertTrue(by_id["action_out"])
        self.assertFalse(by_id["action_in"])


class TestMigration(unittest.TestCase):
    def test_legacy_untyped_becomes_event_lossless(self):
        raw = {"from": "a", "to": "b", "custom_key": 7}
        edge, notes = pins.migrate_edge(raw)
        self.assertEqual(edge["pin_type"], "event")
        self.assertEqual(edge["from_pin"], "event_out")
        self.assertEqual(edge["to_pin"], "event_in")
        self.assertEqual(edge["custom_key"], 7)
        self.assertEqual(raw, {"from": "a", "to": "b", "custom_key": 7})
        self.assertTrue(notes)

    def test_labels_map_to_signal_types(self):
        for label, pin_type in (("give_task", "action"),
                                ("story_flow", "event"),
                                ("next", "event")):
            edge, _ = pins.migrate_edge(
                {"from": "a", "to": "b", "label": label})
            self.assertEqual(edge["pin_type"], pin_type)
            self.assertEqual(edge["label"], label)  # preserved

    def test_unknown_label_preserved_and_flagged(self):
        edge, notes = pins.migrate_edge(
            {"from": "a", "to": "b", "label": "mystery"})
        self.assertEqual(edge["label"], "mystery")
        self.assertEqual(edge["pin_type"], "event")
        self.assertTrue(any("unknown" in n for n in notes))

    def test_typed_edge_passes_through(self):
        raw = {"from": "a", "to": "b", "from_pin": "action_out",
               "to_pin": "action_in", "pin_type": "action"}
        edge, notes = pins.migrate_edge(raw)
        self.assertEqual(edge, raw)
        self.assertEqual(notes, [])

    def test_legacy_pin_names_and_half_typed(self):
        edge, _ = pins.migrate_edge(
            {"from": "a", "to": "b", "from_pin": "OUT", "to_pin": "IN"})
        self.assertEqual((edge["from_pin"], edge["to_pin"]),
                         ("event_out", "event_in"))
        edge, _ = pins.migrate_edge(
            {"from": "a", "to": "b", "to_pin": "condition_in"})
        self.assertEqual(edge["from_pin"], "condition_out")
        self.assertEqual(edge["pin_type"], "condition")

    def test_migrate_graph_does_not_mutate_input(self):
        payload = {"nodes": [{"id": "a"}, {"id": "b"}],
                   "edges": [{"from": "a", "to": "b"}]}
        snapshot = copy.deepcopy(payload)
        migrated = pins.migrate_graph(payload)
        self.assertEqual(payload, snapshot)
        self.assertEqual(migrated["pin_schema_version"], 2)
        self.assertEqual(
            migrated["pin_migration"]["legacy_edges_migrated"], 1)
        self.assertEqual(len(migrated["nodes"][0]["pins"]), 6)


class TestValidatorPins(unittest.TestCase):
    def test_promzone_base_graph_still_validates(self):
        import promzone_base_service as prom
        graph = prom.quest_dialog_graph()
        self.assertEqual(len(graph["nodes"]), 22)
        r = v010.validate_quest_or_dialog_graph(graph)
        self.assertTrue(r["ok"], r["issues"])
        self.assertEqual(r["pin_migration"]["edge_count"], 30)
        self.assertTrue(all(e["pin_type"] == "event"
                            for e in r["migrated_edges"]))

    def test_campaign_and_dialog_labels_validate(self):
        r = v010.validate_quest_or_dialog_graph({
            "nodes": [{"id": "task_a"}, {"id": "task_b"},
                      {"id": "phr_0"}, {"id": "phr_1"}],
            "edges": [{"from": "task_a", "to": "task_b",
                       "label": "give_task"},
                      {"from": "phr_0", "to": "phr_1",
                       "label": "next"}]})
        self.assertTrue(r["ok"], r["issues"])
        self.assertEqual([e["pin_type"] for e in r["migrated_edges"]],
                         ["action", "event"])

    def test_incompatible_connection_is_error(self):
        for from_pin, to_pin in (("action_out", "condition_in"),
                                 ("event_out", "action_in"),
                                 ("condition_out", "event_in")):
            r = v010.validate_quest_or_dialog_graph({
                "nodes": [{"id": "a"}, {"id": "b"}],
                "edges": [{"from": "a", "to": "b",
                           "from_pin": from_pin, "to_pin": to_pin}]})
            self.assertIn("INCOMPATIBLE_PIN_CONNECTION", codes(r))
            self.assertFalse(r["ok"])

    def test_unknown_direction_and_type_mismatch(self):
        r = v010.validate_quest_or_dialog_graph({
            "nodes": [{"id": "a"}, {"id": "b"}],
            "edges": [{"from": "a", "to": "b",
                       "from_pin": "bogus_out", "to_pin": "event_out",
                       "pin_type": "action"},
                      {"from": "a", "to": "b",
                       "from_pin": "event_in", "to_pin": "event_in",
                       "pin_type": "action"}]})
        self.assertIn("UNKNOWN_PIN", codes(r))
        self.assertIn("PIN_DIRECTION_MISMATCH", codes(r))
        self.assertIn("PIN_TYPE_MISMATCH", codes(r))

    def test_multiple_typed_edges_same_pair_ok_duplicate_warns(self):
        r = v010.validate_quest_or_dialog_graph({
            "nodes": [{"id": "a"}, {"id": "b"}],
            "edges": [
                {"from": "a", "to": "b", "pin_type": "event",
                 "from_pin": "event_out", "to_pin": "event_in"},
                {"from": "a", "to": "b", "pin_type": "action",
                 "from_pin": "action_out", "to_pin": "action_in"},
                {"from": "a", "to": "b", "pin_type": "event",
                 "from_pin": "event_out", "to_pin": "event_in"}]})
        self.assertTrue(r["ok"], r["issues"])
        self.assertEqual(codes(r).count("DUPLICATE_TYPED_EDGE"), 1)
        self.assertEqual(r["simulation"]["order"], ["a", "b"])

    def test_info_without_producer_custom_warn_base_info(self):
        r = v010.validate_quest_or_dialog_graph({
            "nodes": [
                {"id": "custom_quest_1", "custom": True,
                 "cond_0": "{+never_granted} complete"},
                {"id": "vanilla_task",
                 "cond": "{+base_dialog_info} complete"},
                {"id": "producer", "on_complete": "+made_here"},
                {"id": "consumer",
                 "cond_0": "{+made_here} complete"}],
            "edges": [{"from": "producer", "to": "consumer"}]})
        sev = {i["node_id"]: i["severity"] for i in r["issues"]
               if i["code"] == "INFO_WITHOUT_PRODUCER"}
        self.assertEqual(sev["custom_quest_1"], "WARN")
        self.assertEqual(sev["vanilla_task"], "INFO")
        self.assertNotIn("consumer", sev)
        self.assertEqual(r["info_portions"]["without_producer"],
                         ["base_dialog_info", "never_granted"])


class TestReferenceRegistry(unittest.TestCase):
    def _fake_all_spawn(self, warnings=(), unresolved=False):
        entities = [
            {"name": "prom_9", "section": "smart_terrain",
             "level": "promzona", "story_id": None},
            {"name": "esc_smart_terrain_7_11",
             "section": "smart_terrain", "level": "l01_escape",
             "story_id": None},
            {"name": "some_stalker", "section": "stalker",
             "level": None if unresolved else "promzona",
             "story_id": 42},
        ]
        return {
            "header": {"spawn_guid": "g1", "entity_count": 3,
                       "level_count": 2},
            "size_bytes": 123,
            "entities": entities,
            "graph": {"levels": [{"name": "promzona"},
                                 {"name": "l01_escape"}]},
            "patrols": [{"name": "prom_9_guard_2_walk"}],
            "warnings": list(warnings),
            "source": {"source": "loose", "path": "/x/all.spawn"},
        }

    def setUp(self):
        spawn_data_service.clear_cache()

    def tearDown(self):
        spawn_data_service.clear_cache()

    def test_complete_registry_proves_smart_and_level_only(self):
        with mock.patch.object(
                spawn_data_service, "get_all_spawn",
                return_value=(self._fake_all_spawn(), {})):
            reg = spawn_data_service.reference_registry()
        self.assertTrue(reg["complete"])
        self.assertEqual(reg["refs_complete_kinds"],
                         ["smart_terrain", "level"])
        self.assertIn("prom_9", reg["known_refs"]["smart_terrain"])
        self.assertIn("promzona", reg["known_refs"]["level"])
        self.assertIn("npc", reg["not_proven_kinds"])

    def test_warnings_or_unresolved_downgrade_completeness(self):
        for fake in (self._fake_all_spawn(
                warnings=["unknown top-level chunks kept opaque: [9]"]),
                self._fake_all_spawn(unresolved=True)):
            spawn_data_service.clear_cache()
            with mock.patch.object(
                    spawn_data_service, "get_all_spawn",
                    return_value=(fake, {})):
                reg = spawn_data_service.reference_registry()
            self.assertFalse(reg["complete"])
            self.assertEqual(reg["refs_complete_kinds"], [])
            self.assertTrue(reg["incomplete_reasons"])

    def test_unavailable_registry_is_honest(self):
        # Paket J: enrich also merges the config index, so "nothing
        # available" now means all.spawn *and* configs unavailable.
        empty_config = config_index_service.build_index_from_texts({})
        with mock.patch.object(
                spawn_data_service, "get_all_spawn",
                return_value=(None, {"code": "ALL_SPAWN_NOT_FOUND",
                                     "error": "nope"})), \
                mock.patch.object(config_index_service, "config_index",
                                  return_value=empty_config):
            reg = spawn_data_service.reference_registry()
            body = spawn_data_service.enrich_validation_payload(
                {"nodes": [], "edges": []})
        self.assertFalse(reg["available"])
        self.assertEqual(reg["refs_complete_kinds"], [])
        self.assertFalse(body["reference_registry"]["available"])
        self.assertNotIn("known_refs", body)

    def test_enrich_respects_caller_registry_and_opt_out(self):
        body = {"nodes": [], "edges": [], "known_refs": {"npc": ["x"]}}
        self.assertIs(
            spawn_data_service.enrich_validation_payload(body), body)
        body = {"nodes": [], "edges": [], "use_spawn_registry": False}
        self.assertIs(
            spawn_data_service.enrich_validation_payload(body), body)

    def test_missing_smart_errors_missing_npc_does_not(self):
        node = {"id": "custom_quest_1", "custom": True,
                "cond_0": "{=dist_to_smart_terrain_le(no_such_smart:25) "
                          "=talking_to_actor(esc_2_12_stalker_wolf) "
                          "=actor_on_level(promzona)} complete"}
        with mock.patch.object(
                spawn_data_service, "get_all_spawn",
                return_value=(self._fake_all_spawn(), {})), \
                mock.patch.object(
                    config_index_service, "config_index",
                    return_value={"available": False, "known_refs": {}}):
            body = spawn_data_service.enrich_validation_payload(
                {"nodes": [node], "edges": []})
        r = v010.validate_quest_or_dialog_graph(body)
        missing = [i["ref"] for i in r["issues"]
                   if i["code"] == "MISSING_REFERENCE"]
        self.assertEqual(missing, ["no_such_smart"])
        resolved = {x["ref"]: x["resolved"] for x in r["references"]}
        self.assertTrue(resolved["promzona"])
        self.assertFalse(resolved["esc_2_12_stalker_wolf"])
        self.assertEqual(r["refs_complete_kinds"],
                         ["level", "smart_terrain"])

    def test_bound_spawn_resolves_cross_level_via_registry(self):
        # Bound to a spawn that is not in the current level list but
        # exists in all.spawn: no MISSING_BOUND_REFERENCE.  A placed
        # object that is gone still errors.
        with mock.patch.object(
                spawn_data_service, "get_all_spawn",
                return_value=(self._fake_all_spawn(), {})):
            body = spawn_data_service.enrich_validation_payload({
                "nodes": [
                    {"id": "q1", "bound_object_id": "some_stalker"},
                    {"id": "q2", "bound_object_id": "obj_gone"}],
                "edges": [],
                "placed_objects": [{"id": "obj_other"}],
                "spawn_refs": []})
        r = v010.validate_quest_or_dialog_graph(body)
        missing = [i["node_id"] for i in r["issues"]
                   if i["code"] == "MISSING_BOUND_REFERENCE"]
        self.assertEqual(missing, ["q2"])


class TestFrontendWiring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = read_pro_tabs_js()

    def test_typed_pin_ui_present(self):
        wire = (ROOT / "frontend" / "modules" / "quest_graph_wire.js"
                ).read_text(encoding="utf-8")
        render = (ROOT / "frontend" / "modules" / "quest_graph_render.js"
                  ).read_text(encoding="utf-8")
        validation = (ROOT / "frontend" / "modules" / "quest_graph_validation.js"
                      ).read_text(encoding="utf-8")
        for needle in ("QUEST_PIN_TYPES", "pinsCompatible",
                       "Incompatible pins", "pin_type"):
            self.assertIn(needle, wire)
        for needle in ("bp-pin-chip", "data-pin-type"):
            self.assertIn(needle, render)
        self.assertIn("reference_registry", validation)


if __name__ == "__main__":
    unittest.main()

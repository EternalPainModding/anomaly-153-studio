from pro_tabs_sources import read_pro_tabs_js
"""Paket G: quest-blueprint live validation, bound-object references,
simulation order (backend) + frontend wiring."""
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
import v010_core_service as v010  # noqa: E402


def codes(result):
    return [i["code"] for i in result["issues"]]


class TestReferenceExtraction(unittest.TestCase):
    def test_functor_and_plain_target_refs(self):
        refs = v010.extract_quest_references({
            "target_functor": "{=actor_has_item(quest_case_01)} "
                              "esc_2_12_stalker_wolf, esc_smart_terrain_7_11",
            "cond_0": "{=actor_has_item(quest_case_01) "
                      "=talking_to_actor(esc_2_12_stalker_wolf)} complete",
            "on_complete": "%=remove_item(quest_case_01) "
                           "=reward_random_money(4500:6000)% +q_done",
        })
        by_ref = {r["ref"]: r["kind"] for r in refs}
        self.assertEqual(by_ref["quest_case_01"], "item")
        self.assertEqual(by_ref["esc_2_12_stalker_wolf"], "npc")
        self.assertIn("esc_smart_terrain_7_11", by_ref)
        self.assertNotIn("complete", by_ref)
        self.assertNotIn("4500", by_ref)

    def test_create_squad_and_dist_refs(self):
        refs = v010.extract_quest_references({
            "on_init": "%=create_squad(esc_bandit_squad:"
                       "esc_smart_terrain_7_11)%",
            "cond": "{=dist_to_smart_terrain_le(prom_smart:25)} complete",
        })
        pairs = {(r["ref"], r["kind"]) for r in refs}
        self.assertIn(("esc_bandit_squad", "squad"), pairs)
        self.assertIn(("esc_smart_terrain_7_11", "smart_terrain"), pairs)
        self.assertIn(("prom_smart", "smart_terrain"), pairs)

    def test_guided_fields_are_refs(self):
        refs = v010.extract_quest_references({
            "target_smart": "prom_smart", "giver_id": "prom_trader",
            "item_section": "quest_case_01"})
        self.assertEqual({r["ref"] for r in refs},
                         {"prom_smart", "prom_trader", "quest_case_01"})


class TestValidatorPaketG(unittest.TestCase):
    def test_duplicate_and_missing_ids(self):
        r = v010.validate_quest_or_dialog_graph({
            "nodes": [{"id": "a"}, {"id": "a"}, {"title": "no id"}],
            "edges": []})
        self.assertIn("DUPLICATE_NODE_ID", codes(r))
        self.assertIn("MISSING_NODE_ID", codes(r))
        self.assertFalse(r["ok"])

    def test_self_loop_warns_but_is_not_softlock(self):
        r = v010.validate_quest_or_dialog_graph({
            "nodes": [{"id": "a"}, {"id": "b"}],
            "edges": [{"from": "a", "to": "a"}, {"from": "a", "to": "b"}]})
        self.assertIn("SELF_LOOP", codes(r))
        self.assertNotIn("SOFTLOCK_INFINITE_LOOP", codes(r))

    def test_isolated_custom_warns_vanilla_is_info(self):
        r = v010.validate_quest_or_dialog_graph({
            "nodes": [{"id": "custom_quest_1"}, {"id": "vanilla_task"},
                      {"id": "a"}, {"id": "b"}],
            "edges": [{"from": "a", "to": "b"}]})
        sev = {i["node_id"]: i["severity"] for i in r["issues"]
               if i["code"] == "ORPHAN_ISOLATED_NODE"}
        self.assertEqual(sev["custom_quest_1"], "WARN")
        self.assertEqual(sev["vanilla_task"], "INFO")
        self.assertTrue(r["ok"])  # warnings/info do not fail the graph

    def test_condlist_fields_target_and_cond_checked(self):
        # Campaign nodes spell the fields target/cond (not
        # target_functor/cond_0); both must be syntax-checked.
        r = v010.validate_quest_or_dialog_graph({
            "nodes": [{"id": "a", "target": "{=actor_has_item(x} smart",
                       "cond": "{+info complete"}],
            "edges": []})
        self.assertEqual(codes(r).count("INVALID_CONDLIST_SYNTAX"), 2)

    def test_bound_object_missing_is_error(self):
        r = v010.validate_quest_or_dialog_graph({
            "nodes": [{"id": "q1", "bound_object_id": "obj_gone"}],
            "edges": [],
            "placed_objects": [{"id": "obj_other", "name": "crate"}]})
        self.assertIn("MISSING_BOUND_REFERENCE", codes(r))
        self.assertFalse(r["ok"])

    def test_bound_object_present_resolves(self):
        r = v010.validate_quest_or_dialog_graph({
            "nodes": [{"id": "q1", "bound_object_id": "obj_1",
                       "bound_ref": {"id": "obj_1", "name": "prom_trader"}}],
            "edges": [],
            "placed_objects": [{"id": "obj_1", "name": "prom_trader",
                                "section": "stalker"}],
            "spawn_refs": [{"name": "prom_smart",
                            "section": "smart_terrain"}]})
        self.assertNotIn("MISSING_BOUND_REFERENCE", codes(r))
        bound = [x for x in r["references"] if x["kind"] == "bound_object"]
        self.assertTrue(bound and bound[0]["resolved"])

    def test_functor_refs_only_error_when_registry_complete(self):
        node = {"id": "q1",
                "cond_0": "{=talking_to_actor(prom_trader)} complete"}
        partial = v010.validate_quest_or_dialog_graph({
            "nodes": [node], "edges": [], "placed_objects": []})
        self.assertNotIn("MISSING_REFERENCE", codes(partial))
        self.assertEqual(partial["unresolved_reference_count"], 1)
        complete = v010.validate_quest_or_dialog_graph({
            "nodes": [node], "edges": [], "placed_objects": [],
            "refs_complete": True})
        self.assertIn("MISSING_REFERENCE", codes(complete))
        known = v010.validate_quest_or_dialog_graph({
            "nodes": [node], "edges": [], "refs_complete": True,
            "known_refs": {"npc": ["prom_trader"]}})
        self.assertNotIn("MISSING_REFERENCE", codes(known))

    def test_simulation_order_roots_terminals_cycle(self):
        r = v010.validate_quest_or_dialog_graph({
            "nodes": [{"id": "b"}, {"id": "a"}, {"id": "c"},
                      {"id": "x"}, {"id": "y"}],
            "edges": [{"from": "a", "to": "b"}, {"from": "b", "to": "c"},
                      {"from": "x", "to": "y"}, {"from": "y", "to": "x"}]})
        sim = r["simulation"]
        self.assertEqual(sim["order"][:3], ["a", "b", "c"])
        self.assertEqual(set(sim["cycle_nodes"]), {"x", "y"})
        self.assertEqual(sim["roots"], ["a"])
        self.assertIn("c", sim["terminals"])
        self.assertEqual([s["node_id"] for s in sim["steps"]],
                         sim["order"])

    def test_malformed_payload_does_not_crash(self):
        for payload in (None, {}, {"nodes": "x", "edges": [1, None]},
                        {"nodes": [None, 3], "edges": "y"}):
            r = v010.validate_quest_or_dialog_graph(payload)
            self.assertIn("issues", r)


class TestFrontendWiring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = read_pro_tabs_js()

    def test_live_validation_ui_present(self):
        validation = (ROOT / "frontend" / "modules" / "quest_graph_validation.js"
                      ).read_text(encoding="utf-8")
        for needle in ("qValidationBadge", "qValidationPanel",
                       "scheduleLiveGraphValidation",
                       "renderGraphValidation", "placed_objects",
                       "spawn_refs"):
            self.assertIn(needle, validation)

    def test_bound_object_picker_present(self):
        # The picker/bound fields live in the extracted builder form; the
        # bind-change handler (bound_ref resolution) lives in the events
        # module; the shell only dispatches to both.
        form = (ROOT / "frontend" / "modules" / "quest_graph_inspector_builder_form.js"
                ).read_text(encoding="utf-8")
        events = (ROOT / "frontend" / "modules" / "quest_graph_inspector_builder_events.js"
                  ).read_text(encoding="utf-8")
        shell = (ROOT / "frontend" / "modules" / "quest_graph_inspector_quest.js"
                 ).read_text(encoding="utf-8")
        for needle in ("qiBoundObject", "bound_object_id"):
            self.assertIn(needle, form)
        self.assertIn("bound_ref", events)
        self.assertIn("bindQuestBuilderInspectorEvents(n, presets", shell)


if __name__ == "__main__":
    unittest.main()

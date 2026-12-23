#!/usr/bin/env python3
"""
Unit tests for backend/quest_validation_service.py (M2.1 slice: quest_validation_service).

Tests the extracted module directly. Its functions are pure functions of
their payload (they close over nothing but their imports:
``quest_pin_schema`` and ``console_log.append_log``), so there is no
module state to reset.

Also verifies that `validate_quest_or_dialog_graph` and
`extract_quest_references` remain on the `v010_core_service` namespace and
stay patchable via `mock.patch.object(v010, "NAME")` (anchor:
tests/test_qa_fixes_20261220.py).

State-sharing note: `quest_validation_service` owns the extracted
implementation; `v010_core_service` keeps its own backward-compatible
self-contained shims so existing importers (`server.py`,
`promzone_base_service.py`, `promzone_merc_service.py`, `export_service.py`)
and the `mock.patch.object(v010, "NAME")` tests keep working. Same
precedent as `console_log`, `autosave_service`, `placement_actions`,
`spawn_check_service` and `export_service`.
"""

from __future__ import annotations

import pathlib
import sys
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import quest_validation_service as qvs  # noqa: E402
import v010_core_service as v010  # noqa: E402


def codes(result):
    return [i["code"] for i in result["issues"]]


class TestReferenceExtraction(unittest.TestCase):
    """Direct tests of qvs.extract_quest_references (Paket G)."""

    def test_functor_and_plain_target_refs(self):
        refs = qvs.extract_quest_references({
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
        refs = qvs.extract_quest_references({
            "on_init": "%=create_squad(esc_bandit_squad:"
                       "esc_smart_terrain_7_11)%",
            "cond": "{=dist_to_smart_terrain_le(prom_smart:25)} complete",
        })
        pairs = {(r["ref"], r["kind"]) for r in refs}
        self.assertIn(("esc_bandit_squad", "squad"), pairs)
        self.assertIn(("esc_smart_terrain_7_11", "smart_terrain"), pairs)
        self.assertIn(("prom_smart", "smart_terrain"), pairs)

    def test_guided_fields_are_refs(self):
        refs = qvs.extract_quest_references({
            "target_smart": "prom_smart", "giver_id": "prom_trader",
            "item_section": "quest_case_01"})
        self.assertEqual({r["ref"] for r in refs},
                         {"prom_smart", "prom_trader", "quest_case_01"})

    def test_engine_target_functors_are_skipped(self):
        refs = qvs.extract_quest_references({
            "target_functor": "general_fetch_task",
            "target": "some_npc",
        })
        refs_by_ref = {r["ref"] for r in refs}
        self.assertNotIn("general_fetch_task", refs_by_ref)
        self.assertIn("some_npc", refs_by_ref)

    def test_dedup_is_by_ref_and_kind(self):
        refs = qvs.extract_quest_references({
            "target_functor": "stalker, stalker",
            "target": "stalker, smart_1",
            "cond": "{=talking_to_actor(stalker)}",
        })
        pairs = [(r["ref"], r["kind"]) for r in refs]
        self.assertEqual(len(pairs), len(set(pairs)))  # deduped
        self.assertIn(("stalker", "target"), pairs)
        self.assertIn(("smart_1", "target"), pairs)
        self.assertIn(("stalker", "npc"), pairs)

    def test_empty_node_returns_no_refs(self):
        self.assertEqual(qvs.extract_quest_references({}), [])
        self.assertEqual(qvs.extract_quest_references(
            {"target_functor": "", "cond": ""}), [])


class TestReferenceResolutionHelpers(unittest.TestCase):
    """Direct tests of qvs._known_by_kind / _ref_resolved / _known_reference_ids."""

    def test_dict_known_refs_resolve_only_declared_kinds(self):
        generic, by_kind = qvs._known_by_kind({
            "known_refs": {"npc": ["prom_trader"], "item": ["vodka"]},
            "placed_objects": [], "spawn_refs": []})
        self.assertEqual(generic, set())
        self.assertEqual(by_kind, {"npc": {"prom_trader"}, "item": {"vodka"}})
        self.assertTrue(qvs._ref_resolved("prom_trader", "npc", generic, by_kind))
        self.assertFalse(qvs._ref_resolved("prom_trader", "item", generic, by_kind))
        self.assertTrue(qvs._ref_resolved("vodka", "item", generic, by_kind))

    def test_list_known_refs_become_generic(self):
        generic, by_kind = qvs._known_by_kind({
            "known_refs": ["obj_a", "obj_b"], "placed_objects": [], "spawn_refs": []})
        self.assertEqual(generic, {"obj_a", "obj_b"})
        self.assertEqual(by_kind, {})
        # Generic resolves any kind.
        self.assertTrue(qvs._ref_resolved("obj_a", "npc", generic, by_kind))
        self.assertTrue(qvs._ref_resolved("obj_a", "item", generic, by_kind))

    def test_placed_objects_and_spawn_refs_are_generic(self):
        generic, _ = qvs._known_by_kind({
            "known_refs": {},
            "placed_objects": [{"id": "placed_1", "name": "crate",
                                "story_id": "stalker_01"}],
            "spawn_refs": [{"name": "prom_smart", "section": "smart_terrain"}],
        })
        self.assertIn("placed_1", generic)
        self.assertIn("crate", generic)
        self.assertIn("stalker_01", generic)
        self.assertIn("prom_smart", generic)

    def test_bound_object_resolves_any_bucket(self):
        generic, by_kind = qvs._known_by_kind({
            "known_refs": {"item": ["obj_1"]},
            "placed_objects": [], "spawn_refs": []})
        # bound_object (sources None) resolves against any bucket.
        self.assertTrue(qvs._ref_resolved("obj_1", "bound_object", generic, by_kind))
        self.assertFalse(qvs._ref_resolved("missing", "bound_object", generic, by_kind))

    def test_known_reference_ids_merges_all_buckets(self):
        known = qvs._known_reference_ids({
            "known_refs": {"npc": ["a"], "item": ["b"]},
            "placed_objects": [{"id": "c"}],
        })
        self.assertEqual(known, {"a", "b", "c"})


class TestValidator(unittest.TestCase):
    """Direct tests of qvs.validate_quest_or_dialog_graph."""

    def test_duplicate_and_missing_ids(self):
        r = qvs.validate_quest_or_dialog_graph({
            "nodes": [{"id": "a"}, {"id": "a"}, {"title": "no id"}],
            "edges": []})
        self.assertIn("DUPLICATE_NODE_ID", codes(r))
        self.assertIn("MISSING_NODE_ID", codes(r))
        self.assertFalse(r["ok"])

    def test_self_loop_warns_but_is_not_softlock(self):
        r = qvs.validate_quest_or_dialog_graph({
            "nodes": [{"id": "a"}, {"id": "b"}],
            "edges": [{"from": "a", "to": "a"}, {"from": "a", "to": "b"}]})
        self.assertIn("SELF_LOOP", codes(r))
        self.assertNotIn("SOFTLOCK_INFINITE_LOOP", codes(r))

    def test_isolated_custom_warns_vanilla_is_info(self):
        r = qvs.validate_quest_or_dialog_graph({
            "nodes": [{"id": "custom_quest_1"}, {"id": "vanilla_task"},
                      {"id": "a"}, {"id": "b"}],
            "edges": [{"from": "a", "to": "b"}]})
        sev = {i["node_id"]: i["severity"] for i in r["issues"]
               if i["code"] == "ORPHAN_ISOLATED_NODE"}
        self.assertEqual(sev["custom_quest_1"], "WARN")
        self.assertEqual(sev["vanilla_task"], "INFO")
        self.assertTrue(r["ok"])  # warnings/info do not fail the graph

    def test_no_entry_node_is_softlock_error(self):
        r = qvs.validate_quest_or_dialog_graph({
            "nodes": [{"id": "a"}, {"id": "b"}],
            "edges": [{"from": "a", "to": "b"}, {"from": "b", "to": "a"}]})
        self.assertIn("SOFTLOCK_NO_ENTRY", codes(r))
        self.assertFalse(r["ok"])

    def test_all_nodes_lacking_ids_no_spurious_softlock(self):
        # Every node lacks an id: MISSING_NODE_ID per node, but no
        # SOFTLOCK_NO_ENTRY (no id qualified as an entry -> nothing to
        # softlock-check).
        r = qvs.validate_quest_or_dialog_graph({
            "nodes": [{"title": "orphan a"}, {"title": "orphan b"}],
            "edges": []})
        self.assertEqual(codes(r).count("MISSING_NODE_ID"), 2)
        self.assertNotIn("SOFTLOCK_NO_ENTRY", codes(r))
        self.assertFalse(r["ok"])

    def test_some_nodes_lacking_ids_with_valid_entry_no_spurious_softlock(self):
        # Mixed graph: one entry node with an id (in_deg 0), other nodes
        # without ids. No SOFTLOCK_NO_ENTRY because an entry exists; the
        # id-less nodes still report MISSING_NODE_ID.
        r = qvs.validate_quest_or_dialog_graph({
            "nodes": [{"id": "entry"}, {"id": "leaf"},
                      {"title": "no id a"}, {"title": "no id b"}],
            "edges": [{"from": "entry", "to": "leaf"}],
        })
        self.assertEqual(codes(r).count("MISSING_NODE_ID"), 2)
        self.assertNotIn("SOFTLOCK_NO_ENTRY", codes(r))
        self.assertFalse(r["ok"])

    def test_missing_ids_and_cycle_on_id_nodes_still_softlocks(self):
        # Regression guard: id-less nodes plus a genuine no-entry cycle
        # among id-bearing nodes -> SOFTLOCK_NO_ENTRY still reported.
        r = qvs.validate_quest_or_dialog_graph({
            "nodes": [{"id": "a"}, {"id": "b"}, {"title": "no id"}] ,
            "edges": [{"from": "a", "to": "b"}, {"from": "b", "to": "a"}]})
        self.assertIn("MISSING_NODE_ID", codes(r))
        self.assertIn("SOFTLOCK_NO_ENTRY", codes(r))
        self.assertFalse(r["ok"])

    def test_condlist_fields_target_and_cond_checked(self):
        # Campaign nodes spell the fields target/cond (not
        # target_functor/cond_0); both must be syntax-checked.
        r = qvs.validate_quest_or_dialog_graph({
            "nodes": [{"id": "a", "target": "{=actor_has_item(x} smart",
                       "cond": "{+info complete"}],
            "edges": []})
        self.assertEqual(codes(r).count("INVALID_CONDLIST_SYNTAX"), 2)

    def test_missing_bound_reference_is_error(self):
        r = qvs.validate_quest_or_dialog_graph({
            "nodes": [{"id": "q1", "bound_object_id": "obj_gone"}],
            "edges": [],
            "placed_objects": [{"id": "obj_other", "name": "crate"}]})
        self.assertIn("MISSING_BOUND_REFERENCE", codes(r))
        self.assertFalse(r["ok"])

    def test_bound_object_present_resolves(self):
        r = qvs.validate_quest_or_dialog_graph({
            "nodes": [{"id": "q1", "bound_object_id": "obj_1",
                       "bound_ref": {"id": "obj_1", "name": "prom_trader"}}],
            "edges": [],
            "placed_objects": [{"id": "obj_1", "name": "prom_trader",
                                "section": "stalker"}]})
        self.assertNotIn("MISSING_BOUND_REFERENCE", codes(r))
        bound = [x for x in r["references"] if x["kind"] == "bound_object"]
        self.assertTrue(bound and bound[0]["resolved"])

    def test_functor_refs_only_error_when_registry_complete(self):
        node = {"id": "q1",
                "cond_0": "{=talking_to_actor(prom_trader)} complete"}
        partial = qvs.validate_quest_or_dialog_graph({
            "nodes": [node], "edges": [], "placed_objects": []})
        self.assertNotIn("MISSING_REFERENCE", codes(partial))
        self.assertEqual(partial["unresolved_reference_count"], 1)
        complete = qvs.validate_quest_or_dialog_graph({
            "nodes": [node], "edges": [], "placed_objects": [],
            "refs_complete": True})
        self.assertIn("MISSING_REFERENCE", codes(complete))
        self.assertFalse(complete["ok"])
        known = qvs.validate_quest_or_dialog_graph({
            "nodes": [node], "edges": [], "refs_complete": True,
            "known_refs": {"npc": ["prom_trader"]}})
        self.assertNotIn("MISSING_REFERENCE", codes(known))

    def test_dangling_edge_is_error(self):
        r = qvs.validate_quest_or_dialog_graph({
            "nodes": [{"id": "a"}],
            "edges": [{"from": "a", "to": "ghost"}]})
        self.assertIn("DANGLING_EDGE", codes(r))
        self.assertFalse(r["ok"])

    def test_simulation_order_roots_terminals_cycle(self):
        r = qvs.validate_quest_or_dialog_graph({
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

    def test_simulation_playthrough_give_task_gating(self):
        r = qvs.validate_quest_or_dialog_graph({
            "nodes": [{"id": "a", "on_complete": "give_task(b)"},
                      {"id": "b"}],
            "edges": [{"from": "a", "to": "b"}],
            "simulation_assume_external": True})
        sim = r["simulation"]
        self.assertIn("a", sim["fired"])
        self.assertIn("b", sim["fired"])
        self.assertTrue(sim["proven_complete"])
        self.assertEqual(sim["task_givers"], {"b": ["a"]})
        step_b = next(s for s in sim["playthrough"] if s["node_id"] == "b")
        self.assertEqual(step_b["status"], "fires")
        self.assertEqual(step_b["task_started_by"], ["a"])

    def test_malformed_payload_does_not_crash(self):
        for payload in (None, {}, {"nodes": "x", "edges": [1, None]},
                        {"nodes": [None, 3], "edges": "y"}):
            r = qvs.validate_quest_or_dialog_graph(payload)
            self.assertIn("issues", r)
            self.assertIsInstance(r["ok"], bool)

    def test_pin_schema_and_migrated_edges_present(self):
        r = qvs.validate_quest_or_dialog_graph({
            "nodes": [{"id": "a"}], "edges": [{"from": "a", "to": "a"}]})
        self.assertIn("pin_schema", r)
        self.assertIn("migrated_edges", r)
        self.assertIn("node_pins", r)
        self.assertIn("info_portions", r)
        self.assertIn("node_kinds", r)
        self.assertIn("kind_compiles", r)


class TestFacadeAppendLogPatchability(unittest.TestCase):
    """Graph validation logging must honor quest_validation_service.append_log patches."""

    def test_validate_logs_through_facade_append_log(self):
        calls: list = []

        def fake_append_log(*args, **kwargs):
            calls.append((args, kwargs))

        with mock.patch.object(qvs, "append_log", fake_append_log):
            qvs.validate_quest_or_dialog_graph(
                {"id": "g", "nodes": [{"id": "a"}], "edges": []},
                log_result=True,
            )
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][1].get("category"), "quest_validator")


class TestV010ShimPatchability(unittest.TestCase):
    """v010 keeps its own shims; tests patching v010.<name> keep working."""

    def test_validate_quest_or_dialog_graph_patchable_on_v010(self):
        with mock.patch.object(v010, "validate_quest_or_dialog_graph",
                               return_value={"ok": True, "patched": True}) as m:
            res = v010.validate_quest_or_dialog_graph({"nodes": [], "edges": []})
            self.assertTrue(res["patched"])
            m.assert_called_once()

    def test_extract_quest_references_patchable_on_v010(self):
        with mock.patch.object(v010, "extract_quest_references",
                               return_value=[{"ref": "x", "kind": "npc",
                                              "field": "cond_0"}]) as m:
            res = v010.extract_quest_references({"cond_0": "whatever"})
            self.assertEqual(res[0]["ref"], "x")
            m.assert_called_once()

    def test_v010_and_qvs_are_consistent_on_sample(self):
        payload = {
            "nodes": [{"id": "a", "cond_0": "{=talking_to_actor(npc_x)}"},
                      {"id": "b"}],
            "edges": [{"from": "a", "to": "b"}],
            "placed_objects": [{"id": "npc_x", "name": "trader"}],
        }
        self.assertEqual(v010.validate_quest_or_dialog_graph(payload)["ok"],
                         qvs.validate_quest_or_dialog_graph(payload)["ok"])


if __name__ == "__main__":
    unittest.main()

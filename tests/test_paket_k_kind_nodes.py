from pro_tabs_sources import read_pro_tabs_js
"""Paket K: real Condition/Action node kinds.

Schema (node_kind + condition_expr/action_expr), compile targets
(desired_kind_compiles), validator (expression grammar, pins per
kind, stale compiles, dead-end kind nodes), simulation (event flow
through kind chains, functor gates, give_task from action_expr),
persistence (save without a fake task section, export skips kind
entries silently) and backward compatibility (legacy graphs and the
22-node Promzone base unchanged).

Fixtures are synthetic; no game data.
"""
import json
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
import promzone_base_service as promzone  # noqa: E402
import quest_logic_service as quest  # noqa: E402
import quest_pin_schema as pins  # noqa: E402
import v010_core_service as v010  # noqa: E402


def codes(result):
    return [i["code"] for i in result["issues"]]


def ev(a, b):
    return {"from": a, "to": b, "pin_type": "event",
            "from_pin": "event_out", "to_pin": "event_in"}


def chain_nodes(compiled=True):
    """quest a -> condition c -> action x -> quest b."""
    return [
        {"id": "a", "cond_0": "complete",
         "on_complete": ("%=give_task(b)% +a_done +gate_open"
                         if compiled else "")},
        {"id": "c", "node_kind": "condition", "custom": True,
         "condition_expr": "{=actor_has_item(medkit)}"},
        {"id": "x", "node_kind": "action", "custom": True,
         "action_expr": "%=give_task(b)% +gate_open"},
        {"id": "b", "cond_0": ("{+a_done} {=actor_has_item(medkit)} "
                               "complete" if compiled else "complete"),
         "on_complete": ""},
    ]


CHAIN_EDGES = [ev("a", "c"), ev("c", "x"), ev("x", "b")]


class TestKindSchema(unittest.TestCase):
    def test_legacy_node_is_quest_with_six_pins(self):
        self.assertEqual(pins.node_kind({"id": "q1"}), "quest")
        self.assertEqual(len(pins.pins_for_node({"id": "q1"})), 6)
        self.assertEqual(pins.node_kind({"id": "phr_0"}), "dialog")
        self.assertEqual(
            [p["id"] for p in pins.pins_for_node({"id": "phr_0"})],
            ["event_in", "event_out"])

    def test_kind_pins(self):
        cond = pins.pins_for_node(
            {"id": "c", "node_kind": "condition",
             "condition_expr": "{+gate}"})
        self.assertEqual([p["id"] for p in cond],
                         ["event_in", "event_out", "condition_out"])
        act = pins.pins_for_node(
            {"id": "x", "node_kind": "action",
             "action_expr": "+gate"})
        self.assertEqual([p["id"] for p in act],
                         ["event_in", "action_in", "event_out",
                          "action_out"])
        self.assertTrue(all(p["active"] for p in cond + act))

    def test_unknown_kind_has_no_pins_and_is_flagged(self):
        node = {"id": "z", "node_kind": "branch"}
        self.assertEqual(pins.pins_for_node(node), [])
        result = v010.validate_quest_or_dialog_graph(
            {"nodes": [node], "edges": []})
        self.assertIn("UNKNOWN_NODE_KIND", codes(result))
        self.assertFalse(result["ok"])

    def test_condition_expr_grammar(self):
        self.assertEqual(
            pins.normalize_condition_expr("=actor_has_item(medkit)"),
            ("{=actor_has_item(medkit)}", ""))
        self.assertEqual(
            pins.normalize_condition_expr("{+a =f(x:1)} {-b}")[0],
            "{+a =f(x:1)} {-b}")
        for bad in ("", "medkit", "%=give_task(b)%", "{+a} complete",
                    "{+a", "{}"):
            canonical, error = pins.normalize_condition_expr(bad)
            self.assertIsNone(canonical, bad)
            self.assertTrue(error, bad)

    def test_action_expr_grammar(self):
        self.assertEqual(
            pins.normalize_action_expr("give_task(b) +gate")[0],
            "%=give_task(b)% +gate")
        self.assertEqual(
            pins.normalize_action_expr(
                "%=reward_random_money(1:2)% -gate")[0],
            "%=reward_random_money(1:2)% -gate")
        for bad in ("", "{+gate}", "reward", "%=give_task(b)"):
            canonical, error = pins.normalize_action_expr(bad)
            self.assertIsNone(canonical, bad)
            self.assertTrue(error, bad)

    def test_schema_document_lists_kinds(self):
        doc = pins.schema_document()
        self.assertEqual(set(doc["node_kinds"]),
                         {"quest", "condition", "action", "dialog"})
        self.assertEqual(
            doc["node_kinds"]["condition"]["expr_field"],
            "condition_expr")


class TestDesiredCompiles(unittest.TestCase):
    def test_event_chain_compiles_through(self):
        desired = pins.desired_kind_compiles(chain_nodes(),
                                             CHAIN_EDGES)
        got = {(d["node_id"], d["field"], d["token"])
               for d in desired}
        self.assertEqual(got, {
            ("a", "on_complete", "%=give_task(b)%"),
            ("a", "on_complete", "+a_done"),
            ("a", "on_complete", "+gate_open"),
            ("b", "cond_0", "{+a_done}"),
            ("b", "cond_0", "{=actor_has_item(medkit)}"),
        })
        # No fake +<kind>_done: no task exists to grant it.
        self.assertFalse(any("c_done" in t or "x_done" in t
                             for _n, _f, t in got))

    def test_provider_wires(self):
        nodes = chain_nodes(compiled=False)
        edges = [
            {"from": "c", "to": "b", "pin_type": "condition",
             "from_pin": "condition_out", "to_pin": "condition_in"},
            {"from": "a", "to": "x", "pin_type": "action",
             "from_pin": "action_out", "to_pin": "action_in"},
        ]
        got = {(d["node_id"], d["field"], d["token"])
               for d in pins.desired_kind_compiles(nodes, edges)}
        self.assertIn(("b", "cond_0", "{=actor_has_item(medkit)}"),
                      got)
        self.assertIn(("a", "on_complete", "%=give_task(b)%"), got)
        # Action OUT into a quest compiles into on_init.
        edges = [{"from": "x", "to": "b", "pin_type": "action",
                  "from_pin": "action_out", "to_pin": "action_in"}]
        got = {(d["node_id"], d["field"], d["token"])
               for d in pins.desired_kind_compiles(nodes, edges)}
        self.assertIn(("b", "on_init", "+gate_open"), got)
        self.assertNotIn(("b", "cond_0", "{+a_done}"), got)

    def test_no_predecessor_action_goes_to_on_init(self):
        nodes = chain_nodes(compiled=False)
        got = {(d["node_id"], d["field"], d["token"])
               for d in pins.desired_kind_compiles(
                   nodes, [ev("x", "b")])}
        self.assertIn(("b", "on_init", "%=give_task(b)%"), got)

    def test_terminal_action_compiles_into_predecessor(self):
        nodes = chain_nodes(compiled=False)
        got = {(d["node_id"], d["field"], d["token"])
               for d in pins.desired_kind_compiles(
                   nodes, [ev("a", "x")])}
        self.assertIn(("a", "on_complete", "+gate_open"), got)
        self.assertIn(("a", "on_complete", "+a_done"), got)

    def test_legacy_graph_has_no_kind_compiles(self):
        graph = promzone.quest_dialog_graph()
        self.assertEqual(
            pins.desired_kind_compiles(graph["nodes"],
                                       graph["edges"]), [])


class TestValidatorKinds(unittest.TestCase):
    def test_compiled_chain_validates_clean(self):
        result = v010.validate_quest_or_dialog_graph(
            {"nodes": chain_nodes(), "edges": CHAIN_EDGES})
        self.assertTrue(result["ok"], result["issues"])
        self.assertEqual(result["issues"], [])
        self.assertEqual(result["node_kinds"]["condition"], 1)
        self.assertEqual(result["node_kinds"]["action"], 1)
        self.assertEqual(len(result["kind_compiles"]), 5)

    def test_stale_compile_is_error(self):
        result = v010.validate_quest_or_dialog_graph(
            {"nodes": chain_nodes(compiled=False),
             "edges": CHAIN_EDGES})
        self.assertFalse(result["ok"])
        stale = [i for i in result["issues"]
                 if i["code"] == "KIND_NODE_COMPILE_STALE"]
        self.assertEqual(len(stale), 5)

    def test_empty_and_invalid_expr_errors(self):
        nodes = [
            {"id": "c", "node_kind": "condition", "custom": True,
             "condition_expr": ""},
            {"id": "x", "node_kind": "action", "custom": True,
             "action_expr": "{+gate}"},
        ]
        result = v010.validate_quest_or_dialog_graph(
            {"nodes": nodes, "edges": [ev("c", "x")]})
        self.assertIn("CONDITION_EXPR_EMPTY", codes(result))
        self.assertIn("ACTION_EXPR_INVALID", codes(result))

    def test_pin_not_on_kind(self):
        nodes = chain_nodes()
        edges = [{"from": "c", "to": "b", "pin_type": "action",
                  "from_pin": "action_out", "to_pin": "action_in"}]
        result = v010.validate_quest_or_dialog_graph(
            {"nodes": nodes, "edges": edges})
        self.assertIn("PIN_NOT_ON_NODE_KIND", codes(result))

    def test_dead_end_kind_nodes_warn(self):
        nodes = [
            {"id": "a", "cond_0": "complete",
             "on_complete": "+a_done"},
            {"id": "c", "node_kind": "condition", "custom": True,
             "condition_expr": "{+gate}"},
            {"id": "x", "node_kind": "action", "custom": True,
             "action_expr": "+gate"},
            {"id": "d", "node_kind": "condition", "custom": True,
             "condition_expr": "{+other}"},
        ]
        # a -> x -> d: action chain reaches no quest; d gates
        # nothing; c is isolated and gates nothing.
        result = v010.validate_quest_or_dialog_graph(
            {"nodes": nodes, "edges": [ev("a", "x"), ev("x", "d")]})
        self.assertIn("ACTION_NODE_NO_TARGET", codes(result))
        self.assertIn("CONDITION_NODE_NO_CONSUMER", codes(result))

    def test_references_from_expressions(self):
        result = v010.validate_quest_or_dialog_graph(
            {"nodes": chain_nodes(), "edges": CHAIN_EDGES,
             "known_refs": {"item": ["medkit"]}})
        refs = {(r["node_id"], r["ref"], r["kind"], r["resolved"])
                for r in result["references"]}
        self.assertIn(("c", "medkit", "item", True), refs)
        self.assertIn(("x", "b", "task", True), refs)

    def test_promzone_base_unchanged(self):
        graph = promzone.quest_dialog_graph()
        self.assertEqual(len(graph["nodes"]), 22)
        self.assertEqual(len(graph["edges"]), 30)
        result = v010.validate_quest_or_dialog_graph(graph)
        self.assertTrue(result["ok"], result["issues"])
        self.assertEqual(result["error_count"], 0)
        self.assertEqual(result["warn_count"], 0)
        self.assertEqual(result["node_kinds"]["condition"], 0)
        self.assertEqual(result["node_kinds"]["action"], 0)


class TestSimulationKinds(unittest.TestCase):
    def test_chain_fires_in_order_functor_not_proven(self):
        result = v010.validate_quest_or_dialog_graph(
            {"nodes": chain_nodes(), "edges": CHAIN_EDGES})
        sim = result["simulation"]
        self.assertEqual(sim["fired"], ["a", "c", "x", "b"])
        self.assertEqual(sim["blocked"], [])
        self.assertTrue(sim["complete"])
        # The medkit functor gate is listed, never proven.
        self.assertFalse(sim["proven_complete"])
        self.assertIn("actor_has_item(medkit)",
                      sim["functor_gates"]["c"])
        steps = {s["node_id"]: s for s in sim["playthrough"]}
        self.assertEqual(steps["c"]["node_kind"], "condition")
        self.assertEqual(steps["x"]["produces"], ["gate_open"])
        self.assertEqual(sim["task_givers"].get("b"), ["a", "x"])

    def test_blocked_predecessor_blocks_kind_chain(self):
        nodes = chain_nodes()
        nodes[0]["cond_0"] = "{+external_gate} complete"
        result = v010.validate_quest_or_dialog_graph(
            {"nodes": nodes, "edges": CHAIN_EDGES})
        sim = result["simulation"]
        self.assertEqual(sim["fired"], [])
        steps = {s["node_id"]: s for s in sim["playthrough"]}
        self.assertEqual(steps["c"]["waiting_for_nodes"], ["a"])
        self.assertEqual(steps["b"]["waiting_for_nodes"], ["x"])
        # Assuming the external info lets the whole chain fire.
        result2 = v010.validate_quest_or_dialog_graph(
            {"nodes": nodes, "edges": CHAIN_EDGES,
             "simulation_assume_external": True})
        self.assertEqual(result2["simulation"]["fired"],
                         ["a", "c", "x", "b"])
        self.assertFalse(result2["simulation"]["proven_complete"])

    def test_condition_info_gate_and_action_producer(self):
        nodes = [
            {"id": "x", "node_kind": "action", "custom": True,
             "action_expr": "+gate_open"},
            {"id": "c", "node_kind": "condition", "custom": True,
             "condition_expr": "{+gate_open}"},
            # No quest predecessor: action effect compiles into
            # b.on_init, condition group into b.cond_0.
            {"id": "b", "cond_0": "{+gate_open} complete",
             "on_init": "+gate_open", "on_complete": ""},
        ]
        edges = [ev("x", "c"), ev("c", "b")]
        result = v010.validate_quest_or_dialog_graph(
            {"nodes": nodes, "edges": edges})
        self.assertTrue(result["ok"], result["issues"])
        self.assertEqual(result["simulation"]["fired"],
                         ["x", "c", "b"])
        # Produced by the action node and (compiled) by b.on_init.
        self.assertEqual(
            result["info_portions"]["produced"]["gate_open"],
            ["x", "b"])
        self.assertIn("c",
                      result["info_portions"]["consumed"]["gate_open"])


class TestKindPersistence(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name)

        def patch(name, value):
            old = getattr(quest, name)
            setattr(quest, name, value)
            self.addCleanup(setattr, quest, name, old)

        patch("INDEX_DIR", self.root / "index")
        patch("CONFIGS", self.root / "configs")
        patch("STRING_CACHE", {"eng": {}, "rus": {}})
        patch("TASKS_CACHE", None)

    def _overrides(self):
        return json.loads(
            (quest.INDEX_DIR / "quests_custom_overrides.json")
            .read_text(encoding="utf-8"))

    def test_save_kind_node_without_task_section(self):
        res = quest.save_quest_and_text({
            "quest_id": "custom_condition_1",
            "node_kind": "condition",
            "condition_expr": "=actor_has_item(medkit)",
            "compiled_ltx": "[custom_condition_1]\ntitle = x\n",
            "title_en": "Has medkit",
        })
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["node_kind"], "condition")
        self.assertFalse(res["compiled_ltx_saved"])
        self.assertTrue(any("compiled_ltx dropped" in w
                            for w in res.get("warnings", [])))
        entry = self._overrides()["tasks"]["custom_condition_1"]
        self.assertEqual(entry["node_kind"], "condition")
        # Canonicalized on save.
        self.assertEqual(entry["condition_expr"],
                         "{=actor_has_item(medkit)}")
        self.assertNotIn("compiled_ltx", entry)

    def test_save_kind_node_invalid_expr_rejected(self):
        res = quest.save_quest_and_text({
            "quest_id": "custom_action_1", "node_kind": "action",
            "action_expr": "{+gate}"})
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "INVALID_NODE_EXPR")
        res = quest.save_quest_and_text({
            "quest_id": "q1", "node_kind": "branch"})
        self.assertFalse(res["ok"])
        self.assertEqual(res["code"], "BAD_REQUEST")

    def test_resave_quest_as_kind_drops_old_ltx(self):
        quest.save_quest_and_text({
            "quest_id": "custom_quest_9",
            "compiled_ltx": "[custom_quest_9]\ntitle = x\n"})
        self.assertIn("compiled_ltx",
                      self._overrides()["tasks"]["custom_quest_9"])
        quest.save_quest_and_text({
            "quest_id": "custom_quest_9", "node_kind": "action",
            "action_expr": "+gate_open"})
        entry = self._overrides()["tasks"]["custom_quest_9"]
        self.assertNotIn("compiled_ltx", entry)
        self.assertEqual(entry["action_expr"], "+gate_open")

    def test_quest_save_unchanged(self):
        res = quest.save_quest_and_text({
            "quest_id": "custom_quest_1",
            "compiled_ltx": "[custom_quest_1]\ntitle = x\n"})
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["node_kind"], "quest")
        self.assertTrue(res["compiled_ltx_saved"])


class TestExportGateKinds(unittest.TestCase):
    def test_invalid_kind_expr_blocks_export_gate(self):
        gate = v010._validate_quest_edits_for_export({
            "custom_condition_1": {
                "node_kind": "condition",
                "condition_expr": "medkit"},
            "custom_quest_1": {"condlist_0": "complete"},
        })
        self.assertFalse(gate["ok"])
        self.assertIn("CONDITION_EXPR_INVALID",
                      [i["code"] for i in gate["errors"]])

    def test_valid_kind_edit_passes_export_gate(self):
        gate = v010._validate_quest_edits_for_export({
            "custom_action_1": {
                "node_kind": "action",
                "action_expr": "%=reward_random_money(1:2)%"},
            "custom_quest_1": {"condlist_0": "complete"},
        })
        self.assertTrue(gate["ok"], gate["issues"])


class TestFrontendWiring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pro = read_pro_tabs_js()
        cls.wire = (ROOT / "frontend"
                    / "studio_quest_wire.js").read_text(encoding="utf-8")

    def test_creation_buttons_and_inspector(self):
        inspector = (ROOT / "frontend" / "modules" / "quest_graph_inspector_kind.js"
                     ).read_text(encoding="utf-8")
        events = (ROOT / "frontend" / "modules" / "quest_graph_events.js"
                  ).read_text(encoding="utf-8")
        render = (ROOT / "frontend" / "modules" / "quest_graph_render.js"
                  ).read_text(encoding="utf-8")
        # Creation buttons live in the events module; inspector + kind
        # rendering in the inspector module; node-kind chip class in
        # the render module. The monolith only keeps the button HTML.
        for token in ("btnAddConditionNode", "btnAddActionNode",
                      "addBlueprintNode"):
            self.assertIn(token, events)
        for token in ("renderKindNodeInspector", "qiKindExpr",
                      "btnSaveKindNode", "syncKindCompiles",
                      "kindAllowsPin", "node_kind", "condition_expr",
                      "action_expr", "compiled_into"):
            self.assertIn(token, inspector)
        self.assertIn("bp-node-kind-", render)
        for token in ("desiredKindCompiles", "syncKindCompiles",
                      "normalizeConditionExpr",
                      "normalizeActionExpr", "KIND_PINS"):
            self.assertIn(token, self.wire)


if __name__ == "__main__":
    unittest.main()

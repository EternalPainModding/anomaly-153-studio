#!/usr/bin/env python3
"""R1 refactor guard: quest_pin_schema.py is a thin re-export shell.

The 846-line monolith was split into tables/expr/pins/migration/
validation/kind_validation/info_flow modules.  This test locks the
public surface (historical names importable from the facade), proves
the facade owns no implementation, and proves facade outputs equal
their owning modules on a representative graph.
"""
from __future__ import annotations

import copy
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

import quest_pin_kind_validation as kind_validation  # noqa: E402
import quest_pin_migration as migration  # noqa: E402
import quest_pin_schema as facade  # noqa: E402
import quest_pin_tables as tables  # noqa: E402
import quest_pin_validation as validation  # noqa: E402
import quest_pin_expr as expr  # noqa: E402
import quest_pin_pins as pins  # noqa: E402
import quest_pin_info_flow as info_flow  # noqa: E402


NODES = [
    {"id": "a", "on_complete": "+a_done",
     "cond_0": "{=actor_has_item(x)}"},
    {"id": "phr_b", "on_init": "give_info(x)"},
    {"id": "c", "node_kind": "condition",
     "condition_expr": "{+a_done -b_done =functor(z)}"},
    {"id": "d", "node_kind": "action",
     "action_expr": "give_task(c) +a_done"},
    {"id": "e", "node_kind": "condition", "condition_expr": ""},
    {"id": "f", "node_kind": "weird"},
    {"id": "g", "bound_object_id": "obj1"},
    {"id": "i", "cond_0": "{+a_done +b_done =actor_has_item(x)}"},
]

EDGES = [
    {"from": "a", "to": "i"},
    {"from": "a", "to": "c"},
    {"from": "c", "to": "i"},
    {"from": "d", "to": "i"},
    {"from": "a", "to": "d", "label": "give_task"},
    {"from": "a", "to": "b", "from_pin": "in", "to_pin": "out"},
    {"from": "a", "to": "b", "from_pin": "event_out",
     "to_pin": "event_in", "pin_type": "condition"},
    {"from": "a", "to": "b"},
    {"from": "a", "to": "b", "label": "story_flow"},
    {"from": "a", "to": "b", "from_pin": "bogus"},
    {"from": "c", "to": "d"},
    {"from": "d", "to": "c"},
    {"from": "a", "to": "a"},
]


class TestQuestPinSchemaSplitFacade(unittest.TestCase):
    def test_historical_names_are_owned_by_focused_modules(self):
        pairs = [
            (facade.PIN_SCHEMA_VERSION, tables.PIN_SCHEMA_VERSION),
            (facade.PIN_TYPES, tables.PIN_TYPES),
            (facade.PIN_DEFS, tables.PIN_DEFS),
            (facade._LEGACY_PINS, tables._LEGACY_PINS),
            (facade._LABEL_PIN_TYPE, tables._LABEL_PIN_TYPE),
            (facade.NODE_KINDS, tables.NODE_KINDS),
            (facade.KIND_NODE_KINDS, tables.KIND_NODE_KINDS),
            (facade.schema_document, tables.schema_document),
            (facade._COND_TOKEN, expr._COND_TOKEN),
            (facade._ACTION_TOKEN, expr._ACTION_TOKEN),
            (facade.normalize_condition_expr,
             expr.normalize_condition_expr),
            (facade.normalize_action_expr, expr.normalize_action_expr),
            (facade.condition_groups, expr.condition_groups),
            (facade.action_tokens, expr.action_tokens),
            (facade.node_kind, pins.node_kind),
            (facade.is_kind_node, pins.is_kind_node),
            (facade.pins_for_node, pins.pins_for_node),
            (facade.pin_type_of, pins.pin_type_of),
            (facade.pins_compatible, pins.pins_compatible),
            (facade.migrate_edge, migration.migrate_edge),
            (facade.migrate_graph, migration.migrate_graph),
            (facade.validate_pin_edges, validation.validate_pin_edges),
            (facade.edge_pin_type, validation.edge_pin_type),
            (facade._token_present,
             kind_validation._token_present),
            (facade.desired_kind_compiles,
             kind_validation.desired_kind_compiles),
            (facade.validate_node_kinds,
             kind_validation.validate_node_kinds),
            (facade._INFO_PRODUCER, info_flow._INFO_PRODUCER),
            (facade._INFO_GROUP, info_flow._INFO_GROUP),
            (facade._INFO_IN_GROUP, info_flow._INFO_IN_GROUP),
            (facade.info_portion_flow, info_flow.info_portion_flow),
            (facade.copy, copy),
            (facade.re, re),
        ]
        for got, expected in pairs:
            self.assertIs(got, expected)

    def test_facade_is_a_pure_re_export_shell(self):
        src = (BACKEND / "quest_pin_schema.py").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"^def ", src, re.M),
                        "facade must not define functions")
        self.assertIsNone(re.search(r"^class ", src, re.M),
                        "facade must not define classes")
        self.assertLess(len(src.splitlines()), 300)
        # Implementation and data tables must live in the owners.
        for forbidden in ("def migrate_graph", "def pins_for_node",
                         "PIN_TYPES: Dict", "NODE_KINDS: Dict",
                         "_COND_TOKEN = re"):
            self.assertNotIn(forbidden, src)
        # New modules stay within the ~450-line new-file cap.
        for name in (
            "quest_pin_tables.py",
            "quest_pin_expr.py",
            "quest_pin_pins.py",
            "quest_pin_migration.py",
            "quest_pin_validation.py",
            "quest_pin_kind_validation.py",
            "quest_pin_info_flow.py",
        ):
            self.assertLessEqual(
                len((BACKEND / name).read_text(encoding="utf-8")
                    .splitlines()), 450, name)

    def test_facade_delegates_equivalently(self):
        payload = {"nodes": NODES, "edges": EDGES,
                   "pin_schema_version": 1}
        self.assertEqual(facade.migrate_graph(payload),
                         migration.migrate_graph(payload))
        for edge in EDGES:
            self.assertEqual(facade.migrate_edge(edge),
                             migration.migrate_edge(edge))
        for node in NODES:
            self.assertEqual(facade.node_kind(node), pins.node_kind(node))
            self.assertEqual(facade.is_kind_node(node),
                             pins.is_kind_node(node))
            self.assertEqual(facade.pins_for_node(node),
                             pins.pins_for_node(node))
            self.assertEqual(
                facade.normalize_condition_expr(node.get("condition_expr")),
                expr.normalize_condition_expr(
                    node.get("condition_expr")))
            self.assertEqual(
                facade.normalize_action_expr(node.get("action_expr")),
                expr.normalize_action_expr(node.get("action_expr")))
        self.assertEqual(facade.validate_pin_edges(NODES, EDGES),
                         validation.validate_pin_edges(NODES, EDGES))
        self.assertEqual(facade.validate_node_kinds(NODES, EDGES),
                         kind_validation.validate_node_kinds(NODES, EDGES))
        self.assertEqual(facade.desired_kind_compiles(NODES, EDGES),
                         kind_validation.desired_kind_compiles(NODES, EDGES))
        self.assertEqual(facade.info_portion_flow(NODES),
                         info_flow.info_portion_flow(NODES))
        self.assertEqual(facade.schema_document(),
                         tables.schema_document())
        self.assertEqual(facade.edge_pin_type(EDGES[0]),
                         validation.edge_pin_type(EDGES[0]))

    def test_facade_migration_and_schema_are_isolated(self):
        # Legacy edge migration keeps the historical notes/report.
        edge, notes = facade.migrate_edge(
            {"from": "a", "to": "b", "from_pin": "in", "to_pin": "out"})
        self.assertEqual(edge["from_pin"], "event_in")
        self.assertEqual(edge["to_pin"], "event_out")
        self.assertEqual(edge["pin_type"], "event")
        self.assertNotIn("migrated_from", edge)
        self.assertEqual(len(notes), 2)  # 'in' and 'out' both rewritten

        untyped, untyped_notes = facade.migrate_edge({"from": "a", "to": "b"})
        self.assertEqual(untyped["from_pin"], "event_out")
        self.assertEqual(untyped["to_pin"], "event_in")
        self.assertEqual(untyped["pin_type"], "event")
        self.assertEqual(untyped["migrated_from"], "legacy_untyped")
        self.assertEqual(len(untyped_notes), 1)

        # schema_document deep-copies the live tables.
        doc = facade.schema_document()
        doc["types"]["event"]["label"] = "MUTATED"
        doc["pins"][0]["label"] = "MUTATED"
        self.assertEqual(facade.PIN_TYPES["event"]["label"], "Event")
        self.assertEqual(facade.PIN_DEFS["event_in"][2], "Wait info")

        # Malformed input: facade and owner raise the same type/message.
        bad_edges = [3]
        with self.assertRaises(AttributeError) as facade_ctx:
            facade.validate_pin_edges(NODES, bad_edges)
        with self.assertRaises(AttributeError) as owner_ctx:
            validation.validate_pin_edges(NODES, bad_edges)
        self.assertEqual(type(facade_ctx.exception),
                         type(owner_ctx.exception))
        self.assertEqual(str(facade_ctx.exception),
                         str(owner_ctx.exception))


if __name__ == "__main__":
    unittest.main()
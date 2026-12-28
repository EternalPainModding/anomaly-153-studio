#!/usr/bin/env python3
"""
R1 regression: malformed quest-validation payloads must not crash the
validator or produce a false OK.

Two real defects were fixed here:

1. A scalar/string in an optional enrichment field (``placed_objects``,
   ``spawn_refs``, ``external_info_producers``, ``refs_complete_kinds``)
   reached code that iterated it, raising ``TypeError`` -> HTTP 500 on
   ``POST /api/quests/validate_graph``.
2. A string ``placed_objects`` was iterated character by character, so
   single-character ids could "resolve" a bound object and the validator
   reported ``ok=True`` for a graph with a dangling reference.

The public route now rejects non-array enrichment fields with 400
``INVALID_VALIDATION_PAYLOAD``; the pure validator treats malformed
fields as empty so internal callers can never 500 either.
"""
from __future__ import annotations

import json
import pathlib
import sys
import unittest
from unittest import mock

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(REPO))

import quest_validation_service as qv  # noqa: E402
import routes.quest_dialog as quest_dialog  # noqa: E402
import server  # noqa: E402


def call_route(body: dict) -> tuple[int, dict]:
    raw = json.dumps(body).encode("utf-8")
    status, _ctype, payload = server.dispatch_inprocess_request(
        "POST", "/api/quests/validate_graph", raw)
    try:
        data = json.loads(payload.decode("utf-8"))
    except Exception:
        data = {}
    return status, data


# JSON scalars/containers that are NOT arrays.  None is deliberately
# allowed by both layers (it means "not supplied").
NON_ARRAY = (True, False, 0, 1, -1, 1.5, "", "nonsense", {"id": "n"})


class TestMalformedEnrichmentFields(unittest.TestCase):
    def test_core_never_raises_on_malformed_enrichment_fields(self):
        for field in ("placed_objects", "spawn_refs",
                      "external_info_producers", "refs_complete_kinds"):
            for bad in NON_ARRAY:
                with self.subTest(field=field, value=bad):
                    result = qv.validate_quest_or_dialog_graph(
                        {"nodes": [], "edges": [], field: bad},
                        log_result=False)
                    self.assertIn("ok", result)
                    self.assertIsInstance(result["ok"], bool)
                    self.assertIsInstance(result["issues"], list)

    def test_string_placed_objects_cannot_falsely_resolve_ids(self):
        # Regression: iterating the string "nonsense" produced the
        # single-character id "n", which resolved a bound object and
        # returned ok=True for a dangling reference.
        result = qv.validate_quest_or_dialog_graph(
            {"nodes": [{"id": "a", "bound_object_id": "n"}],
             "edges": [], "placed_objects": "nonsense"},
            log_result=False)
        self.assertFalse(result["ok"])
        self.assertIn("MISSING_BOUND_REFERENCE",
                      [i["code"] for i in result["issues"]])
        self.assertFalse(result["references"][0]["resolved"])

    def test_bool_placed_objects_reports_dangling_reference(self):
        result = qv.validate_quest_or_dialog_graph(
            {"nodes": [{"id": "a", "bound_object_id": "n"}],
             "edges": [], "placed_objects": True},
            log_result=False)
        self.assertFalse(result["ok"])
        self.assertIn("MISSING_BOUND_REFERENCE",
                      [i["code"] for i in result["issues"]])

    def test_valid_lists_still_resolve_and_declare_external_infos(self):
        ok = qv.validate_quest_or_dialog_graph({
            "nodes": [{"id": "a", "bound_object_id": "obj_1"}],
            "edges": [],
            "placed_objects": [{"id": "obj_1"}],
        }, log_result=False)
        self.assertTrue(ok["ok"])
        self.assertTrue(ok["references"][0]["resolved"])

        external = qv.validate_quest_or_dialog_graph({
            "nodes": [{"id": "a", "cond_0": "{+quest_done}"}],
            "edges": [],
            "external_info_producers": ["quest_done"],
        }, log_result=False)
        codes = [i["code"] for i in external["issues"]]
        self.assertNotIn("INFO_WITHOUT_PRODUCER", codes)
        self.assertIn("INFO_EXTERNAL_PRODUCER", codes)

        complete = qv.validate_quest_or_dialog_graph({
            "nodes": [{"id": "a",
                       "target_functor": "talking_to_actor(npc_x)"}],
            "edges": [],
            "refs_complete_kinds": ["npc"],
        }, log_result=False)
        self.assertFalse(complete["ok"])
        self.assertIn("MISSING_REFERENCE",
                      [i["code"] for i in complete["issues"]])


class TestGraphStructureIsNotSilentlyEmpty(unittest.TestCase):
    def test_missing_keys_are_rejected_not_false_ok(self):
        for body in ({}, {"nodes": []}, {"edges": []}):
            with self.subTest(body=body):
                result = qv.validate_quest_or_dialog_graph(
                    body, log_result=False)
                self.assertFalse(result["ok"], msg=result)
                self.assertIn("INVALID_GRAPH_STRUCTURE",
                              [i["code"] for i in result["issues"]])

    def test_non_object_entries_are_rejected(self):
        cases = (
            ({"nodes": [None], "edges": []}, "INVALID_NODE_ENTRY"),
            ({"nodes": [], "edges": [None]}, "INVALID_EDGE_ENTRY"),
            ({"nodes": "not-a-list", "edges": []},
             "INVALID_GRAPH_STRUCTURE"),
            ({"nodes": [], "edges": {}}, "INVALID_GRAPH_STRUCTURE"),
        )
        for body, code in cases:
            with self.subTest(body=body):
                result = qv.validate_quest_or_dialog_graph(
                    body, log_result=False)
                self.assertFalse(result["ok"], msg=result)
                self.assertIn(code, [i["code"] for i in result["issues"]])


class TestRouteRejectsNonArrayGraphFields(unittest.TestCase):
    def test_non_array_nodes_or_edges_return_400(self):
        for field in ("nodes", "edges"):
            for bad in ("x", {}, 5):
                with self.subTest(field=field, value=bad):
                    status, data = call_route(
                        {"id": "g", "nodes": [], "edges": [], field: bad})
                    self.assertEqual(status, 400)
                    self.assertEqual(
                        data["code"], "INVALID_VALIDATION_PAYLOAD")
                    self.assertIn(field, data["error"])

    def test_non_object_entries_surface_as_invalid_graph(self):
        # The route accepts arrays (the schema is arrays), but entries
        # that are not objects must not be silently dropped into a
        # valid empty graph.
        with mock.patch.object(
                quest_dialog.spawn_data_service,
                "enrich_validation_payload",
                side_effect=lambda body: body):
            status, data = call_route({"id": "g", "nodes": [None], "edges": []})
        self.assertEqual(status, 200)
        self.assertFalse(data["ok"])
        self.assertIn("INVALID_NODE_ENTRY",
                      [i["code"] for i in data["issues"]])


class TestRouteRejectsMalformedEnrichment(unittest.TestCase):
    def test_malformed_enrichment_returns_400(self):
        for field in ("placed_objects", "spawn_refs",
                      "external_info_producers", "refs_complete_kinds"):
            for bad in NON_ARRAY:
                with self.subTest(field=field, value=bad):
                    status, data = call_route(
                        {"nodes": [], "edges": [], field: bad})
                    self.assertEqual(status, 400)
                    self.assertFalse(data["ok"])
                    self.assertEqual(
                        data["code"], "INVALID_VALIDATION_PAYLOAD")
                    self.assertIn(field, data["error"])

    def test_valid_arrays_are_accepted(self):
        # Patch the registry lookup so the test is hermetic (no local
        # Anomaly install / all.spawn parse required).
        with mock.patch.object(
                quest_dialog.spawn_data_service,
                "enrich_validation_payload",
                side_effect=lambda body: body):
            status, data = call_route({
                "nodes": [{"id": "a", "bound_object_id": "obj_1"}],
                "edges": [],
                "placed_objects": [{"id": "obj_1"}],
            })
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertTrue(data["references"][0]["resolved"])


if __name__ == "__main__":
    unittest.main()
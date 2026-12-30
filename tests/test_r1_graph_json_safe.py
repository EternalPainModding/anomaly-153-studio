#!/usr/bin/env python3
"""R1 regression: quest graph payloads must be JSON-safe before persistence.

Post /api/quests/graph used to raise OverflowError (HTTP 500 instead of a
structured 400) when a JSON integer too large for a double appeared in a
node position, and it could persist NaN/Infinity literals into the project
autosave -- invalid JSON for strict parsers (browsers/Node) while the HTTP
call still returned ok=True.  Graph entries must be rejected with
INVALID_GRAPH and must not touch the autosave.

The fix reuses the autosave JSON-number guard recursively (huge ints and
non-finite floats anywhere in the entry) and keeps a bool/non-number
position check so the previous per-position validation is preserved.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

from studio_autosave_testkit import patch_shared_autosave_globals  # noqa: E402
import graph_persistence as gp  # noqa: E402
import server  # noqa: E402


def _reject_constant(value: str):
    # json.loads accepts NaN/Infinity by default; strict parsers do not.
    raise AssertionError(f"non-standard JSON constant in autosave: {value}")


def _stored_entry(x=0.0, y=0.0, extra=None):
    node = {"id": "phr_0", "node_kind": "quest", "x": x, "y": y}
    if extra is not None:
        node.update(extra)
    return {
        "schema_version": gp.GRAPH_SCHEMA_VERSION,
        "kind": "quest",
        "graph_id": "g1",
        "label": "",
        "layout_mode": "serpentine",
        "selected_id": None,
        "nodes": [node, {"id": "phr_1", "node_kind": "quest", "x": 0, "y": 0}],
        "edges": [{"from": "phr_0", "to": "phr_1"}],
    }


class TestGraphJsonSafeRegression(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        root = Path(self._tmp.name)

        def patch_mod(mod, name, value):
            old = getattr(mod, name)
            setattr(mod, name, value)
            self.addCleanup(setattr, mod, name, old)

        patch_shared_autosave_globals(patch_mod, root, project="default")

    def _post(self, entry):
        body = {"kind": "quest", "graph_id": "g1", **entry}
        status, _ctype, payload = server.dispatch_inprocess_request(
            "POST", "/api/quests/graph", json.dumps(body).encode("utf-8"))
        return status, json.loads(payload)

    def _state_file(self):
        return (Path(self._tmp.name) / "projects" / "default"
                / "autosave" / "state_latest.json")

    def _assert_strict_json(self, raw):
        # Raises if the autosave contains NaN/Infinity/-Infinity literals.
        json.loads(raw, parse_constant=_reject_constant)

    def test_huge_int_in_position_is_400_not_500(self):
        for axis in ("x", "y"):
            with self.subTest(axis=axis):
                node = {"id": "phr_0", "node_kind": "quest", "x": 0, "y": 0}
                node[axis] = 10 ** 400
                status, data = self._post(
                    {"nodes": [node,
                               {"id": "phr_1", "node_kind": "quest",
                                "x": 0, "y": 0}],
                     "edges": [{"from": "phr_0", "to": "phr_1"}]})
                self.assertEqual(status, 400, (axis, data))
                self.assertEqual(data.get("code"), "INVALID_GRAPH")
                self.assertTrue(
                    any(f"$.nodes[0].{axis}" in p
                        for p in data.get("problems", [])))
        self.assertFalse(self._state_file().exists())

    def test_huge_int_in_extra_field_rejected(self):
        status, data = self._post(
            {"nodes": [
                {"id": "phr_0", "node_kind": "quest", "x": 0, "y": 0,
                 "meta": {"n": 10 ** 400}},
                {"id": "phr_1", "node_kind": "quest", "x": 0, "y": 0},
            ], "edges": [{"from": "phr_0", "to": "phr_1"}]})
        self.assertEqual(status, 400)
        self.assertEqual(data.get("code"), "INVALID_GRAPH")
        self.assertTrue(any("$.nodes[0].meta.n" in p
                            for p in data.get("problems", [])))

    def test_nan_in_extra_field_not_persisted(self):
        ok_status, ok_data = self._post(
            {"nodes": [
                {"id": "phr_0", "node_kind": "quest", "x": 0, "y": 0},
                {"id": "phr_1", "node_kind": "quest", "x": 0, "y": 0},
            ], "edges": [{"from": "phr_0", "to": "phr_1"}]})
        self.assertEqual(ok_status, 200, ok_data)
        self.assertTrue(ok_data.get("ok"))
        before = self._state_file().read_text(encoding="utf-8")
        self._assert_strict_json(before)

        status, data = self._post(
            {"nodes": [
                {"id": "phr_0", "node_kind": "quest", "x": 0, "y": 0,
                 "note": {"v": float("nan")}},
                {"id": "phr_1", "node_kind": "quest", "x": 0, "y": 0},
            ], "edges": [{"from": "phr_0", "to": "phr_1"}]})
        self.assertEqual(status, 400)
        self.assertEqual(data.get("code"), "INVALID_GRAPH")
        after = self._state_file().read_text(encoding="utf-8")
        self.assertEqual(before, after,
                         "rejected graph write must not touch the autosave")
        self.assertNotIn("NaN", after)
        self.assertNotIn("Infinity", after)
        self._assert_strict_json(after)

    def test_nan_in_position_rejected(self):
        for axis in ("x", "y"):
            with self.subTest(axis=axis):
                node = {"id": "phr_0", "node_kind": "quest",
                        "x": 0, "y": 0}
                node[axis] = float("nan")
                status, data = self._post(
                    {"nodes": [node, {"id": "phr_1", "node_kind": "quest",
                                      "x": 0, "y": 0}],
                     "edges": [{"from": "phr_0", "to": "phr_1"}]})
                self.assertEqual(status, 400)
                self.assertEqual(data.get("code"), "INVALID_GRAPH")

    def test_finite_large_integer_position_still_accepted(self):
        # 10**18 is finite/representable; validation must not over-reject.
        status, data = self._post(
            {"nodes": [
                {"id": "phr_0", "node_kind": "quest",
                 "x": 10 ** 18, "y": 0},
                {"id": "phr_1", "node_kind": "quest", "x": 0, "y": 0},
            ], "edges": [{"from": "phr_0", "to": "phr_1"}]})
        self.assertEqual(status, 200, data)
        self.assertTrue(data.get("ok"))
        self._assert_strict_json(self._state_file().read_text(encoding="utf-8"))

    def test_bool_or_string_position_rejected(self):
        for bad in (True, False, "1", "0.0"):
            with self.subTest(position=bad):
                status, data = self._post(
                    {"nodes": [
                        {"id": "phr_0", "node_kind": "quest",
                         "x": bad, "y": 0},
                        {"id": "phr_1", "node_kind": "quest", "x": 0, "y": 0},
                    ], "edges": [{"from": "phr_0", "to": "phr_1"}]})
                self.assertEqual(status, 400)
                self.assertEqual(data.get("code"), "INVALID_GRAPH")

    def test_validate_graph_entry_direct(self):
        self.assertEqual(gp.validate_graph_entry(_stored_entry()), [])
        self.assertTrue(gp.validate_graph_entry(_stored_entry(x=10 ** 400)))
        self.assertTrue(
            gp.validate_graph_entry(_stored_entry(extra={"m": float("nan")})))
        self.assertTrue(gp.validate_graph_entry(_stored_entry(x=True)))
        self.assertTrue(gp.validate_graph_entry(_stored_entry(x="1")))


if __name__ == "__main__":
    unittest.main()
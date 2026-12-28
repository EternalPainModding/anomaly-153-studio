#!/usr/bin/env python3
"""Regression tests for malformed /api/map/generate_smart_terrain payloads.

Bug: generate_smart_terrain_and_waypoints() coerced user JSON with raw
int()/float() calls.  A non-numeric number, a wrong-typed list, or a
malformed waypoint made the service raise ValueError/TypeError, which the
HTTP layer turned into a 500 (BACKEND_POST_ERROR) instead of a structured
400 with an actionable problem list.  The tests below fail on the old code
(the exception escapes) and pass once payload validation returns a
structured error before any files are written.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

import server  # noqa: E402
import smart_terrain_waypoint_service as smart  # noqa: E402


class SmartTerrainPayloadValidationTests(unittest.TestCase):
    def _call(self, payload):
        return smart.generate_smart_terrain_and_waypoints(
            {
                "level_name": "l01_escape",
                "smart_name": "validation_smoke",
                "write_files": False,
                **payload,
            }
        )

    def assert_invalid_payload(self, result, *needles):
        self.assertIsInstance(result, dict)
        self.assertFalse(result.get("ok"), f"expected rejection, got: {result}")
        self.assertEqual(result.get("code"), "INVALID_PAYLOAD")
        self.assertEqual(result.get("http_status"), 400)
        problems = result.get("problems", [])
        self.assertTrue(problems, "expected a problem list")
        joined = " ".join(str(p) for p in problems)
        for needle in needles:
            self.assertIn(needle, joined)

    def test_non_numeric_max_population_returns_structured_400(self):
        self.assert_invalid_payload(self._call({"max_population": "abc"}), "max_population")

    def test_non_numeric_squad_id_returns_structured_400(self):
        for bad in (None, {}, [], "not-a-number", 2.5):
            with self.subTest(squad_id=bad):
                self.assert_invalid_payload(
                    self._call({"squad_id": bad}), "squad_id")

    def test_non_numeric_respawn_and_arrival_values_rejected(self):
        for key, bad in (("respawn_idle", "many"), ("arrive_dist", []),
                         ("respawn_idle", None)):
            with self.subTest(key=key, bad=bad):
                self.assert_invalid_payload(
                    self._call({key: bad}), key)

    def test_malformed_respawn_params_dict_rejected(self):
        for bad in ({"spawn_num": "abc"}, {"respawn_idle": None}):
            with self.subTest(respawn_params=bad):
                result = self._call({"respawn_params": bad})
                self.assert_invalid_payload(result, "respawn_params")

    def test_malformed_center_pos_rejected(self):
        for bad in ("not-a-list", [0, 0], [0, "x", 0],
                    [0, 0, float("inf")], {"x": 0, "y": 0, "z": 0}):
            with self.subTest(center_pos=bad):
                self.assert_invalid_payload(
                    self._call({"center_pos": bad}), "center_pos")

    def test_malformed_waypoint_points_rejected(self):
        chains = (
            [{"role": "patrol_walk", "points": "not-a-list"}],
            [{"role": "patrol_walk", "points": [[0, 0]]}],
            [{"role": "patrol_walk", "points": [["x", 0, 0]]}],
            [{"role": "patrol_walk", "points": [{"position": [0, "x", 0]}]}],
            [{"role": "patrol_walk",
              "points": [{"position": [0, 0, 0], "flags": "abc"}]}],
            [{"role": "patrol_walk",
              "points": [{"position": [0, 0, 0], "flags": None}]}],
        )
        for bad_chains in chains:
            with self.subTest(waypoint_chains=bad_chains):
                result = self._call({"waypoint_chains": bad_chains})
                self.assert_invalid_payload(result, "waypoint_chains")

    def test_valid_payload_still_generates(self):
        result = self._call({
            "max_population": 3,
            "squad_id": 55,
            "center_pos": [0, 0, 0],
            "waypoint_chains": [
                {"role": "patrol_walk",
                 "points": [[0, 0, 0], [5, 0, 5]]},
            ],
        })
        self.assertTrue(result.get("ok"), result)
        self.assertTrue(result.get("jobs"))
        self.assertEqual(len(result["waypoint_chains"][0]["points"]), 2)

    def _post(self, payload):
        raw = json.dumps(payload).encode("utf-8")
        return server.dispatch_inprocess_request(
            "POST", "/api/map/generate_smart_terrain", raw)

    def test_http_endpoint_returns_400_not_500_for_malformed_numbers(self):
        status, _ctype, raw = self._post({
            "level_name": "l01_escape",
            "smart_name": "http_validation_smoke",
            "write_files": False,
            "max_population": "abc",
        })
        data = json.loads(raw)
        self.assertEqual(status, 400, data)
        self.assertEqual(data.get("code"), "INVALID_PAYLOAD")
        self.assertIn("max_population", " ".join(data.get("problems", [])))

    def test_http_endpoint_rejects_malformed_center_pos_with_400(self):
        status, _ctype, raw = self._post({
            "level_name": "l01_escape",
            "smart_name": "http_validation_smoke",
            "write_files": False,
            "center_pos": [0, 0, float("inf")],
        })
        data = json.loads(raw)
        self.assertEqual(status, 400, data)
        self.assertEqual(data.get("code"), "INVALID_PAYLOAD")

    def test_http_endpoint_happy_path_returns_200(self):
        status, _ctype, raw = self._post({
            "level_name": "l01_escape",
            "smart_name": "http_validation_smoke",
            "write_files": False,
            "center_pos": [0, 0, 0],
            "waypoint_chains": [
                {"role": "patrol_walk", "points": [[0, 0, 0], [5, 0, 5]]},
            ],
        })
        data = json.loads(raw)
        self.assertEqual(status, 200, data)
        self.assertTrue(data.get("ok"), data)


# --- R1 follow-up: malformed chain entries must never be silently ---
    # dropped or replaced with defaults.  The normaliser used to skip
    # non-object list items and scalar/other dict values, so a partially
    # malformed request still returned ok=True with a different bundle than
    # the caller asked for.
    def test_non_dict_entry_in_waypoint_chains_list_is_rejected(self):
        chains = [
            "not-an-object",
            {"role": "patrol_walk", "points": [[0, 0, 0], [1, 0, 1]]},
            42,
        ]
        self.assert_invalid_payload(
            self._call({"waypoint_chains": chains}),
            "waypoint_chains[0]",
            "waypoint_chains[2]",
        )

    def test_waypoint_chains_dict_with_non_container_value_is_rejected(self):
        for bad_value in (5, "junk", True):
            with self.subTest(value=bad_value):
                result = self._call(
                    {"waypoint_chains": {"patrol_walk": bad_value}})
                self.assert_invalid_payload(
                    result, "waypoint_chains", "patrol_walk")

    def test_respawn_params_must_be_string_or_object(self):
        for bad in ([], 7, True):
            with self.subTest(respawn_params=bad):
                result = self._call({"respawn_params": bad})
                self.assert_invalid_payload(result, "respawn_params")

    def test_valid_dict_chain_mapping_still_works(self):
        # Guard against over-rejection: the supported role -> points shape
        # must keep generating normally.
        result = self._call({
            "waypoint_chains": {
                "patrol_walk": [[0, 0, 0], [1, 0, 1]],
                "sniper_walk": {"points": [[2, 0, 2]], "role": "sniper_walk"},
            },
        })
        self.assertTrue(result.get("ok"), result)
        roles = {c["role"] for c in result["waypoint_chains"]}
        self.assertIn("patrol_walk", roles)
        self.assertIn("sniper_walk", roles)

    def test_waypoint_chain_missing_points_is_rejected(self):
        # A chain object without "points" (or an empty list) is malformed;
        # silently turning it into an empty chain would drop user intent.
        for chains in (
            [
                {"role": "patrol_walk", "points": [[0, 0, 0], [1, 0, 1]]},
                {"role": "sniper_walk"},
            ],
            {"patrol_walk": {"role": "patrol_walk"}},
            [{"role": "patrol_walk", "points": []}],
            {"patrol_walk": {"points": []}},
        ):
            with self.subTest(waypoint_chains=chains):
                self.assert_invalid_payload(
                    self._call({"waypoint_chains": chains}),
                    "waypoint_chains",
                )

    def test_malformed_top_level_chain_is_rejected(self):
        # Top-level chain keys are a supported input shape; a scalar/string,
        # None, or a dict without "points" must not silently become an
        # empty chain.
        for bad in ("junk", 7, True, None, {"role": "patrol_walk"}, []):
            with self.subTest(patrol_walk=bad):
                self.assert_invalid_payload(
                    self._call({"patrol_walk": bad}), "patrol_walk")

    def test_valid_top_level_chain_still_generates(self):
        result = self._call({
            "patrol_walk": [[0, 0, 0], [1, 0, 1]],
            "sniper_walk": {"points": [[2, 0, 2]], "role": "sniper_walk"},
        })
        self.assertTrue(result.get("ok"), result)
        roles = {c["role"] for c in result["waypoint_chains"]}
        self.assertIn("patrol_walk", roles)
        self.assertIn("sniper_walk", roles)


if __name__ == "__main__":
    unittest.main()

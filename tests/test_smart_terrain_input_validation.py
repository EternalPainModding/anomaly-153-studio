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
import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

import server  # noqa: E402
import smart_terrain_resolution as resolution  # noqa: E402
import smart_terrain_waypoint_service as smart  # noqa: E402


# Synthetic level used by the hermetic fixtures below.  The AABB covers
# the service default center (-145, -12, -110) and the coordinates used
# by the payload cases; CI has no mounted Anomaly install, so the tests
# must not depend on an untracked gamedata/levels/<level>/level.ai.
_LEVEL_MIN = (-200.0, -200.0, -200.0)
_LEVEL_MAX = (200.0, 200.0, 200.0)
_LEVEL_CELL = 1.0
_LEVEL_FACTOR_Y = 400.0
# Vertices (x, y, z): (0, 5, 0) and (5, 5, 5).
_LEVEL_NODES = [(0.0, 5.0, 0.0), (5.0, 5.0, 5.0)]


def _make_level_ai(nodes=_LEVEL_NODES, version=13, rec_size=25):
    min_x, min_y, min_z = _LEVEL_MIN
    max_x, max_y, max_z = _LEVEL_MAX
    row_length = int((max_z - min_z) / _LEVEL_CELL + 1.5001)
    header = struct.pack(
        "<IIffffffff", version, len(nodes), _LEVEL_CELL, _LEVEL_FACTOR_Y,
        min_x, min_y, min_z, max_x, max_y, max_z,
    ).ljust(56, b"\x00")
    body = b""
    for x, y, z in nodes:
        rec = bytearray(rec_size)
        x_idx = int(round(x - min_x))
        z_idx = int(round(z - min_z))
        packed_xz = x_idx * row_length + z_idx
        packed_y = int(round((y - min_y) / _LEVEL_FACTOR_Y * 65535))
        if rec_size == 25:
            struct.pack_into("<I", rec, 19, packed_xz)
            struct.pack_into("<H", rec, 23, packed_y)
        else:
            off = rec_size - 5
            rec[off:off + 3] = packed_xz.to_bytes(3, "little")
            struct.pack_into("<H", rec, off + 3, packed_y)
        body += bytes(rec)
    return header + body


_GRAPH_ONLY_VERTICES = {
    "l01_escape": [
        {"gvid": 100, "level": "l01_escape", "lvid": 0,
         "local_pos": [2.0, 5.0, 3.0]},
        {"gvid": 101, "level": "l01_escape", "lvid": 1,
         "local_pos": [8.0, 5.0, 8.0]},
    ]
}


class _CacheSwapTestCase(unittest.TestCase):
    """Installs synthetic level data through the resolver caches/loader."""

    def _swap_caches(self, gvid_cache, level_ai_bytes=None,
                    level_name="l01_escape"):
        self._old_ai = resolution._LEVEL_AI_CACHE
        self._old_gvid = resolution._GVID_CACHE
        self._old_load_ai = resolution._load_level_ai_bytes
        resolution._LEVEL_AI_CACHE = {}
        resolution._GVID_CACHE = gvid_cache
        if level_ai_bytes is None:
            # Simulate an unmounted level: no level.ai on disk either, so
            # the real local install cannot leak into the result.
            resolution._load_level_ai_bytes = lambda name: None
        else:
            resolution._load_level_ai_bytes = (
                lambda name: level_ai_bytes if name == level_name else None)
        self.addCleanup(self._restore_caches)

    def _restore_caches(self):
        resolution._LEVEL_AI_CACHE = self._old_ai
        resolution._GVID_CACHE = self._old_gvid
        resolution._load_level_ai_bytes = self._old_load_ai


class SmartTerrainPayloadValidationTests(_CacheSwapTestCase):
    def setUp(self):
        # Hermetic fixture: valid synthetic level.ai + graph so the
        # generation paths do not depend on a local Anomaly install.
        self._swap_caches(_GRAPH_ONLY_VERTICES, _make_level_ai())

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

    def test_non_string_chain_name_is_rejected_with_structured_400(self):
        # A numeric/bool/dict chain "name" used to reach
        # _normalize_chains() and raise AttributeError ('int' object has no
        # attribute 'startswith') -> HTTP 500.  It must be a structured
        # 400 instead.
        for bad_name in (123, 0, True, {"bad": "name"}, ["wp"]):
            with self.subTest(name=bad_name):
                chains = [
                    {"role": "patrol_walk", "name": bad_name,
                     "points": [[0, 0, 0], [5, 0, 5]]},
                ]
                result = self._call({"waypoint_chains": chains})
                self.assert_invalid_payload(result, "name")

    def test_non_string_chain_role_is_rejected_with_structured_400(self):
        # Previously a non-empty dict role was accepted and stringified by
        # _safe_ltx_name() with no complaint; a numeric role silently
        # renamed the chain.  Both are malformed and must be rejected.
        for bad_role in (123, {"bad": "role"}, ["patrol_walk"]):
            with self.subTest(role=bad_role):
                chains = [
                    {"role": bad_role, "points": [[0, 0, 0], [5, 0, 5]]},
                ]
                result = self._call({"waypoint_chains": chains})
                self.assert_invalid_payload(result, "role")

    def test_non_string_name_in_dict_chain_mapping_is_rejected(self):
        chains = {"patrol_walk": {
            "name": 7, "points": [[0, 0, 0], [1, 0, 1]]}}
        self.assert_invalid_payload(
            self._call({"waypoint_chains": chains}), "name")

    def test_non_string_name_in_dict_role_value_is_rejected(self):
        chains = {"patrol_walk": {
            "role": 3, "points": [[0, 0, 0], [1, 0, 1]]}}
        self.assert_invalid_payload(
            self._call({"waypoint_chains": chains}), "role")

    def test_valid_string_chain_names_still_generate(self):
        # A string name that already carries the smart-name prefix passes
        # through untouched (the existing prefix rule for other names is
        # intentionally preserved).
        result = self._call({"waypoint_chains": [
            {"role": "patrol_walk", "name": "validation_smoke_custom",
             "points": [[0, 0, 0], [5, 0, 5]]},
        ]})
        self.assertTrue(result.get("ok"), result)
        self.assertEqual(result["waypoint_chains"][0]["name"],
                         "validation_smoke_custom")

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

    def test_http_endpoint_returns_400_not_500_for_non_string_chain_name(self):
        # Regression: numeric chain name crashed _normalize_chains() with
        # AttributeError ('int' object has no attribute 'startswith'),
        # which the HTTP layer turned into a 500.  It must be a structured
        # 400 with an actionable problem.
        status, _ctype, raw = self._post({
            "level_name": "l01_escape",
            "smart_name": "http_validation_smoke",
            "write_files": False,
            "waypoint_chains": [
                {"role": "patrol_walk", "name": 123,
                 "points": [[0, 0, 0], [5, 0, 5]]},
            ],
        })
        data = json.loads(raw)
        self.assertEqual(status, 400, data)
        self.assertEqual(data.get("code"), "INVALID_PAYLOAD")
        self.assertIn("name", " ".join(data.get("problems", [])))

    def test_http_endpoint_returns_400_not_500_for_non_string_chain_role(self):
        status, _ctype, raw = self._post({
            "level_name": "l01_escape",
            "smart_name": "http_validation_smoke",
            "write_files": False,
            "waypoint_chains": [
                {"role": {"bad": "role"},
                 "points": [[0, 0, 0], [5, 0, 5]]},
            ],
        })
        data = json.loads(raw)
        self.assertEqual(status, 400, data)
        self.assertEqual(data.get("code"), "INVALID_PAYLOAD")
        self.assertIn("role", " ".join(data.get("problems", [])))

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


class NormalizerHardeningTests(unittest.TestCase):
    def test_normalizer_total_on_non_string_chain_name(self):
        # Defense in depth: direct callers of the normaliser (bypassing the
        # API validator) must not raise AttributeError on a non-string name.
        from smart_terrain_chains import _normalize_chains

        chains = _normalize_chains(
            {"waypoint_chains": [{"role": "patrol_walk", "name": 123,
                                 "points": [[0, 0, 0], [1, 0, 1]]}]},
            "smoke", [0, 0, 0],
        )
        self.assertIsInstance(chains[0]["name"], str)
        self.assertEqual(chains[0]["name"], "smoke_patrol_walk")


class SmartTerrainMissingLevelTests(_CacheSwapTestCase):
    def test_missing_level_ai_with_graph_vertices_is_rejected(self):
        # Regression guard: a graph without level.ai must not silently
        # emit LVID 0; it stays a structured 400.
        self._swap_caches(_GRAPH_ONLY_VERTICES)
        result = smart.generate_smart_terrain_and_waypoints({
            "level_name": "l01_escape",
            "smart_name": "missing_level_smoke",
            "write_files": False,
            "center_pos": [1.0, 1.0, 1.0],
            "waypoint_chains": [
                {"role": "patrol_walk",
                 "points": [[1.0, 1.0, 1.0], [2.0, 1.0, 2.0]]},
            ],
        })
        self.assertFalse(result.get("ok"), result)
        self.assertEqual(result.get("code"), "INVALID_PAYLOAD")
        joined = " ".join(str(p) for p in result.get("problems", []))
        self.assertIn("cannot resolve LVID", joined)


class SmartTerrainWriteTargetOrderingTests(_CacheSwapTestCase):
    def test_disallowed_output_dir_rejected_before_level_lookup(self):
        # Regression for the clean-checkout CI failure: /etc/evil must be
        # rejected by the write allowlist even though l01_escape has a
        # graph but no level.ai (which would otherwise be a 400 first).
        self._swap_caches(_GRAPH_ONLY_VERTICES)
        result = smart.generate_smart_terrain_and_waypoints(
            {"output_dir": "/etc/evil", "write_files": True})
        self.assertFalse(result.get("ok"), result)
        self.assertEqual(result.get("code"), "WRITE_TARGET_REJECTED")
        self.assertEqual(result.get("written_files"), [])


if __name__ == "__main__":
    unittest.main()

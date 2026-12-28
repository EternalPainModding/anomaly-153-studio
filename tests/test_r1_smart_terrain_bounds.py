#!/usr/bin/env python3
"""R1: out-of-bounds smart-terrain positions must be rejected, not snapped.

Bug: generate_smart_terrain_and_waypoints() resolved every position with
resolve_lvid_and_gvid(), which always picks the nearest AI/GVID vertex and
never checks that the requested point is actually inside the level.  A
position far outside the level (e.g. 1e9) was silently snapped to some
vertex and the bundle was reported ok=True, so the caller got a smart
terrain placed at the wrong coordinates with no warning.

The tests below use a small synthetic level (0..10 grid) so the check is
hermetic and does not depend on a mounted Anomaly install.  They fail on
the current code (HTTP 200 / ok=True with a snapped LVID) and pass once
positions outside the level bounds are rejected with a structured 400
before any resolution or write happens.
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
import smart_terrain_waypoint_service as smart  # noqa: E402

# Synthetic level: 10x10x10, cell 1.0, two nodes (row, col, packed_y).
# Node 0 -> (2, ~5.0, 3); node 1 -> (8, ~5.0, 8).  The AI AABB is
# 0..10, so anything beyond 10 in any axis is out of bounds.
NODES = [(2, 3, 0x8000), (8, 8, 0x4000)]


def _make_level_ai(rec_size: int = 25, version: int = 13) -> bytes:
    header = struct.pack(
        "<IIffffffff", version, len(NODES), 1.0, 10.0,
        0.0, 0.0, 0.0, 10.0, 10.0, 10.0,
    ).ljust(56, b"\x00")
    body = b""
    for row, col, packed_y in NODES:
        rec = bytearray(rec_size)
        packed_xz = row * 11 + col
        if rec_size == 25:
            struct.pack_into("<I", rec, 19, packed_xz)
            struct.pack_into("<H", rec, 23, packed_y)
        else:
            off = rec_size - 5
            rec[off:off + 3] = packed_xz.to_bytes(3, "little")
            struct.pack_into("<H", rec, off + 3, packed_y)
        body += bytes(rec)
    return header + body


class SmartTerrainBoundsTests(unittest.TestCase):
    def setUp(self):
        self._old_ai = smart._LEVEL_AI_CACHE
        self._old_gvid = smart._GVID_CACHE
        smart._LEVEL_AI_CACHE = {"l01_escape": _make_level_ai()}
        smart._GVID_CACHE = {
            "l01_escape": [
                {"gvid": 100, "level": "l01_escape", "lvid": 0,
                 "local_pos": [2.0, 5.0, 3.0]},
                {"gvid": 101, "level": "l01_escape", "lvid": 1,
                 "local_pos": [8.0, 5.0, 8.0]},
            ]
        }
        self.addCleanup(self._restore)

    def _restore(self):
        smart._LEVEL_AI_CACHE = self._old_ai
        smart._GVID_CACHE = self._old_gvid

    def _post(self, payload):
        raw = json.dumps(payload).encode("utf-8")
        return server.dispatch_inprocess_request(
            "POST", "/api/map/generate_smart_terrain", raw)

    def _base(self, **overrides):
        payload = {
            "level_name": "l01_escape",
            "smart_name": "bounds_probe",
            "write_files": False,
            "center_pos": [1.0, 1.0, 1.0],
            "waypoint_chains": [
                {"role": "patrol_walk",
                 "points": [[1.0, 1.0, 1.0], [2.0, 1.0, 2.0]]},
            ],
        }
        payload.update(overrides)
        return payload

    def assert_out_of_bounds(self, payload, needle):
        status, _ctype, raw = self._post(payload)
        data = json.loads(raw)
        self.assertEqual(
            status, 400,
            f"expected a structured 400 for out-of-bounds input, got "
            f"{status}: {data}")
        self.assertFalse(data.get("ok"), data)
        self.assertEqual(data.get("code"), "INVALID_PAYLOAD")
        joined = " ".join(str(p) for p in data.get("problems", []))
        self.assertIn(needle, joined)

    def test_offmap_center_is_rejected_not_snapped(self):
        # 1e9 is nowhere near the 0..10 level; the old code returned
        # ok=True with a snapped LVID instead of an error.
        self.assert_out_of_bounds(
            self._base(center_pos=[1e9, 1e9, 1e9]), "center_pos")

    def test_offmap_waypoint_is_rejected_not_snapped(self):
        self.assert_out_of_bounds(
            self._base(waypoint_chains=[
                {"role": "patrol_walk",
                 "points": [[1.0, 1.0, 1.0], [1e9, 1e9, 1e9]]},
            ]),
            "waypoint_chains[0].points[1]",
        )

    def test_position_far_beyond_one_axis_is_rejected(self):
        # Inside the other axes but 100x outside the level on X.
        self.assert_out_of_bounds(
            self._base(center_pos=[100.0, 0.0, 0.0]), "center_pos")

    def test_inside_position_still_generates(self):
        # Guard against over-rejection: in-bounds positions must keep
        # producing a bundle (snapping to the nearest node is intended).
        status, _ctype, raw = self._post(
            self._base(center_pos=[1.0, 1.0, 1.0]))
        data = json.loads(raw)
        self.assertEqual(status, 200, data)
        self.assertTrue(data.get("ok"), data)
        self.assertEqual(len(data["waypoint_chains"][0]["points"]), 2)

    def test_empty_chain_list_uses_default_layout_without_bounds_rejection(self):
        # The service intentionally supplies a default 5-chain layout when
        # the caller passes an empty list.  Defaults are generated layout,
        # not caller positions, so they must not be rejected by the bounds
        # check even when a default point falls outside a small level.
        status, _ctype, raw = self._post(
            self._base(center_pos=[5.0, 5.0, 5.0], waypoint_chains=[]))
        data = json.loads(raw)
        self.assertEqual(status, 200, data)
        self.assertTrue(data.get("ok"), data)
        self.assertEqual(len(data["waypoint_chains"]), 5)

    def test_point_without_position_is_rejected(self):
        # A point with no position/pos/x/y/z (or only a null position)
        # used to be silently placed at the smart-terrain center.
        for point in ({"name": "wp00"}, {"x": 1.0}, {"position": None}):
            with self.subTest(point=point):
                status, _ctype, raw = self._post(
                    self._base(waypoint_chains=[
                        {"role": "patrol_walk", "points": [point]},
                    ]))
                data = json.loads(raw)
                self.assertEqual(status, 400, data)
                self.assertEqual(data.get("code"), "INVALID_PAYLOAD")
                joined = " ".join(str(p) for p in data.get("problems", []))
                self.assertIn("waypoint_chains[0].points[0]", joined)

    def test_level_without_game_graph_vertices_is_rejected(self):
        # A mounted level.ai with no game-graph entries used to produce
        # GVID 0 and ok=True; an unresolved position is not success.
        old_gvid = smart._GVID_CACHE
        smart._GVID_CACHE = {}
        self.addCleanup(setattr, smart, "_GVID_CACHE", old_gvid)
        status, _ctype, raw = self._post(
            self._base(center_pos=[1.0, 1.0, 1.0]))
        data = json.loads(raw)
        self.assertEqual(status, 400, data)
        self.assertEqual(data.get("code"), "INVALID_PAYLOAD")
        joined = " ".join(str(p) for p in data.get("problems", []))
        self.assertIn("game graph", joined)

    def test_generated_lua_script_has_valid_length_expression(self):
        # The registration script interpolated the Python chain count into
        # the Lua length operator, emitting the invalid token `#1`
        # (Lua length operator applied to a number).  The generated
        # script must be valid Lua and report the chain table length.
        status, _ctype, raw = self._post(
            self._base(center_pos=[1.0, 1.0, 1.0]))
        data = json.loads(raw)
        self.assertEqual(status, 200, data)
        lua = data["lua_script"]
        self.assertNotIn("#1)", lua)
        self.assertIn("#SMART_WAYPOINT_CHAINS", lua)


if __name__ == "__main__":
    unittest.main()
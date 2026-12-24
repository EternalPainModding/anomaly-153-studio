from frontend_shell_sources import read_shell_js
from pro_tabs_sources import read_pro_tabs_js
"""Paket AB: real AI-node snap instead of the 0.7m grid fake.

The "Vertex/AI-Snap" checkbox used to round X/Z to a 0.7m grid
(two different formulas for placed objects vs spawns) and never
touched AI data, although /api/nearest_ai_node already returned
node_pos/distance.  Ground (G) with the checkbox on now moves
the selection onto the nearest real level.ai node (max 10m),
refuses honestly without level.ai / off-navmesh, and aborts if
the selection changed during the fetch.

Backend finds while wiring it up: the Python fallback scanner
(no native lib) read rec_size-25 (level.ai v13) records wrong
(xz truncated to 3 bytes, y one byte early) and omitted the
game_vertex_id the native path returns, so placement rebinds
kept a stale gvid on machines without the native lib.
"""
import pathlib
import struct
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import ai_graph  # noqa: E402

# cell 1.0, AABB 0..10 -> row_length = int(10/1 + 1.5001) = 11
# node position: x = row*cell, z = col*cell, packed = row*11+col
# y = min_y + packed_y/65535 * factor_y (factor 10, 0x8000 -> ~5.0)
NODES = [(2, 3, 0x8000), (8, 8, 0x4000)]  # (row, col, packed_y)


def make_level_ai(rec_size, version):
    header = struct.pack(
        "<IIffffffff", version, len(NODES), 1.0, 10.0,
        0.0, 0.0, 0.0, 10.0, 10.0, 10.0)
    header = header.ljust(56, b"\x00")  # parser: 56-byte header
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


class AiGraphCase(unittest.TestCase):
    def run_nearest(self, data, q=(2.2, 5.0, 2.8), native=False):
        old_raw = ai_graph._get_level_ai_raw
        old_lib = ai_graph.FAST_CFORM_LIB
        old_gvid = ai_graph.lookup_exact_game_vertex_id
        ai_graph._get_level_ai_raw = lambda level, addon_id=None: data
        if not native:
            ai_graph.FAST_CFORM_LIB = None
        ai_graph.lookup_exact_game_vertex_id = (
            lambda level, x, y, z: {"game_vertex_id": 4242,
                                    "gvid_min": 1, "gvid_max": 9})
        try:
            return ai_graph.find_nearest_ai_node("testlevel", *q)
        finally:
            ai_graph._get_level_ai_raw = old_raw
            ai_graph.FAST_CFORM_LIB = old_lib
            ai_graph.lookup_exact_game_vertex_id = old_gvid


class TestPythonFallback(AiGraphCase):
    def test_v13_rec25_node_position_and_y(self):
        # Old fallback read y one byte early: packed_y 0x8000
        # became 0, i.e. y=0 instead of ~5.0.
        res = self.run_nearest(make_level_ai(25, 13))
        self.assertNotIn("error", res)
        self.assertEqual(res["level_vertex_id"], 0)
        self.assertEqual(res["node_pos"][0], 2.0)
        self.assertEqual(res["node_pos"][2], 3.0)
        self.assertAlmostEqual(res["node_pos"][1], 5.0, places=2)
        self.assertAlmostEqual(res["distance"], 0.283, places=2)

    def test_older_rec23_node_position(self):
        res = self.run_nearest(make_level_ai(23, 10),
                               q=(7.6, 2.5, 8.4))
        self.assertEqual(res["level_vertex_id"], 1)
        self.assertEqual(res["node_pos"][0], 8.0)
        self.assertEqual(res["node_pos"][2], 8.0)
        self.assertAlmostEqual(res["node_pos"][1], 2.5, places=2)

    def test_fallback_returns_gvid_like_native(self):
        res = self.run_nearest(make_level_ai(25, 13))
        self.assertEqual(res["game_vertex_id"], 4242)

    def test_missing_level_ai_is_error_not_node_zero(self):
        res = self.run_nearest(None)
        self.assertIn("error", res)
        self.assertNotIn("level_vertex_id", res)

    def test_native_and_python_agree_when_lib_present(self):
        if ai_graph.FAST_CFORM_LIB is None:
            self.skipTest("native lib not available")
        for rec_size, version in ((25, 13), (23, 10)):
            data = make_level_ai(rec_size, version)
            py = self.run_nearest(data)
            native = self.run_nearest(data, native=True)
            self.assertEqual(py["level_vertex_id"],
                             native["level_vertex_id"])
            self.assertEqual(py["node_pos"], native["node_pos"])
            self.assertAlmostEqual(py["distance"],
                                   native["distance"], places=3)


class TestFrontendWiring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = read_shell_js()
        cls.index_html = (ROOT / "frontend" / "index.html").read_text(
            encoding="utf-8")
        cls.pro = read_pro_tabs_js()

    def test_grid_fake_gone(self):
        self.assertNotIn("Math.round(sx * 0.7) / 0.7", self.index)
        self.assertNotIn("Math.round(sx / 0.7) * 0.7", self.index)
        self.assertNotIn("Vertex/AI-Snap</label>", self.index)
        self.assertNotIn("nearest AI NavMesh node or CFORM vertex "
                         "while dragging", self.index)

    def test_real_ai_snap_wired(self):
        self.assertIn("AI-Node Snap (G)", self.index_html)
        # snapSelectedSpawnToGround now lives in map_viewport_inspector.js;
        # the shell only exposes it as a live window delegate.
        state = (ROOT / "frontend" / "modules" / "map_viewport_inspector.js").read_text(
            encoding="utf-8")
        self.assertIn("export function snapSelectedSpawnToGround", state)
        self.assertIn("window.snapSelectedSpawnToGround = snapSelectedSpawnToGround", self.index)
        # honest failure / race paths: snapSelectedSpawnToGround now lives
        # in map_viewport_state.js and returns silently when there is no
        # ground hit or no selected spawn, so no failure toast is emitted.
        # The fetchAiNodeSnap helper and the AI_NODE_SNAP_MAX_DIST cap now
        # live in frontend/modules/gizmo_transform.js; the viewport
        # delegates to the gizmo instance at call time.
        MOD = (ROOT / "frontend" / "modules" / "gizmo_transform.js").read_text(
            encoding="utf-8")
        self.assertIn("fetchAiNodeSnap", MOD)
        self.assertIn("AI_NODE_SNAP_MAX_DIST = 10.0", MOD)
        self.assertIn("gizmo.fetchAiNodeSnap", self.index)

    def test_shortcuts_tab_documents_ai_snap_key(self):
        # Handbook removed 2026-12-21 (shortcuts only); the control
        # itself lives in index.html, the G key in the shortcuts tab.
        self.assertIn("AI-Node Snap", self.index_html)
        self.assertIn("Snap selection to ground (AI node", self.pro)


if __name__ == "__main__":
    unittest.main()

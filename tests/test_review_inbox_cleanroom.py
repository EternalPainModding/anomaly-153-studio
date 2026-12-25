"""Regression pins for REVIEW_INBOX.md cleanroom review fixes."""
from __future__ import annotations

import pathlib
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"


def read(rel: str) -> str:
    return (FE / rel).read_text(encoding="utf-8", errors="replace")


class TestReviewInboxCleanroomFixes(unittest.TestCase):
    def test_placement_bar_split_left_and_inspector(self):
        src = read("modules/placement_bar.js")
        self.assertIn('leftBar.id = "v010PlacementBar"', src)
        self.assertIn('inspBar.id = "v010PlacementInspectorBar"', src)
        self.assertIn("leftSidebar.insertBefore(leftBar", src)
        self.assertNotIn('id="selPlacedEntityList"', src)

    def test_render_placed_list_on_viewport_select(self):
        mp = read("modules/map_viewport_render.js")
        self.assertIn("export function renderPlacedList()", mp)
        self.assertIn("window.renderPlacedList?.();", read("modules/placement_bar.js"))

    def test_placed_list_multiselect_behavior(self):
        mp = read("modules/map_viewport.js")
        self.assertIn("applyPlacedOutlinerPointerSelect", mp)
        self.assertIn("placedListSelectionClick", read("studio_quest_wire.js"))
        proc = subprocess.run(
            ["node", str(ROOT / "tests" / "quest_wire_node_test.js")],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            cwd=str(ROOT),
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("placed list: shift+click range", proc.stdout)

    def test_quest_pick_auto_binds_placed_object(self):
        qg = read("modules/quest_graph_events.js")
        idx = qg.index("window.selectedStudioObjectIds = [d.object.id];")
        self.assertGreater(idx, 0)
        block = qg[idx: idx + 500]
        self.assertIn("bindQuestNodeToObject", block)

    def test_open_mesh_handoff_label_and_selection(self):
        self.assertIn("Open mesh", read("index.html"))
        self.assertIn("kind: 'asset'", read("modules/map_viewport_render.js"))

    def test_canonical_tab_strip_no_segment_switcher(self):
        seg = read("modules/studio_segment_nav_core.js")
        self.assertIn("i18nKey: 'tab_quests'", seg)
        self.assertIn("i18nKey: 'tab_ltx'", seg)
        self.assertIn("legacySeg.remove()", seg)
        self.assertIn("syncCanonicalTabStrip", seg)

    def test_store_has_no_parallel_undo_stack(self):
        store = read("modules/store.js")
        self.assertNotIn("function push(entry)", store)
        self.assertNotIn("function undo()", store)
        self.assertIn("getHistorySnapshot", store)


if __name__ == "__main__":
    unittest.main()
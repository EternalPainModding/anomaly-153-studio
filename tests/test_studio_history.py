from pro_tabs_sources import read_pro_tabs_js
"""Unified undo history: real Node logic tests + wiring invariants.

The history core (frontend/studio_history.js) is DOM-free, so its
ordering/dedupe/coalesce/reentrancy behaviour is tested by executing it
under Node (tests/history_node_test.js), not by string matching. The
wiring tests below only assert the structural facts that cannot be
executed without a browser: exactly one history module is loaded, the
old parallel stacks are gone, and every mutating path records into it.
"""
import pathlib
import shutil
import subprocess
import unittest
from frontend_shell_sources import read_shell_js

from v010_sources import read_v010_alpha_js
ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"


def read(name):
    return (FE / name).read_text(encoding="utf-8")


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestHistoryLogicNode(unittest.TestCase):
    def test_node_logic_suite(self):
        proc = subprocess.run(
            ["node", str(ROOT / "tests" / "history_node_test.js")],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("HISTORY_NODE_TESTS_PASS", proc.stdout)

    def test_history_module_syntax(self):
        proc = subprocess.run(
            ["node", "--check", str(FE / "studio_history.js")],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


class TestHistoryWiring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index_html = read("index.html")
        cls.index = read_shell_js()
        cls.pro = read_pro_tabs_js()
        cls.v010 = read_v010_alpha_js()
        cls.state = read("modules/map_viewport_inspector.js")
        cls.lvl = read("modules/map_viewport_level_entities.js")

    def test_history_loaded_before_inline_script(self):
        self.assertIn('<script src="studio_history.js"></script>', self.index_html)
        self.assertIn('/modules/index_app.js', self.index_html)
        self.assertLess(
            self.index_html.index("studio_history.js"),
            self.index_html.index("/modules/index_app.js"),
        )

    def test_no_parallel_stacks_left(self):
        for name, src in (("index", self.index), ("pro", self.pro), ("v010", self.v010)):
            self.assertNotIn("graphUndoStack", src, name)
            self.assertNotIn("graphRedoStack", src, name)
        self.assertNotIn("let undoStack", self.index)
        self.assertNotIn("let redoStack", self.index)

    def test_all_worlds_record_into_one_history(self):
        # spawn snapshots (index); static level visuals are inspect-only,
        # graph snapshots (pro tabs), placed-object commands (R1 history
        # module + pro tabs)
        self.assertIn('kind: \'spawn\'', self.state)
        # Static-visual guard is null-safe in the extracted inspector module:
        # map_viewport_inspector.js returns early when no static proxy exists.
        self.assertIn("staticVisual.getSelectedStaticVisual?.()?.proxyGroup", self.state)
        self.assertIn('kind: "graph"', read("modules/quest_graph_persistence.js"))
        self.assertIn('kind: "placed"', read("modules/studio_v010_history.js"))
        self.assertNotIn("window.recordPlacedObjectHistory = function", self.v010)
        self.assertGreaterEqual(
            read("modules/quest_graph_events.js").count("recordPlacedObjectHistory")
            + read("modules/quest_graph_inspector_builder_events.js").count("recordPlacedObjectHistory"),
            2)

    def test_no_tab_based_undo_dispatch_or_fallback_chain(self):
        # Ctrl+Z must not branch on the active tab any more, and the old
        # "graph first, then backend, then graph again" chain is gone.
        self.assertNotIn("questsTabActive", self.v010)
        self.assertNotIn("if (mapTabActive) {\n          if (redo) redoSpawnEdit", self.index)

    def test_gizmo_commit_is_one_backend_op(self):
        # move+rotate_scale was two backend undo steps per gizmo drag.
        gizmo = read("modules/placement_gizmo.js")
        commit = gizmo[gizmo.index("async function commitStudioObjectGizmoTransform"):]
        self.assertEqual(commit.count("postPlacementAction("), 1)
        self.assertIn('op: "update"', commit)

    def test_level_and_graph_reload_clear_only_their_kinds(self):
        self.assertIn("window.studioHistory?.clearKinds?.(['spawn', 'placed', 'visual'])", self.lvl)
        self.assertGreaterEqual(
            read("modules/quest_graph_overview.js").count('clearKinds(["graph"])')
            + read("modules/quest_graph_persistence.js").count('clearKinds(["graph"])'),
            3)


if __name__ == "__main__":
    unittest.main()

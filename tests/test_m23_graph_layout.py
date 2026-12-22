"""M2.3 slice 4: shared frontend graph layout (frontend/modules/graph_layout.js).

The layout is a plain ES module with no DOM/fetch/localStorage, so its
hierarchical DAG auto-layout logic is executed for real under Node
(tests/m23_graph_layout_node_test.js, driven here), not string-matched.
"""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
MODULE = FE / "modules" / "graph_layout.js"
NODE_TEST = ROOT / "tests" / "m23_graph_layout_node_test.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestGraphLayoutLogicNode(unittest.TestCase):
    def test_graph_layout_node_logic_suite(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("GRAPH_LAYOUT_NODE_TESTS_PASS", proc.stdout)

    def test_graph_layout_module_syntax(self):
        proc = subprocess.run(
            ["node", "--check", str(MODULE)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()

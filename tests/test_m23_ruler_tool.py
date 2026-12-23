"""M2.3 slice 10: 3D ruler tool (frontend/modules/ruler_tool.js).

The ruler is a plain ES module: all browser access goes through injected
getters/callbacks, so its arm / measure / clear behaviour is executed for
real under Node with a fake window + THREE stub (tests/m23_ruler_tool_node_test.js),
not string-matched.
"""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
MODULE = FE / "modules" / "ruler_tool.js"
NODE_TEST = ROOT / "tests" / "m23_ruler_tool_node_test.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestRulerToolNode(unittest.TestCase):
    def test_ruler_tool_node_logic_suite(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("RULER_TOOL_NODE_TESTS_PASS 13", proc.stdout)

    def test_ruler_tool_module_syntax(self):
        proc = subprocess.run(
            ["node", "--check", str(MODULE)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()

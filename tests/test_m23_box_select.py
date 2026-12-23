"""M2.3 slice 11: shift+drag marquee box selection (frontend/modules/box_select.js).

The box select is a plain ES module: all browser access goes through injected
getters/callbacks, so its shift+drag marquee + screen-space projection
behaviour is executed for real under Node with a fake window + THREE stub
(tests/m23_box_select_node_test.js), not string-matched.
"""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
MODULE = FE / "modules" / "box_select.js"
NODE_TEST = ROOT / "tests" / "m23_box_select_node_test.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestBoxSelectNode(unittest.TestCase):
    def test_box_select_node_logic_suite(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("BOX_SELECT_NODE_TESTS_PASS 11", proc.stdout)

    def test_box_select_module_syntax(self):
        proc = subprocess.run(
            ["node", "--check", str(MODULE)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()

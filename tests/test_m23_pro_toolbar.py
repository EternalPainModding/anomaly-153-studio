"""M2.3 slice 14: 3D Pro toolbar (frontend/modules/pro_toolbar.js).

The toolbar is a plain ES module: all browser access goes through injected
getters/callbacks, so mounting, ruler arming and camera bookmark
save/delete/apply behaviour is executed for real under Node with a fake
window + DOM (tests/m23_pro_toolbar_node_test.js), not string-matched.
"""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
MODULE = FE / "modules" / "pro_toolbar.js"
NODE_TEST = ROOT / "tests" / "m23_pro_toolbar_node_test.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestProToolbarNode(unittest.TestCase):
    def test_pro_toolbar_node_logic_suite(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PRO_TOOLBAR_NODE_TESTS_PASS 11", proc.stdout)

    def test_pro_toolbar_module_syntax(self):
        proc = subprocess.run(
            ["node", "--check", str(MODULE)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()

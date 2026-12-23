"""M3.3 slice 1: direct placement handoff from the OGF viewer into Tab 2 3D
Placement.

`frontend/modules/ogf_viewer_tab.js` is a plain ES module: all browser access
goes through injected `window` globals, so `placeIn3DWorld` runs for real
under Node with a fake window (tests/m33_ogf_handoff_node_test.js), not
string-matched.
"""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
MODULE = FE / "modules" / "ogf_viewer_tab.js"
NODE_TEST = ROOT / "tests" / "m33_ogf_handoff_node_test.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestOgfHandoffNode(unittest.TestCase):
    def test_ogf_handoff_node_logic_suite(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("OGF_HANDOFF_NODE_TESTS_PASS 8", proc.stdout)

    def test_ogf_viewer_tab_module_syntax(self):
        proc = subprocess.run(
            ["node", "--check", str(MODULE)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()

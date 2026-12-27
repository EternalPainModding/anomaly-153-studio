"""M3.6 slice 1: Handbook tab accuracy (frontend/studio_pro_tabs.js).

The Handbook tab content lives as static HTML in the extracted
frontend/modules/pro_tab_reference.js ES module, so the real logic suite runs
under Node (tests/m36_handbook_node_test.js) and asserts:
  * the "handbook comes later" placeholder is gone,
  * reserved v0.3 keys Q (Zone Director) and L (Landscape) are not listed as
    active shortcuts,
  * every implemented §4.6 shortcut is listed.
"""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
PRO = ROOT / "frontend" / "modules" / "pro_tab_reference.js"
NODE_TEST = ROOT / "tests" / "m36_handbook_node_test.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestM36HandbookNode(unittest.TestCase):
    def test_handbook_node_logic_suite(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("M36_HANDBOOK_NODE_TESTS_PASS", proc.stdout)

    def test_handbook_module_syntax(self):
        proc = subprocess.run(
            ["node", "--check", str(PRO)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()

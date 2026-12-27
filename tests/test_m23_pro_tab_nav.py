"""M2.3 slice 27: pro header tabs + global switchTab wrapper
(tests/m23_pro_tab_nav_node_test.js).

The nav module is a plain ES module with an injected DOM/window, so button
creation, active-state bookkeeping, map resizing, the broken-original fallback
and dispose run for real under Node (not string-matched).
"""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
MODULE = ROOT / "frontend/modules/pro_tab_nav.js"
NODE_TEST = ROOT / "tests/m23_pro_tab_nav_node_test.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestProTabNavNode(unittest.TestCase):
    def test_pro_tab_nav_node_logic_suite(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PRO_TAB_NAV_NODE_TESTS_PASS 8", proc.stdout)

    def test_pro_tab_nav_module_syntax(self):
        proc = subprocess.run(
            ["node", "--check", str(MODULE)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()
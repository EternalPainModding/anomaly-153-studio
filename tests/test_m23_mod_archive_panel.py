"""M2.3 slice 7: mod-archive export panel (frontend/modules/mod_archive_panel.js).

The panel is a plain ES module: all browser access goes through a captured
`win`, so its open/preview/export/close logic is executed for real under
Node with a fake window/DOM (tests/m23_mod_archive_panel_node_test.js),
not string-matched.
"""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
MODULE = FE / "modules" / "mod_archive_panel.js"
NODE_TEST = ROOT / "tests" / "m23_mod_archive_panel_node_test.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestModArchivePanelNode(unittest.TestCase):
    def test_mod_archive_panel_node_logic_suite(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("MOD_ARCHIVE_PANEL_NODE_TESTS_PASS", proc.stdout)

    def test_mod_archive_panel_module_syntax(self):
        proc = subprocess.run(
            ["node", "--check", str(MODULE)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()

"""M2.3 slice 7: console/log panel (frontend/modules/console_panel.js).

The panel is a plain ES module with no DOM/fetch/localStorage at load time --
all browser access goes through a captured `win`, so its logic executes for
real under Node with a fake window (tests/m23_console_panel_node_test.js),
not string-matched.
"""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
PANEL = FE / "modules" / "console_panel.js"
NODE_TEST = ROOT / "tests" / "m23_console_panel_node_test.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestConsolePanelLogicNode(unittest.TestCase):
    def test_console_panel_node_logic_suite(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("passed", proc.stdout)

    def test_console_panel_module_syntax(self):
        proc = subprocess.run(
            ["node", "--check", str(PANEL)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()

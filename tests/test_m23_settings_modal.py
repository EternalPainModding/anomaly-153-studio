"""M2.3 slice 19: workspace-paths settings modal (frontend/modules/settings_modal.js).

The settings modal is a plain ES module: all browser access goes through
injected getters/callbacks, so its settings fetch/save/import/browse behaviour
is executed for real under Node with a fake window + fake DOM
(tests/m23_settings_modal_node_test.js), not string-matched.
"""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
MODULE = FE / "modules" / "settings_modal.js"
NODE_TEST = ROOT / "tests" / "m23_settings_modal_node_test.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestSettingsModalNode(unittest.TestCase):
    def test_settings_modal_node_logic_suite(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertNotIn("FAIL", proc.stdout, proc.stdout)

    def test_settings_modal_module_syntax(self):
        proc = subprocess.run(
            ["node", "--check", str(MODULE)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()

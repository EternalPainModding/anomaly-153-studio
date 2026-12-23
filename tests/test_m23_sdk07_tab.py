"""M2.3 slice 16: SDK 0.7 preview tab (frontend/modules/sdk07_tab.js).

The module is a plain ES module: all browser access goes through injected
getters/callbacks, so loading, sub-tab switching, item inspection and
validation behaviour is executed for real under Node with a fake window +
DOM (tests/m23_sdk07_tab_node_test.js), not string-matched.
"""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
MODULE = FE / "modules" / "sdk07_tab.js"
NODE_TEST = ROOT / "tests" / "m23_sdk07_tab_node_test.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestSdk07TabNode(unittest.TestCase):
    def test_sdk07_tab_node_logic_suite(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("SDK07_TAB_NODE_TESTS_PASS 16", proc.stdout)

    def test_sdk07_tab_module_syntax(self):
        proc = subprocess.run(
            ["node", "--check", str(MODULE)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()

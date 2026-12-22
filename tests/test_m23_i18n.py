"""M2.3 slice 2: shared i18n module (frontend/modules/i18n.js).

The dictionary + translation logic is a plain ES module with no DOM,
no fetch and no localStorage, so it is executed for real under Node
(tests/m23_i18n_node_test.js), not string-matched.
"""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
I18N = FE / "modules" / "i18n.js"
NODE_TEST = ROOT / "tests" / "m23_i18n_node_test.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestI18nNodeLogic(unittest.TestCase):
    def test_i18n_node_logic_suite(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("I18N_NODE_TESTS_PASS", proc.stdout)

    def test_i18n_module_syntax(self):
        proc = subprocess.run(
            ["node", "--check", str(I18N)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()

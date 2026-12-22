"""M2.3 slice 3: frontend input validation (frontend/modules/input_validation.js).

The validators are pure functions with no DOM/fetch/localStorage, so their
logic is executed for real under Node (tests/m23_input_validation_node_test.js),
not string-matched.
"""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
MODULE = FE / "modules" / "input_validation.js"
NODE_TEST = ROOT / "tests" / "m23_input_validation_node_test.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestInputValidationNode(unittest.TestCase):
    def test_input_validation_node_logic_suite(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("INPUT_VALIDATION_NODE_TESTS_PASS", proc.stdout)

    def test_input_validation_module_syntax(self):
        proc = subprocess.run(
            ["node", "--check", str(MODULE)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()

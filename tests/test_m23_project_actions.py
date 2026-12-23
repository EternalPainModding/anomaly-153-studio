"""M2.3 slice 18: project actions (Lua placer simulation + .db0 export) live in
frontend/modules/project_actions.js; thin delegates in studio_v010_alpha.js.

The module is executed for real under Node with a fake fetch + fake DOM
(tests/m23_project_actions_node_test.js), not string-matched.
"""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
MODULE = FE / "modules" / "project_actions.js"
NODE_TEST = ROOT / "tests" / "m23_project_actions_node_test.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestProjectActionsNode(unittest.TestCase):
    def test_project_actions_node_logic_suite(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PROJECT_ACTIONS_NODE_TESTS_PASS", proc.stdout)

    def test_project_actions_module_syntax(self):
        proc = subprocess.run(
            ["node", "--check", str(MODULE)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()

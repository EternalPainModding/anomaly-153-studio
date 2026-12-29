"""M2.3 slice 15: Project Workspace Manager modal (frontend/modules/project_manager.js).

The project manager is a plain ES module: all browser access goes through
injected getters/callbacks, so its manifest/list/create/switch/snapshot/
export behaviour is executed for real under Node with a fake window + DOM
(tests/m23_project_manager_node_test.js), not string-matched.
"""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
MODULE = FE / "modules" / "project_manager.js"
NODE_TEST = ROOT / "tests" / "m23_project_manager_node_test.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestProjectManagerNode(unittest.TestCase):
    def test_project_manager_node_logic_suite(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PROJECT_MANAGER_NODE_TESTS_PASS", proc.stdout)
        self.assertIn("0 failed", proc.stdout)

    def test_project_manager_module_syntax(self):
        proc = subprocess.run(
            ["node", "--check", str(MODULE)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()

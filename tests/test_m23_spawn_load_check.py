"""M2.3 slice 21: Spawn & Load Check (frontend/modules/spawn_load_check.js).

The module is a plain ES module: all browser access goes through injected
getters/callbacks, so its /api/spawn_load_check fetch, PASS/WARN/FAIL toast,
console-panel reveal and pack-log write are executed for real under Node
with a fake window (tests/m23_spawn_load_check_node_test.js), not
string-matched.
"""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
MODULE = FE / "modules" / "spawn_load_check.js"
NODE_TEST = ROOT / "tests" / "m23_spawn_load_check_node_test.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestSpawnLoadCheckNode(unittest.TestCase):
    def test_spawn_load_check_node_logic_suite(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("SPAWN_LOAD_CHECK_NODE_TESTS_PASS 11", proc.stdout)

    def test_spawn_load_check_module_syntax(self):
        proc = subprocess.run(
            ["node", "--check", str(MODULE)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()

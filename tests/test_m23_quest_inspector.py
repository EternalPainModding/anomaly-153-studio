"""M2.3 slice 20: resizable quest/dialog inspector (frontend/modules/quest_inspector.js).

The inspector is a plain ES module: all browser access goes through injected
callbacks, so its build/drag/clamp logic is executed for real under Node with
a fake DOM (tests/m23_quest_inspector_node_test.js), not string-matched.
"""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
MODULE = FE / "modules" / "quest_inspector.js"
NODE_TEST = ROOT / "tests" / "m23_quest_inspector_node_test.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestQuestInspectorNode(unittest.TestCase):
    def test_quest_inspector_node_logic_suite(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("QUEST_INSPECTOR_NODE_TESTS_PASS", proc.stdout)

    def test_quest_inspector_module_syntax(self):
        proc = subprocess.run(
            ["node", "--check", str(MODULE)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()

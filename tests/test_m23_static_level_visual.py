"""M2.3 slice: static level visual selection extracted from frontend/modules/map_viewport.js
into frontend/modules/static_level_visual.js.

The module is a plain ES module: all browser/3D/DOM access is injected via
options, so its behaviour is executed for real under Node with fake getters
(tests/static_level_visual_node_test.js), not string-matched.
"""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
MODULE = FE / "modules" / "static_level_visual.js"
NODE_TEST = ROOT / "tests" / "static_level_visual_node_test.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestStaticLevelVisualNode(unittest.TestCase):
    def test_static_level_visual_node_logic_suite(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("STATIC_LEVEL_VISUAL_NODE_TESTS_PASS", proc.stdout)

    def test_static_level_visual_module_syntax(self):
        proc = subprocess.run(
            ["node", "--check", str(MODULE)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()

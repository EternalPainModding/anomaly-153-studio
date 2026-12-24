"""M2.3 map viewport state: level-load-wait window accessors.

The waitForLevelLoaded browser-E2E helper relies on window.__loadedLevelName
and window.__cformMeshCount (installed by installMapSpawnWindowAccessors) to
prove a level actually loaded with real level geometry. These accessors run
for real under Node (tests/m23_level_load_wait_node_test.js, driven here),
not string-matched.
"""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
NODE_TEST = ROOT / "tests" / "m23_level_load_wait_node_test.js"
STORE = ROOT / "frontend" / "modules" / "map_viewport_store.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestLevelLoadWaitNode(unittest.TestCase):
    def test_level_load_wait_node_logic_suite(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("LEVEL_LOAD_WAIT_NODE_TESTS_PASS", proc.stdout)

    def test_store_module_syntax(self):
        proc = subprocess.run(
            ["node", "--check", str(STORE)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()

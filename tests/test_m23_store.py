"""M2.3 slice 1: shared frontend store (frontend/modules/store.js).

The store is a plain ES module with no DOM/fetch/localStorage, so its
project/selection/undo-redo/notification logic is executed for real under
Node (tests/m23_store_node_test.js, driven here), not string-matched.
"""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
STORE = FE / "modules" / "store.js"
NODE_TEST = ROOT / "tests" / "m23_store_node_test.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestStoreLogicNode(unittest.TestCase):
    def test_store_node_logic_suite(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("STORE_NODE_TESTS_PASS", proc.stdout)

    def test_store_module_syntax(self):
        proc = subprocess.run(
            ["node", "--check", str(STORE)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()

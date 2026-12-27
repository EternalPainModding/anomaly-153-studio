"""M2.3 slice 27: Zone 3D Director (tests/m23_eden_editor_node_test.js).

The Eden editor is a plain ES module with injected DOM/THREE/fetch, so
placement, auto-links, dragging, inspector apply/delete, per-level sync and
the honest save/no-AI-node paths run for real under Node with a fake DOM and
THREE stub (not string-matched).
"""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
MODULE = ROOT / "frontend/modules/eden_editor.js"
NODE_TEST = ROOT / "tests/m23_eden_editor_node_test.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestEdenEditorNode(unittest.TestCase):
    def test_eden_editor_node_logic_suite(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("EDEN_EDITOR_NODE_TESTS_PASS 12", proc.stdout)

    def test_eden_editor_module_syntax(self):
        proc = subprocess.run(
            ["node", "--check", str(MODULE)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()
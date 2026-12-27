"""M2.3 slice 27: URL params + automated QA boot (tests/m23_studio_web_qa_node_test.js).

The QA module is a plain ES module with injected runtime/document/fetch/timers,
so tab routing, the QA hold image, one-shot qa_auto scheduling, the
runStudioWebQA report and the cam/grass/play polling run for real under Node
(not string-matched). The 14-step browser flow itself remains an E2E script.
"""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
MODULE = ROOT / "frontend/modules/studio_web_qa.js"
NODE_TEST = ROOT / "tests/m23_studio_web_qa_node_test.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestStudioWebQaNode(unittest.TestCase):
    def test_studio_web_qa_node_logic_suite(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("STUDIO_WEB_QA_NODE_TESTS_PASS 6", proc.stdout)

    def test_studio_web_qa_module_syntax(self):
        proc = subprocess.run(
            ["node", "--check", str(MODULE)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()
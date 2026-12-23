"""M2.3 slice: German scrubber module (frontend/modules/german_scrubber.js).

The scrubber is a plain ES module with no fetch/localStorage, so its
DOM text-node and placeholder replacement runs for real under Node with
an injected document-like DOM (tests/m23_german_scrubber_node_test.js),
not string-matched.
"""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
MODULE = FE / "modules" / "german_scrubber.js"
NODE_TEST = ROOT / "tests" / "m23_german_scrubber_node_test.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestGermanScrubberNode(unittest.TestCase):
    def test_german_scrubber_node_logic_suite(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("GERMAN_SCRUBBER_NODE_TESTS_PASS", proc.stdout)

    def test_german_scrubber_module_syntax(self):
        proc = subprocess.run(
            ["node", "--check", str(MODULE)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()

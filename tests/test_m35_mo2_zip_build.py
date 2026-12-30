"""M3.5 slice 3 / P0 review fix: `buildMo2Zip` runs for real under Node.

Regression guard for the `ReferenceError: res is not defined` bug: `buildMo2Zip()`
declared `const res` inside its `try` block but read `res` outside it at the
`if (!res.ok || ...)` check, so every MO2 .zip click after a passed pre-flight
crashed. This runner executes the module under Node with a fake window/fetch and
asserts `res` stays in scope (no ReferenceError) and the download is triggered.
"""
import pathlib
import re
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
NODE_TEST = ROOT / "tests" / "m35_mo2_zip_build_node_test.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestMo2ZipBuildNode(unittest.TestCase):
    def test_mo2_zip_build_node_logic_suite(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertNotIn("FAIL -", proc.stdout, proc.stdout)
        match = re.search(r"(\d+) passed, (\d+) failed", proc.stdout)
        self.assertIsNotNone(match, proc.stdout)
        self.assertEqual(match.group(2), "0", proc.stdout)
        self.assertGreaterEqual(int(match.group(1)), 9, proc.stdout)
        self.assertIn(f"MO2_ZIP_BUILD_NODE_TESTS_PASS {match.group(1)}", proc.stdout)

    def test_mo2_zip_build_module_syntax(self):
        proc = subprocess.run(
            ["node", "--check", str(ROOT / "frontend" / "modules" / "db0_packer_tab.js")],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()

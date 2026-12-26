"""M2.3 slice 13: camera bookmarks (frontend/modules/camera_bookmarks.js).

Camera bookmarks is a plain ES module: all browser access goes through
injected getters/callbacks, so load/save/delete/apply/dropdown behaviour
is executed for real under Node with a fake window + storage
(tests/m23_camera_bookmarks_node_test.js), not string-matched.
"""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
MODULE = FE / "modules" / "camera_bookmarks.js"
NODE_TEST = ROOT / "tests" / "m23_camera_bookmarks_node_test.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestCameraBookmarksNode(unittest.TestCase):
    def test_camera_bookmarks_node_logic_suite(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("CAMERA_BOOKMARKS_NODE_TESTS_PASS 22", proc.stdout)

    def test_camera_bookmarks_module_syntax(self):
        proc = subprocess.run(
            ["node", "--check", str(MODULE)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()

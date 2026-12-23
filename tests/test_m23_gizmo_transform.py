"""M2.3 slice 23: gizmo transform / normal / ground helpers extracted from
frontend/modules/map_viewport.js into frontend/modules/gizmo_transform.js.

The module is a plain ES module: all browser/3D access is injected via
options, so its behaviour is executed for real under Node with a fake window
+ THREE stub + fake fetch (tests/m23_gizmo_transform_node_test.js), not
string-matched.
"""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
MODULE = FE / "modules" / "gizmo_transform.js"
NODE_TEST = ROOT / "tests" / "m23_gizmo_transform_node_test.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestGizmoTransformNode(unittest.TestCase):
    def test_gizmo_transform_node_logic_suite(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("GIZMO_TRANSFORM_NODE_TESTS_PASS", proc.stdout)

    def test_gizmo_transform_module_syntax(self):
        proc = subprocess.run(
            ["node", "--check", str(MODULE)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()

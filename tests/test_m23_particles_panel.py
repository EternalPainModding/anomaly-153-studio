"""M2.3 slice 22: particle preview panel (frontend/modules/particles_panel.js).

The panel is a plain ES module: all browser access goes through injected
callbacks, so its load / select / render / wire behaviour is executed for
real under Node with a fake window + fake DOM (tests/m23_particles_panel_node_test.js),
not string-matched.
"""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
MODULE = FE / "modules" / "particles_panel.js"
NODE_TEST = ROOT / "tests" / "m23_particles_panel_node_test.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestParticlesPanelNode(unittest.TestCase):
    def test_particles_panel_node_logic_suite(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PARTICLES_PANEL_NODE_TESTS_PASS", proc.stdout)
        self.assertNotIn("PARTICLES_PANEL_NODE_TESTS_FAILED", proc.stdout)

    def test_particles_panel_module_syntax(self):
        proc = subprocess.run(
            ["node", "--check", str(MODULE)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()

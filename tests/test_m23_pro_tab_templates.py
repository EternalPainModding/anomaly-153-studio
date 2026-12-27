"""M2.3 slice 27: pro tab markup templates (tests/m23_pro_tab_templates_node_test.js).

The templates are static DOM strings, so the suite asserts the id/control
contract the monolith wiring depends on, the English-only copy rule, and that
frontend/studio_pro_tabs.js no longer carries the inline markup. The templates
are pure strings, so they run under Node with a plain import (no browser).
"""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
MODULE = ROOT / "frontend/modules/pro_tab_templates.js"
NODE_TEST = ROOT / "tests/m23_pro_tab_templates_node_test.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestProTabTemplatesNode(unittest.TestCase):
    def test_pro_tab_templates_node_logic_suite(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PRO_TAB_TEMPLATES_NODE_TESTS_PASS 8", proc.stdout)

    def test_pro_tab_templates_module_syntax(self):
        proc = subprocess.run(
            ["node", "--check", str(MODULE)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()
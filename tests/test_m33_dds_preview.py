"""M3.3 slice 2: .dds texture previewing in the OGF/DDS asset viewer.

The ogf_viewer_tab texture-preview logic (ogfTextureUrl / renderOgfTextureRow /
ogfTextureMissing) runs for real under Node via tests/m33_dds_preview_node_test.js.
"""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
MODULE = FE / "modules" / "ogf_viewer_tab.js"
NODE_TEST = ROOT / "tests" / "m33_dds_preview_node_test.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestDdsPreviewNodeLogic(unittest.TestCase):
    def test_dds_preview_node_logic_suite(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("DDS_PREVIEW_NODE_TESTS_PASS", proc.stdout)

    def test_dds_preview_module_syntax(self):
        proc = subprocess.run(
            ["node", "--check", str(MODULE)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()

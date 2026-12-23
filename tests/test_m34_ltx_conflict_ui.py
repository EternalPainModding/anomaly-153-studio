#!/usr/bin/env python3
"""Runner for the M3.4 LTX conflict-warning UI Node logic suite.

Executes ``tests/m34_ltx_conflict_ui_node_test.js`` under Node and asserts
the suite reports `LTX_CONFLICT_UI_NODE_TESTS_PASS` with exit code 0.
"""
from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class TestM34LtxConflictUiNodeSuite(unittest.TestCase):
    def test_node_suite_passes(self):
        result = subprocess.run(
            ["node", "tests/m34_ltx_conflict_ui_node_test.js"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("LTX_CONFLICT_UI_NODE_TESTS_PASS 12", result.stdout)

    def test_node_file_syntax(self):
        result = subprocess.run(
            ["node", "--check", "tests/m34_ltx_conflict_ui_node_test.js"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)


if __name__ == "__main__":
    unittest.main()

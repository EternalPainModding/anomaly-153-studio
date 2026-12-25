#!/usr/bin/env python3
"""Regression tests for Grok 4.7 High Audit Round 2 — Stage 1 fixes."""
from __future__ import annotations

import importlib
import pathlib
import subprocess
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "cli"))


class TestStage1AuditFixes(unittest.TestCase):
    def test_typechecker_user_strings_have_no_german_hint_words(self):
        release_gate = importlib.import_module("release_gate_check")
        text = (ROOT / "backend" / "xray_typechecker_service.py").read_text(
            encoding="utf-8")
        hits = release_gate.GERMAN_HINT_WORDS.findall(text)
        self.assertEqual(
            [], hits,
            f"German hint words still in typechecker messages: {sorted(set(hits))[:10]}")

    def test_release_gate_static_passes_on_repo(self):
        release_gate = importlib.import_module("release_gate_check")
        rc = release_gate.run_static_gate(ROOT)
        self.assertEqual(rc, 0, "release_gate_check static gate should pass")

    def _run_node_test(self, rel: str) -> None:
        p = subprocess.run(
            ["node", str(ROOT / "tests" / rel)],
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(
            p.returncode, 0,
            f"{rel} failed:\n{p.stdout}\n{p.stderr}")

    def test_addons_panel_node_test(self):
        self._run_node_test("m23_addons_panel_node_test.js")

    def test_init_app_wraps_init_map3d_in_try_catch(self):
        boot = (ROOT / "frontend/modules/map_viewport_bootstrap.js").read_text(
            encoding="utf-8")
        self.assertIn("try {", boot)
        self.assertIn("initMap3D();", boot)
        self.assertIn("WebGL / 3D viewport init failed", boot)
        self.assertIn("3D map viewport unavailable", boot)


if __name__ == "__main__":
    unittest.main()
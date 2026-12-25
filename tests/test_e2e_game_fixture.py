#!/usr/bin/env python3
"""Hermetic E2E fixture generation (M5.1) — no committed .cform/.spawn."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "backend"))

from lib.e2e_game_fixture_bytes import ensure_e2e_anomaly_gamedata  # noqa: E402
import spawn_data_service  # noqa: E402
import spawn_parser  # noqa: E402


class TestE2eGameFixture(unittest.TestCase):
    def test_generated_spawn_files_parse(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ensure_e2e_anomaly_gamedata(root)
            all_bytes = (root / "gamedata" / "spawns" / "all.spawn").read_bytes()
            spawn_parser.parse_all_spawn(all_bytes)
            lvl_bytes = (root / "gamedata" / "levels" / "l01_escape" / "level.spawn").read_bytes()
            self.assertGreater(len(lvl_bytes), 32)

    def test_fixture_setup_script_writes_settings(self):
        import os
        import subprocess
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            settings = Path(td) / "studio_settings.local.json"
            env = {
                **os.environ,
                "ANOMALY_STUDIO_E2E": "1",
                "ANOMALY_STUDIO_E2E_SETTINGS": str(settings),
            }
            proc = subprocess.run(
                [sys.executable, "tests/lib/e2e_fixture_setup.py"],
                cwd=ROOT,
                capture_output=True,
                text=True,
                env=env,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
            self.assertTrue(settings.is_file())
        cform = ROOT / "tests" / "fixtures" / "e2e_anomaly" / "gamedata" / "levels" / "l01_escape" / "level.cform"
        self.assertTrue(cform.is_file())


if __name__ == "__main__":
    unittest.main()
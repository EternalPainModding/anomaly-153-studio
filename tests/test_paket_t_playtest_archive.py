"""Paket T: playtest package + Linux archive + CI-matrix simulation.

- docs/PLAYTEST.md exists, covers the honest playtest steps and is a
  required file in both release archives and the static gate.
- The Linux archive builds/verifies without the Windows launcher or
  embedded runtime (and the Windows build still refuses honestly).
- Archive verification rejects bundled game assets.
- Editor FPS overlay is wired to a measured frame counter.
- All Python sources parse with the Python 3.10 grammar (the oldest
  CI matrix version; only 3.12 is installed on the dev machine, so
  this guards syntax that would break 3.10/3.11 CI legs).
"""
import ast
import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tarfile
import tempfile
import unittest
from frontend_shell_sources import read_shell_js

ROOT = pathlib.Path(__file__).resolve().parent.parent


def load_cli(name):
    spec = importlib.util.spec_from_file_location(
        name, ROOT / "cli" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


build_releases = load_cli("build_releases")


def make_linux_repo(td):
    repo = pathlib.Path(td) / "repo"
    (repo / "frontend").mkdir(parents=True)
    (repo / "tools").mkdir()
    (repo / "docs").mkdir()
    (repo / "frontend" / "index.html").write_text("<html>ANOMALY</html>", encoding="utf-8")
    (repo / "docs" / "PLAYTEST.md").write_text("# Playtest\n", encoding="utf-8")
    (repo / "tools" / "native_launcher_linux64.c").write_text(
        (ROOT / "tools" / "native_launcher_linux64.c").read_text(encoding="utf-8"), encoding="utf-8")
    (repo / "launch_anomaly_studio.sh").write_text("#!/bin/sh\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    # Untracked game/user data must never be packed:
    (repo / "secret.db0").write_bytes(b"game data")
    (repo / "notes.txt").write_text("private", encoding="utf-8")
    return repo


class TestLinuxOnlyArchive(unittest.TestCase):
    @unittest.skipUnless(os.name == "posix",
                         "Linux archive needs a Linux gcc for the launcher")
    def test_linux_builds_without_windows_runtime(self):
        with tempfile.TemporaryDirectory() as td:
            repo = make_linux_repo(td)
            out = pathlib.Path(td) / "out"
            path = build_releases.build_linux_archive(
                root=repo, releases_dir=out)
            self.assertTrue(path.is_file())
            with tarfile.open(path, "r:gz") as tf:
                names = tf.getnames()
            self.assertIn("AnomalyStudio/AnomalyStudio", names)
            self.assertIn("AnomalyStudio/start_studio.sh", names)
            self.assertIn("AnomalyStudio/docs/PLAYTEST.md", names)
            self.assertFalse(any(n.endswith(".db0") for n in names), names)
            self.assertFalse(any("notes.txt" in n for n in names), names)
            # No half-written temp archive left behind.
            self.assertEqual(list(out.glob("*.tmp")), [])

    def test_windows_build_refuses_without_runtime(self):
        with tempfile.TemporaryDirectory() as td:
            repo = make_linux_repo(td)
            with self.assertRaises(RuntimeError):
                build_releases.build_windows_archive(
                    root=repo, releases_dir=pathlib.Path(td) / "out")

    def test_verify_rejects_bundled_game_asset(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "AnomalyStudio"
            (root / "config").mkdir(parents=True)
            (root / "config" / "studio_settings.json").write_text(json.dumps(
                {"anomaly_path": "", "mo2_path": "",
                 "first_run_completed": False}), encoding="utf-8")
            (root / "level.spawn").write_bytes(b"x")
            errors = []
            build_releases._check_extracted_tree(
                "LINUX", root, [], errors)
            self.assertTrue(
                any("game asset" in e for e in errors), errors)

    def test_playtest_doc_required_in_both_archives(self):
        self.assertIn("docs/PLAYTEST.md", build_releases.REQUIRED_LINUX)
        self.assertIn("docs/PLAYTEST.md", build_releases.REQUIRED_WINDOWS)

    def test_cli_flags_mutually_exclusive(self):
        with self.assertRaises(SystemExit):
            build_releases.main(["--linux-only", "--windows-only"])


class TestPlaytestDoc(unittest.TestCase):
    def test_doc_covers_honest_steps(self):
        text = (ROOT / "docs" / "PLAYTEST.md").read_text(encoding="utf-8")
        for needle in ("Nobara", "Paths & Settings",
                       "Save & Validate All Paths", "promzona",
                       "build_promzone_base.py", "prom_station_base_mo2.zip",
                       "FPS", "Vokzal", "Shpal", "## 8. Report bugs",
                       "| Scene | Level | FPS |", "127.0.0.1"):
            self.assertIn(needle, text)
        # Honest limits, no fake success claims.
        self.assertIn("never run in the engine", text)

    def test_gate_requires_playtest_doc(self):
        gate = (ROOT / "cli" / "release_gate_check.py").read_text(encoding="utf-8")
        self.assertIn("docs/PLAYTEST.md", gate)


class TestFpsOverlay(unittest.TestCase):
    def test_overlay_wired_to_measured_frames(self):
        index_html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
        index_js = read_shell_js()
        self.assertIn('id="fpsOverlay"', index_html)
        self.assertIn("window.__editorFps", index_js)
        self.assertIn("_fpsFrames * 1000 / _fpsElapsed", index_js)


class TestPython310Grammar(unittest.TestCase):
    def test_all_sources_parse_as_python310(self):
        bad = []
        for base in ("backend", "cli", "tools", "tests"):
            for p in sorted((ROOT / base).rglob("*.py")):
                if "__pycache__" in p.parts:
                    continue
                try:
                    ast.parse(p.read_text(encoding="utf-8"),
                              feature_version=(3, 10))
                except SyntaxError as e:  # pragma: no cover - failure path
                    bad.append(f"{p.relative_to(ROOT)}: {e}")
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()

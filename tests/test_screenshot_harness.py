"""M5.1 screenshot harness — Node core tests, syntax checks, optional Playwright smoke."""
import json
import os
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
NODE_TEST = ROOT / "tests" / "screenshot_harness_node_test.mjs"
HARNESS_CLI = ROOT / "tests" / "screenshot_harness.mjs"
HARNESS_CORE = ROOT / "tests" / "lib" / "screenshot_harness_core.mjs"
HARNESS_BROWSER = ROOT / "tests" / "lib" / "screenshot_harness_browser.mjs"
HARNESS_BOOT = ROOT / "tests" / "lib" / "e2e_bootstrap.mjs"
TOOLS_CLI = ROOT / "tools" / "screenshot_harness.mjs"


def _node_check(path: pathlib.Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["node", "--check", str(path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        cwd=ROOT,
    )


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestScreenshotHarnessNode(unittest.TestCase):
    def test_screenshot_harness_core_node_suite(self):
        proc = subprocess.run(
            ["node", str(NODE_TEST)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            cwd=ROOT,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("SCREENSHOT_HARNESS_NODE_TESTS_PASS", proc.stdout)

    def test_harness_mjs_syntax(self):
        for path in (HARNESS_CLI, HARNESS_CORE, HARNESS_BROWSER, HARNESS_BOOT, TOOLS_CLI):
            with self.subTest(path=path.name):
                proc = _node_check(path)
                self.assertEqual(proc.returncode, 0, proc.stderr)


def _playwright_usable() -> bool:
    if os.environ.get("SCREENSHOT_HARNESS_SKIP_SMOKE") == "1":
        return False
    try:
        proc = subprocess.run(
            [
                "node",
                "-e",
                "import('./tests/lib/e2e_bootstrap.mjs').then(m => m.resolvePlaywrightModule())",
            ],
            capture_output=True,
            text=True,
            timeout=30,
            cwd=ROOT,
        )
        return proc.returncode == 0
    except (subprocess.TimeoutExpired, OSError):
        return False


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestScreenshotHarnessSmoke(unittest.TestCase):
    @unittest.skipUnless(_playwright_usable(), "playwright-core / chromium not available")
    def test_smoke_capture_writes_manifest(self):
        out_rel = "tmp/screenshot-harness-smoke-pytest"
        out_dir = ROOT / out_rel
        if out_dir.exists():
            shutil.rmtree(out_dir)
        proc = subprocess.run(
            ["node", str(HARNESS_CLI), "--smoke", "--out-dir", out_rel, "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
            cwd=ROOT,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        manifest_path = out_dir / "manifest.json"
        report_path = out_dir / "report.md"
        self.assertTrue(manifest_path.is_file(), "manifest.json missing")
        self.assertTrue(report_path.is_file(), "report.md missing")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(manifest.get("captures", [])), 1)
        # Without a mounted game VFS, 3D level assets may 404; smoke verifies artifacts only.
        pngs = list((out_dir / "screenshots").glob("*.png"))
        self.assertGreaterEqual(len(pngs), 1)
        if out_dir.exists():
            shutil.rmtree(out_dir)


if __name__ == "__main__":
    unittest.main()
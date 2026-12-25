"""M5.2 live engine smoke harness — guardrails without a local Anomaly install."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "cli"))
sys.path.insert(0, str(REPO / "backend"))

import live_engine_smoke_test as smoke  # noqa: E402


class TestForbiddenPathGuard(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.studio = self.base / "studio"
        self.studio.mkdir()
        self.zona = self.base / "Zona"
        self.zona.mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def test_studio_root_forbidden(self):
        target = self.studio / "exports" / "x.zip"
        self.assertTrue(
            smoke.path_is_forbidden(target, studio_root=self.studio,
                                    forbidden_zona=self.zona))

    def test_zona_root_forbidden(self):
        target = self.zona / "mods" / "evil"
        self.assertTrue(
            smoke.path_is_forbidden(target, studio_root=self.studio,
                                    forbidden_zona=self.zona))

    def test_temp_sandbox_allowed(self):
        outside = self.base / "sandbox"
        outside.mkdir()
        self.assertFalse(
            smoke.path_is_forbidden(outside, studio_root=self.studio,
                                    forbidden_zona=self.zona))

    def test_symlink_target_forbidden(self):
        link = self.base / "link_out"
        try:
            link.symlink_to(self.zona / "inner", target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks not supported")
        self.assertTrue(
            smoke.path_is_forbidden(link, studio_root=self.studio,
                                    forbidden_zona=self.zona))

    def test_assert_forbidden_raises(self):
        with self.assertRaises(smoke.SmokeHarnessError):
            smoke.assert_forbidden_paths_absent(
                [self.studio / "gamedata"],
                studio_root=self.studio,
                forbidden_zona=self.zona,
                purpose="unit test",
            )


class TestSandboxCreation(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.anomaly = self.base / "anomaly"
        (self.anomaly / "db" / "configs").mkdir(parents=True)
        (self.anomaly / "db" / "configs" / "configs.db0").write_bytes(b"db0")
        (self.anomaly / "bin").mkdir()
        (self.anomaly / "bin" / "AnomalyDX11.exe").write_bytes(b"MZ")
        (self.anomaly / "appdata" / "logs").mkdir(parents=True)
        (self.anomaly / "appdata" / "logs" / "old.log").write_text("old\n")
        (self.anomaly / "gamedata" / "scripts").mkdir(parents=True)
        (self.anomaly / "gamedata" / "scripts" / "x.script").write_text("--\n")
        self.sandbox = self.base / "sandbox"
        self.studio = self.base / "studio"
        self.studio.mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def _cp_al_mock(self, args, check=True):
        # Simulate cp -al by copying bytes (tests do not rely on inode sharing).
        src, dest = Path(args[2]), Path(args[3])
        if dest.exists():
            dest.unlink()
        subprocess.run(
            ["cp", "-r", str(src), str(dest)],
            check=check,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return subprocess.CompletedProcess(args, 0)

    def test_build_smoke_sandbox_layout(self):
        smoke.build_smoke_sandbox(
            self.anomaly,
            self.sandbox,
            cp_al=self._cp_al_mock,
        )
        self.assertTrue((self.sandbox / "db" / "configs" / "configs.db0").is_file())
        self.assertTrue((self.sandbox / "bin" / "AnomalyDX11.exe").is_file())
        self.assertTrue((self.sandbox / "gamedata" / "scripts" / "x.script").is_file())
        self.assertTrue((self.sandbox / "appdata" / "logs" / "old.log").is_file())
        # Writable copy: mutating sandbox appdata must not touch source.
        dst_log = self.sandbox / "appdata" / "logs" / "old.log"
        dst_log.write_text("mutated\n", encoding="utf-8")
        self.assertEqual(
            (self.anomaly / "appdata" / "logs" / "old.log").read_text(),
            "old\n",
        )

    def test_sandbox_rejects_studio_path(self):
        bad = self.studio / "sb"
        with self.assertRaises(smoke.SmokeHarnessError):
            smoke.build_smoke_sandbox(self.anomaly, bad, studio_root=self.studio)


class TestAnomalySourceAssertion(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.anomaly = self.base / "anomaly"
        self.anomaly.mkdir(parents=True, exist_ok=True)
        (self.anomaly / "db").mkdir()
        (self.anomaly / "bin").mkdir()
        (self.anomaly / "db" / "x.db0").write_bytes(b"\x00\x00")

    def tearDown(self):
        self._tmp.cleanup()

    def test_valid_source_passes(self):
        val = smoke.assert_anomaly_source_readonly(self.anomaly)
        self.assertTrue(val["anomaly_valid"])

    def test_missing_db0_fails(self):
        (self.anomaly / "db" / "x.db0").unlink()
        with self.assertRaises(smoke.SmokeHarnessError):
            smoke.assert_anomaly_source_readonly(self.anomaly)


class TestMo2ZipAndHarness(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.sandbox = self.base / "sandbox"
        self.sandbox.mkdir()
        self.zip_path = self.base / "mod.zip"

    def tearDown(self):
        self._tmp.cleanup()

    def _write_zip(self):
        with zipfile.ZipFile(self.zip_path, "w") as zf:
            zf.writestr("meta.ini", "gameName=stalkeranomaly\n")
            zf.writestr("gamedata/configs/a.ltx", "[a]\n")

    def test_verify_and_unpack(self):
        self._write_zip()
        smoke.verify_mo2_zip_layout(self.zip_path)
        smoke.unpack_mo2_gamedata(self.zip_path, self.sandbox / "gamedata")
        self.assertTrue((self.sandbox / "gamedata" / "configs" / "a.ltx").is_file())

    def test_inject_harness_script(self):
        path = smoke.inject_smoke_harness(self.sandbox)
        self.assertEqual(path.name, smoke.HARNESS_SCRIPT_NAME)
        self.assertIn("studio_smoke_result.json", path.read_text(encoding="utf-8"))


class TestLogParser(unittest.TestCase):
    def test_parse_counts_errors(self):
        text = (
            "line\n"
            "FATAL ERROR: something\n"
            "LUA error: bad\n"
            "SCRIPT ERROR in x\n"
        )
        counts = smoke.parse_xray_log(text)
        self.assertGreaterEqual(counts["fatal_error"], 1)
        self.assertGreaterEqual(counts["lua_error"], 1)
        self.assertGreaterEqual(counts["script_error"], 1)

    def test_verify_clean_log(self):
        with tempfile.TemporaryDirectory() as td:
            log = Path(td) / "xray_user.log"
            log.write_text("started ok\n", encoding="utf-8")
            counts = smoke.verify_xray_log_clean(log)
            self.assertEqual(counts["fatal_error"], 0)

    def test_verify_rejects_fatal(self):
        with tempfile.TemporaryDirectory() as td:
            log = Path(td) / "xray_user.log"
            log.write_text("FATAL ERROR\n", encoding="utf-8")
            with self.assertRaises(smoke.SmokeHarnessError):
                smoke.verify_xray_log_clean(log)


class TestHarnessResultFailClosed(unittest.TestCase):
    def test_missing_result_fails(self):
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "nope.json"
            with self.assertRaises(smoke.SmokeHarnessError):
                smoke.load_harness_result(missing)

    def test_false_assertions_fail(self):
        data = {"ok": True, "assertions": {"a": True, "b": False}}
        with self.assertRaises(smoke.SmokeHarnessError):
            smoke.verify_harness_result(data)

    def test_ok_false_fails(self):
        data = {"ok": False, "assertions": {"a": True}}
        with self.assertRaises(smoke.SmokeHarnessError):
            smoke.verify_harness_result(data)

    def test_all_true_passes(self):
        smoke.verify_harness_result({
            "ok": True,
            "assertions": {"game_started": True, "actor_exists": True},
        })


class TestLaunchHelpers(unittest.TestCase):
    def test_gamescope_wrapper_when_available(self):
        with mock.patch.object(smoke.shutil, "which", return_value="/usr/bin/gamescope"):
            cmd = smoke.wrap_with_gamescope(["wine", "a.exe"])
        self.assertEqual(cmd[:3], ["gamescope", "--", "wine"])

    def test_terminate_process_group_idempotent(self):
        class _Proc:
            pid = os.getpid()

            def poll(self):
                return 0

        smoke.terminate_process_group(_Proc())  # should not raise

    def test_build_launch_command_resolves_runner(self):
        with tempfile.TemporaryDirectory() as td:
            exe = Path(td) / "AnomalyDX11.exe"
            exe.write_bytes(b"MZ")
            sandbox = Path(td)
            cmd, cwd = smoke.build_engine_launch_command(exe, sandbox)
            self.assertTrue(cmd)
            self.assertEqual(cwd, str(sandbox.resolve()))


class TestRunSmokeHarnessIntegrated(unittest.TestCase):
    def test_end_to_end_with_mocked_export_and_launch(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            anomaly = base / "anomaly"
            anomaly.mkdir(parents=True, exist_ok=True)
            (anomaly / "db").mkdir()
            (anomaly / "db" / "a.db0").write_bytes(b"\x00")
            (anomaly / "bin").mkdir()
            (anomaly / "bin" / "AnomalyDX11.exe").write_bytes(b"MZ")
            (anomaly / "appdata").mkdir()
            (anomaly / "gamedata").mkdir()
            studio = base / "studio"
            (studio / "projects" / "default").mkdir(parents=True)
            (studio / "projects" / "default" / "project.anomaly").write_text(
                "{}", encoding="utf-8")
            sandbox = base / "sb"

            def fake_export(_root, _project, zip_path):
                with zipfile.ZipFile(zip_path, "w") as zf:
                    zf.writestr("meta.ini", "gameName=stalkeranomaly\n")
                    zf.writestr("gamedata/configs/x.ltx", "[x]\n")
                return zip_path

            def fake_popen(cmd, **kwargs):
                sb = Path(kwargs["cwd"])
                log_dir = sb / "appdata" / "logs"
                log_dir.mkdir(parents=True, exist_ok=True)
                (log_dir / "studio_smoke_result.json").write_text(
                    json.dumps({
                        "ok": True,
                        "assertions": {
                            "game_started": True,
                            "actor_exists": True,
                        },
                    }),
                    encoding="utf-8",
                )
                (log_dir / "xray_test.log").write_text("clean\n", encoding="utf-8")

                class _P:
                    pid = 4242
                    returncode = 0

                    def wait(self, timeout=None):
                        return 0

                    def poll(self):
                        return 0

                return _P()

            def cp_al_copy(args, check=True):
                src, dest = Path(args[2]), Path(args[3])
                subprocess.run(
                    ["cp", "-r", str(src), str(dest)],
                    check=check,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return subprocess.CompletedProcess(args, 0)

            with mock.patch.object(smoke, "export_smoke_mo2_zip", fake_export):
                res = smoke.run_smoke_harness(
                    anomaly_dir=anomaly,
                    studio_root=studio,
                    sandbox=sandbox,
                    project="default",
                    popen=fake_popen,
                    cp_al=cp_al_copy,
                )
            self.assertTrue(res["ok"])
            self.assertFalse(sandbox.exists(), "sandbox must be cleaned up")


if __name__ == "__main__":
    unittest.main()
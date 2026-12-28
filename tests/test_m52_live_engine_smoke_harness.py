"""M5.2 live engine smoke harness — guardrails without a local Anomaly install."""
from __future__ import annotations

import copy
import errno
import json
import os
import shutil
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
import db0_mount  # noqa: E402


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
        (self.anomaly / "fsgame.ltx").write_text("$game_data$ = gamedata\n")
        (self.anomaly / "default-44100.mhr").write_bytes(b"mhr")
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
        self.assertTrue((self.sandbox / "fsgame.ltx").is_file())
        self.assertTrue((self.sandbox / "default-44100.mhr").is_file())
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
        text = path.read_text(encoding="utf-8")
        self.assertIn("studio_smoke_result.json", text)
        self.assertIn('"$logs$"', text)
        self.assertIn("appdata/logs/studio_smoke_result.json", text)
        self.assertEqual(smoke.HARNESS_RESULT_REL, "appdata/logs/studio_smoke_result.json")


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

    def test_vanilla_stopscriptanim_lua_stack_is_benign(self):
        text = (
            "![player_hud::StopScriptAnim()] invalid script_anim_part 255, must be < 3\n"
            "! [LUA]  0 : [C  ] stop_hud_motion\n"
            "! [LUA]  1 : [Lua] ...\\gamedata\\scripts\\actor_effects.script(1856) : func_or_userdata\n"
            "! [LUA]  2 : [Lua] ...\\gamedata\\scripts\\axr_main.script(613) : make_callback\n"
            "! [LUA]  3 : [Lua] ...\\gamedata\\scripts\\_g.script(118) : SendScriptCallback\n"
            "! [LUA]  4 : [Lua] ...\\gamedata\\scripts\\bind_stalker_ext.script(77) : actor_on_first_update\n"
            "! [LUA]  5 : [Lua] ...\\gamedata\\scripts\\bind_stalker.script(218) :\n"
        )
        counts = smoke.parse_xray_log(text)
        self.assertEqual(counts["script_error"], 0)
        with tempfile.TemporaryDirectory() as td:
            log = Path(td) / "xray_user.log"
            log.write_text(text, encoding="utf-8")
            smoke.verify_xray_log_clean(log)

    def test_standalone_lua_stack_still_fails(self):
        text = "! [LUA]  0 : [Lua] ...\\gamedata\\scripts\\bad.script(1) : boom\n"
        counts = smoke.parse_xray_log(text)
        self.assertGreaterEqual(counts["script_error"], 1)
        with tempfile.TemporaryDirectory() as td:
            log = Path(td) / "xray_user.log"
            log.write_text(text, encoding="utf-8")
            with self.assertRaises(smoke.SmokeHarnessError):
                smoke.verify_xray_log_clean(log)

    def test_lua_error_and_script_error_still_strict(self):
        cases = (
            ("LUA ERROR", "something LUA ERROR here\n"),
            ("SCRIPT ERROR", "SCRIPT ERROR in bad.script\n"),
            ("FATAL ERROR", "FATAL ERROR: boom\n"),
        )
        for label, text in cases:
            with self.subTest(label=label):
                counts = smoke.parse_xray_log(text)
                self.assertGreater(
                    counts["fatal_error"]
                    + counts["lua_error"]
                    + counts["script_error"],
                    0,
                    msg=f"expected verification failure for: {text!r}",
                )
                with tempfile.TemporaryDirectory() as td:
                    log = Path(td) / "xray_user.log"
                    log.write_text(text, encoding="utf-8")
                    with self.assertRaises(smoke.SmokeHarnessError):
                        smoke.verify_xray_log_clean(log)

    def test_stopscriptanim_stack_with_studio_script_still_fails(self):
        text = (
            "![player_hud::StopScriptAnim()] invalid script_anim_part 255, must be < 3\n"
            "! [LUA]  0 : [Lua] ...\\gamedata\\scripts\\zz_studio_smoke_harness.script(10) : boom\n"
        )
        counts = smoke.parse_xray_log(text)
        self.assertGreaterEqual(counts["script_error"], 1)
        with tempfile.TemporaryDirectory() as td:
            log = Path(td) / "xray_user.log"
            log.write_text(text, encoding="utf-8")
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
    def test_gamescope_opt_in_only(self):
        with mock.patch.object(smoke.shutil, "which", return_value="/usr/bin/gamescope"):
            self.assertEqual(
                smoke.wrap_with_gamescope(["wine", "a.exe"]), ["wine", "a.exe"])
            cmd = smoke.wrap_with_gamescope(
                ["wine", "a.exe"], use_gamescope=True)
        self.assertEqual(cmd[:3], ["gamescope", "--", "wine"])

    def test_gamescope_not_wrapped_by_default_in_launch_command(self):
        with tempfile.TemporaryDirectory() as td, \
             mock.patch.object(smoke.shutil, "which", return_value="/usr/bin/gamescope"):
            exe = Path(td) / "AnomalyDX11.exe"
            exe.write_bytes(b"MZ")
            cmd, _cwd = smoke.build_engine_launch_command(exe, Path(td))
            self.assertNotEqual(cmd[0], "gamescope")

    def test_wine_bin_builds_direct_command(self):
        with tempfile.TemporaryDirectory() as td:
            exe = Path(td) / "AnomalyDX11.exe"
            exe.write_bytes(b"MZ")
            wine = Path(td) / "custom-wine"
            wine.write_text("#!/bin/sh\n", encoding="utf-8")
            wine.chmod(0o755)
            cmd, _cwd = smoke.build_engine_launch_command(
                exe, Path(td), wine_bin=str(wine))
            self.assertEqual(cmd[0], str(wine.resolve()))

    def test_launch_env_merges_wineprefix_and_overrides(self):
        env = smoke.build_smoke_launch_env(
            {"HOME": "/tmp/h"},
            wineprefix="/tmp/pfx",
            winedlloverrides="d3d11=n",
            ld_library_path="/opt/lib",
        )
        self.assertEqual(env["WINEPREFIX"], str(Path("/tmp/pfx").resolve()))
        self.assertEqual(env["WINEDLLOVERRIDES"], "d3d11=n")
        self.assertEqual(env["LD_LIBRARY_PATH"], "/opt/lib")
        self.assertEqual(env["HOME"], "/tmp/h")

    def test_portproton_flatpak_rejects_tmp_sandbox(self):
        with mock.patch.object(smoke, "runner_uses_portproton_flatpak", return_value=True):
            with self.assertRaises(smoke.SmokeHarnessError):
                smoke.assert_sandbox_accessible_for_runner(
                    Path("/tmp/anomaly-smoke-sandbox"), "auto")

    def test_preserve_xray_logs_prints_crash_excerpt(self):
        with tempfile.TemporaryDirectory() as td:
            log_dir = Path(td) / "logs"
            log_dir.mkdir()
            log = log_dir / "xray_user.log"
            log.write_text(
                "boot\n"
                "FATAL ERROR\n"
                "[error]Expression    : string_text\n"
                "[error]Description   : no text\n",
                encoding="utf-8",
            )
            import io
            from contextlib import redirect_stderr
            buf = io.StringIO()
            with redirect_stderr(buf):
                smoke.preserve_fresh_xray_logs(
                    log_dir, not_before=log.stat().st_mtime - 1)
            err = buf.getvalue()
            self.assertIn("[error]Expression", err)
            self.assertIn("[error]Description", err)

    def test_ephemeral_quest_has_nonempty_descr(self):
        state = smoke._smoke_project_autosave_state(smoke.EPHEMERAL_SMOKE_PROJECT)
        q = state["quest_edits"]["studio_live_smoke_quest"]
        self.assertTrue(str(q.get("descr_en", "")).strip())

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
            self.assertIn("server(all/single/alife/new)", cmd)


class TestRunSmokeHarnessIntegrated(unittest.TestCase):
    def test_end_to_end_with_mocked_export_and_launch(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            anomaly = base / "anomaly"
            anomaly.mkdir(parents=True, exist_ok=True)
            (anomaly / "db").mkdir(parents=True)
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

            def fake_export(_root, _project, zip_path, **_kwargs):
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
                    preferred_runner="wine",
                    popen=fake_popen,
                    cp_al=cp_al_copy,
                )
            self.assertTrue(res["ok"])
            self.assertFalse(sandbox.exists(), "sandbox must be cleaned up")


class TestCrossDeviceStaging(unittest.TestCase):
    def test_stage_readonly_file_falls_back_on_exdev(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            src = base / "src" / "a.bin"
            dst = base / "dst" / "a.bin"
            src.parent.mkdir(parents=True)
            src.write_bytes(b"abc")

            real_link = os.link

            def flaky_link(s: str, d: str) -> None:
                raise OSError(errno.EXDEV, "Invalid cross-device link")

            with mock.patch("live_engine_smoke_test.os.link", flaky_link):
                mode = smoke._stage_readonly_file(src, dst)
            self.assertIn(mode, ("symlink", "copy"))
            self.assertTrue(dst.is_symlink() or dst.is_file())
            self.assertEqual(dst.read_bytes(), b"abc")

    def test_duplicate_tree_uses_fallback_when_hardlink_fails(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            src = base / "src"
            dst = base / "dst"
            (src / "sub").mkdir(parents=True)
            (src / "sub" / "x.dat").write_bytes(b"x")
            with mock.patch(
                    "live_engine_smoke_test._stage_readonly_file",
                    side_effect=lambda s, d: (
                        d.parent.mkdir(parents=True, exist_ok=True)
                        or d.write_bytes(s.read_bytes())
                        or "copy"
                    ),
            ):
                smoke._duplicate_tree(src, dst, link_mode=True)
            self.assertTrue((dst / "sub" / "x.dat").is_file())


class TestReadOnlySandboxStaging(unittest.TestCase):
    def test_db_and_bin_are_real_copies_and_cp_al_is_ignored(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            anomaly = base / "anomaly"
            (anomaly / "db").mkdir(parents=True)
            (anomaly / "db" / "configs.db0").write_bytes(b"db-payload")
            (anomaly / "bin").mkdir()
            (anomaly / "bin" / "AnomalyDX11AVX.exe").write_bytes(b"MZ-payload")
            sandbox = base / "sandbox"

            def cp_al_must_not_be_used(*args, **kwargs):
                raise AssertionError("cp -al hardlinked the vanilla source")

            def link_must_not_be_used(*args, **kwargs):
                raise AssertionError("hardlink used for smoke staging")

            with mock.patch.object(smoke.os, "link", link_must_not_be_used):
                smoke.build_smoke_sandbox(
                    anomaly, sandbox, cp_al=cp_al_must_not_be_used)
            for rel in ("db/configs.db0", "bin/AnomalyDX11AVX.exe"):
                src = anomaly / rel
                dst = sandbox / rel
                self.assertTrue(dst.is_file(), rel)
                self.assertFalse(dst.is_symlink(), rel)
                self.assertEqual(dst.read_bytes(), src.read_bytes(), rel)
                self.assertNotEqual(
                    os.stat(src).st_ino, os.stat(dst).st_ino, rel)

    def test_duplicate_tree_ignores_legacy_hardlink_mode(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            src = base / "src"
            dst = base / "dst"
            src.mkdir()
            (src / "a.bin").write_bytes(b"x")
            smoke._duplicate_tree(src, dst, link_mode=True)
            self.assertEqual((dst / "a.bin").read_bytes(), b"x")
            self.assertNotEqual(
                os.stat(src / "a.bin").st_ino, os.stat(dst / "a.bin").st_ino)

    def test_stage_readonly_file_always_copies(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            src = base / "src.bin"
            dst = base / "dst.bin"
            src.write_bytes(b"abc")
            mode = smoke._stage_readonly_file(src, dst)
            self.assertEqual(mode, "copy")
            self.assertEqual(dst.read_bytes(), b"abc")
            self.assertNotEqual(os.stat(src).st_ino, os.stat(dst).st_ino)


class TestSmokeHarnessAssertions(unittest.TestCase):
    def test_assertions_are_computed_not_hardcoded(self):
        lua = smoke.SMOKE_HARNESS_LUA
        self.assertIn("game_started = false", lua)
        self.assertIn("game_started = game_started", lua)
        self.assertIn('resolve_game_dir() ~= ""', lua)
        self.assertIn('update_path("$game_dir$", "")', lua)
        self.assertNotIn("game_started = true,", lua)
        self.assertNotIn("engine_dir_exists = true,", lua)
        start = lua.index("function on_game_start()")
        self.assertIn("game_started = true", lua[start:start + 200])


class TestSmokeHarnessLuaEngine(unittest.TestCase):
    """The harness Lua must compute assertions, not hardcode them.

    Runs the generated harness under Luajit with a minimal mock engine
    (when available): happy path must be all-true, and a missing game
    directory must fail closed while ``game_started`` stays true.
    """

    MOCK_ENGINE_LUA = r'''
local harness_path = assert(os.getenv("HARNESS_LUA"))
local logs_dir = assert(os.getenv("SMOKE_LOGS"))
local game_dir = os.getenv("SMOKE_GAME_DIR") or "/game"
local no_game_dir = os.getenv("SMOKE_NO_GAME_DIR") == "1"

local fs = {
    update_path = function(_self, virtual, mask)
        local suffix = (mask and mask ~= "") and ("/" .. mask) or ""
        if virtual == "$logs$" then
            return logs_dir .. suffix
        elseif virtual == "$game_dir$" then
            if no_game_dir then return "" end
            return game_dir .. suffix
        end
        return ""
    end,
}
getFS = function() return fs end
db = { actor = { name = "player" } }
level = { name = function() return "l01_escape" end }
local callbacks = {}
function RegisterScriptCallback(name, fn) callbacks[name] = fn end
function CreateTimeEvent() end
function get_console() return { execute = function() end } end
function printf(fmt, ...) io.stderr:write(string.format(fmt, ...)) end
time_global = function() return 0 end

local f = assert(io.open(harness_path, "r"))
local src = f:read("*a")
f:close()
assert(load(src, "studio_smoke_harness", "t"))()
on_game_start()
local cb = assert(callbacks["actor_on_first_update"],
                  "actor callback not registered")
cb()
local rf = assert(io.open(logs_dir .. "/studio_smoke_result.json", "r"))
local body = rf:read("*a")
rf:close()
io.write(body)
'''

    def setUp(self):
        self.luajit = shutil.which("luajit")
        if not self.luajit:
            self.skipTest("luajit not available")
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.harness = self.base / "harness.script"
        self.harness.write_text(smoke.SMOKE_HARNESS_LUA, encoding="utf-8")
        self.mock = self.base / "mock_engine.lua"
        self.mock.write_text(self.MOCK_ENGINE_LUA, encoding="utf-8")

    def _run(self, *, no_game_dir: bool = False) -> dict:
        logs = self.base / ("logs_nogame" if no_game_dir else "logs_good")
        logs.mkdir(exist_ok=True)
        env = dict(
            os.environ,
            HARNESS_LUA=str(self.harness),
            SMOKE_LOGS=str(logs),
            SMOKE_GAME_DIR="/game",
            SMOKE_NO_GAME_DIR="1" if no_game_dir else "0",
        )
        proc = subprocess.run(
            [self.luajit, str(self.mock)],
            env=env, capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def test_harness_assertions_reflect_real_engine_state(self):
        good = self._run()
        self.assertTrue(good["ok"], good)
        self.assertTrue(all(good["assertions"].values()), good)
        self.assertTrue(good["assertions"]["game_started"])
        self.assertTrue(good["assertions"]["engine_dir_exists"])

    def test_missing_game_dir_fails_closed(self):
        bad = self._run(no_game_dir=True)
        self.assertFalse(bad["ok"], bad)
        self.assertTrue(bad["assertions"]["game_started"])
        self.assertFalse(bad["assertions"]["engine_dir_exists"])


class TestEphemeralSmokeProject(unittest.TestCase):
    def test_materialize_and_preflight_zero_errors(self):
        sys.path.insert(0, str(REPO / "tests"))
        from lib.e2e_game_fixture_bytes import ensure_e2e_anomaly_gamedata  # noqa: E402

        import export_service  # noqa: E402
        import autosave_service as asvc  # noqa: E402

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            anomaly = base / "anomaly"
            (anomaly / "db").mkdir(parents=True)
            (anomaly / "db" / "configs.db0").write_bytes(b"\x00\x00")
            (anomaly / "bin").mkdir()
            (anomaly / "gamedata").mkdir()
            ensure_e2e_anomaly_gamedata(anomaly)
            projects_dir = base / "projects"
            exports_dir = base / "exports"
            exports_dir.mkdir()
            smoke.materialize_ephemeral_smoke_project(projects_dir)
            proj_dir = projects_dir / smoke.EPHEMERAL_SMOKE_PROJECT
            smoke_state = smoke._load_smoke_project_state(
                proj_dir, smoke.EPHEMERAL_SMOKE_PROJECT)

            prev_state = copy.deepcopy(dict(asvc.CURRENT_STATE))
            prev_projects = asvc.PROJECTS_DIR
            prev_exports = asvc.EXPORTS_DIR
            hermetic_settings = {
                "anomaly_path": str(anomaly.resolve()),
                "mo2_path": "",
                "e2e_hermetic": True,
            }
            try:
                with mock.patch(
                        "settings_service.load_settings",
                        return_value=hermetic_settings), \
                     smoke._smoke_vfs_context(anomaly):
                    asvc.CURRENT_STATE.clear()
                    asvc.CURRENT_STATE.update(smoke_state)
                    asvc.PROJECTS_DIR = projects_dir
                    asvc.EXPORTS_DIR = exports_dir
                    pre = export_service.run_preflight_check(
                        {
                            "project": smoke.EPHEMERAL_SMOKE_PROJECT,
                            "level": "l01_escape",
                        },
                        state=smoke_state,
                        projects_dir=projects_dir,
                        exports_dir=exports_dir,
                    )
            finally:
                asvc.CURRENT_STATE.clear()
                asvc.CURRENT_STATE.update(prev_state)
                asvc.PROJECTS_DIR = prev_projects
                asvc.EXPORTS_DIR = prev_exports

            self.assertTrue(pre.get("ok"), pre)
            self.assertEqual(pre["summary"]["error_count"], 0)


class TestAnomalyPathOverridesSettings(unittest.TestCase):
    def test_smoke_vfs_uses_cli_install_not_local_settings(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            cli_install = base / "real_anomaly"
            (cli_install / "db").mkdir(parents=True)
            (cli_install / "db" / "a.db0").write_bytes(b"\x00")
            settings_install = base / "settings_fixture"
            settings_install.mkdir()

            import db0_vfs  # noqa: E402

            prev_vfs = db0_mount._GLOBAL_VFS
            try:
                with mock.patch(
                        "settings_service.load_settings",
                        return_value={
                            "anomaly_path": str(settings_install.resolve()),
                            "mo2_path": "",
                        }), \
                     smoke._smoke_vfs_context(cli_install):
                    vfs = db0_vfs.get_global_vfs()
                    self.assertEqual(
                        Path(vfs.anomaly_path).resolve(),
                        cli_install.resolve(),
                    )
            finally:
                db0_mount._GLOBAL_VFS = prev_vfs

    def test_export_smoke_mo2_zip_passes_anomaly_install(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            studio = base / "studio"
            studio.mkdir()
            anomaly = base / "anomaly"
            (anomaly / "db").mkdir(parents=True)
            (anomaly / "db" / "x.db0").write_bytes(b"\x00")
            (anomaly / "bin").mkdir()
            (anomaly / "gamedata").mkdir()
            zip_path = base / "out.zip"

            import db0_vfs  # noqa: E402

            calls: list[str] = []
            real_reload = db0_vfs.reload_global_vfs

            def tracking_reload(anomaly_path=None, mo2_path="", force_rescan=False):
                if anomaly_path:
                    calls.append(str(Path(anomaly_path).resolve()))
                return real_reload(
                    anomaly_path, mo2_path=mo2_path, force_rescan=force_rescan)

            with mock.patch.object(
                    db0_vfs, "reload_global_vfs", side_effect=tracking_reload), \
                 mock.patch(
                     "settings_service.load_settings",
                     return_value={
                         "anomaly_path": str(base / "wrong"),
                         "mo2_path": "",
                     }), \
                 mock.patch(
                     "export_service.run_preflight_check",
                     return_value={"ok": True, "summary": {"error_count": 0}}), \
                 mock.patch(
                     "export_db0.export_project_to_db0",
                     return_value={"ok": True}), \
                 mock.patch(
                     "promzone_base_service.write_mo2_zip",
                     return_value={"ok": True}):
                smoke.export_smoke_mo2_zip(
                    studio,
                    smoke.EPHEMERAL_SMOKE_PROJECT,
                    zip_path,
                    anomaly_install=anomaly,
                )
            self.assertEqual(calls[0], str(anomaly.resolve()))


class TestSpawnCheckMissingName(unittest.TestCase):
    def test_missing_name_is_reported_not_keyerror(self):
        sys.path.insert(0, str(REPO / "backend"))
        import spawn_check_service as scs  # noqa: E402

        class _FakeVfs:
            total_archives = 1
            anomaly_path = "/fake"
            entries = {
                "levels/l01_escape/level.cform": type("E", (), {"size_real": 1})(),
                "levels/l01_escape/level.ai": type("E", (), {"size_real": 1})(),
            }

            def exists(self, key: str) -> bool:
                return key in self.entries

        with mock.patch.object(
                scs, "append_log",
                side_effect=lambda *a, **k: {"id": 1}), \
             mock.patch.object(
                 scs.db0_vfs, "get_global_vfs",
                 return_value=_FakeVfs()):
            res = scs.run_spawn_and_load_check(
                {"level": "l01_escape"},
                state={
                    "active_level": "l01_escape",
                    "placed_objects": [{"id": "o1", "level": "l01_escape"}],
                },
            )
        self.assertFalse(res["ok"])
        codes = [c["code"] for c in res["checks"]]
        self.assertIn("SPAWN_OBJECT_INVALID", codes)


if __name__ == "__main__":
    unittest.main()
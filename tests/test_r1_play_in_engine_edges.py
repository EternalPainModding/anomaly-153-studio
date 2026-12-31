"""R1 bug hunt: Play-in-Engine adversarial inputs and error paths.

Subsystem: backend/play_in_engine.py (Play-in-Engine CLI/API), reached
through POST /api/play_in_engine when opted in.

Genuine bugs pinned here (all reproduced before the fix):

1. A non-boolean ``launch`` value was coerced with bool(), so the JSON
   string "false" (also "0"/"no"/"off" as any non-empty string) counted
   as True and spawned the game / deployed the teleport hook even though
   the caller asked not to launch.  Malformed strings were silently
   treated as "launch".

2. With launch_mode="mo2" but no ModOrganizer.exe under the configured
   MO2 directory, the code silently fell through to a direct launch of
   the Anomaly binary.  That direct launch does not load the MO2 live
   mod, so the generated teleport hook never runs, yet the response
   reported a launched game in MO2 mode.

3. An unreadable ModOrganizer.ini or profiles directory raised an
   unhandled PermissionError (HTTP 500) instead of returning an honest
   structured failure.  The profile listing/ini read happened before the
   try/except that guards the rest of the MO2 sync.

All filesystem state lives in temp dirs; the real Studio tree, settings
file and any game installation are never touched.  subprocess.Popen is
patched so a test can prove whether a launch was attempted without
running a game.  Runner availability is injected for the launch tests so
they are deterministic on CI images that do not have wine/umu-run/
PortProton installed; the "no runner" case asserts the honest failure
instead of requiring a host to have one.
"""
import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import play_in_engine
import settings_service


class _FakeProc:
    pid = 4242


class TestR1PlayInEngineEdges(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)

        self.studio_root = self.base / "studio"
        self.unpacked = self.base / "unpacked"
        self._old_root = play_in_engine.ROOT
        self._old_unpacked = play_in_engine.UNPACKED_DIR
        play_in_engine.ROOT = self.studio_root
        play_in_engine.UNPACKED_DIR = self.unpacked
        self.addCleanup(setattr, play_in_engine, "ROOT", self._old_root)
        self.addCleanup(setattr, play_in_engine, "UNPACKED_DIR", self._old_unpacked)

        # Fake Anomaly installation: bin/ + gamedata/.
        self.anomaly = self.base / "anomaly"
        (self.anomaly / "bin").mkdir(parents=True)
        (self.anomaly / "bin" / "AnomalyDX11AVX.exe").write_bytes(b"MZ fake binary")
        (self.anomaly / "gamedata").mkdir()

        # Fake MO2 installation.
        self.mo2 = self.base / "mo2"
        self.mo2.mkdir()
        (self.mo2 / "ModOrganizer.exe").write_bytes(b"MZ fake mo2")
        (self.mo2 / "profiles" / "Default").mkdir(parents=True)
        (self.mo2 / "profiles" / "Default" / "modlist.txt").write_text(
            "# header\n+Some\n", encoding="utf-8")
        (self.mo2 / "mods").mkdir()

        self._old_settings = settings_service.load_settings
        settings_service.load_settings = lambda: {
            "anomaly_path": str(self.anomaly),
            "mo2_path": str(self.mo2),
            "active_project": "default",
        }
        self.addCleanup(setattr, settings_service, "load_settings",
                        self._old_settings)

        self.popen_calls = []

        def _fake_popen(cmd, **kwargs):
            self.popen_calls.append((cmd, kwargs))
            return _FakeProc()

        self._popen_patch = mock.patch.object(
            play_in_engine.subprocess, "Popen", side_effect=_fake_popen)
        self._popen_patch.start()
        self.addCleanup(self._popen_patch.stop)

    def _run(self, body):
        return play_in_engine.handle_play_in_engine(copy.deepcopy(body))

    def _skip_if_permission_denial_unavailable(self):
        if os.name == "nt" or os.geteuid() == 0:
            self.skipTest("permission-based denial unavailable on this "
                          "platform/user; the mock-based tests cover the "
                          "same error paths")

    def _make_unreadable(self, path):
        path.chmod(0o000)
        # Restore before TemporaryDirectory teardown (cleanups run LIFO).
        self.addCleanup(lambda: path.chmod(0o755))

    # -- 1. launch flag must be a real boolean ---------------------------
    def test_falsey_string_launch_flag_does_not_launch(self):
        for flag in ("false", "FALSE", "0", "no", "off", 0):
            with self.subTest(launch=flag):
                self.popen_calls.clear()
                out = self._run({
                    "level": "l01_escape", "launch_mode": "direct",
                    "launch": flag, "position": [1, 2, 3],
                })
                self.assertEqual(
                    self.popen_calls, [],
                    f"launch={flag!r} spawned the game (bool() truthiness bug)")
                self.assertFalse(out["launched"])
                # The plan is still valid and the hook is still deployed.
                self.assertTrue(out["ok"], out)
                self.assertTrue(
                    (self.anomaly / "gamedata" / "configs" / "scripts"
                     / "studio_play_here.ltx").is_file(),
                    "direct teleport hook should still be staged for the preview")

    def test_invalid_launch_flag_is_rejected_before_any_write(self):
        self.popen_calls.clear()
        out = self._run({
            "level": "l01_escape", "launch_mode": "direct",
            "launch": "maybe", "position": [0, 0, 0],
        })
        self.assertFalse(out["ok"], out)
        self.assertEqual(out.get("code"), "INVALID_LAUNCH_FLAG", out)
        self.assertEqual(self.popen_calls, [], "invalid launch flag launched the game")
        self.assertFalse(
            (self.anomaly / "gamedata" / "configs" / "scripts"
             / "studio_play_here.ltx").exists(),
            "invalid launch flag must not deploy the teleport hook")

    def _launch_body(self, flag):
        return {
            "level": "l01_escape",
            "launch_mode": "direct",
            "launch": flag,
            "position": [1, 2, 3],
        }

    def _fake_runner_available(self, exe, extra_args,
                               preferred_runner="auto", *, is_mo2=False):
        # A host that has a working Windows runner (Windows native, or Linux
        # with wine/umu-run/PortProton).  The command uses a fake token on
        # purpose: subprocess.Popen is mocked in setUp, so nothing is executed
        # and the test needs no executable fake binary or local runner.  The
        # temp Anomaly .exe is only a path the launcher resolves.
        return ("fake-runner",
                ["fake-runner", str(exe)] + list(extra_args), True)

    def _fake_runner_unavailable(self, exe, extra_args,
                                 preferred_runner="auto", *, is_mo2=False):
        # Exactly what play_in_engine_runner._resolve_windows_exe_runner
        # returns on a clean Linux CI runner when no wine/umu-run/PortProton
        # is installed: a plan is built, but the runner is unavailable, so
        # the launcher must not claim a launch it did not attempt.
        return ("wine", ["wine", str(exe)] + list(extra_args), False)

    def test_real_boolean_true_still_launches(self):
        # Contract: a real boolean True/1 must actually attempt the spawn and
        # report launched=True/pid when the launcher has a usable runner.
        # The runner is injected so this holds on any CI image (including a
        # bare Linux runner without wine) instead of depending on host tools.
        # This keeps the original CI node name; the no-runner counterpart is
        # test_real_boolean_true_reports_not_launched_without_runner.
        for flag in (True, 1):
            with self.subTest(launch=flag):
                self.popen_calls.clear()
                with mock.patch.object(
                        play_in_engine, "_resolve_windows_exe_runner",
                        side_effect=self._fake_runner_available):
                    out = self._run(self._launch_body(flag))
                self.assertTrue(out["launched"], out)
                self.assertIsNone(out["launch_error"], out)
                self.assertIsNotNone(out["pid"], out)
                self.assertEqual(out["runner"], "fake-runner", out)
                self.assertEqual(len(self.popen_calls), 1, out)
                cmd, kwargs = self.popen_calls[0]
                self.assertEqual(
                    cmd,
                    ["fake-runner",
                     str(self.anomaly / "bin" / "AnomalyDX11AVX.exe"),
                     "-dbg", "-start",
                     "server(all/single/alife/new)",
                     "client(localhost)"], out)
                self.assertEqual(kwargs.get("cwd"), str(self.anomaly), out)
                self.assertEqual(
                    out["binary_path"],
                    str(self.anomaly / "bin" / "AnomalyDX11AVX.exe"), out)
                self.assertIn("AnomalyDX11AVX.exe", out["command"], out)
                for token in ("-dbg", "-start",
                              "server(all/single/alife/new)",
                              "client(localhost)"):
                    self.assertIn(token, out["command"], out)

    def test_real_boolean_true_reports_not_launched_without_runner(self):
        # Regression for the CI red: a clean Linux runner has no
        # wine/umu-run/PortProton, so the launcher builds a wine plan but
        # cannot spawn it.  It must say so truthfully (launched=False,
        # pid=None, launch_error) and must NOT report a launch that never
        # happened.  ok=True is the existing API contract for a handled
        # request/plan; launched=False + launch_error is the spawn result.
        for flag in (True, 1):
            with self.subTest(launch=flag):
                self.popen_calls.clear()
                with mock.patch.object(
                        play_in_engine, "_resolve_windows_exe_runner",
                        side_effect=self._fake_runner_unavailable):
                    out = self._run(self._launch_body(flag))
                self.assertEqual(out["launched"], False, out)
                self.assertIsNone(out["pid"], out)
                self.assertEqual(self.popen_calls, [],
                                 "spawned the game without a runner")
                self.assertIsNotNone(out["launch_error"], out)
                self.assertTrue(
                    "not found" in out["launch_error"].lower()
                    or "not launched" in out["launch_error"].lower(), out)
                # The resolved plan/command is still reported honestly.
                self.assertTrue(out["ok"], out)
                self.assertEqual(
                    out["binary_path"],
                    str(self.anomaly / "bin" / "AnomalyDX11AVX.exe"), out)
                self.assertIn("AnomalyDX11AVX.exe", out["command"], out)
                for token in ("-dbg", "-start",
                              "server(all/single/alife/new)",
                              "client(localhost)"):
                    self.assertIn(token, out["command"], out)

    # -- route level: invalid input is a 400, never a 500 -----------------
    def _route_post(self, body):
        import server
        raw = json.dumps(body).encode("utf-8")
        with mock.patch.dict(
                os.environ,
                {"ANOMALY_STUDIO_ENABLE_PLAY_IN_ENGINE_API": "1"}):
            return server.dispatch_inprocess_request(
                "POST", "/api/play_in_engine", raw)

    def test_route_invalid_launch_flag_returns_400_not_500(self):
        status, _ctype, payload = self._route_post({
            "level": "l01_escape", "launch_mode": "direct",
            "launch": "maybe", "position": [0, 0, 0],
        })
        data = json.loads(payload)
        self.assertEqual(status, 400, (status, payload))
        self.assertFalse(data["ok"])
        self.assertEqual(data.get("code"), "INVALID_LAUNCH_FLAG")
        self.assertEqual(self.popen_calls, [])
        self.assertFalse(
            (self.anomaly / "gamedata" / "configs" / "scripts"
             / "studio_play_here.ltx").exists(),
            "invalid launch flag must not deploy the teleport hook")

    def test_route_mo2_missing_exe_returns_400_not_500(self):
        self._remove_mo2_exe()
        status, _ctype, payload = self._route_post({
            "level": "l01_escape", "launch_mode": "mo2",
            "mo2_path": str(self.mo2), "launch": True,
            "position": [1, 2, 3],
        })
        data = json.loads(payload)
        self.assertEqual(status, 400, (status, payload))
        self.assertFalse(data["ok"])
        self.assertEqual(data.get("code"), "MO2_NOT_AVAILABLE")
        self.assertEqual(self.popen_calls, [])
        self.assertEqual(data.get("command"), "")
        self.assertEqual(data.get("binary_path"), "")

    def test_route_unresolvable_mo2_body_path_returns_400_not_500(self):
        # A body-supplied ~user for a nonexistent account used to raise
        # RuntimeError in _resolve_mo2_dir -> HTTP 500.
        status, _ctype, payload = self._route_post({
            "level": "l01_escape", "launch_mode": "mo2",
            "mo2_path": "~no_such_user_xyz/mo2", "launch": False,
            "position": [1, 2, 3],
        })
        data = json.loads(payload)
        self.assertEqual(status, 400, (status, payload))
        self.assertFalse(data["ok"])
        self.assertEqual(data.get("code"), "INVALID_PATH")
        self.assertIn("no_such_user_xyz", data["error"])
        self.assertEqual(self.popen_calls, [])

    def test_unresolvable_configured_anomaly_path_is_rejected(self):
        # Same class via settings: the configured anomaly_path with an
        # unknown ~user must be a clean refusal, not a 500.
        old = settings_service.load_settings
        settings_service.load_settings = lambda: {
            "anomaly_path": "~no_such_user_xyz/anomaly",
            "mo2_path": str(self.mo2),
            "active_project": "default",
        }
        self.addCleanup(setattr, settings_service, "load_settings", old)
        out = self._run({"level": "l01_escape", "launch_mode": "mo2",
                         "launch": False, "position": [1, 2, 3]})
        self.assertFalse(out["ok"])
        self.assertEqual(out["code"], "INVALID_PATH")
        self.assertIn("no_such_user_xyz", out["error"])
        self.assertEqual(self.popen_calls, [])

    # -- 2. MO2 missing exe must not fall back to a direct launch -------
    def _remove_mo2_exe(self):
        (self.mo2 / "ModOrganizer.exe").unlink()
        self.addCleanup(
            lambda: (self.mo2 / "ModOrganizer.exe").write_bytes(b"MZ fake mo2"))

    def test_mo2_missing_exe_refuses_direct_fallback_when_launching(self):
        self._remove_mo2_exe()
        out = self._run({
            "level": "l01_escape", "launch_mode": "mo2",
            "mo2_path": str(self.mo2), "launch": True,
            "position": [1, 2, 3],
        })
        self.assertEqual(
            self.popen_calls, [],
            "MO2 mode with no ModOrganizer.exe launched the game directly")
        self.assertFalse(out["launched"])
        self.assertFalse(out["ok"], out)
        self.assertEqual(out.get("code"), "MO2_NOT_AVAILABLE", out)
        self.assertEqual(out.get("command"), "",
                         "response must not advertise a direct launch command")
        self.assertEqual(out.get("binary_path"), "",
                         "response must not point at the direct Anomaly binary")
        self.assertIn("MO2", out.get("launch_error", ""), out)

    def test_mo2_missing_exe_preview_is_not_a_direct_plan(self):
        self._remove_mo2_exe()
        out = self._run({
            "level": "l01_escape", "launch_mode": "mo2",
            "mo2_path": str(self.mo2), "launch": False,
            "position": [1, 2, 3],
        })
        self.assertFalse(out["ok"], out)
        self.assertEqual(out.get("code"), "MO2_NOT_AVAILABLE", out)
        self.assertEqual(out.get("command"), "", out)
        self.assertEqual(out.get("binary_path"), "", out)
        self.assertFalse(out["launched"])

    def test_missing_mo2_ini_refuses_to_guess_profile(self):
        # Regression: with no ModOrganizer.ini the active profile is unknown.
        # Previously the code picked the alphabetically-first profile (e.g.
        # "Alpha"), deployed the live mod there and launched MO2 with it.
        # It must refuse instead, for previews and launches alike.
        for name in ("Alpha", "Beta"):
            profile_dir = self.mo2 / "profiles" / name
            profile_dir.mkdir(parents=True, exist_ok=True)
            (profile_dir / "modlist.txt").write_text(
                "# header\n", encoding="utf-8")
        out = self._run({
            "level": "l01_escape", "launch_mode": "mo2",
            "mo2_path": str(self.mo2), "launch": False,
            "position": [1, 2, 3],
        })
        self.assertFalse(out["ok"], out)
        self.assertEqual(out.get("code"), "MO2_PROFILE_UNKNOWN", out)
        self.assertIn("ModOrganizer.ini",
                      out.get("mo2_sync_error") or "", out)
        self.assertEqual(out.get("mo2_profile"), "", out)
        self.assertFalse(out["launched"])
        self.assertEqual(self.popen_calls, [])
        for name in ("Alpha", "Beta", "Default"):
            modlist = self.mo2 / "profiles" / name / "modlist.txt"
            self.assertNotIn(
                "+ZZZ_Anomaly_Studio_Live_PIE",
                modlist.read_text(encoding="utf-8"),
                msg=f"live mod was deployed into guessed profile {name!r}",
            )

        out_launch = self._run({
            "level": "l01_escape", "launch_mode": "mo2",
            "mo2_path": str(self.mo2), "launch": True,
            "position": [1, 2, 3],
        })
        self.assertFalse(out_launch["ok"], out_launch)
        self.assertEqual(out_launch.get("code"), "MO2_PROFILE_UNKNOWN",
                         out_launch)
        self.assertFalse(out_launch["launched"])
        self.assertEqual(self.popen_calls, [],
                         "missing ini must not launch MO2 in a guessed profile")

        # An explicit profile still works without an ini: the client knows
        # which profile MO2 should use, so there is nothing to guess.
        out_explicit = self._run({
            "level": "l01_escape", "launch_mode": "mo2",
            "mo2_path": str(self.mo2), "mo2_profile": "Alpha",
            "launch": False, "position": [1, 2, 3],
        })
        self.assertTrue(out_explicit["ok"], out_explicit)
        self.assertTrue(out_explicit["mo2_synced"], out_explicit)
        self.assertEqual(out_explicit.get("mo2_profile"), "Alpha", out_explicit)
        self.assertIsNone(out_explicit.get("mo2_sync_error"), out_explicit)
        self.assertIn(
            "+ZZZ_Anomaly_Studio_Live_PIE",
            (self.mo2 / "profiles" / "Alpha" / "modlist.txt").read_text(
                encoding="utf-8"),
        )
        self.assertNotIn(
            "+ZZZ_Anomaly_Studio_Live_PIE",
            (self.mo2 / "profiles" / "Beta" / "modlist.txt").read_text(
                encoding="utf-8"),
        )

    # -- 3. unreadable MO2 ini/profiles: honest error, no 500 -------------
    def test_unreadable_mo2_ini_returns_honest_error(self):
        self._skip_if_permission_denial_unavailable()
        if os.name == "nt":
            self.skipTest("chmod-000 does not deny reads on Windows")
        ini = self.mo2 / "ModOrganizer.ini"
        ini.write_text(
            "[General]\nselected_profile=@ByteArray(Default)\n", encoding="utf-8")
        self._make_unreadable(ini)
        out = self._run({
            "level": "l01_escape", "launch_mode": "mo2",
            "mo2_path": str(self.mo2), "launch": False,
            "position": [1, 2, 3],
        })
        # Must not raise PermissionError (which became HTTP 500).
        self.assertFalse(out["launched"])
        self.assertFalse(out["mo2_synced"], out)
        self.assertIn("ModOrganizer.ini",
                      out.get("mo2_sync_error") or "", out)
        self.assertEqual(self.popen_calls, [])

    def test_unreadable_mo2_ini_blocks_launch(self):
        self._skip_if_permission_denial_unavailable()
        ini = self.mo2 / "ModOrganizer.ini"
        ini.write_text(
            "[General]\nselected_profile=@ByteArray(Default)\n", encoding="utf-8")
        self._make_unreadable(ini)
        out = self._run({
            "level": "l01_escape", "launch_mode": "mo2",
            "mo2_path": str(self.mo2), "launch": True,
            "position": [1, 2, 3],
        })
        self.assertEqual(self.popen_calls, [],
                         "unreadable ini must not launch a stale/missing hook")
        self.assertFalse(out["launched"])
        self.assertIn("Not launched", out.get("launch_error", ""), out)
        self.assertIn("ModOrganizer.ini",
                      out.get("launch_error", "") + out.get("mo2_sync_error", ""), out)

    def test_unreadable_mo2_profiles_dir_returns_honest_error(self):
        self._skip_if_permission_denial_unavailable()
        self._make_unreadable(self.mo2 / "profiles")
        out = self._run({
            "level": "l01_escape", "launch_mode": "mo2",
            "mo2_path": str(self.mo2), "launch": False,
            "position": [1, 2, 3],
        })
        # Must not raise PermissionError from profiles_root.iterdir().
        self.assertFalse(out["launched"])
        self.assertTrue(out.get("mo2_sync_error"), out)
        self.assertEqual(self.popen_calls, [])

    def test_ini_read_oserror_is_reported_not_raised(self):
        ini = self.mo2 / "ModOrganizer.ini"
        ini.write_text("[General]\nselected_profile=@ByteArray(Default)\n",
                       encoding="utf-8")
        real_read_text = Path.read_text

        def fake_read_text(self, *args, **kwargs):
            if self == ini:
                raise PermissionError(13, "Permission denied", str(self))
            return real_read_text(self, *args, **kwargs)

        with mock.patch.object(Path, "read_text", fake_read_text):
            out = self._run({
                "level": "l01_escape", "launch_mode": "mo2",
                "mo2_path": str(self.mo2), "launch": False,
                "position": [1, 2, 3],
            })
        self.assertFalse(out["launched"])
        self.assertFalse(out["mo2_synced"], out)
        self.assertIn("ModOrganizer.ini", out.get("mo2_sync_error") or "", out)
        self.assertEqual(self.popen_calls, [])

    def test_profiles_list_oserror_is_reported_not_raised(self):
        profiles_root = self.mo2 / "profiles"
        ini = self.mo2 / "ModOrganizer.ini"
        ini.write_text(
            "[General]\nselected_profile=@ByteArray(Default)\n",
            encoding="utf-8")
        real_iterdir = Path.iterdir
        real_read_text = Path.read_text

        def fake_iterdir(path):
            if path == profiles_root:
                raise PermissionError(13, "Permission denied", str(path))
            return real_iterdir(path)

        def fake_read_text(path, *args, **kwargs):
            if path == ini:
                raise PermissionError(13, "Permission denied", str(path))
            return real_read_text(path, *args, **kwargs)

        with mock.patch.object(Path, "iterdir", fake_iterdir), \
                mock.patch.object(Path, "read_text", fake_read_text):
            out = self._run({
                "level": "l01_escape", "launch_mode": "mo2",
                "mo2_path": str(self.mo2), "launch": False,
                "position": [1, 2, 3],
            })
        self.assertFalse(out["launched"])
        self.assertIn("ModOrganizer.ini",
                      out.get("mo2_sync_error") or "", out)
        self.assertEqual(self.popen_calls, [])

    def test_explicit_profile_with_unreadable_ini_still_works(self):
        # Regression: an explicit profile does not need ModOrganizer.ini.
        ini = self.mo2 / "ModOrganizer.ini"
        ini.write_text(
            "[General]\nselected_profile=@ByteArray(Default)\n", encoding="utf-8")
        self._make_unreadable(ini)
        out = self._run({
            "level": "l01_escape", "launch_mode": "mo2",
            "mo2_path": str(self.mo2), "mo2_profile": "Default",
            "launch": False, "position": [1, 2, 3],
        })
        self.assertTrue(out["ok"], out)
        self.assertTrue(out["mo2_synced"], out)
        self.assertIsNone(out["mo2_sync_error"], out)
        self.assertFalse(out["launched"])
        self.assertEqual(self.popen_calls, [])


if __name__ == "__main__":
    unittest.main()
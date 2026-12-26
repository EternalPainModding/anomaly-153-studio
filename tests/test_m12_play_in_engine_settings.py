"""M1.2 regression tests: Play-in-Engine safe paths + settings hygiene.

H-1: ``play_in_engine.py`` uses the configured Anomaly/MO2 installation
paths from settings, stages teleport files in the Studio cache and
deploys them only under the configured MO2 live mod or the configured
game ``gamedata`` -- never into the Studio source tree; ``bin/`` and the
launch working directory come from ``anomaly_path``; MO2 writes are
atomic; failed syncs refuse the launch.
M-2: empty settings paths are never interpreted as ``Path("")`` /
current working directory.
M-3: ``validate_paths`` (the GET default) creates no directories.

All filesystem state lives in temp dirs; the real Studio tree, settings
file and any game installation are never touched.
"""
import copy
import os
import shutil
import stat
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import play_in_engine
import settings_service


def _patch(module, name, value):
    old = getattr(module, name)
    setattr(module, name, value)
    return old


def _cleanup_tempdir(tmp: tempfile.TemporaryDirectory) -> None:
    """Clean *tmp* and detach its finalizer (avoids a late ResourceWarning).

    Falls back to the Windows-tolerant remover if the default cleanup hits
    a locked file.
    """
    try:
        tmp.cleanup()
    except OSError:
        _rmtree_safe(Path(tmp.name))


def _rmtree_safe(path: Path) -> None:
    """Remove *path*'s tree, tolerating Windows locked/read-only files.

    The ``onerror`` handler never re-enters ``rmtree`` (no recursion, so no
    ``RecursionError`` on Windows teardowns): on ``PermissionError`` it makes
    the offending entry writable once and retries that single operation;
    anything it cannot remove is left behind rather than failing the test.
    """
    def on_error(func, p, exc_info) -> None:
        exc = exc_info[1] if isinstance(exc_info, tuple) else exc_info
        if isinstance(exc, PermissionError):
            try:
                os.chmod(p, stat.S_IWRITE | stat.S_IREAD | stat.S_IEXEC)
            except OSError:
                pass
            try:
                func(p)
            except OSError:
                pass  # locked by another process: leave it, do not recurse
        else:
            raise

    if path.is_dir() or path.is_symlink():
        shutil.rmtree(path, onerror=on_error)
    elif path.exists():
        try:
            path.unlink()
        except OSError:
            pass


class TestM12SettingsHygiene(unittest.TestCase):
    """M-2 / M-3: settings path validation must be CWD-safe and side-effect free."""

    def test_empty_paths_never_mean_current_working_directory(self):
        """M-2: with empty anomaly_path/mo2_path, validation must stay
        invalid even when the CWD coincidentally contains db/ and mods/."""
        old_cwd = os.getcwd()
        self.addCleanup(os.chdir, old_cwd)
        with tempfile.TemporaryDirectory() as td:
            os.chdir(td)
            Path(td, "db").mkdir()
            Path(td, "db", "x.db0").write_bytes(b"\x00\x00")
            Path(td, "mods").mkdir()
            val = settings_service.validate_paths("", "")
            self.assertFalse(val["anomaly_path"], val)
            self.assertFalse(val["anomaly_valid"], val)
            self.assertFalse(val["mo2_path"], val)
            self.assertFalse(val["mo2_valid"], val)
            # Path("") / CWD interpretation would have reported these as valid.
            self.assertEqual(val["anomaly_db0_count"], 0)
            self.assertEqual(val["mo2_mod_count"], 0)
            # Restore CWD *before* TemporaryDirectory teardown removes *td*:
            # on Windows a directory that is the current working directory of
            # the process cannot be deleted (PermissionError).
            os.chdir(old_cwd)
        # CWD must be restored before/at teardown, never left pointing into
        # the (now removed) temp dir. On Windows a live CWD inside `td`
        # makes TemporaryDirectory cleanup fail with PermissionError.
        self.assertEqual(os.getcwd(), old_cwd)

    def test_validate_paths_creates_no_directories_by_default(self):
        """M-3: GET-flavoured validation (create_dirs=False) materialises
        nothing; only explicit write operations (create_dirs=True) create."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            in_p = root / "addons_input"
            out_p = root / "mods_output"
            old_in = _patch(settings_service, "ADDONS_INPUT_DIR", in_p)
            old_out = _patch(settings_service, "EXPORTS_DIR", out_p)
            self.addCleanup(_patch, settings_service, "ADDONS_INPUT_DIR", old_in)
            self.addCleanup(_patch, settings_service, "EXPORTS_DIR", old_out)
            val = settings_service.validate_paths("", "", "", "")
            self.assertFalse(in_p.exists(), "addons_input must not be created on GET validation")
            self.assertFalse(out_p.exists(), "mods_output must not be created on GET validation")
            self.assertEqual(val["addons_input_path"], str(in_p))
            self.assertEqual(val["mods_output_path"], str(out_p))
            val2 = settings_service.validate_paths("", "", "", "", create_dirs=True)
            self.assertTrue(in_p.is_dir(), "explicit create_dirs must create addons_input")
            self.assertTrue(out_p.is_dir(), "explicit create_dirs must create mods_output")


class TestM12PlayInEngine(unittest.TestCase):
    """H-1: Play-in-Engine deploys only under configured installations."""

    def test_forbidden_zona_path_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            zona = Path(td) / "zona"
            zona.mkdir()
            old_load = settings_service.load_settings
            old_zona = play_in_engine.ZONA_FORBIDDEN
            play_in_engine.ZONA_FORBIDDEN = zona
            settings_service.load_settings = lambda: {
                "anomaly_path": str(zona),
                "mo2_path": "",
            }
            try:
                out = play_in_engine.handle_play_in_engine({"launch_mode": "direct"})
            finally:
                settings_service.load_settings = old_load
                play_in_engine.ZONA_FORBIDDEN = old_zona
        self.assertFalse(out.get("ok", True))
        self.assertEqual(out.get("code"), "FORBIDDEN_PATH")

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(_cleanup_tempdir, self._tmp)
        self.base = Path(self._tmp.name)

        # Fake Studio tree: teleport files must never land here.
        self.studio_root = self.base / "studio"
        self.unpacked = self.base / "unpacked"
        self._old_root = play_in_engine.ROOT
        self._old_unpacked = play_in_engine.UNPACKED_DIR
        play_in_engine.ROOT = self.studio_root
        play_in_engine.UNPACKED_DIR = self.unpacked
        self.addCleanup(setattr, play_in_engine, "ROOT", self._old_root)
        self.addCleanup(setattr, play_in_engine, "UNPACKED_DIR", self._old_unpacked)

        # Configured Anomaly installation: bin/ + gamedata/.
        self.anomaly_dir = self.base / "anomaly"
        (self.anomaly_dir / "bin").mkdir(parents=True)
        (self.anomaly_dir / "bin" / "AnomalyDX11AVX.exe").write_bytes(b"MZ fake binary")
        (self.anomaly_dir / "gamedata").mkdir(parents=True)

        # Configured MO2 installation.
        self.mo2_dir = self.base / "mo2"
        self.mo2_dir.mkdir(parents=True)
        (self.mo2_dir / "ModOrganizer.exe").write_bytes(b"MZ fake mo2")
        (self.mo2_dir / "profiles" / "Default").mkdir(parents=True)
        (self.mo2_dir / "profiles" / "Default" / "modlist.txt").write_text(
            "# header\n+SomeMod\n", encoding="utf-8")
        (self.mo2_dir / "mods").mkdir()

        self._old_load_settings = settings_service.load_settings
        settings_service.load_settings = lambda: {
            "anomaly_path": str(self.anomaly_dir),
            "mo2_path": str(self.mo2_dir),
            "addons_input_path": str(self.base / "addons_input"),
            "mods_output_path": str(self.base / "exports"),
            "active_project": "default",
            "language": "en",
        }
        self.addCleanup(setattr, settings_service, "load_settings", self._old_load_settings)

    def _run(self, body: dict) -> dict:
        return play_in_engine.handle_play_in_engine(copy.deepcopy(body))

    def _studio_tree_untouched(self):
        """No PIE teleport file may exist anywhere under the Studio root."""
        hits = list(self.studio_root.rglob("*studio_play_here*"))
        self.assertEqual(hits, [], f"Studio source tree written: {hits}")

    def test_direct_mode_deploys_only_under_configured_anomaly_path(self):
        out = self._run({
            "level": "l01_escape", "position": [1.5, 2.5, 3.5],
            "launch_mode": "direct", "launch": False,
        })
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["anomaly_path"], str(self.anomaly_dir))
        self.assertTrue(out["gamedata_synced"], out)
        self.assertIsNone(out["gamedata_sync_error"], out)
        deployed_ltx = self.anomaly_dir / "gamedata" / "configs" / "scripts" / "studio_play_here.ltx"
        deployed_lua = self.anomaly_dir / "gamedata" / "scripts" / "studio_play_here.script"
        self.assertTrue(deployed_ltx.is_file(), "direct teleport LTX must land in configured gamedata")
        self.assertTrue(deployed_lua.is_file(), "direct teleport script must land in configured gamedata")
        self.assertIn("[studio_play_here]", deployed_ltx.read_text(encoding="utf-8"))
        # Staged in the Studio cache as well (allowed -- isolated cache).
        cache_ltx = self.unpacked.parent / "play_in_engine" / "configs" / "scripts" / "studio_play_here.ltx"
        self.assertTrue(cache_ltx.is_file())
        # Binary and launch command resolve under anomaly_path, never ROOT/bin.
        self.assertEqual(
            Path(out["binary_path"]),
            self.anomaly_dir / "bin" / "AnomalyDX11AVX.exe",
        )
        self.assertIn(str(self.anomaly_dir), out["command"])
        # Launch working directory is the game install (cwd=anomaly_path).
        self.assertIn(f'cd "{self.anomaly_dir}"', out["command"])
        self._studio_tree_untouched()

    def test_all_spawn_args_use_all_and_keep_level_for_teleport(self):
        for body in (
            {"launch_mode": "direct"},
            {"launch_mode": "mo2", "mo2_path": str(self.mo2_dir),
             "mo2_profile": "Default"},
        ):
            with self.subTest(launch_mode=body["launch_mode"]):
                out = self._run({
                    **body, "level": "l01_escape",
                    "position": [1.5, 2.5, 3.5], "launch": False,
                })
                self.assertTrue(out["ok"], out)
                ltx = Path(out["gamedata_script_path"]).read_text(encoding="utf-8")
                # Anomaly 1.5.3 starts the full level (all.spawn); the level
                # name remains metadata/teleport input, never the server arg.
                self.assertIn(
                    "startup_args = -dbg -start "
                    "server(all/single/alife/new) client(localhost)", ltx)
                self.assertIn("level = l01_escape", ltx)
                self.assertIn("actor_on_level(l01_escape)", ltx)
                self.assertNotIn("server(l01_escape/single/alife/new)", ltx)
                if body["launch_mode"] == "direct":
                    self.assertIn("server(all/single/alife/new)", out["command"])
                    self.assertNotIn(
                        "server(l01_escape/single/alife/new)", out["command"])

    def test_mo2_mode_deploys_only_under_configured_mo2(self):
        out = self._run({
            "level": "l01_escape", "position": [1, 2, 3],
            "launch_mode": "mo2", "mo2_path": str(self.mo2_dir),
            "mo2_profile": "Default", "launch": False,
        })
        self.assertTrue(out["ok"], out)
        self.assertTrue(out["mo2_available"], out)
        self.assertTrue(out["mo2_synced"], out)
        self.assertIsNone(out["mo2_sync_error"], out)
        live_ltx = (self.mo2_dir / "mods" / "ZZZ_Anomaly_Studio_Live_PIE"
                    / "gamedata" / "configs" / "scripts" / "studio_play_here.ltx")
        live_lua = (self.mo2_dir / "mods" / "ZZZ_Anomaly_Studio_Live_PIE"
                    / "gamedata" / "scripts" / "studio_play_here.script")
        self.assertTrue(live_ltx.is_file(), "MO2 live-mod LTX must land under the configured MO2")
        self.assertTrue(live_lua.is_file())
        modlist = (self.mo2_dir / "profiles" / "Default" / "modlist.txt").read_text(encoding="utf-8")
        self.assertIn("+ZZZ_Anomaly_Studio_Live_PIE", modlist)
        # Atomic modlist write leaves a .bak backup next to it.
        self.assertTrue(
            (self.mo2_dir / "profiles" / "Default" / "modlist.txt.bak").is_file(),
        )
        # meta.ini marks the live mod.
        self.assertTrue((self.mo2_dir / "mods" / "ZZZ_Anomaly_Studio_Live_PIE" / "meta.ini").is_file())
        self._studio_tree_untouched()

    def test_mo2_body_path_mismatch_with_configured_is_rejected(self):
        other_mo2 = self.base / "other_mo2"
        other_mo2.mkdir(parents=True)
        (other_mo2 / "ModOrganizer.exe").write_bytes(b"MZ")
        out = self._run({
            "launch_mode": "mo2", "mo2_path": str(other_mo2), "launch": False,
        })
        self.assertFalse(out["ok"], out)
        self.assertEqual(out.get("code"), "MO2_PATH_MISMATCH", out)
        self.assertIn("differs from the configured", out.get("error", ""))
        # Nothing was deployed under the rejected path.
        self.assertFalse(
            (other_mo2 / "mods" / "ZZZ_Anomaly_Studio_Live_PIE").exists(),
        )
        self._studio_tree_untouched()

    def test_system_mo2_path_is_rejected(self):
        out = self._run({
            "launch_mode": "mo2", "mo2_path": "/usr", "launch": False,
        })
        self.assertFalse(out["ok"], out)
        self.assertEqual(out.get("code"), "WRITE_TARGET_REJECTED", out)
        self.assertIn("system directory", out.get("error", ""))
        self._studio_tree_untouched()

    def test_launch_refused_when_mo2_sync_fails(self):
        # Make the live-mod target a file, so deployment fails.
        (self.mo2_dir / "mods" / "ZZZ_Anomaly_Studio_Live_PIE").write_text(
            "not a directory", encoding="utf-8")
        out = self._run({
            "launch_mode": "mo2", "mo2_path": str(self.mo2_dir),
            "mo2_profile": "Default", "launch": True,
        })
        self.assertTrue(out["ok"], out)  # API call itself succeeds
        self.assertFalse(out["mo2_synced"], out)
        self.assertTrue(out["mo2_sync_error"], out)
        self.assertFalse(out["launched"], out)
        self.assertIn("Not launched", out["launch_error"], out)
        self.assertIn("stale", out["launch_error"], out)
        self._studio_tree_untouched()

    def test_direct_launch_refused_without_configured_anomaly_path(self):
        settings_service.load_settings = lambda: {
            "anomaly_path": "", "mo2_path": str(self.mo2_dir),
            "addons_input_path": "", "mods_output_path": "",
            "active_project": "default", "language": "en",
        }
        self.addCleanup(setattr, settings_service, "load_settings", self._old_load_settings)
        out = self._run({
            "level": "l01_escape", "launch_mode": "direct", "launch": True,
        })
        self.assertTrue(out["ok"], out)
        self.assertFalse(out["launched"], out)
        self.assertIn("anomaly_path is not configured", out["launch_error"], out)
        self._studio_tree_untouched()

    def test_never_writes_to_studio_source_tree_in_any_mode(self):
        self._run({"launch_mode": "direct", "launch": False})
        self._run({"launch_mode": "mo2", "mo2_path": str(self.mo2_dir), "launch": False})
        self._studio_tree_untouched()




class TestPlayInEngineCrossPlatformRunner(unittest.TestCase):
    """Cross-platform runner resolution for Windows .exe binaries."""

    def test_windows_uses_native_runner(self):
        from unittest import mock
        exe = Path("C:/Anomaly/bin/AnomalyDX11AVX.exe")
        with mock.patch.object(play_in_engine.sys, "platform", "win32"):
            runner, cmd, ok = play_in_engine._resolve_windows_exe_runner(exe, ["-dbg"])
        self.assertEqual(runner, "native")
        self.assertEqual(cmd, [str(exe), "-dbg"])
        self.assertTrue(ok)

    def test_linux_prefers_portproton_flatpak_then_umu_then_wine(self):
        from unittest import mock
        exe = Path("/tmp/AnomalyDX11.exe")
        with tempfile.TemporaryDirectory() as fake_home:
            pp_dir = Path(fake_home) / ".var" / "app" / "ru.linux_gaming.PortProton"
            pp_dir.mkdir(parents=True)
            with (
                mock.patch.object(play_in_engine.sys, "platform", "linux"),
                mock.patch.object(play_in_engine.Path, "home", return_value=Path(fake_home)),
                mock.patch.object(
                    play_in_engine.shutil,
                    "which",
                    side_effect=lambda name: "/usr/bin/flatpak" if name == "flatpak" else (
                        "/usr/bin/wine" if name == "wine" else None
                    ),
                ),
            ):
                runner, cmd, ok = play_in_engine._resolve_windows_exe_runner(exe, ["-dbg"])
            self.assertEqual(runner, "flatpak")
            self.assertEqual(cmd[:4], ["flatpak", "run", "ru.linux_gaming.PortProton", str(exe)])
            self.assertTrue(ok)

        with tempfile.TemporaryDirectory() as empty_home:
            with (
                mock.patch.object(play_in_engine.sys, "platform", "linux"),
                mock.patch.object(play_in_engine.Path, "home", return_value=Path(empty_home)),
                mock.patch.object(
                    play_in_engine.shutil,
                    "which",
                    side_effect=lambda name: "/usr/bin/umu-run" if name == "umu-run" else (
                        "/usr/bin/wine" if name == "wine" else None
                    ),
                ),
            ):
                runner, cmd, ok = play_in_engine._resolve_windows_exe_runner(exe, ["-dbg"])
            self.assertEqual(runner, "umu-run")
            self.assertEqual(cmd, ["/usr/bin/umu-run", str(exe), "-dbg"])
            self.assertTrue(ok)

            with (
                mock.patch.object(play_in_engine.sys, "platform", "linux"),
                mock.patch.object(play_in_engine.Path, "home", return_value=Path(empty_home)),
                mock.patch.object(
                    play_in_engine.shutil,
                    "which",
                    side_effect=lambda name: "/usr/bin/wine" if name == "wine" else None,
                ),
            ):
                runner, cmd, ok = play_in_engine._resolve_windows_exe_runner(exe, ["-dbg"])
            self.assertEqual(runner, "/usr/bin/wine")
            self.assertEqual(cmd, ["/usr/bin/wine", str(exe), "-dbg"])
            self.assertTrue(ok)

    def test_linux_explicit_wine_override_bypasses_portproton(self):
        from unittest import mock
        exe = Path("/tmp/AnomalyDX11.exe")
        with tempfile.TemporaryDirectory() as fake_home:
            (Path(fake_home) / ".var" / "app" / "ru.linux_gaming.PortProton").mkdir(parents=True)
            with (
                mock.patch.object(play_in_engine.sys, "platform", "linux"),
                mock.patch.object(play_in_engine.Path, "home", return_value=Path(fake_home)),
                mock.patch.object(
                    play_in_engine.shutil,
                    "which",
                    side_effect=lambda name: "/usr/bin/flatpak" if name == "flatpak" else (
                        "/usr/bin/wine" if name == "wine" else None
                    ),
                ),
            ):
                runner, cmd, ok = play_in_engine._resolve_windows_exe_runner(
                    exe, ["-dbg"], preferred_runner="wine"
                )
            self.assertEqual(runner, "/usr/bin/wine")
            self.assertEqual(cmd, ["/usr/bin/wine", str(exe), "-dbg"])
            self.assertTrue(ok)


if __name__ == "__main__":
    unittest.main()

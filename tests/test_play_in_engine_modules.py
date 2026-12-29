"""R1 split tests: play_in_engine facade and focused modules.

Covers the facade re-export identity, the extracted payload builders, the
MO2 profile resolver, the flag coercion, the live-mod sync and the launch
plan so future refactors cannot silently move or alter behaviour.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import play_in_engine  # noqa: E402
import play_in_engine_content as content  # noqa: E402
import play_in_engine_flags as flags  # noqa: E402
import play_in_engine_launch as launch  # noqa: E402
import play_in_engine_paths as paths  # noqa: E402
import play_in_engine_runner as runner  # noqa: E402
import play_in_engine_sync as sync  # noqa: E402


class TestFacadeReexports(unittest.TestCase):
    def test_facade_reexports_extracts(self):
        self.assertIs(play_in_engine._parse_launch_flag, flags._parse_launch_flag)
        self.assertIs(play_in_engine._resolve_mo2_dir, paths._resolve_mo2_dir)
        self.assertIs(
            play_in_engine._resolve_windows_exe_runner,
            runner._resolve_windows_exe_runner)


class TestLaunchFlags(unittest.TestCase):
    def test_string_false_is_not_truthy(self):
        self.assertEqual(flags._parse_launch_flag("false"), (False, None))
        self.assertEqual(flags._parse_launch_flag("FALSE"), (False, None))
        self.assertEqual(flags._parse_launch_flag(0), (False, None))
        self.assertEqual(flags._parse_launch_flag(1), (True, None))
        self.assertEqual(
            flags._parse_launch_flag("maybe"),
            (None, "INVALID_LAUNCH_FLAG"))

    def test_coerce_float_rejects_nonfinite(self):
        self.assertEqual(flags._coerce_float("nan"), 0.0)
        self.assertEqual(flags._coerce_float("inf", 5.0), 5.0)
        self.assertEqual(flags._coerce_float("1.5"), 1.5)


class TestMo2Profiles(unittest.TestCase):
    def _mo2(self, root: Path, profiles=("Alpha", "Beta")):
        mo2 = root / "mo2"
        for name in profiles:
            (mo2 / "profiles" / name).mkdir(parents=True)
        return mo2

    def test_missing_ini_refuses_to_guess(self):
        with tempfile.TemporaryDirectory() as td:
            mo2 = self._mo2(Path(td))
            profile_list, selected, problem = paths.resolve_mo2_profile(
                mo2, "", "mo2")
            self.assertEqual(profile_list, ["Alpha", "Beta"])
            self.assertEqual(selected, "")
            self.assertIn("ModOrganizer.ini not found", problem or "")

    def test_explicit_profile_does_not_need_ini(self):
        with tempfile.TemporaryDirectory() as td:
            mo2 = self._mo2(Path(td))
            profile_list, selected, problem = paths.resolve_mo2_profile(
                mo2, "Beta", "mo2")
            self.assertEqual(profile_list, ["Alpha", "Beta"])
            self.assertEqual(selected, "Beta")
            self.assertIsNone(problem)


class TestContentBuilders(unittest.TestCase):
    def test_ltx_payload(self):
        text = content.build_ltx_content(
            "l01_escape", "anomaly153", 1.5, -2.25, 0.0, 0.0, 1.0, 0.0, 42)
        self.assertIn("level = l01_escape", text)
        self.assertIn("position = 1.500, -2.250, 0.000", text)
        self.assertIn("level_vertex_id = 42", text)
        self.assertIn(
            "on_info = {=actor_on_level(l01_escape)} "
            "%=teleport_actor(1.500:-2.250:0.000)% nil",
            text)
        self.assertTrue(text.endswith("\n"))

    def test_lua_payload(self):
        text = content.build_lua_content("l01_escape", 1.0, 2.0, 3.0)
        self.assertIn('local TARGET_LEVEL = "l01_escape"', text)
        self.assertIn(
            "local TARGET_POS = vector():set(1.000, 2.000, 3.000)", text)
        self.assertTrue(text.endswith("\n"))

    def test_mo2_meta(self):
        text = content.build_mo2_meta_content()
        self.assertIn("modid=0", text)
        self.assertIn(
            "notes=Auto-generated Live Play-in-Engine Teleport Hook", text)
        self.assertTrue(text.endswith("\n"))


class TestLiveModSync(unittest.TestCase):
    def _paths(self, root: Path):
        cache = root / "cache"
        cache_ltx = cache / "configs" / "scripts" / "studio_play_here.ltx"
        cache_lua = cache / "scripts" / "studio_play_here.script"
        cache_ltx.parent.mkdir(parents=True)
        cache_lua.parent.mkdir(parents=True)
        cache_ltx.write_text("cache-ltx", encoding="utf-8")
        cache_lua.write_text("cache-lua", encoding="utf-8")
        return cache_ltx, cache_lua

    def test_missing_modlist_reports_not_enabled(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            mo2 = root / "mo2"
            (mo2 / "profiles" / "Default").mkdir(parents=True)
            cache_ltx, cache_lua = self._paths(root)
            synced, error, active_ltx, active_lua = sync.sync_mo2_live_mod(
                mo2, "Default", "ltx", "lua", "meta", cache_ltx, cache_lua)
            self.assertFalse(synced)
            self.assertIn("modlist.txt not found", error or "")
            self.assertEqual((active_ltx, active_lua), (cache_ltx, cache_lua))

    def test_success_enables_mod_and_writes_live_files(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            mo2 = root / "mo2"
            (mo2 / "profiles" / "Default").mkdir(parents=True)
            (mo2 / "profiles" / "Default" / "modlist.txt").write_text(
                "# header\n+Some\n", encoding="utf-8")
            cache_ltx, cache_lua = self._paths(root)
            synced, error, active_ltx, active_lua = sync.sync_mo2_live_mod(
                mo2, "Default", "ltx", "lua", "meta", cache_ltx, cache_lua)
            self.assertTrue(synced)
            self.assertIsNone(error)
            modlist = (mo2 / "profiles" / "Default" / "modlist.txt"
                       ).read_text(encoding="utf-8")
            self.assertIn(f"+{content.LIVE_MOD_NAME}", modlist)
            live = mo2 / "mods" / content.LIVE_MOD_NAME
            self.assertTrue(
                (live / "gamedata" / "scripts" / "studio_play_here.script"
                 ).is_file())
            self.assertEqual(
                active_ltx,
                live / "gamedata" / "configs" / "scripts"
                / "studio_play_here.ltx")
            self.assertEqual(active_lua, live / "gamedata" / "scripts"
                             / "studio_play_here.script")


class TestLaunchPlan(unittest.TestCase):
    def _plan(self, **overrides):
        kwargs = dict(
            launch_mode="direct",
            mo2_available=False,
            mo2_dir=Path("/tmp/mo2"),
            mo2_exe=Path("/tmp/mo2/ModOrganizer.exe"),
            anomaly_dir=Path("/tmp/anomaly"),
            selected_profile="Default",
            mo2_exec_title="Anomaly",
            chosen_bin=Path("/tmp/anomaly/bin/xr_3da"),
            native_xr=None,
            px=1.0,
            py=2.0,
            pz=3.0,
            lvid=7,
            live_mod_name=content.LIVE_MOD_NAME,
            preferred_runner="auto",
            resolve_runner=lambda exe, args, preferred_runner="auto", *,
            is_mo2=False: ("native", [str(exe)] + list(args), True),
            platform="linux",
            which=lambda name: None,
            studio_root=Path("/tmp/studio"),
        )
        kwargs.update(overrides)
        return launch.build_launch_plan(**kwargs)

    def test_direct_xr3da_native_plan(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            anomaly = root / "anomaly"
            (anomaly / "bin").mkdir(parents=True)
            xr = anomaly / "bin" / "xr_3da"
            xr.write_bytes(b"fake")
            plan = self._plan(anomaly_dir=anomaly, chosen_bin=xr)
            self.assertEqual(plan["runner"], "native")
            self.assertEqual(
                plan["cmd_list"],
                [str(xr), "-dbg", "-start",
                 "server(all/single/alife/new)", "client(localhost)"])
            self.assertEqual(plan["work_cwd"], str(anomaly))
            self.assertTrue(plan["target_exists"])
            self.assertIn("Teleport -> [1.00, 2.00, 3.00] (LVID 7)", plan["command"])

    def test_mo2_plan_uses_profile_and_live_mod(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            mo2 = root / "mo2"
            mo2.mkdir()
            exe = mo2 / "ModOrganizer.exe"
            exe.write_bytes(b"fake")
            plan = self._plan(
                launch_mode="mo2",
                mo2_available=True,
                mo2_dir=mo2,
                mo2_exe=exe,
                chosen_bin=None,
                native_xr=None,
                resolve_runner=lambda exe, args, preferred_runner="auto", *,
                is_mo2=False: ("wine", ["wine", str(exe)] + list(args), True),
            )
            self.assertEqual(plan["runner"], "wine")
            self.assertEqual(plan["work_cwd"], str(mo2))
            self.assertIn("moshortcut://:Anomaly", plan["command"])
            self.assertIn(f"+{content.LIVE_MOD_NAME}", plan["command"])
            self.assertTrue(plan["target_exists"])


if __name__ == "__main__":
    unittest.main()
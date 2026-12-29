"""R1 regression: the play_in_engine facade helpers must be the live patch seam.

Commit 61aca13 split the monolith but left ``handle_play_in_engine`` calling
the extracted modules directly while still re-exporting the helpers on the
facade.  ``mock.patch.object(play_in_engine, "_parse_launch_flag")`` (and
``_resolve_mo2_dir``) was therefore silently ignored, breaking the pre-split
patch contract that CLI/tests rely on.

These tests fail on the split without the fix and pass once the facade names
are used by the live handler.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import play_in_engine  # noqa: E402


class TestPlayInEngineFacadePatchSeam(unittest.TestCase):
    def _run_handle(self, root: Path, body: dict, *, parse=None, resolve=None):
        cache_ltx = root / "cache" / "studio_play_here.ltx"
        cache_lua = root / "cache" / "studio_play_here.script"
        cache_ltx.parent.mkdir(parents=True, exist_ok=True)
        cache_ltx.write_text("ltx", encoding="utf-8")
        cache_lua.write_text("lua", encoding="utf-8")

        patches = [
            mock.patch.object(
                play_in_engine.settings_service, "load_settings",
                return_value={}),
            mock.patch.object(
                play_in_engine._sync, "stage_scripts",
                return_value=(cache_ltx, cache_lua)),
            mock.patch.object(
                play_in_engine._sync, "sync_mo2_live_mod",
                return_value=(False, "test-skip", cache_ltx, cache_lua)),
            mock.patch.object(
                play_in_engine._sync, "sync_direct_gamedata",
                return_value=(False, "test-skip", cache_ltx, cache_lua)),
        ]
        if parse is not None:
            patches.append(mock.patch.object(
                play_in_engine, "_parse_launch_flag", parse))
        if resolve is not None:
            patches.append(mock.patch.object(
                play_in_engine, "_resolve_mo2_dir", resolve))
        for patcher in patches:
            patcher.start()
        self.addCleanup(lambda: [p.stop() for p in reversed(patches)])
        return play_in_engine.handle_play_in_engine(body)

    def test_handle_uses_facade_parse_launch_flag(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            calls = []

            def fake_parse(value):
                calls.append(value)
                return False, None

            out = self._run_handle(
                root,
                {"level": "l01_escape", "launch": "maybe"},
                parse=fake_parse,
            )
            self.assertEqual(
                calls, ["maybe"],
                "handle_play_in_engine ignored the facade "
                "_parse_launch_flag patch",
            )
            self.assertNotEqual(out.get("code"), "INVALID_LAUNCH_FLAG")
            self.assertFalse(out["launched"])

    def test_handle_uses_facade_resolve_mo2_dir(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            fake_mo2 = root / "fake-mo2"
            (fake_mo2 / "profiles" / "Default").mkdir(parents=True)
            (fake_mo2 / "ModOrganizer.exe").write_bytes(b"fake")
            (fake_mo2 / "profiles" / "Default" / "modlist.txt").write_text(
                "+Some\n", encoding="utf-8")
            calls = []

            def fake_resolve(raw):
                calls.append(raw)
                return fake_mo2

            out = self._run_handle(
                root,
                {"level": "l01_escape", "launch": False,
                 "mo2_path": "/does/not/matter",
                 "mo2_profile": "Default"},
                resolve=fake_resolve,
            )
            self.assertEqual(
                calls, ["/does/not/matter"],
                "handle_play_in_engine ignored the facade "
                "_resolve_mo2_dir patch",
            )
            self.assertEqual(out["mo2_dir"], str(fake_mo2))
            self.assertTrue(out["ok"], out)


if __name__ == "__main__":
    unittest.main()
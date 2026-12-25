#!/usr/bin/env python3
"""Regression tests for fresh-install honesty and repo cache isolation."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

import export_service  # noqa: E402
import spawn_check_service as scs  # noqa: E402
from lib.studio_cache_isolation import isolated_db0_cache_dir  # noqa: E402


def _read_fe(rel: str) -> str:
    return (FE / rel).read_text(encoding="utf-8")


class TestWorldTabFreshInstallHonesty(unittest.TestCase):
    def test_map_tab_does_not_fallback_load_escape_without_mount(self):
        ui = _read_fe("modules/map_viewport_ui.js")
        switch = ui[ui.index("export function switchTab(tab)"):]
        switch = switch[: switch.index("window.switchTab = switchTab;")]
        self.assertIn("getLoadableLevelKeys()", switch)
        self.assertNotIn("|| 'l01_escape'", switch)
        self.assertIn("showWorldTabNoLevelEmptyState", switch)

    def test_bootstrap_respects_mount_before_autoload(self):
        boot = _read_fe("modules/map_viewport_bootstrap.js")
        self.assertIn("isWorldDataMounted()", boot)
        self.assertNotIn("spInit.get('level') || 'l01_escape'", boot)


class TestPreflightSpawnHonestyEmptyAnomalyPath(unittest.TestCase):
    def test_spawn_check_reports_unconfigured_path_not_slash_db(self):
        fake_vfs = mock.Mock()
        fake_vfs.anomaly_path = ""
        fake_vfs.total_archives = 0
        fake_vfs.entries = {}
        with mock.patch.object(scs.db0_vfs, "get_global_vfs", return_value=fake_vfs), \
             mock.patch.object(scs, "_hermetic_e2e_loose_level", return_value=(False, None)):
            res = scs.run_spawn_and_load_check({})
        vfs_check = [c for c in res["checks"] if c["code"] == "ANOMALY_PATH_UNCONFIGURED"]
        self.assertEqual(len(vfs_check), 1)
        self.assertIn("installation path is not configured", vfs_check[0]["msg_en"])
        self.assertNotIn("/db.", vfs_check[0]["msg_en"])

    def test_preflight_includes_unconfigured_anomaly_message(self):
        fake_vfs = mock.Mock()
        fake_vfs.anomaly_path = ""
        fake_vfs.total_archives = 0
        fake_vfs.entries = {}
        with mock.patch.object(export_service, "get_global_vfs", return_value=fake_vfs), \
             mock.patch.object(
                 export_service, "_validate_quest_edits_for_export",
                 return_value={"ok": True, "errors": [], "warnings": []}), \
             mock.patch.object(
                 export_service, "run_spawn_and_load_check",
                 return_value={
                     "ok": False,
                     "checks": [{
                         "status": "FAIL",
                         "code": "ANOMALY_PATH_UNCONFIGURED",
                         "msg_en": "S.T.A.L.K.E.R. Anomaly 1.5.3 installation path is not configured.",
                         "msg_ru": "",
                     }],
                 }):
            out = export_service.run_preflight_check({})
        msgs = " ".join(
            e.get("message_en", "") for c in out.get("checks", []) for e in c.get("errors", []))
        self.assertIn("installation path is not configured", msgs)
        self.assertNotIn("No packed .db0 archives found at /db", msgs)


class TestDefaultProjectQuestItems(unittest.TestCase):
    def test_tracked_custom_quest_items_has_no_qa_leftovers(self):
        data = json.loads((ROOT / "index" / "custom_quest_items.json").read_text(encoding="utf-8"))
        ids = {item.get("section_id") for item in data.get("items", [])}
        self.assertNotIn("qa_test_convoy_transceiver", ids)
        self.assertNotIn("custom_quest_item", ids)
        self.assertEqual(data.get("count"), 0)


class TestRepoStudioCacheIsolation(unittest.TestCase):
    def test_e2e_fixture_setup_leaves_repo_studio_cache_clean(self):
        proc = subprocess.run(
            [sys.executable, "tests/lib/e2e_fixture_setup.py"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        alife = ROOT / ".studio_cache" / "vfs_mount" / "configs" / "alife.ltx"
        if alife.is_file():
            self.assertNotIn("; E2E fixture", alife.read_text(encoding="utf-8", errors="replace"))

    def test_build_index_does_not_write_repo_db0_vfs_index(self):
        import db0_vfs

        repo_index = ROOT / ".studio_cache" / "db0_vfs_index.json"
        before = repo_index.read_bytes() if repo_index.is_file() else None
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            inst = tmp / "anomaly"
            (inst / "db").mkdir(parents=True)
            (inst / "db" / "configs.db0").write_bytes(b"\x00" * 128)
            with isolated_db0_cache_dir(tmp / "cache"):
                vfs = db0_vfs.AnomalyDb0VFS(str(inst))
                vfs.build_index()
                self.assertTrue((tmp / "cache" / "db0_vfs_index.json").is_file())
        after = repo_index.read_bytes() if repo_index.is_file() else None
        self.assertEqual(before, after)

    def test_repo_cache_has_no_tmp_mount_marker_leak(self):
        cache = ROOT / ".studio_cache"
        if not cache.is_dir():
            return
        for marker in cache.rglob(".vfs_mount_v1.json"):
            text = marker.read_text(encoding="utf-8", errors="replace")
            self.assertNotIn('"/tmp/', text, str(marker))
            self.assertNotIn("'/tmp/", text, str(marker))


class TestSmallUxFixes(unittest.TestCase):
    def test_windows_path_placeholders_use_escaped_backslashes(self):
        modal = _read_fe("modules/settings_modal.js")
        self.assertIn('placeholder="C:\\\\Games\\\\Anomaly-1.5.3', modal)
        self.assertNotRegex(
            modal,
            r'placeholder="C:\\Games\\Anomaly-1\.5\.3',
        )

    def test_console_spawn_check_avoids_doubled_level_prefix(self):
        panel = _read_fe("modules/console_panel.js")
        self.assertIn('l.category === "spawn_check"', panel)

    def test_quest_validation_empty_graph_is_not_ok(self):
        val = _read_fe("modules/quest_graph_validation.js")
        self.assertIn('badge.textContent = "No nodes"', val)

    def test_pick_badge_default_is_not_click_selection_ready(self):
        html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="pickTypeBadge">No selection', html)


if __name__ == "__main__":
    unittest.main()
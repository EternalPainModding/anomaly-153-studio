from pro_tabs_sources import read_pro_tabs_js
"""Paket AS: corrupt index/meta files must not degrade silently.

Next layer after Paket AR.  A corrupt game_graph_gvids.json made
every placement GVID 0 with no signal (and malformed entries
crashed the lookup); a corrupt legacy spawn-claim meta counted as
"unclaimed" and shipped another project's spawns into the active
project's export; the export gate silently validated against
l01_escape when the active level was unreadable; the spawns
summary silently dropped files past its 512 cap; a corrupt VFS
mount marker silently forced a full remount; a corrupt project
autosave read as 0 objects/quests in the project list.  Frontend:
Play-mode audio failures and tab-switch handler failures were
swallowed.
"""
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

from v010_sources import read_v010_alpha_js
ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
sys.path.insert(0, str(ROOT / "backend"))


def read(name):
    return (FE / name).read_text(encoding="utf-8")


class TestGvidIndexHonesty(unittest.TestCase):
    def _lookup(self, td, content):
        import ai_graph
        base = pathlib.Path(td)
        (base / "index").mkdir(parents=True, exist_ok=True)
        if content is not None:
            (base / "index" / "game_graph_gvids.json").write_text(
                content, encoding="utf-8")
        old = (ai_graph.STUDIO_DIR, ai_graph.INDEX_DIR,
               ai_graph._GAME_GRAPH_GVID_CACHE,
               ai_graph._GAME_GRAPH_GVID_STATUS)
        ai_graph.STUDIO_DIR = base
        ai_graph.INDEX_DIR = base / "index"
        ai_graph.invalidate_ai_graph_caches()
        try:
            with self.assertLogs("ai_graph", level="WARNING") \
                    if content and "{" in content[:1] and \
                    "by_level" not in content else \
                    _NoLog(self):
                return ai_graph.lookup_exact_game_vertex_id(
                    "l01_escape", 0.0, 0.0, 0.0)
        finally:
            (ai_graph.STUDIO_DIR, ai_graph.INDEX_DIR,
             ai_graph._GAME_GRAPH_GVID_CACHE,
             ai_graph._GAME_GRAPH_GVID_STATUS) = old

    def test_corrupt_index_is_named_not_plain_zero(self):
        with tempfile.TemporaryDirectory() as td:
            out = self._lookup(td, "{not json")
            self.assertEqual(out["game_vertex_id"], 0)
            self.assertTrue(
                out["gvid_index_status"].startswith("corrupt"))
            self.assertIn("corrupt", out["gvid_unavailable_reason"])

    def test_missing_index_and_malformed_entries(self):
        with tempfile.TemporaryDirectory() as td:
            out = self._lookup(td, None)
            self.assertEqual(out["gvid_index_status"], "missing")
        with tempfile.TemporaryDirectory() as td:
            payload = json.dumps({"by_level": {"l01_escape": [
                {"gvid": 7, "local_pos": [1, 2, 3]},
                {"gvid": "x", "local_pos": [0, 0, 0]},
                {"nope": True},
                "junk",
            ]}})
            out = self._lookup(td, payload)
            # Valid entry still resolves; malformed ones are
            # skipped + counted, not a crash.
            self.assertEqual(out["game_vertex_id"], 7)
            self.assertIn("3 malformed", out["gvid_index_status"])


class _NoLog:
    def __init__(self, case):
        self.case = case

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class TestLegacySpawnClaimHonesty(unittest.TestCase):
    def _collect(self, td, meta_content):
        import export_bundle
        root = pathlib.Path(td)
        legacy = root / ".studio_cache" / "spawns_parsed"
        legacy.mkdir(parents=True)
        (legacy / "l01_escape_spawns.json").write_text(
            "[]", encoding="utf-8")
        if meta_content is not None:
            (legacy / "l01_escape_spawns.meta.json").write_text(
                meta_content, encoding="utf-8")
        old = export_bundle.project_scope.active_project_id
        export_bundle.project_scope.active_project_id = \
            lambda: "mine"
        try:
            return export_bundle.collect_spawn_overrides(
                root, "mine")
        finally:
            export_bundle.project_scope.active_project_id = old

    def test_corrupt_meta_excludes_and_warns(self):
        with tempfile.TemporaryDirectory() as td:
            out = self._collect(td, "{corrupt")
            self.assertEqual(out["levels"], {})
            codes = [w["code"] for w in out["warnings"]]
            self.assertIn("SPAWN_OVERRIDE_LEGACY_META_CORRUPT",
                          codes)
            self.assertNotIn("SPAWN_OVERRIDE_LEGACY_UNCLAIMED",
                             codes)

    def test_missing_meta_keeps_legacy_assumption(self):
        with tempfile.TemporaryDirectory() as td:
            out = self._collect(td, None)
            self.assertIn("l01_escape", out["levels"])
            codes = [w["code"] for w in out["warnings"]]
            self.assertIn("SPAWN_OVERRIDE_LEGACY_UNCLAIMED", codes)

    def test_other_project_claim_stays_excluded_quietly(self):
        with tempfile.TemporaryDirectory() as td:
            out = self._collect(
                td, json.dumps({"project": "other"}))
            self.assertEqual(out["levels"], {})
            codes = [w["code"] for w in out["warnings"]]
            self.assertNotIn("SPAWN_OVERRIDE_LEGACY_META_CORRUPT",
                             codes)


class TestSummaryMarkerProjectHonesty(unittest.TestCase):
    def test_spawns_summary_cap_is_named(self):
        import studio_context
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            parsed = base / "parsed"
            cache = base / "cache"
            parsed.mkdir()
            cache.mkdir()
            for i in range(513):
                (parsed / f"lvl{i:03d}_spawns.json").write_text(
                    "[]", encoding="utf-8")
            old = (studio_context.SPAWNS_PARSED_DIR,
                   studio_context.SPAWNS_CACHE_DIR)
            studio_context.SPAWNS_PARSED_DIR = parsed
            studio_context.SPAWNS_CACHE_DIR = cache
            try:
                with self.assertLogs("studio_context",
                                     level="WARNING"):
                    out = studio_context._load_spawns_summary()
            finally:
                (studio_context.SPAWNS_PARSED_DIR,
                 studio_context.SPAWNS_CACHE_DIR) = old
            self.assertEqual(len(out["levels"]), 512)
            self.assertEqual(out["truncated_files"], 1)

    def test_corrupt_mount_marker_logs_once(self):
        import db0_vfs
        with tempfile.TemporaryDirectory() as td:
            mount = pathlib.Path(td)
            (mount / db0_vfs._MOUNT_MARKER_NAME).write_text(
                "{corrupt", encoding="utf-8")
            db0_vfs._MARKER_CACHE.pop(
                str(mount / db0_vfs._MOUNT_MARKER_NAME), None)
            with self.assertLogs("db0_vfs", level="WARNING") as cm:
                self.assertEqual(
                    db0_vfs._read_mount_marker(mount), {})
            self.assertEqual(len(cm.output), 1)
            # Cached: second read of the same marker version
            # does not spam the log again.
            with self.assertNoLogs("db0_vfs", level="WARNING"):
                self.assertEqual(
                    db0_vfs._read_mount_marker(mount), {})

    def test_corrupt_autosave_counts_flagged_and_snapshot_cap(self):
        import project_service
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            proj = base / "proj"
            (proj / "autosave").mkdir(parents=True)
            (proj / "autosave" / "state_latest.json").write_text(
                "{corrupt", encoding="utf-8")
            snaps = proj / "snapshots"
            snaps.mkdir()
            for i in range(17):
                (snaps / f"s{i:02d}.json").write_text(
                    "{}", encoding="utf-8")
            old = project_service.PROJECTS_DIR
            project_service.PROJECTS_DIR = base
            try:
                with self.assertLogs("project_service",
                                     level="WARNING"):
                    out = project_service.get_project_summary(
                        "proj", "other")
            finally:
                project_service.PROJECTS_DIR = old
            self.assertIn("autosave unreadable",
                          out["stats_warning"])
            self.assertEqual(out["stats"]["snapshots_count"], 17)
            self.assertEqual(out["snapshots_returned"], 15)
            self.assertTrue(out["snapshots_truncated"])


class TestFrontendHonesty(unittest.TestCase):
    def test_audio_helper_under_node(self):
        audio = read("modules/pie_audio.js")
        start = audio.index("function noteAudioUnavailable()")
        end = audio.index("export function ensureAudioContext", start)
        helper = audio[start:end]
        code = f"""
global.window = {{ toasts: [],
  showStudioToast: (m, e) => window.toasts.push([m, e]) }};
{helper}
noteAudioUnavailable();
noteAudioUnavailable();
console.log(JSON.stringify(window.toasts));
"""
        proc = subprocess.run(["node", "-e", code],
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=30)
        self.assertEqual(proc.returncode, 0,
                         proc.stdout + proc.stderr)
        toasts = json.loads(proc.stdout)
        self.assertEqual(len(toasts), 1)
        self.assertIn("sound unavailable", toasts[0][0])
        self.assertTrue(toasts[0][1])

    def test_wiring_pins(self):
        audio = read("modules/pie_audio.js")
        self.assertIn("resumed.catch(noteAudioUnavailable)", audio)
        self.assertNotIn("audioCtx.resume().catch(() => {})", audio)
        tabs = read_pro_tabs_js()
        self.assertNotIn("try { origSwitch(tabId); } catch (_e) {}",
                         tabs)
        self.assertIn("_tabSwitchFallbackToastShown", tabs)
        nav = read("modules/studio_segment_nav_core.js")
        self.assertIn("_tabSwitchFallbackToastShown", nav)
        v010 = read_v010_alpha_js()
        PM = read("modules/project_manager.js")
        # M2.3 slice 15: the project-list stats-warning rendering moved with
        # the Project Workspace Manager modal into project_manager.js;
        # v010 keeps only the thin call-time delegate.
        self.assertIn("Counts unreliable:", PM)
        self.assertIn("p.stats_warning", PM)
        quest = (ROOT / "backend" / "quest_logic_service.py") \
            .read_text(encoding="utf-8")
        self.assertIn("validation ran "
                      "against l01_escape",
                      quest)


if __name__ == "__main__":
    unittest.main()

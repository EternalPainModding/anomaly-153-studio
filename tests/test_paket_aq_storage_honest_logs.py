"""Paket AQ: storage that cannot kill the UI + named silent spots.

Next layer after Paket AP.  Frontend: localStorage throws in
blocked/private contexts and when full; the language init
(index.html inline + studio_v010_alpha top level), inspector
width and every Play-in-Engine preference were unguarded, so a
throwing storage aborted whole scripts or silently lost prefs.
New shared studioStorageGet/Set (studio_utils, loaded first):
fallback/false + one session-only toast.  Backend: OGF texture
list capped at 30 without a total; corrupt/non-list spawn
summary files counted as 0 silently; VFS/texture/atlas/export-
gate/hot-reload failures swallowed by except: pass now log.
"""
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
from frontend_shell_sources import read_shell_js

from v010_sources import read_v010_alpha_js
ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"
sys.path.insert(0, str(ROOT / "backend"))


def read(name):
    return (FE / name).read_text(encoding="utf-8")


class TestStorageHelper(unittest.TestCase):
    def test_helper_under_node(self):
        code = f"""
global.window = {{ toasts: [],
  showStudioToast: (m, e) => window.toasts.push([m, e]) }};
const u = require({json.dumps(str(FE / "studio_utils.js"))});
const out = {{}};
const mem = {{ d: {{}}, getItem(k) {{ return k in this.d ? this.d[k] : null; }},
              setItem(k, v) {{ this.d[k] = v; }} }};
out.missing = u.studioStorageGet("lang", "en", mem);
out.set_ok = u.studioStorageSet("lang", "ru", mem);
out.roundtrip = u.studioStorageGet("lang", "en", mem);
const boom = {{ getItem() {{ throw new Error("blocked"); }},
                setItem() {{ throw new Error("quota"); }} }};
out.boom_get = u.studioStorageGet("lang", "en", boom);
out.boom_set = u.studioStorageSet("lang", "ru", boom);
out.boom_set2 = u.studioStorageSet("width", "420", boom);
out.toasts = window.toasts;
console.log(JSON.stringify(out));
"""
        proc = subprocess.run(["node", "-e", code],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        out = json.loads(proc.stdout)
        self.assertEqual(out["missing"], "en")
        self.assertTrue(out["set_ok"])
        self.assertEqual(out["roundtrip"], "ru")
        self.assertEqual(out["boom_get"], "en")
        self.assertFalse(out["boom_set"])
        self.assertFalse(out["boom_set2"])
        # Exactly one toast for the whole session of failures.
        self.assertEqual(len(out["toasts"]), 1)
        self.assertIn("session only", out["toasts"][0][0])
        self.assertTrue(out["toasts"][0][1])

    def test_unguarded_sites_routed_through_helper(self):
        index = read_shell_js()
        self.assertIn("window.studioStorageGet('anomaly_studio_lang'",
                      index)
        self.assertIn("window.studioStorageSet('anomaly_studio_lang'",
                      index)
        v010 = read_v010_alpha_js()
        qi = read("modules/quest_inspector.js")
        self.assertIn('window.studioStorageGet("anomaly_studio_lang"',
                      v010)
        # M2.3 slice 20: the inspector width storage moved verbatim into the
        # extracted module (storageGet/storageSet + the anomaly_qinspector_width
        # key); v010 keeps only the thin call-time delegate.
        self.assertIn("anomaly_qinspector_width", qi)
        self.assertIn("storageGet(STORAGE_KEY", qi)
        self.assertIn("storageSet(STORAGE_KEY", qi)
        self.assertIn("window.studioQuestInspector?.init()", v010)
        self.assertNotIn("qInspectorSplitter", v010)
        pie = read("studio_play_mode.js")
        ui = read("modules/pie_ui.js")
        # Thin shell: no direct localStorage in the monolith shell;
        # storage calls live in the PIE UI module.
        self.assertNotIn("localStorage.", pie)
        self.assertIn('studioStorageGet("studio_pie_launch_mode"', ui)
        self.assertIn('studioStorageSet("studio_pie_launch_mode"', ui)
        self.assertIn('studioStorageSet("studio_pie_mo2_path"', ui)


class TestBackendHonesty(unittest.TestCase):
    def test_ogf_texture_cap_counted(self):
        src = (ROOT / "backend" / "ogf_geometry.py").read_text(encoding="utf-8")
        self.assertIn('"textures_total": len(textures)', src)
        self.assertIn('"textures_truncated": len(textures) > 30', src)

    def test_corrupt_spawn_summary_logged_not_silent_zero(self):
        import studio_context
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            (d / "good_spawns.json").write_text("[1, 2, 3]", encoding="utf-8")
            (d / "bad_spawns.json").write_text("{not json", encoding="utf-8")
            (d / "obj_spawns.json").write_text('{"a": 1}', encoding="utf-8")
            old = (studio_context.SPAWNS_PARSED_DIR,
                   studio_context.SPAWNS_CACHE_DIR)
            studio_context.SPAWNS_PARSED_DIR = d
            studio_context.SPAWNS_CACHE_DIR = d / "none"
            try:
                with self.assertLogs("studio_context",
                                     level="WARNING") as logs:
                    summary = studio_context._load_spawns_summary()
            finally:
                (studio_context.SPAWNS_PARSED_DIR,
                 studio_context.SPAWNS_CACHE_DIR) = old
        self.assertEqual(summary["levels"]["good"]["spawns"], 3)
        self.assertEqual(summary["levels"]["bad"]["spawns"], 0)
        self.assertEqual(summary["total_spawns"], 3)
        joined = "\n".join(logs.output)
        self.assertIn("bad_spawns.json unreadable", joined)
        self.assertIn("obj_spawns.json is not a list", joined)

    def test_former_silent_passes_now_log(self):
        checks = {
            "backend/texture_pipeline.py": [
                "VFS texture lookup failed",
                "Texture disk-cache write failed",
                "Texture decode failed",
                "Terrain mask ensure failed"],
            "backend/level_geometry.py": [
                "Atlas disk-cache write failed"],
            "backend/export_bundle.py": [
                "Quest-item template list unavailable"],
            "backend/debug_console_service.py": [
                "Config-index clear failed during"],
            "backend/ogf_geometry.py": [
                "ensure_vfs_file failed for meshes/"],
        }
        for rel, needles in checks.items():
            src = (ROOT / rel).read_text(encoding="utf-8")
            for needle in needles:
                self.assertIn(needle, src, f"{rel}: {needle}")


if __name__ == "__main__":
    unittest.main()

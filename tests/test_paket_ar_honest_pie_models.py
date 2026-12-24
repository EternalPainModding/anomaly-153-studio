"""Paket AR: honest Play-in-Engine sync + model/pointer-lock failures.

Next layer after Paket AQ.  The MO2 live-mod sync in
play_in_engine ended in ``except Exception: pass`` while the
payload/UI claimed "Teleport hook synchronized" -- a failed write
(read-only MO2 folder, missing modlist.txt) launched the game
with a stale/missing teleport hook and said nothing.  Placed
objects and the placement ghost silently stayed wireframe
cage/ring when their OGF failed (spawn models already toast
since Paket AO), pointer-lock failures in Play mode were
swallowed, and the gizmo world/local preference still used raw
localStorage with a silent session-only fallback (missed in AQ).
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


class TestMo2SyncHonesty(unittest.TestCase):
    def _run(self, td, *, modlist=True, block_mods=False,
             launch=False):
        import play_in_engine
        base = pathlib.Path(td)
        root = base / "anomaly"
        unpacked = base / "unpacked"
        mo2 = base / "mo2"
        (mo2 / "profiles" / "Default").mkdir(parents=True)
        (mo2 / "ModOrganizer.exe").write_bytes(b"MZ")
        if modlist:
            (mo2 / "profiles" / "Default" / "modlist.txt").write_text(
                "# header\n+SomeMod\n", encoding="utf-8")
        if block_mods:
            (mo2 / "mods").mkdir()
            (mo2 / "mods" / "ZZZ_Anomaly_Studio_Live_PIE").write_text(
                "not a directory", encoding="utf-8")
        old = (play_in_engine.ROOT, play_in_engine.UNPACKED_DIR)
        play_in_engine.ROOT = root
        play_in_engine.UNPACKED_DIR = unpacked
        try:
            return play_in_engine.handle_play_in_engine({
                "level": "l01_escape",
                "position": [1, 2, 3],
                "launch_mode": "mo2",
                "mo2_path": str(mo2),
                "mo2_profile": "Default",
                "launch": launch,
            }), mo2
        finally:
            play_in_engine.ROOT, play_in_engine.UNPACKED_DIR = old

    def test_sync_success_is_reported_and_mod_enabled(self):
        with tempfile.TemporaryDirectory() as td:
            out, mo2 = self._run(td)
            self.assertTrue(out["ok"])
            self.assertTrue(out["mo2_synced"])
            self.assertIsNone(out["mo2_sync_error"])
            modlist = (mo2 / "profiles" / "Default"
                       / "modlist.txt").read_text(encoding="utf-8")
            self.assertIn("+ZZZ_Anomaly_Studio_Live_PIE", modlist)
            live = (mo2 / "mods" / "ZZZ_Anomaly_Studio_Live_PIE"
                    / "gamedata" / "scripts" / "studio_play_here.script")
            self.assertTrue(live.is_file())

    def test_missing_modlist_is_named_not_synchronized(self):
        with tempfile.TemporaryDirectory() as td:
            out, _mo2 = self._run(td, modlist=False)
            self.assertFalse(out["mo2_synced"])
            self.assertIn("modlist.txt not found",
                          out["mo2_sync_error"])
            self.assertIn("not enabled", out["mo2_sync_error"])

    def test_write_failure_is_named_and_launch_refused(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertLogs("play_in_engine", level="WARNING"):
                out, _mo2 = self._run(td, block_mods=True, launch=True)
            self.assertFalse(out["mo2_synced"])
            self.assertTrue(out["mo2_sync_error"])
            self.assertFalse(out["launched"])
            self.assertIn("Not launched", out["launch_error"])
            self.assertIn("stale", out["launch_error"])


class TestFrontendHonesty(unittest.TestCase):
    def test_pointer_lock_helper_under_node(self):
        src = read("modules/pie_audio.js")
        start = src.index("function requestStudioPointerLock")
        end = src.index("export function noteAudioUnavailable", start)
        helper = src[start:end]
        code = f"""
global.window = {{ toasts: [],
  showStudioToast: (m, e) => window.toasts.push([m, e]) }};
{helper}
const out = {{}};
requestStudioPointerLock({{ requestPointerLock() {{
  return Promise.reject(new Error("denied")); }} }});
requestStudioPointerLock({{ requestPointerLock() {{
  throw new Error("denied sync"); }} }});
requestStudioPointerLock(null);
requestStudioPointerLock({{}});
setTimeout(() => {{
  out.toasts = window.toasts;
  console.log(JSON.stringify(out));
}}, 20);
"""
        proc = subprocess.run(["node", "-e", code],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        out = json.loads(proc.stdout)
        # Both failure shapes, exactly one toast, drag fallback named.
        self.assertEqual(len(out["toasts"]), 1)
        self.assertIn("Pointer lock unavailable", out["toasts"][0][0])
        self.assertIn("drag", out["toasts"][0][0])
        self.assertTrue(out["toasts"][0][1])

    def test_wiring_pins(self):
        engine = read("modules/pie_engine.js")
        ai = read("modules/pie_ai.js")
        self.assertIn("data.mo2_sync_error", engine)
        self.assertIn("teleport hook NOT synchronized", engine)
        self.assertNotIn("catch (e) {}\n }\n\n queryNearestAiNode", ai)
        v010 = read_v010_alpha_js()
        ghost = read("modules/placement_ghost.js")
        render = read("modules/placement_render.js")
        self.assertIn("Placement ghost model could not be loaded", ghost)
        self.assertIn("_ghostModelToastSeen", ghost)
        self.assertIn("Some placed-object models failed to load", render)
        self.assertIn("_placedModelToastLevel", render)
        self.assertIn("placedModelFailed(); return;", render)
        index = read_shell_js()
        self.assertIn(
            "window.studioStorageGet('anomaly_studio_gizmo_space'",
            index)
        # gizmo space persistence lives in map_viewport_view.js
        # (applyGizmoSpace), not inline in the thin shell.
        view = (ROOT / "frontend" / "modules" / "map_viewport_view.js"
                ).read_text(encoding="utf-8")
        self.assertIn(
            "window.studioStorageSet('anomaly_studio_gizmo_space'",
            view)
        self.assertNotIn(
            "localStorage.getItem('anomaly_studio_gizmo_space')",
            index)
        self.assertNotIn(
            "localStorage.setItem('anomaly_studio_gizmo_space',",
            index)
        # Handbook prose removed 2026-12-21 (shortcuts only).


if __name__ == "__main__":
    unittest.main()

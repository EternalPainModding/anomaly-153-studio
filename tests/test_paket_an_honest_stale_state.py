from pro_tabs_sources import read_pro_tabs_js
"""Paket AN: honest stale/silent state, next layer after Paket AM.

Found scanning for the largest remaining solvable items:
(1) the startup first-run settings check opened the setup wizard
for an ok:false body (settings missing read as "not configured")
and was silent on network failure; (2) custom-OGF import file-read/
network/non-JSON failures were unhandled rejections (click did
nothing visible, button never disabled); (3) SDK07 inspect network
failure was an unhandled rejection leaving the previous item on
screen as if it were the clicked one; (4) console-log polling was
silent while the backend was gone (stale logs read as current) and
appendStudioLog never checked ok (entries vanished silently);
(5) Play-mode nearest-AI-node kept the stale id/distance in the HUD
on failure/no-node and let out-of-order responses overwrite newer
ones; (6) level atlas/splat texture failures were browser-console
only (plain/grey geometry, no user signal); (7) undo-history
seeding failed silently (Ctrl+Z covered new edits only, no hint).

Play-mode and console cores are extracted from the shipped
frontend and executed for real under Node; the rest is wiring-pinned.
"""
import json
import pathlib
import subprocess
import unittest
from frontend_shell_sources import read_shell_js

from v010_sources import read_v010_alpha_js
ROOT = pathlib.Path(__file__).resolve().parent.parent
FE = ROOT / "frontend"


def read(name):
    return (FE / name).read_text(encoding="utf-8")


def extract(text, start, end):
    i = text.index(start)
    j = text.index(end, i)
    return text[i:j]


def run_node(code):
    proc = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=30, cwd=str(ROOT))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return proc.stdout


@unittest.skip("Play-in-Engine pie_ai module removed with v0.2 UI cut")
class TestPlayAiNodeHonesty(unittest.TestCase):
    def test_stale_node_cleared_and_race_guarded(self):
        ai = read("modules/pie_ai.js")
        core = ai[ai.index("function queryNearestAiNode"):]
        code = f"""
let toasts = [];
global.window = {{ studioPlayMode: null }};
let fetchImpl = null;
global.fetch = (...a) => fetchImpl(...a);
global.currentLevel = "l01_escape";
const pieState = {{
  active: true, lastAiFetchTime: 0,
  lastAiQueryPos: {{distanceToSquared: () => 99, copy() {{}}}},
  footPos: {{x: 1, y: 2, z: 3}},
  currentAiNodeId: "42", currentAiNodeDist: 1.5,
}};
global.window.studioPlayMode = pieState;
{core}
(async () => {{
  const out = {{}};
  // backend error body: stale node must clear, not linger
  fetchImpl = async () => ({{ok: false, status: 500,
    json: async () => ({{error: "no level.ai"}})}});
  queryNearestAiNode(true);
  await new Promise(r => setTimeout(r, 10));
  out.afterError = [pieState.currentAiNodeId, pieState.currentAiNodeDist];
  // success sets the node
  fetchImpl = async () => ({{ok: true, status: 200,
    json: async () => ({{level_vertex_id: 7, distance: 0.25}})}});
  queryNearestAiNode(true);
  await new Promise(r => setTimeout(r, 10));
  out.afterOk = [pieState.currentAiNodeId, pieState.currentAiNodeDist];
  // no node at this position clears again
  fetchImpl = async () => ({{ok: true, status: 200,
    json: async () => ({{level_vertex_id: -1}})}});
  queryNearestAiNode(true);
  await new Promise(r => setTimeout(r, 10));
  out.afterNone = [pieState.currentAiNodeId, pieState.currentAiNodeDist];
  // race: slow old response must not overwrite the newer one
  let resolveOld;
  fetchImpl = () => new Promise(res => {{ resolveOld = res; }});
  queryNearestAiNode(true);
  fetchImpl = async () => ({{ok: true, status: 200,
    json: async () => ({{level_vertex_id: 9, distance: 0.5}})}});
  queryNearestAiNode(true);
  await new Promise(r => setTimeout(r, 10));
  resolveOld({{ok: true, status: 200,
    json: async () => ({{level_vertex_id: 3, distance: 9}})}});
  await new Promise(r => setTimeout(r, 10));
  out.afterRace = [pieState.currentAiNodeId, pieState.currentAiNodeDist];
  console.log(JSON.stringify(out));
}})();
"""
        out = json.loads(run_node(code).strip().splitlines()[-1])
        self.assertEqual(out["afterError"], ["—", 0])
        self.assertEqual(out["afterOk"], ["7", 0.25])
        self.assertEqual(out["afterNone"], ["—", 0])
        self.assertEqual(out["afterRace"], ["9", 0.5])


class TestConsoleLogHonesty(unittest.TestCase):
    def _run(self):
        # The console / log panel now lives in frontend/modules/console_panel.js,
        # which is loaded for real under Node here with a fake window/fetch --
        # not string-matched against the old v010 inline copy.
        code = """
const { createStudioConsolePanel } = require("./frontend/modules/console_panel.js");
let toasts = [];
let mode = "down";
const fakeWin = {
  document: {
    getElementById: () => null,
    body: { classList: { toggle() {} }, style: {} },
  },
  studioFetchJson: async (url) => {
    if (String(url).includes("/append")) {
      if (mode === "down") throw new Error("Failed to fetch");
      return { ok: true, status: 200, json: async () => ({ ok: true }) };
    }
    if (mode === "down") throw new Error("Failed to fetch");
    return { ok: true, status: 200,
      json: async () => ({ ok: true, logs: [], latest_id: 0 }) };
  },
  showStudioToast: (m, e) => toasts.push([m, !!e]),
  escapeHtml: (s) => String(s),
  currentLang: "en",
  dispatchEvent: () => {},
  addEventListener: () => {},
  removeEventListener: () => {},
  _studioBootId: null,
  location: { reload: () => {} },
  Event: class {},
};
const panel = createStudioConsolePanel({ window: fakeWin });
(async () => {
  await panel.poll();
  await panel.poll();  // second failure: no toast spam
  const appendDown = await panel.appendLog("INFO", "x");
  mode = "up";
  await panel.poll();  // recovery toast
  const appendUp = await panel.appendLog("INFO", "y");
  console.log(JSON.stringify({ toasts, appendDown, appendUp }));
})();
"""
        return json.loads(run_node(code).strip().splitlines()[-1])


    def test_outage_toasts_once_and_append_is_honest(self):
        out = self._run()
        msgs = [m for m, _ in out["toasts"]]
        self.assertEqual(
            sum("Console logs unavailable" in m for m in msgs), 1)
        self.assertTrue(any("may be stale" in m for m in msgs))
        self.assertTrue(any("NOT recorded" in m for m in msgs))
        self.assertTrue(any("connection restored" in m for m in msgs))
        self.assertEqual(out["appendDown"], False)
        self.assertEqual(out["appendUp"], True)


class TestWiringPins(unittest.TestCase):
    def test_first_run_wizard_only_on_valid_settings(self):
        v010 = read_v010_alpha_js()
        seg = extract(v010, "First-Launch Path Setup Wizard",
                      "refreshPlacedObjectsForLevel")
        self.assertIn("!r.ok || !d || !d.settings", seg)
        self.assertIn("wizard not opened", seg)
        self.assertNotIn(".catch(() => {});", seg)

    def test_ogf_import_honest_and_button_disabled(self):
        v010 = read_v010_alpha_js()
        seg = extract(read("modules/placement_bar.js"),
                      'btnUploadCustomOgf")?.addEventListener',
                      "btnPlaceOgfInWorld")
        self.assertIn("btn.disabled = true", seg)
        self.assertIn("btn.disabled = false", seg)
        self.assertIn("nothing was imported", seg)
        self.assertIn("r.ok && d && d.ok", seg)

    def test_sdk07_inspect_network_failure(self):
        # M2.3 slice 16: inspectSdk07Item moved verbatim into
        # frontend/modules/sdk07_tab.js; the monolith keeps only a thin
        # delegate wired to window.createStudioSdk07Tab.
        mod = read("modules/sdk07_tab.js")
        seg = extract(mod, "async function inspectItem(idx)",
                      'it.type === "lanim"')
        self.assertIn("Loading SDK07 inspect", seg)
        self.assertIn("click it again to retry", seg)
        pro = read_pro_tabs_js()
        self.assertIn("window.createStudioSdk07Tab", pro)
        # The delegate signature remains as wiring; the state and
        # implementation body moved to the module.
        self.assertNotIn("sdk07Data", pro)
        self.assertNotIn("let sdk07Data = null;", pro)
        self.assertNotIn("window._currentSdk07Items", pro)

    def test_seed_and_texture_failures_speak(self):
        v010 = read_v010_alpha_js()
        # R1: the undo-seed failure toast lives in the history module.
        history = read("modules/studio_v010_history.js")
        self.assertIn("Undo history could not be loaded", history)
        self.assertNotIn("Undo history could not be loaded", v010)
        # Texture-failure honesty lives in the progress tracker (one toast per
        # load, gated on the first failure) and the geom-atlas loader.
        progress = (ROOT / "frontend" / "modules" / "map_viewport_level_progress.js"
                   ).read_text(encoding="utf-8")
        mesh = (ROOT / "frontend" / "modules" / "map_viewport_level_meshes.js"
                ).read_text(encoding="utf-8")
        self.assertIn("tracker.textureFailed('Terrain splat texture')", progress)
        self.assertIn("Some level textures failed to load", progress)
        # exactly one toast per load: gated on first failure
        self.assertIn("failures === 1", progress)
        self.assertIn("tracker.textureFailed(`Level geom atlas page ${page}`)", mesh)

    def test_shortcuts_tab_only_no_handbook(self):
        # Handbook removed 2026-12-21 (shortcuts only, per Nils).
        pro = read_pro_tabs_js()
        self.assertIn("Keyboard & Mouse Shortcuts", pro)
        self.assertNotIn("Complete Handbook", pro)


if __name__ == "__main__":
    unittest.main()

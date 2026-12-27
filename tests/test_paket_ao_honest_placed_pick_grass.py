from pro_tabs_sources import read_pro_tabs_js
"""Paket AO: honest placed-object/pick/grass/model failures.

Next layer after Paket AN, found by scanning the remaining raw
fetch sites: (1) refreshPlacedObjectsForLevel swallowed network
errors and ignored ok:false bodies -- the previous level's placed
objects stayed on screen as if current; (2) the gizmo transform
commit mutated the local object before the backend confirmed and
died as an unhandled rejection on network/non-JSON failure,
leaving viewport/list diverged from backend state with no
rollback; (3) placed-object delete likewise died silently on
network failure; (4) quest 3D pick network failure was an
unhandled rejection (banner kept saying "click terrain", nothing
said the pick never happened); (5) the 3D-grass toggle reverted
to OFF console-only, with no reason shown; (6) failed spawn 3D
models vanished silently (batch counter already advanced, no
retry this load) and model-texture placeholders were console-only;
(7) blueprint wire connect/disconnect logged via a silent raw
fetch, bypassing Paket AN's honest appendStudioLog.

Placed-object cores are extracted from the shipped frontend and
executed for real under Node; the rest is wiring-pinned.
"""
import json
import os
import pathlib
import subprocess
import tempfile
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
    # ESM (top-level await + dynamic import) so the test can load the
    # standalone placement modules that now live under frontend/modules/.
    import tempfile
    fd, path = tempfile.mkstemp(suffix=".mjs")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(code)
        proc = subprocess.run(
            ["node", path], capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=30)
    finally:
        os.unlink(path)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return proc.stdout


class TestPlacedObjectHonesty(unittest.TestCase):
    def test_refresh_delete_gizmo_cores_under_node(self):
        gizmo_mod = (ROOT / "frontend" / "modules" / "placement_gizmo.js").as_uri()
        crud_mod = (ROOT / "frontend" / "modules" / "placement_crud.js").as_uri()
        level_mod = (ROOT / "frontend" / "modules" / "placement_level.js").as_uri()
        code = f"""
let toasts = [];
let fetchImpl = null;
global.fetch = (...a) => fetchImpl(...a);
global.document = {{ getElementById: () => null }};
global.window = {{
  currentLevel: "l01_escape",
  placedStudioObjects: [{{id: "o1", x: 1, y: 2, z: 3,
                         rot_y: 10, scale: 1}}],
  selectedStudioObjectId: "o1",
  selectedStudioObjectIds: ["o1"],
  showStudioToast: (m, e) => toasts.push([m, e]),
  studioBackendError: (d, s) =>
    (d && (d.error || d.message_en)) || ("HTTP " + s),
  syncStudioObjectGizmoLive: () => {{}},
  selectionRingMesh: null,
  recordPlacedObjectHistory: () => {{}},
  refreshActiveProjectBadge: () => {{}},
  pollConsoleLogs: async () => {{}},
  guardSingleUnlockedSelection: () => true,
  syncPlacedGroupState: () => {{}},
  renderPlaced3DObjectsOnMap: () => {{}},
  syncInspectorToStudioObject: () => {{}},
  pollConsoleLogs: async () => {{}},
  renderPlacedList: () => {{}},
  refreshPlacedEntityListDropdown: () => {{}},
  captureProjectSwitchEpoch: () => "epoch",
  rejectIfStaleProjectResponse: () => null,
}};
window.studioFetchJson = async (url, options) => {{
  const res = await fetchImpl(url, options);
  const data = await res.json();
  if (!res.ok || !data || data.ok === false) {{
    throw new Error(window.studioBackendError(data, res.status));
  }}
  return data;
}};
async function postPlacementAction(body) {{
  try {{
    return await window.studioFetchJson("/api/placement/action", {{
      method: "POST",
      headers: {{ "Content-Type": "application/json" }},
      body: JSON.stringify(body),
    }});
  }} catch (e) {{
    return {{ ok: false, error: String((e && e.message) || e) }};
  }}
}}
await import("{gizmo_mod}");
await import("{crud_mod}");
await import("{level_mod}");
(async () => {{
  const out = {{}};
  const mkVec = (x, y, z) => ({{
    x, y, z,
    set(nx, ny, nz) {{ this.x = nx; this.y = ny; this.z = nz; }},
  }});
  const group = {{
    userData: {{studioObjectId: "o1"}},
    position: mkVec(99, 99, 99),
    rotation: {{y: Math.PI}},
    scale: mkVec(2, 2, 2),
  }};
  // gizmo commit, network dead: rollback + toast, no rejection
  fetchImpl = async () => {{ throw new Error("Failed to fetch"); }};
  let res = await window.commitStudioObjectGizmoTransform(group);
  out.gizmoNet = [res.ok, window.placedStudioObjects[0].x,
                  window.placedStudioObjects[0].rot_y,
                  toasts[toasts.length - 1][0]];
  // gizmo commit, ok:false body: rollback too
  fetchImpl = async () => ({{ok: false, status: 500,
    json: async () => ({{ok: false, error: "locked"}})}});
  res = await window.commitStudioObjectGizmoTransform(group);
  out.gizmoErr = [res.ok, window.placedStudioObjects[0].x,
                  toasts[toasts.length - 1][0]];
  // gizmo commit success reads the group pose (rollback paths reset it)
  group.position.set(99, 99, 99);
  group.rotation.y = Math.PI;
  group.scale.set(2, 2, 2);
  fetchImpl = async () => ({{ok: true, status: 200,
    json: async () => ({{ok: true, changed: true}})}});
  res = await window.commitStudioObjectGizmoTransform(group);
  out.gizmoOk = [res.ok, window.placedStudioObjects[0].x];
  window.placedStudioObjects[0].x = 1;
  // delete, network dead: honest result + toast, object stays
  fetchImpl = async () => {{ throw new Error("Failed to fetch"); }};
  res = await window.deleteSelectedStudio3DObject();
  out.deleteNet = [res.ok, window.placedStudioObjects.length,
                   toasts[toasts.length - 1][0]];
  // delete, non-JSON 500: honest result, object stays
  fetchImpl = async () => ({{ok: false, status: 500,
    json: async () => {{ throw new Error("not json"); }}}});
  res = await window.deleteSelectedStudio3DObject();
  out.delete500 = [res.ok, window.placedStudioObjects.length,
                   toasts[toasts.length - 1][0]];
  // refresh, ok:false body: toast "may be stale", list untouched
  const before = window.placedStudioObjects;
  fetchImpl = async () => ({{ok: false, status: 500,
    json: async () => ({{ok: false, error: "boom"}})}});
  out.refreshErr = [await window.refreshPlacedObjectsForLevel(
                      "l01_escape"),
                    window.placedStudioObjects === before,
                    toasts[toasts.length - 1][0]];
  // refresh, network dead: same honesty
  fetchImpl = async () => {{ throw new Error("Failed to fetch"); }};
  out.refreshNet = [await window.refreshPlacedObjectsForLevel(
                      "l01_escape"),
                    toasts[toasts.length - 1][0]];
  // refresh success replaces the list
  fetchImpl = async () => ({{ok: true, status: 200,
    json: async () => ({{ok: true,
      objects: [{{id: "o2"}}, {{id: "o3"}}]}})}});
  out.refreshOk = [await window.refreshPlacedObjectsForLevel(
                     "l01_escape"),
                   window.placedStudioObjects.map(o => o.id)];
  // stale-level failure must NOT toast over the current level
  const toastCount = toasts.length;
  fetchImpl = async () => {{ throw new Error("Failed to fetch"); }};
  out.refreshStale = [await window.refreshPlacedObjectsForLevel(
                        "l02_garbage"),
                      toasts.length === toastCount];
  console.log(JSON.stringify(out));
}})();
"""
        out = json.loads(run_node(code))
        self.assertEqual(out["gizmoNet"][:3], [False, 1, 10])
        self.assertIn("restored to its previous position",
                      out["gizmoNet"][3])
        self.assertIn("Failed to fetch", out["gizmoNet"][3])
        self.assertEqual(out["gizmoErr"][:2], [False, 1])
        self.assertIn("locked", out["gizmoErr"][2])
        self.assertEqual(out["gizmoOk"], [True, 99])
        self.assertEqual(out["deleteNet"][:2], [False, 1])
        self.assertIn("Delete failed", out["deleteNet"][2])
        self.assertEqual(out["delete500"][:2], [False, 1])
        self.assertTrue(
            "HTTP 500" in out["delete500"][2] or "not json" in out["delete500"][2],
            out["delete500"][2],
        )
        self.assertEqual(out["refreshErr"][:2], [False, True])
        self.assertIn("may be stale", out["refreshErr"][2])
        self.assertIn("boom", out["refreshErr"][2])
        self.assertFalse(out["refreshNet"][0])
        self.assertIn("Failed to fetch", out["refreshNet"][1])
        self.assertEqual(out["refreshOk"], [True, ["o2", "o3"]])
        self.assertEqual(out["refreshStale"], [False, True])


class TestWiringPins(unittest.TestCase):
    def test_quest_pick_network_failure(self):
        ev = (ROOT / "frontend" / "modules" / "quest_graph_events.js"
              ).read_text(encoding="utf-8")
        core = extract(ev, "window.completeQuest3DPickAtPoint",
                       "window.quest3DPickState = null;\n"
                       "    if (typeof window.hideStudio3DGhostPreview")
        self.assertIn("nothing was placed; click terrain to retry",
                      core)
        self.assertIn("Quest 3D pick failed:", core)
        # pick stays active for retry: catch returns false and only
        # the Cancel button clears the pick state
        catch = extract(core, "} catch (e) {", "if (!(d && d.ok")
        self.assertIn("return false;", catch)
        self.assertEqual(catch.count("quest3DPickState = null"), 1)

    def test_wire_logs_use_honest_append(self):
        pro = read_pro_tabs_js()
        wire = (ROOT / "frontend" / "modules" / "quest_graph_wire.js"
                ).read_text(encoding="utf-8")
        # No raw console_logs append fetch anywhere.
        for text in (pro, wire):
            self.assertNotIn('fetch("/api/console_logs/append"', text)
        # Wire connects/disconnects log through appendStudioLog (honest append):
        # 2 `if (window.appendStudioLog)` guards + 2 call sites.
        self.assertEqual(wire.count("window.appendStudioLog"), 4)
        # The monolith no longer carries the QA harness; it uses the injected
        # rt.appendStudioLog in studio_web_qa.js (no raw fetch).
        qa = (ROOT / "frontend" / "modules" / "studio_web_qa.js").read_text(
            encoding="utf-8")
        self.assertNotIn('fetch("/api/console_logs/append"', qa)
        self.assertIn("rt.appendStudioLog", qa)
        self.assertEqual(pro.count("window.appendStudioLog"), 0)

    def test_grass_revert_toasts_reason(self):
        seg = read("modules/studio_segment_nav_grass.js")
        self.assertIn("toggle is OFF again", seg)
        self.assertIn("the 3D map is not initialized yet", seg)
        self.assertIn("resp.json().catch(() => null)", seg)

    def test_spawn_model_and_texture_toast_once(self):
        mtc = (ROOT / "frontend" / "modules" / "map_texture_cache.js").read_text(encoding="utf-8")
        # Spawn-model failure toast now lives in map_viewport_render.js.
        state = (ROOT / "frontend" / "modules" / "map_viewport_render.js"
                 ).read_text(encoding="utf-8")
        self.assertIn("_spawnModelFailToastLevel", state)
        self.assertIn("Some spawn 3D models could not be loaded", state)
        # The one-session texture-failure toast lives in map_texture_cache.js
        # (extracted from map_viewport.js's getThreeTexture).
        self.assertIn("_texPlaceholderToastShown", mtc)
        self.assertIn("grey checker placeholder", mtc)
        # map_viewport.js delegates texture loading to the module
        # (map_viewport_render.js is the live consumer of map_texture_cache.js).
        self.assertIn("from \"./map_texture_cache.js\"",
                      (ROOT / "frontend" / "modules" / "map_viewport_render.js").read_text(encoding="utf-8"))

    def test_shortcuts_tab_only_no_handbook(self):
        # Handbook removed 2026-12-21 (shortcuts only, per Nils).
        pro = read_pro_tabs_js()
        self.assertIn("Keyboard & Mouse Shortcuts", pro)
        self.assertNotIn("Complete Handbook", pro)


if __name__ == "__main__":
    unittest.main()

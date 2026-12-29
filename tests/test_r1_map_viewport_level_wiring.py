#!/usr/bin/env python3
"""R1 wiring guard for the map_viewport_level split (regression lock).

The split moved the CFORM/geom/AI/spawn orchestration out of the monolith
into frontend/modules/map_viewport_level.js.  Two behaviours that lived in
the monolith must still happen in the shell's real loadLevel3DInner:

  1. the progress line advances to "building meshes" before the mesh builder
     runs (the old monolith set window.__levelLoadPhase and called the
     phase helper there; the split dropped it, so the ticker stayed on the
     base phase during the slowest part of the load), and
  2. the honest atlas-cap accounting reads X-Studio-Geom-Textures from the
     /api/level_geom/ response (that is where the backend sets it), not the
     CFORM response.  Reading the wrong response silently disabled the
     "Atlas cap" toast even when the geom payload reported dropped textures.

The test extracts the real loadLevel3DInner from the shipped shell and runs
it under Node with the heavy collaborators stubbed, so it exercises the
actual orchestration text (not a copy) while keeping the harness small.
"""
from __future__ import annotations

import json
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHELL = ROOT / "frontend" / "modules" / "map_viewport_level.js"


def extract_loader() -> str:
    src = SHELL.read_text(encoding="utf-8")
    start = src.index("async function loadLevel3DInner")
    # loadLevel3DInner is the last declaration in the shell: from here to
    # EOF is the real, un-stubbed orchestration body.
    return src[start:]


NODE_HARNESS_HEAD = r"""
const state = { metaAtBuild: null, phases: [], toasts: [], finalized: false };
const metaEl = { textContent: "" };
function makeEl() { return { textContent: "", style: {}, disabled: false, checked: true }; }
const elements = {
  currentLevelBadge: makeEl(), infoLevelName: makeEl(), infoLevelMeta: metaEl,
  btnCancelLevelLoad: makeEl(), chkSpawnModels: makeEl(),
};
global.document = { getElementById: (id) => elements[id] || makeEl() };

const geomHeaders = { current: new Map() };
const cformHeaders = { current: new Map() };
global.window = {
  __levelLoadPhase: "", __levelLoadTimer: null, __level3DLoadedOnce: false,
  __pendingLevelTextures: 0,
  showStudioToast: (msg) => { state.toasts.push(String(msg)); },
  clearMapViewportEmptyState: () => {},
  mapScene: { remove() {} },
  mapControls: { target: { set() {} }, update() {} },
  mapCamera: { position: { set() {} } },
  syncEdenCampaignForLevel: () => {},
  filterLevels: () => {},
};
global.fetch = (url) => {
  const u = String(url);
  if (u.includes("/api/level_cform_bin/")) {
    return Promise.resolve({
      ok: true, status: 200, headers: cformHeaders.current,
      arrayBuffer: async () => new Uint8Array(128).buffer,
    });
  }
  if (u.includes("/api/level_geom/")) {
    return Promise.resolve({
      ok: true, status: 200, headers: geomHeaders.current,
      arrayBuffer: async () => new Uint8Array(64).buffer,
    });
  }
  if (u.includes("/api/level_ai/")) {
    return Promise.resolve({
      ok: true, status: 200,
      json: async () => ({ positions: [], covers: [], total_nodes: 0 }),
    });
  }
  if (u.includes("/api/level_spawns/")) {
    return Promise.resolve({
      ok: true, status: 200,
      json: async () => ({ spawns: [], patrols: {}, level_changers: [] }),
    });
  }
  throw new Error("unexpected fetch: " + u);
};

function makeTracker() {
  return {
    start() { metaEl.textContent = "Loading test level: level data (CFORM, geometry, AI, spawns) (0.0s)..."; },
    showPhase(phase) { state.phases.push(phase); metaEl.textContent = `Loading test level: ${phase} (0.0s)...`; },
    setFinalMeta() {}, finalize() {}, increment() {}, textureDone() {}, textureFailed() {},
  };
}
function buildLevelMeshes() {
  state.metaAtBuild = metaEl.textContent;
  return {
    geomState: { status: "ok" }, geomEarly: null,
    catCounts: [0, 0, 0, 0, 0, 0], totalTriangles: 0,
    bounds: { minX: 0, minY: 0, minZ: 0, maxX: 1, maxY: 1, maxZ: 1 },
  };
}
function buildLevelEntities() {}
function finalizeLevelLoad() { state.finalized = true; }
function createLevelProgress() { return makeTracker(); }
function createLevelTextures() {
  return { splatPromise: Promise.resolve(), terrainShaderPromise: Promise.resolve() };
}
function setCurrentLevel() {}
function setSpawnOgfLoadedCount() {}
function getSpawnGroup() { return null; }
function setSpawnGroup() {}
function getSpawnOgfGroup() { return null; }
function setSpawnOgfGroup() {}
function getPatrolGroup() { return null; }
function setPatrolGroup() {}
function getCformMeshes() { return [null, null, null, null, null, null]; }
function disposeStudioObject3D() {}
function getLevelLoadToken() { return 1; }
function describeLevelPartialLoad() { return { notes: [], toast: null }; }

"""


NODE_HARNESS_TAIL = r"""
(async () => {
  const run = async ({ geom, cform }) => {
    geomHeaders.current = new Map(geom ? [["X-Studio-Geom-Textures", geom]] : []);
    cformHeaders.current = new Map(cform ? [["X-Studio-Geom-Textures", cform]] : []);
    state.toasts.length = 0;
    state.phases.length = 0;
    state.metaAtBuild = null;
    await loadLevel3DInner("l01_escape", 1, new AbortController().signal);
    return {
      metaAtBuild: state.metaAtBuild,
      phases: state.phases.slice(),
      finalized: state.finalized,
      atlasToast: state.toasts.find((t) => t.includes("Atlas cap")) || null,
    };
  };

  // Scenario A: the geom response carries the atlas-cap header, the CFORM
  // response does not.  The shell must still announce the cap.
  const a = await run({
    geom: "kept=2;total=10;dropped=8;dropped_indices=16;pages=2",
    cform: null,
  });
  // Scenario B: the header is on the CFORM response only.  The geom response
  // is authoritative, so no atlas-cap toast may appear.
  const b = await run({
    geom: null,
    cform: "kept=2;total=10;dropped=8;dropped_indices=16;pages=2",
  });
  console.log(JSON.stringify({ a, b }));
})();
"""


class TestMapViewportLevelSplitWiring(unittest.TestCase):
    def _run(self):
        proc = subprocess.run(
            ["node", "-e", NODE_HARNESS_HEAD + extract_loader() + NODE_HARNESS_TAIL],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        return json.loads(proc.stdout.strip().splitlines()[-1])

    def test_building_meshes_phase_is_reported_before_mesh_build(self):
        out = self._run()
        self.assertTrue(
            out["a"]["finalized"],
            "loadLevel3DInner returned before finalization (stale-token guard "
            "inverted or load aborted), so the shell did not complete a load",
        )
        self.assertIsInstance(out["a"]["metaAtBuild"], str)
        self.assertIn(
            "building meshes", out["a"]["metaAtBuild"],
            f"meta line at mesh-build time was: {out['a']['metaAtBuild']!r}; "
            "the load must advance the progress phase to 'building meshes' "
            "before buildLevelMeshes runs",
        )
        self.assertIn("building meshes", out["a"]["phases"])

    def test_meshes_module_imports_level_load_token(self):
        # The split moved the atlas/atlas-page token re-checks into
        # map_viewport_level_meshes.js, which calls getLevelLoadToken() but
        # did not import it -- a ReferenceError once the load actually reached
        # the mesh callbacks (previously masked by the early return).  Lock
        # that the symbol is a real import binding and a real export.
        meshes = (ROOT / "frontend" / "modules"
                  / "map_viewport_level_meshes.js").read_text(encoding="utf-8")
        import_block = re.search(
            r'import\s*\{([^}]*)\}\s*from\s*"\./map_viewport_state\.js"',
            meshes,
        )
        self.assertIsNotNone(import_block,
                             "meshes module must import from map_viewport_state.js")
        names = [n.strip() for n in import_block.group(1).split(",")]
        self.assertIn(
            "getLevelLoadToken", names,
            "map_viewport_level_meshes.js must import getLevelLoadToken "
            "from ./map_viewport_state.js (it calls it in the atlas/atlas-page "
            "callbacks); without the import those callbacks throw "
            "'getLevelLoadToken is not defined'",
        )
        state = (ROOT / "frontend" / "modules"
                 / "map_viewport_state.js").read_text(encoding="utf-8")
        self.assertIn("getLevelLoadToken", state,
                      "map_viewport_state.js must export getLevelLoadToken")
        # The module must still import cleanly under real Node ESM resolution.
        proc = subprocess.run(
            ["node", "--input-type=module", "-e",
             "globalThis.window = {}; globalThis.THREE = {}; "
             "globalThis.document = { getElementById: () => null, createElement: () => ({}) }; "
             "globalThis.performance = { now: () => 0 }; "
             "await import('./frontend/modules/map_viewport_level_meshes.js'); "
             "console.log('OK');"],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("OK", proc.stdout)

    def test_atlas_cap_header_is_read_from_geom_response(self):
        out = self._run()
        self.assertTrue(out["a"]["finalized"])
        self.assertTrue(out["b"]["finalized"])
        self.assertIsNotNone(
            out["a"]["atlasToast"],
            "geom response reported dropped textures but no 'Atlas cap' "
            f"toast was shown (meta: {out['a']['metaAtBuild']!r})",
        )
        self.assertIsNone(
            out["b"]["atlasToast"],
            "CFORM response alone carried the atlas-cap header but the geom "
            "response did not; the shell must read the header from the geom "
            "response, not the CFORM response",
        )


if __name__ == "__main__":
    unittest.main()
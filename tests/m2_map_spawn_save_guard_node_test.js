/* Node regression test for the World-tab spawn save guard and the window
 * exposure of the spawn/placement helpers (M2 live-walk defects).
 *
 * Root causes fixed:
 *  1. saveCurrentSpawns() read window.levelLoading/window.loadedLevelName,
 *     which are never assigned, so every unbound Save was blocked with
 *     "Save blocked: current level is not fully loaded yet." even after a
 *     normal level load. It now uses the module state getters
 *     (getLevelLoading/getLoadedLevelName/getCurrentLevel).
 *  2. Several ES-module exports (saveCurrentSpawns, deleteSelectedSpawn,
 *     duplicateSelectedSpawn, ensureGhostMeshLoaded, findPlacedThreeGroup,
 *     renderPlacedList, loadSpawn3DModelsBatch,
 *     openSelectedSpawnInOgfViewer) were never attached to window, while
 *     index.html inline handlers and other modules call window.*; that threw
 *     "saveCurrentSpawns is not defined" / "ensureGhostMeshLoaded is not a
 *     function" / "findPlacedThreeGroup is not a function".
 *
 * Run: node tests/m2_map_spawn_save_guard_node_test.js
 * Exits non-zero on any failed assertion. No skips.
 */
"use strict";
const assert = require("assert");

// ---- minimal browser globals, installed before the modules are required ----
global.window = {};
const statusEl = { textContent: "", style: {} };
global.fetch = async (url, opts) => {
  global.__fetchCall = { url, opts };
  return { ok: true, json: async () => ({ ok: true, count: 1 }) };
};
global.document = {
  getElementById: (id) => (id === "saveSpawnStatus" ? statusEl : null),
  activeElement: null,
  querySelectorAll: () => [],
  addEventListener() {},
  dispatchEvent() {},
};

const state = require("../frontend/modules/map_viewport_state_core.js");
const inspector = require("../frontend/modules/map_viewport_inspector.js");
require("../frontend/modules/placement_ghost.js");
require("../frontend/modules/placement_gizmo.js");
require("../frontend/modules/map_viewport_render.js");

let passed = 0;
let failed = 0;
function check(name, fn) {
  try {
    fn();
    passed++;
    console.log(`ok - ${name}`);
  } catch (e) {
    failed++;
    console.error(`NOT ok - ${name}: ${e.message}`);
  }
}

function resetState() {
  state.setCurrentLevel("l01_escape");
  state.setLoadedLevelName("l01_escape");
  state.setLevelLoading(false);
  state.setCurrentSpawns([{ id: "s1", position: [0, 0, 0] }]);
  global.__fetchCall = null;
}

(async () => {
  // --- window exposures (regression for the undefined-global page errors) ---
  check("window.saveCurrentSpawns exposed", () =>
    assert.strictEqual(typeof window.saveCurrentSpawns, "function"));
  check("window.deleteSelectedSpawn exposed", () =>
    assert.strictEqual(typeof window.deleteSelectedSpawn, "function"));
  check("window.duplicateSelectedSpawn exposed", () =>
    assert.strictEqual(typeof window.duplicateSelectedSpawn, "function"));
  check("window.ensureGhostMeshLoaded exposed", () =>
    assert.strictEqual(typeof window.ensureGhostMeshLoaded, "function"));
  check("window.findPlacedThreeGroup exposed", () =>
    assert.strictEqual(typeof window.findPlacedThreeGroup, "function"));
  check("window.renderPlacedList exposed", () =>
    assert.strictEqual(typeof window.renderPlacedList, "function"));
  check("window.loadSpawn3DModelsBatch exposed", () =>
    assert.strictEqual(typeof window.loadSpawn3DModelsBatch, "function"));
  check("window.openSelectedSpawnInOgfViewer exposed", () =>
    assert.strictEqual(typeof window.openSelectedSpawnInOgfViewer, "function"));

  // --- save guard: allowed when the module state says loaded+current ---
  resetState();
  const ok = await inspector.saveCurrentSpawns(false);
  check("unbound save allowed when loaded==current and not loading", () => {
    assert.strictEqual(ok, true);
    assert.ok(global.__fetchCall, "expected a save request");
    assert.strictEqual(global.__fetchCall.url, "/api/save_spawns");
  });

  // --- save guard: blocked while a level is loading ---
  resetState();
  state.setLevelLoading(true);
  const blockedLoading = await inspector.saveCurrentSpawns(false);
  check("unbound save blocked while level loading", () => {
    assert.strictEqual(blockedLoading, false);
    assert.strictEqual(global.__fetchCall, null, "must not send a save while loading");
  });

  // --- save guard: blocked when loaded level != current level ---
  resetState();
  state.setLoadedLevelName("other_level");
  const blockedMismatch = await inspector.saveCurrentSpawns(false);
  check("unbound save blocked when loaded != current", () => {
    assert.strictEqual(blockedMismatch, false);
    assert.strictEqual(global.__fetchCall, null, "must not send a mismatched save");
  });

  // --- bound save bypasses the load guard (explicit target) ---
  resetState();
  state.setLevelLoading(true);
  const boundOk = await inspector.saveCurrentSpawns(false, "l01_escape");
  check("bound save allowed even while loading (explicit target)", () => {
    assert.strictEqual(boundOk, true);
    assert.ok(global.__fetchCall, "expected a bound save request");
  });

  // --- payload carries the current spawns and level ---
  resetState();
  await inspector.saveCurrentSpawns(false);
  check("save payload carries level and spawns", () => {
    const body = JSON.parse(global.__fetchCall.opts.body);
    assert.strictEqual(body.level, "l01_escape");
    assert.ok(Array.isArray(body.spawns));
    assert.strictEqual(body.spawns.length, 1);
    assert.strictEqual(body.spawns[0].id, "s1");
  });

  console.log(`\n${passed} passed, ${failed} failed`);
  process.exit(failed === 0 ? 0 : 1);
})();
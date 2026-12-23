/* Node logic tests for frontend/modules/ogf_viewer_tab.js (M3.3 slice 1).
 *
 * Direct placement handoff: `placeIn3DWorld(rel)` reuses the existing
 * place-palette mechanism (placePalettePick -> studioPlacePaletteSpec, read
 * first by getActivePlacementSpec() in placement_3d_workspace.js), enters
 * Place (R) mode, then switches to the map tab.
 *
 *   node tests/m33_ogf_handoff_node_test.js
 * Exits non-zero on any failed assertion.
 */
"use strict";
const assert = require("assert");

let paletteCalls = [];
let tabCalls = [];
let toasts = [];

const document = {
  getElementById() { return null; },
};

global.window = {
  document,
  placePalettePick(section, mesh, category) {
    paletteCalls.push([section, mesh, category]);
  },
  switchTab(tab) {
    tabCalls.push(tab);
  },
  showStudioToast(msg, isErr) {
    toasts.push([String(msg), !!isErr]);
  },
};
global.document = document;

function reset() {
  paletteCalls = [];
  tabCalls = [];
  toasts = [];
}

const ogf = require("../frontend/modules/ogf_viewer_tab.js");

let passed = 0;
let failed = 0;
let _chain = Promise.resolve();
function check(name, fn) {
  _chain = _chain.then(async () => {
    try {
      await fn();
      passed += 1;
      console.log(`ok - ${name}`);
    } catch (err) {
      failed += 1;
      console.error(`FAIL - ${name}: ${err && err.stack ? err.stack : String(err)}`);
    }
  });
}

check("placeIn3DWorld is registered on window", () => {
  reset();
  assert.strictEqual(typeof global.window.placeIn3DWorld, "function");
});

check("placeIn3DWorld with no arg falls back to the module's currentOgfPath", async () => {
  reset();
  global.window.placeIn3DWorld();
  assert.deepStrictEqual(paletteCalls, [[
    "wpn_ak74", "dynamics/weapons/wpn_ak74/wpn_ak74.ogf", "item",
  ]]);
  assert.deepStrictEqual(tabCalls, ["map"]);
});

check("placeIn3DWorld sets the palette spec to the inspected mesh and switches to map", async () => {
  reset();
  const rel = "dynamics/weapons/wpn_ak74/wpn_ak74.ogf";
  global.window.placeIn3DWorld(rel);
  assert.deepStrictEqual(paletteCalls, [[
    "wpn_ak74", rel, "item",
  ]]);
  assert.deepStrictEqual(tabCalls, ["map"]);
  assert.deepStrictEqual(toasts, []); // placePalettePick is stubbed, no real toast
});

check("placeIn3DWorld derives a safe section name from the mesh base name", async () => {
  reset();
  const rel = "actors/stalker_neutral/stalker_neutral_1.ogf";
  global.window.placeIn3DWorld(rel);
  assert.deepStrictEqual(paletteCalls, [[
    "stalker_neutral_1", rel, "item",
  ]]);
  assert.deepStrictEqual(tabCalls, ["map"]);
});

check("placeIn3DWorld sanitizes weird base names to a safe section", async () => {
  reset();
  const rel = "weapons/wpn_ak74/wpn-ak74 (scope).ogf";
  global.window.placeIn3DWorld(rel);
  assert.deepStrictEqual(paletteCalls, [[
    "wpn_ak74__scope_", rel, "item",
  ]]);
});

check("placeIn3DWorld tolerates missing window.placePalettePick (degrades to switchTab only)", async () => {
  reset();
  const realPick = global.window.placePalettePick;
  global.window.placePalettePick = undefined;
  const rel = "dynamics/equipments/quest/box_black.ogf";
  global.window.placeIn3DWorld(rel);
  assert.deepStrictEqual(paletteCalls, []);
  assert.deepStrictEqual(tabCalls, ["map"]);
  global.window.placePalettePick = realPick;
});

check("placeIn3DWorld tolerates missing window.switchTab (degrades to palette only)", async () => {
  reset();
  const realSwitch = global.window.switchTab;
  global.window.switchTab = undefined;
  const rel = "dynamics/weapons/wpn_ak74/wpn_ak74.ogf";
  global.window.placeIn3DWorld(rel);
  assert.deepStrictEqual(paletteCalls, [[
    "wpn_ak74", rel, "item",
  ]]);
  assert.deepStrictEqual(tabCalls, []);
  global.window.switchTab = realSwitch;
});

check("createStub is exported", () => {
  reset();
  assert.strictEqual(typeof ogf.createStub, "function");
  assert.deepStrictEqual(ogf.createStub(), {});
});

_chain.then(() => {
  console.log(`\n${passed} passed, ${failed} failed`);
  if (failed > 0) process.exit(1);
  console.log("OGF_HANDOFF_NODE_TESTS_PASS 8");
});

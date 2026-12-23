/* Node logic tests for frontend/modules/map_viewport_spawn_categories.js (M2.3). */
"use strict";

const assert = require("assert");
const {
  spawnCategory,
  MARKER_CATEGORY_KEYS,
  markerCategoryKey,
  isMarkerCategoryVisible,
  getMarkerCategoryVisibility,
  toggleMarkerCategory,
} = require("../frontend/modules/map_viewport_spawn_categories.js");

function check(name, fn) {
  try {
    fn();
    console.log("ok", name);
  } catch (e) {
    console.error("not ok", name);
    throw e;
  }
}

check("spawnCategory classifies NPC sections", () => {
  const [key] = spawnCategory({ section_name: "sim_stalker_novice" });
  assert.strictEqual(key, "npcs");
});

check("markerCategoryKey uses spawnCategory", () => {
  assert.strictEqual(
    markerCategoryKey({ section_name: "sim_stalker_novice" }),
    "npcs");
});

check("toggleMarkerCategory flips visibility state", () => {
  const before = getMarkerCategoryVisibility();
  assert.strictEqual(before.npcs, true);
  let calls = 0;
  toggleMarkerCategory("npcs", () => { calls += 1; });
  assert.strictEqual(getMarkerCategoryVisibility().npcs, false);
  assert.strictEqual(isMarkerCategoryVisible({ section_name: "sim_stalker_novice" }), false);
  assert.strictEqual(calls, 1);
  toggleMarkerCategory("npcs", () => {});
  assert.strictEqual(getMarkerCategoryVisibility().npcs, true);
});

check("MARKER_CATEGORY_KEYS covers entity groups", () => {
  assert.ok(MARKER_CATEGORY_KEYS.includes("logic"));
  assert.ok(MARKER_CATEGORY_KEYS.includes("transitions"));
});

console.log("m23_map_viewport_spawn_categories_node_test: all checks passed");
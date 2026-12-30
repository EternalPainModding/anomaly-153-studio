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
  refreshMarkerCategoryChips,
  toggleMarkerCategoryMenu,
  installMarkerCategoryGlobals,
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

function fakeDom({ panelDisplay = "none" } = {}) {
  const els = {};
  const panel = { style: { display: panelDisplay } };
  els.markerCategory = panel;
  for (const key of MARKER_CATEGORY_KEYS) {
    els["chkMarker-" + key] = { id: "chkMarker-" + key, checked: true };
  }
  global.document = {
    getElementById(id) {
      if (id === "markerCategory") return panel;
      if (!els[id]) els[id] = { id, checked: true };
      return els[id];
    },
  };
  return { els, panel };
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

check("spawnCategory classifies every entity group", () => {
  const cases = [
    [{section_name: "level_changer"}, "transitions"],
    [{section_name: "smart_terrain_1"}, "smart"],
    [{section_name: "anomal_zone_1"}, "anomalies"],
    [{section_name: "space_restrictor_1"}, "logic"],
    [{section_name: "sim_stalker_novice"}, "npcs"],
    [{section_name: "sim_boar_1"}, "mutants"],
    [{section_name: "wpn_ak74", visual: "dynamics/weapons"}, "items"],
    [{section_name: "static_prop_1", visual: "props/tree"}, "props"],
    [{}, "other"],
  ];
  for (const [spawn, key] of cases) {
    assert.strictEqual(markerCategoryKey(spawn), key, JSON.stringify(spawn));
  }
});

check("toggleMarkerCategory ignores unknown keys", () => {
  const before = getMarkerCategoryVisibility();
  toggleMarkerCategory("not_a_category", () => {});
  assert.deepStrictEqual(getMarkerCategoryVisibility(), before);
});

check("getMarkerCategoryVisibility returns a copy", () => {
  const snap = getMarkerCategoryVisibility();
  const key = "items";
  const before = snap[key];
  snap[key] = !before;
  assert.strictEqual(getMarkerCategoryVisibility()[key], before);
});

check("refreshMarkerCategoryChips mirrors the visibility state", () => {
  const { els } = fakeDom();
  toggleMarkerCategory("npcs", () => {});
  refreshMarkerCategoryChips();
  for (const key of MARKER_CATEGORY_KEYS) {
    assert.strictEqual(els["chkMarker-" + key].checked, key !== "npcs", key);
  }
  toggleMarkerCategory("npcs", () => {});
  refreshMarkerCategoryChips();
  for (const key of MARKER_CATEGORY_KEYS) {
    assert.strictEqual(els["chkMarker-" + key].checked, true, key);
  }
});

check("toggleMarkerCategoryMenu toggles the panel and refreshes on hide", () => {
  const { els, panel } = fakeDom({ panelDisplay: "none" });
  const npcsBefore = getMarkerCategoryVisibility().npcs;
  toggleMarkerCategory("npcs", () => {}); // state false, checkboxes still stale true
  toggleMarkerCategoryMenu(); // show (currently hidden): must NOT refresh
  assert.strictEqual(panel.style.display, "");
  assert.strictEqual(els["chkMarker-npcs"].checked, true,
                     "show must not refresh chips");
  toggleMarkerCategoryMenu(); // hide (currently visible): must refresh
  assert.strictEqual(panel.style.display, "none");
  assert.strictEqual(els["chkMarker-npcs"].checked, false,
                     "hide must refresh chips");
  if (getMarkerCategoryVisibility().npcs !== npcsBefore) {
    toggleMarkerCategory("npcs", () => {});
  }
});

check("installMarkerCategoryGlobals exposes and wires the toggle", () => {
  global.window = {};
  const mutantsBefore = getMarkerCategoryVisibility().mutants;
  let changed = 0;
  installMarkerCategoryGlobals(() => { changed += 1; });
  assert.strictEqual(typeof global.window.toggleMarkerCategory, "function");
  assert.strictEqual(typeof global.window.getMarkerCategoryVisibility, "function");
  assert.strictEqual(typeof global.window.refreshMarkerCategoryChips, "function");
  assert.strictEqual(typeof global.window.toggleMarkerCategoryMenu, "function");
  global.window.toggleMarkerCategory("mutants");
  assert.strictEqual(getMarkerCategoryVisibility().mutants, false);
  assert.strictEqual(changed, 1);
  global.window.toggleMarkerCategory("mutants");
  assert.strictEqual(getMarkerCategoryVisibility().mutants, true);
  assert.strictEqual(changed, 2);
  if (getMarkerCategoryVisibility().mutants !== mutantsBefore) {
    global.window.toggleMarkerCategory("mutants");
  }
});

console.log("m23_map_viewport_spawn_categories_node_test: all checks passed");
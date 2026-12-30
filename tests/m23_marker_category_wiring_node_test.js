/* Node regression test: the World-tab Marker Categories window hooks must be
 * installed by the live map_viewport.js shell and drive the real marker rebuild.
 *
 * Bug: the spawn-category extraction (map_viewport_spawn_categories.js) exports
 * installMarkerCategoryGlobals, but nothing called it, so index.html's
 * onclick/onchange handlers (window.toggleMarkerCategory / ...Menu /
 * ...refreshMarkerCategoryChips) were no-ops and marker toggles did nothing.
 *
 * This loads the real frontend/modules/map_viewport.js shell under Node with a
 * minimal window/document/THREE and exercises the installed hooks end to end:
 * hook presence, toggle -> rebuildSpawnMarkers -> hidden category not in the
 * scene, and panel show/hide chip refresh. Exits non-zero on failure.
 */
"use strict";
const assert = require("assert");
const path = require("path");
const { pathToFileURL } = require("url");

const MODULES = path.join(__dirname, "..", "frontend", "modules");
const load = (name) => import(pathToFileURL(path.join(MODULES, name)).href);

class Vector2 {
  constructor(x = 0, y = 0) { this.x = x; this.y = y; }
}
class Vector3 {
  constructor(x = 0, y = 0, z = 0) { this.x = x; this.y = y; this.z = z; }
  set(x, y, z) { this.x = x; this.y = y; this.z = z; return this; }
}
class Geometry {
  constructor() { this.userData = {}; }
  dispose() {}
}
class OctahedronGeometry extends Geometry {}
class MeshStandardMaterial {
  constructor(opts = {}) { Object.assign(this, opts); this.userData = {}; }
  dispose() {}
}
class Mesh {
  constructor(geo, mat) {
    this.geometry = geo;
    this.material = mat;
    this.visible = true;
    this.userData = {};
    this.position = new Vector3();
  }
  traverse(fn) { fn(this); }
}
class Group {
  constructor() { this.children = []; this.userData = {}; }
  add(child) { this.children.push(child); return child; }
  remove(child) {
    const i = this.children.indexOf(child);
    if (i >= 0) this.children.splice(i, 1);
  }
  traverse(fn) {
    fn(this);
    for (const child of this.children) child.traverse(fn);
  }
}
class Raycaster {
  constructor() { this.params = { Points: {}, Line: {} }; }
  setFromCamera() {}
  intersectObjects() { return []; }
}

const CATEGORY_KEYS = [
  "transitions", "smart", "anomalies", "logic", "npcs",
  "mutants", "items", "props", "other",
];

function setupDom() {
  const els = {};
  const panel = { style: { display: "none" } };
  els.markerCategory = panel;
  for (const key of CATEGORY_KEYS) {
    els["chkMarker-" + key] = { id: "chkMarker-" + key, checked: true };
  }
  globalThis.document = {
    getElementById(id) {
      if (id === "markerCategory") return panel;
      if (!els[id]) {
        els[id] = {
          id, checked: true, style: { display: "" },
          addEventListener() {}, classList: { add() {}, remove() {} },
        };
      }
      return els[id];
    },
  };
  return { els, panel };
}

(async () => {
  globalThis.window = globalThis;
  globalThis.addEventListener = () => {};
  globalThis.removeEventListener = () => {};
  globalThis.THREE = {
    Vector2, Vector3, Raycaster, Group, Mesh, MeshStandardMaterial, OctahedronGeometry,
  };

  const { els, panel } = setupDom();
  const scene = {
    children: [],
    add(child) { this.children.push(child); },
    remove(child) {
      const i = this.children.indexOf(child);
      if (i >= 0) this.children.splice(i, 1);
    },
  };
  globalThis.mapScene = scene;

  const state = await load("map_viewport_state.js");
  state.setCurrentSpawns([
    { id: "npc1", entity_name: "novice", section_name: "sim_stalker_novice", position: [0, 0, 0] },
    { id: "mut1", entity_name: "boar", section_name: "sim_boar_1", position: [1, 0, 0] },
  ]);

  await load("map_viewport.js");

  // 1. The shell installed the hooks that index.html calls.
  assert.strictEqual(typeof window.toggleMarkerCategory, "function",
    "window.toggleMarkerCategory must be installed by map_viewport.js");
  assert.strictEqual(typeof window.toggleMarkerCategoryMenu, "function",
    "window.toggleMarkerCategoryMenu must be installed by map_viewport.js");
  assert.strictEqual(typeof window.refreshMarkerCategoryChips, "function",
    "window.refreshMarkerCategoryChips must be installed by map_viewport.js");
  assert.strictEqual(typeof window.getMarkerCategoryVisibility, "function",
    "window.getMarkerCategoryVisibility must be installed by map_viewport.js");
  console.log("ok hooks installed by map_viewport.js");

  // 2. Toggling a category via the installed hook rebuilds markers and hides
  //    that category's meshes (proves installMarkerCategoryGlobals' callback
  //    is wired to the live render path).
  window.toggleMarkerCategory("npcs");
  assert.strictEqual(scene.children.length, 1, "rebuildSpawnMarkers must add a marker group");
  const group = scene.children[0];
  assert.strictEqual(group.children.length, 2, "both spawns should be re-created");
  assert.strictEqual(group.children[0].visible, false, "npc marker must be hidden after toggling npcs off");
  assert.strictEqual(group.children[1].visible, true, "mutant marker must stay visible");
  console.log("ok toggle rebuilds markers and hides category");

  // 3. Menu show/hide toggles the panel and refreshes chips on hide only.
  panel.style.display = "none";
  els["chkMarker-npcs"].checked = true; // stale: checkbox not refreshed by toggle
  window.toggleMarkerCategoryMenu(); // show: must NOT refresh chips
  assert.strictEqual(panel.style.display, "", "panel must open");
  assert.strictEqual(els["chkMarker-npcs"].checked, true, "show must not refresh chips");
  window.toggleMarkerCategoryMenu(); // hide: must refresh chips
  assert.strictEqual(panel.style.display, "none", "panel must close");
  assert.strictEqual(els["chkMarker-npcs"].checked, false, "hide must refresh chips");
  console.log("ok menu show/hide refreshes chips on hide");

  // 4. refreshMarkerCategoryChips mirrors the current state, and a
  // second toggle fully re-runs the rebuild path (old group removed and
  // disposed, new group added) rather than leaving a stale scene.
  window.toggleMarkerCategory("mutants"); // mutants off
  assert.strictEqual(scene.children.length, 1, "second rebuild must replace the marker group");
  const second = scene.children[0];
  assert.strictEqual(second.children.length, 2, "both spawns should be re-created");
  assert.strictEqual(second.children[0].visible, false, "npc marker must stay hidden");
  assert.strictEqual(second.children[1].visible, false, "mutant marker must be hidden after toggling mutants off");
  window.refreshMarkerCategoryChips();
  assert.strictEqual(els["chkMarker-mutants"].checked, false, "chip must mirror visibility");
  assert.strictEqual(els["chkMarker-npcs"].checked, false, "other chips must stay in sync");
  console.log("ok refreshMarkerCategoryChips mirrors state");

  console.log("MARKER_CATEGORY_WIRING_NODE_TESTS_PASS");
})().catch((err) => {
  console.error(err && err.stack ? err.stack : err);
  process.exit(1);
});
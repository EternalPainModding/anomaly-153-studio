/* Node test: real pointer-interaction behaviour for the World (map) tab.
 *
 * The previous version of this file only regex-matched the source of
 * map_viewport_interaction.js, so it passed while the hover CFORM category
 * was hardcoded to 0.  This version loads the real ES module under Node with
 * a target-aware THREE.Raycaster stub and executes onMapPointerMove /
 * onMapPointerUp, so behaviour changes fail instead of surviving a grep.
 *
 * Run: node tests/map_viewport_hover_node_test.js
 * Exits non-zero on any failed assertion.
 */
"use strict";

const assert = require("assert");
const path = require("path");
const { pathToFileURL } = require("url");
const { createDocument, createWindow, createThreeStub } = require("./m23_dom_fakes.js");

const REPO = path.join(__dirname, "..");
const MODULE = path.join(REPO, "frontend", "modules", "map_viewport_interaction.js");

// ---------------------------------------------------------------------------
// Headless harness: DOM fakes from m23_dom_fakes.js plus a THREE stub whose
// Raycaster honours its target list and counts invocations.  The shared fake
// returns one hit regardless of targets, which would let the wrong branch run.
// ---------------------------------------------------------------------------
function makeThreeStub() {
  const api = createThreeStub();
  const state = { queue: [], calls: 0 };
  class TargetAwareRaycaster extends api.Raycaster {
    constructor() {
      super();
      this.params = { Points: { threshold: 0 }, Line: { threshold: 0 } };
    }
    setFromCamera() {}
    _isTarget(object, targets, recursive) {
      for (const target of targets) {
        let cur = object;
        while (cur) {
          if (cur === target) return true;
          if (!recursive) break;
          cur = cur.parent;
        }
      }
      return false;
    }
    intersectObjects(targets, recursive = true) {
      state.calls += 1;
      // The queue holds one batch of hits per raycast; a real raycaster
      // recomputes per call, so the same hit may be returned by a later call.
      const batch = state.queue[0] || [];
      const out = [];
      for (const hit of batch) {
        if (this._isTarget(hit.object, targets, recursive)) out.push(hit);
      }
      return out;
    }
    intersectObject(object, recursive = true) {
      return this.intersectObjects([object], recursive);
    }
  }
  api.Raycaster = TargetAwareRaycaster;
  api.MeshStandardMaterial = class { constructor(opts) { Object.assign(this, opts || {}); this.userData = {}; } };
  api.MeshPhysicalMaterial = class { constructor(opts) { Object.assign(this, opts || {}); this.userData = {}; } };
  api.setQueue = (q) => { state.queue = q; state.calls = 0; };
  Object.defineProperty(api, "calls", { get: () => state.calls });
  return api;
}

const win = createWindow(createDocument());
const doc = win.document;
const THREE = makeThreeStub();
win.THREE = THREE;
globalThis.window = win;
globalThis.document = doc;
globalThis.THREE = THREE;
globalThis.performance = { now: () => 100000 };

const rafQueue = [];
globalThis.requestAnimationFrame = (cb) => { rafQueue.push(cb); return rafQueue.length; };
function flushRaf() {
  const queue = rafQueue.splice(0);
  for (const cb of queue) cb();
}

// The module needs these DOM/window objects; provide the minimum real surface.
const tooltip = doc.createElement("div");
tooltip.id = "hoverTooltip";
doc.body.appendChild(tooltip);
win.hoverRingMesh = { position: { set() {} }, visible: false };
win.mapRenderer = {
  domElement: {
    getBoundingClientRect: () => ({ left: 0, top: 0, width: 800, height: 600 }),
    style: {},
  },
};
win.mapCamera = { position: { set() {} } };
for (const id of [
  "pickTypeBadge", "pickCoordBadge", "pickTitle", "pickSubtitle", "pickDeepBody",
  "universalPickCard", "inspectorEmptyState", "inspectorEditFields",
  "inspName", "inspSection", "inspVisual", "inspPosX", "inspPosY", "inspPosZ",
  "inspRotX", "inspRotY", "inspRotZ", "inspGvid", "inspLvid", "chkLogicZones",
]) {
  const el = doc.createElement("div");
  el.id = id;
  doc.body.appendChild(el);
}

let passed = 0;
let failed = 0;
function check(name, fn) {
  try {
    fn();
    passed += 1;
    console.log(`ok - ${name}`);
  } catch (err) {
    failed += 1;
    console.error(`FAIL - ${name}: ${err && err.stack ? err.stack : String(err)}`);
  }
}

function makeMesh(userData) {
  return {
    userData,
    visible: true,
    children: [],
    parent: null,
    geometry: {
      getAttribute: () => ({
        getX: () => 0, getY: () => 0, getZ: () => 0,
        setXYZ: () => {},
      }),
    },
    material: {},
  };
}

function makeGroup(...children) {
  const group = { children: [], visible: true, userData: {} };
  for (const child of children) {
    group.children.push(child);
    child.parent = group;
  }
  return group;
}

function hit(object, point = { x: 1, y: 2, z: 3 }, faceIndex = 0, face = null) {
  return { object, point, faceIndex, face };
}

async function main() {
  const {
    setSpawnGroup, setCformMeshes, setCurrentSpawns, setSelectedSpawnIndex,
    getSelectedSpawnIndex, setEditorMode, CAT_NAMES,
  } = await import(pathToFileURL(path.join(REPO, "frontend", "modules", "map_viewport_state.js")).href);
  const mod = await import(pathToFileURL(MODULE).href);

  function reset({ orbit = false, editorMode = "translate" } = {}) {
    THREE.setQueue([]);
    rafQueue.length = 0;
    win._transformDragging = orbit;
    win.transformControl = null;
    win.mapControls = null;
    win._rmbFlyActive = false;
    win._mapRmbFlyActive = false;
    win.studioPlacementGroup3D = null;
    win.studioGhostGroup3D = null;
    win.quest3DPickState = null;
    win.hideStudio3DGhostPreview = null;
    win.updateStudio3DGhostPreview = null;
    win.studioHover = null;
    win.pointerDownPos = { x: 0, y: 0 };
    win._lastTransformDragEnd = 0;
    tooltip.style.display = "none";
    tooltip.textContent = "";
    tooltip.style.left = "";
    tooltip.style.top = "";
    win.hoverRingMesh.visible = false;
    setSelectedSpawnIndex(-1);
    setEditorMode(editorMode);
    setCurrentSpawns([]);
    setSpawnGroup(null);
    for (let i = 0; i < 6; i += 1) setCformMeshes(i, null);
  }

  function setupSpawn() {
    const spawnMesh = makeMesh({ spawnIndex: 0 });
    setSpawnGroup(makeGroup(spawnMesh));
    setCurrentSpawns([{ section_name: "sim_stalker_novice" }]);
    return spawnMesh;
  }

  // ---------------------------------------------------------------------------
  // Behaviour
  // ---------------------------------------------------------------------------
  check("hover on a spawn shows a tooltip and does not select it", () => {
    reset();
    const spawnMesh = setupSpawn();
    THREE.setQueue([[hit(spawnMesh)]]);
    mod.onMapPointerMove({ clientX: 10, clientY: 20, altKey: false, button: 0 });
    flushRaf();
    assert.deepStrictEqual(win.studioHover, { kind: "spawn", index: 0 });
    assert.strictEqual(tooltip.textContent, "Spawn #0");
    assert.strictEqual(tooltip.style.display, "block");
    assert.strictEqual(getSelectedSpawnIndex(), -1, "hover must not select");
  });

  check("orbit/fly suppresses hover and does not raycast", () => {
    reset({ orbit: true });
    const spawnMesh = setupSpawn();
    THREE.setQueue([[hit(spawnMesh)]]);
    mod.onMapPointerMove({ clientX: 1, clientY: 2, altKey: false, button: 0 });
    flushRaf();
    assert.strictEqual(win.studioHover, null);
    assert.strictEqual(tooltip.style.display, "none");
    assert.strictEqual(THREE.calls, 0, "no raycast while orbiting/flying");
  });

  check("rapid moves coalesce into one rAF and use the latest pointer", () => {
    reset();
    const spawnMesh = setupSpawn();
    THREE.setQueue([[hit(spawnMesh)]]);
    mod.onMapPointerMove({ clientX: 1, clientY: 1, altKey: false, button: 0 });
    mod.onMapPointerMove({ clientX: 2, clientY: 2, altKey: false, button: 0 });
    mod.onMapPointerMove({ clientX: 3, clientY: 3, altKey: false, button: 0 });
    assert.strictEqual(rafQueue.length, 1, "three moves -> one pending frame");
    flushRaf();
    assert.strictEqual(THREE.calls, 1, "one raycast for three moves");
    assert.strictEqual(win.studioHover && win.studioHover.index, 0);
    assert.strictEqual(tooltip.style.left, "15px", "latest pointer x used");
    assert.strictEqual(tooltip.style.top, "15px", "latest pointer y used");
  });

  check("alt+CFORM hover labels the hit category (regression: not hardcoded)", () => {
    reset();
    const cform = makeMesh({ cformCategory: 2 });
    setCformMeshes(2, cform);
    THREE.setQueue([[hit(cform)]]);
    mod.onMapPointerMove({ clientX: 5, clientY: 6, altKey: true, button: 0 });
    flushRaf();
    assert.strictEqual(tooltip.textContent, CAT_NAMES[2]);
    assert.strictEqual(win.studioHover, null, "hover does not select CFORM");
    assert.strictEqual(win.hoverRingMesh.visible, true);
  });

  check("without Alt, CFORM is not picked on hover", () => {
    reset();
    const cform = makeMesh({ cformCategory: 2 });
    setCformMeshes(2, cform);
    THREE.setQueue([[hit(cform)]]);
    mod.onMapPointerMove({ clientX: 5, clientY: 6, altKey: false, button: 0 });
    flushRaf();
    assert.strictEqual(win.studioHover, null);
    assert.strictEqual(tooltip.style.display, "none");
    assert.strictEqual(win.hoverRingMesh.visible, false);
  });

  check("pointer up on a spawn selects it", () => {
    reset();
    const spawnMesh = setupSpawn();
    THREE.setQueue([[hit(spawnMesh)]]);
    mod.onMapPointerUp({
      clientX: 0, clientY: 0, button: 0,
      altKey: false, shiftKey: false, ctrlKey: false, metaKey: false,
    });
    assert.strictEqual(getSelectedSpawnIndex(), 0);
    assert.strictEqual(THREE.calls, 1, "selection raycast ran");
  });

  check("pointer up with a drag > 5px does not select and does not raycast", () => {
    reset();
    const spawnMesh = setupSpawn();
    THREE.setQueue([[hit(spawnMesh)]]);
    mod.onMapPointerUp({
      clientX: 60, clientY: 0, button: 0,
      altKey: false, shiftKey: false, ctrlKey: false, metaKey: false,
    });
    assert.strictEqual(getSelectedSpawnIndex(), -1);
    assert.strictEqual(THREE.calls, 0, "drag must not raycast");
  });

  check("pointer up with a non-left button does not select", () => {
    reset();
    const spawnMesh = setupSpawn();
    THREE.setQueue([[hit(spawnMesh)]]);
    mod.onMapPointerUp({
      clientX: 0, clientY: 0, button: 2,
      altKey: false, shiftKey: false, ctrlKey: false, metaKey: false,
    });
    assert.strictEqual(getSelectedSpawnIndex(), -1);
    assert.strictEqual(THREE.calls, 0, "right/middle click must not raycast");
  });

  console.log(`\n${passed} passed, ${failed} failed`);
  if (failed > 0) process.exitCode = 1;
  else console.log("MAP_VIEWPORT_HOVER_NODE_TESTS_PASS");
}

main().catch((err) => {
  console.error(err && err.stack ? err.stack : err);
  process.exitCode = 1;
});
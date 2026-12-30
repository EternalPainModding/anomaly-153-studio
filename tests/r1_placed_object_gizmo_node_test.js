import assert from "node:assert/strict";
import path from "node:path";
import { pathToFileURL } from "node:url";

const ROOT = path.resolve(import.meta.dirname, "..");
const gizmoUrl = pathToFileURL(`${ROOT}/frontend/modules/placement_gizmo.js`).href;
const crudUrl = pathToFileURL(`${ROOT}/frontend/modules/placement_crud.js`).href;

function makeVec(x, y, z) {
  return {
    x, y, z,
    set(nx, ny, nz) { this.x = nx; this.y = ny; this.z = nz; },
  };
}

const only = process.argv.slice(2)
  .filter((a) => a.startsWith("--only="))
  .flatMap((a) => a.slice("--only=".length).split(","))
  .map((s) => s.trim())
  .filter(Boolean);

let checks = 0;
async function check(name, fn) {
  if (only.length > 0 && !only.some((needle) => name.includes(needle))) return;
  await fn();
  checks += 1;
  console.log(`ok - ${name}`);
}

// ---------------------------------------------------------------------------
// placement_gizmo.js: transform read/sync and commit behaviour
// ---------------------------------------------------------------------------
globalThis.window = {};
globalThis.document = { getElementById: () => null };
const gizmo = await import(gizmoUrl);
const readTransform = gizmo.readStudioObjectTransformFromGroup;
const syncLive = gizmo.syncStudioObjectGizmoLive;
const commit = gizmo.commitStudioObjectGizmoTransform;
const applyGroup = gizmo.applyStudioObjectDataToGroup;

await check("readStudioObjectTransformFromGroup rounds position/rotation and averages scale",
  () => {
    const group = {
      position: makeVec(1.23456, 2.34567, 3.45678),
      rotation: { y: Math.PI / 4 },
      scale: makeVec(2, 2, 2),
    };
    const obj = { x: 0, y: 0, z: 0, rot_y: 0, scale: 0 };
    assert.equal(readTransform(group, obj), true);
    assert.equal(obj.x, 1.235);
    assert.equal(obj.y, 2.346);
    assert.equal(obj.z, 3.457);
    assert.equal(obj.rot_y, 45);
    assert.equal(obj.scale, 2);
  });

await check("readStudioObjectTransformFromGroup collapses non-uniform scale to the average",
  () => {
    const group = {
      position: makeVec(0, 0, 0),
      rotation: { y: 0 },
      scale: makeVec(2, 4, 6),
    };
    const obj = { x: 0, y: 0, z: 0, rot_y: 0, scale: 0 };
    assert.equal(readTransform(group, obj), true);
    assert.equal(obj.scale, 4);
    assert.deepEqual([group.scale.x, group.scale.y, group.scale.z], [4, 4, 4]);
  });

await check("syncStudioObjectGizmoLive requires force or an active drag",
  () => {
    const group = {
      userData: { studioObjectId: "o1" },
      position: makeVec(40, 50, 60),
      rotation: { y: Math.PI / 2 },
      scale: makeVec(2, 2, 2),
    };
    const obj = { id: "o1", x: 0, y: 0, z: 0, rot_y: 0, scale: 0 };
    const synced = [];
    const ring = { position: makeVec(0, 0, 0), visible: false };
    globalThis.window = {
      placedStudioObjects: [obj],
      syncInspectorToStudioObject: (o) => synced.push(o),
      selectionRingMesh: ring,
      _transformDragging: false,
      guardSingleUnlockedSelection: () => true,
      readStudioObjectTransformFromGroup: readTransform,
    };
    globalThis.document = { getElementById: () => null };

    syncLive(group, { force: true });
    assert.equal(obj.x, 40);
    assert.equal(obj.y, 50);
    assert.equal(obj.z, 60);
    assert.equal(obj.rot_y, 90);
    assert.equal(obj.scale, 2);
    assert.equal(synced.length, 1);
    assert.deepEqual([ring.position.x, ring.position.y, ring.position.z], [40, 50.12, 60]);
    assert.equal(ring.visible, true);

    // No force and no drag: must not touch the object or inspector.
    obj.x = 0; obj.y = 0; obj.z = 0; obj.rot_y = 0; obj.scale = 0;
    synced.length = 0;
    syncLive(group);
    assert.deepEqual([obj.x, obj.y, obj.z], [0, 0, 0]);
    assert.equal(synced.length, 0);

    // Active drag: updates even without force.
    window._transformDragging = true;
    syncLive(group);
    assert.equal(obj.x, 40);
    assert.equal(obj.y, 50);
    assert.equal(obj.z, 60);
    assert.equal(synced.length, 1);
  });

await check("commit success applies the new pose without a full rebuild",
  () => {
    const group = {
      userData: { studioObjectId: "o1" },
      position: makeVec(5, 6, 7),
      rotation: { y: Math.PI / 2 },
      scale: makeVec(2, 2, 2),
    };
    const obj = {
      id: "o1", level: "l01_escape", name: "n", section: "s",
      x: 1, y: 2, z: 3, rot_y: 10, scale: 1,
    };
    const posted = [];
    let renderCalls = 0;
    const refresh = [];
    globalThis.window = {
      placedStudioObjects: [obj],
      currentLevel: "l01_escape",
      _studioGizmoDragPrev: { x: 1, y: 2, z: 3, rot_y: 10, scale: 1 },
      postPlacementAction: async (body) => {
        posted.push(body);
        return { ok: true, changed: true, objects: [obj], object: obj };
      },
      renderPlaced3DObjectsOnMap: () => { renderCalls += 1; },
      refreshPlacedObjectUiAfterTransform: (o, opts) => refresh.push([o, opts]),
      recordPlacedObjectHistory: () => {},
      pollConsoleLogs: async () => {},
      showStudioToast: () => {},
      studioBackendError: () => "err",
      guardSingleUnlockedSelection: () => true,
      readStudioObjectTransformFromGroup: readTransform,
    };
    globalThis.document = { getElementById: () => null };

    return commit(group).then((res) => {
      assert.equal(res.ok, true);
      assert.equal(res.changed, true);
      assert.equal(posted.length, 1);
      assert.equal(posted[0].op, "update");
      assert.equal(posted[0].id, "o1");
      assert.equal(posted[0].x, 5);
      assert.equal(posted[0].y, 6);
      assert.equal(posted[0].z, 7);
      assert.equal(posted[0].rot_y, 90);
      assert.equal(posted[0].scale, 2);
      assert.equal(renderCalls, 0, "successful commit must not trigger a full rebuild");
      assert.equal(refresh.length, 1);
      assert.equal(refresh[0][1].reattachGizmo, true);
      assert.equal(window._studioGizmoDragPrev, null);
    });
  });

await check("commit failure restores the drag-start snapshot and still avoids a full rebuild",
  () => {
    const group = {
      userData: { studioObjectId: "o1" },
      position: makeVec(5, 6, 7),
      rotation: { y: Math.PI / 2 },
      scale: makeVec(2, 2, 2),
    };
    const obj = {
      id: "o1", level: "l01_escape", name: "n", section: "s",
      x: 1, y: 2, z: 3, rot_y: 10, scale: 1,
    };
    const toasts = [];
    let renderCalls = 0;
    let refreshCalls = 0;
    globalThis.window = {
      placedStudioObjects: [obj],
      currentLevel: "l01_escape",
      _studioGizmoDragPrev: { x: 1, y: 2, z: 3, rot_y: 10, scale: 1 },
      postPlacementAction: async () => ({ ok: false, error: "locked" }),
      applyStudioObjectDataToGroup: applyGroup,
      renderPlaced3DObjectsOnMap: () => { renderCalls += 1; },
      refreshPlacedObjectUiAfterTransform: () => { refreshCalls += 1; },
      recordPlacedObjectHistory: () => {},
      pollConsoleLogs: async () => {},
      showStudioToast: (msg) => toasts.push(msg),
      studioBackendError: (res) => res.error,
      guardSingleUnlockedSelection: () => true,
      readStudioObjectTransformFromGroup: readTransform,
    };
    globalThis.document = { getElementById: () => null };

    return commit(group).then((res) => {
      assert.equal(res.ok, false);
      assert.deepEqual([obj.x, obj.y, obj.z, obj.rot_y, obj.scale],
        [1, 2, 3, 10, 1]);
      assert.equal(group.position.x, 1);
      assert.equal(group.position.y, 2);
      assert.equal(group.position.z, 3);
      assert.equal(group.rotation.y, (10 * Math.PI) / 180);
      assert.equal(group.scale.x, 1);
      assert.equal(refreshCalls, 1);
      assert.equal(renderCalls, 0);
      assert.equal(toasts.length, 1);
      assert.match(toasts[0], /Transform failed: locked/);
    });
  });

// ---------------------------------------------------------------------------
// placement_crud.js: stay-in-place mode
// ---------------------------------------------------------------------------
let gizmoModes = [];
let attachCalls = [];
let lastPosted = null;
globalThis.window = {
  editorMode: "translate",
  currentLevel: "l01_escape",
  placedStudioObjects: [],
  getActivePlacementSpec: () => ({
    section: "quest_case_01",
    mesh: "dynamics\\quest\\box.ogf",
    category: "item",
    cloneUnavailable: false,
  }),
  computePlacementSnapPoint: (p) => ({ x: p.x, y: p.y, z: p.z }),
  placedGroupEntryUI: () => ({ locked: false, visible: true }),
  mergePlacedObjects: (_objects, object) => [object],
  syncPlacedGroupState: () => {},
  setGizmoMode: (mode) => gizmoModes.push(mode),
  attachTransformControlToPlacedObject: (id) => attachCalls.push(id),
  recordPlacedObjectHistory: () => {},
  pollConsoleLogs: async () => {},
  refreshActiveProjectBadge: () => {},
  renderPlacedList: () => {},
  renderPlaced3DObjectsOnMap: () => {},
  showStudioToast: () => {},
  studioBackendError: (res) => res.error || "err",
  syncInspectorToStudioObject: () => {},
  toPosixMeshPath: (p) => String(p).replace(/\\/g, "/"),
  studioFetchJson: async (_url, options) => {
    lastPosted = JSON.parse(options.body);
    const obj = {
      id: "o1", name: lastPosted.section, section: lastPosted.section,
      mesh: lastPosted.mesh, category: lastPosted.category,
      group: lastPosted.group, level: lastPosted.level,
      x: lastPosted.x, y: lastPosted.y, z: lastPosted.z,
      rot_y: lastPosted.rot_y, scale: 1,
    };
    return { ok: true, changed: true, objects: [obj], object: obj };
  },
};
globalThis.document = {
  getElementById: (id) => (id === "inpPlacedGroup" ? { value: "Base" } : null),
};
const crud = await import(crudUrl);
assert.equal(typeof globalThis.window.placeStudio3DObject, "function");

await check("placeStudio3DObject stayInPlaceMode leaves gizmo mode/attach alone",
  async () => {
    gizmoModes = [];
    attachCalls = [];
    globalThis.window.placedStudioObjects = [];
    globalThis.window.editorMode = "place";
    const res = await globalThis.window.placeStudio3DObject({
      x: 1, y: 2, z: 3, rot_y: 15, group: "Base", stayInPlaceMode: true,
    });
    assert.equal(res.ok, true);
    assert.deepEqual(gizmoModes, []);
    assert.deepEqual(attachCalls, []);
    assert.equal(lastPosted.snap_to_ai_y, false);
    assert.equal(lastPosted.group, "Base");
    assert.equal(lastPosted.mesh, "dynamics/quest/box.ogf");
  });

await check("placeStudio3DObject without stayInPlaceMode leaves place mode / attaches",
  async () => {
    gizmoModes = [];
    attachCalls = [];
    globalThis.window.placedStudioObjects = [];
    globalThis.window.editorMode = "translate";
    const res = await globalThis.window.placeStudio3DObject({
      x: 4, y: 5, z: 6, rot_y: 30, group: "Base",
    });
    assert.equal(res.ok, true);
    assert.deepEqual(gizmoModes, []);
    assert.deepEqual(attachCalls, ["o1"]);
    assert.equal(lastPosted.snap_to_ai_y, false);
  });

check("placeStudio3DObject without stayInPlaceMode leaves place mode via setGizmoMode",
  async () => {
    gizmoModes = [];
    attachCalls = [];
    globalThis.window.placedStudioObjects = [];
    globalThis.window.editorMode = "place";
    const res = await globalThis.window.placeStudio3DObject({
      x: 7, y: 8, z: 9, rot_y: 40, group: "Base",
    });
    assert.equal(res.ok, true);
    assert.deepEqual(gizmoModes, ["translate"]);
    assert.deepEqual(attachCalls, []);
    assert.equal(lastPosted.snap_to_ai_y, false);
  });

// ---------------------------------------------------------------------------
// map_viewport_init.js: dragging-changed commit/flag ordering
// ---------------------------------------------------------------------------
function extractListener(src, marker) {
  const start = src.indexOf(marker);
  assert.ok(start >= 0, `listener marker not found: ${marker}`);
  const arrow = src.indexOf("(event) =>", start);
  assert.ok(arrow > start, "listener arrow not found");
  const open = src.indexOf("{", arrow);
  assert.ok(open > arrow, "listener body not found");
  let depth = 0;
  let quote = null;
  let inLine = false;
  let inBlock = false;
  for (let i = open; i < src.length; i += 1) {
    const c = src[i];
    const next = src[i + 1];
    if (inLine) {
      if (c === "\n") inLine = false;
      continue;
    }
    if (inBlock) {
      if (c === "*" && next === "/") {
        inBlock = false;
        i += 1;
      }
      continue;
    }
    if (quote) {
      if (c === "\\") i += 1;
      else if (c === quote) quote = null;
      continue;
    }
    if (c === "/" && next === "/") { inLine = true; i += 1; continue; }
    if (c === "/" && next === "*") { inBlock = true; i += 1; continue; }
    if (c === '"' || c === "'" || c === "`") { quote = c; continue; }
    if (c === "{") depth += 1;
    else if (c === "}") {
      depth -= 1;
      if (depth === 0) return src.slice(open, i + 1);
    }
  }
  throw new Error("unbalanced listener braces");
}

const initSrc = await import("node:fs/promises").then((fs) =>
  fs.readFile(`${ROOT}/frontend/modules/map_viewport_init.js`, "utf8"));
const listenerBody = extractListener(
  initSrc,
  "transformControl.addEventListener('dragging-changed'");
const listener = new Function(
  "event", "transformControl", "mapControls", "window", "performance", listenerBody);

await check("dragging-changed end commits while the drag flag is still set",
  () => {
    const order = [];
    const group = { userData: { studioObjectId: "o1" } };
    const transformControl = {
      object: group,
      detach() { order.push("detach"); },
      getMode() { return "translate"; },
    };
    const mapControls = { enabled: false }; // disabled by the drag start
    globalThis.window = {
      _transformDragging: false,
      _lastTransformDragEnd: 0,
      commitStudioObjectGizmoTransform: () => {
        order.push("commit");
        assert.equal(window._transformDragging, true,
          "commit must run before _transformDragging is cleared");
      },
      beginStudioObjectGizmoDrag: () => true,
    };
    window._transformDragging = true;
    listener({ value: false }, transformControl, mapControls, globalThis.window, { now: () => 1 });
    assert.deepEqual(order, ["commit"]);
    assert.equal(window._transformDragging, false);
    assert.equal(mapControls.enabled, true);
  });

await check("dragging-changed start guards and disables controls; failed begin re-enables",
  () => {
    const order = [];
    const group = { userData: { studioObjectId: "o1" } };
    const transformControl = {
      object: group,
      detach() { order.push("detach"); },
      getMode() { return "translate"; },
    };
    const mapControls = { enabled: true };
    globalThis.window = {
      _transformDragging: false,
      _lastTransformDragEnd: 0,
      commitStudioObjectGizmoTransform: () => order.push("commit"),
      beginStudioObjectGizmoDrag: () => true,
    };
    listener({ value: true }, transformControl, mapControls, globalThis.window, { now: () => 1 });
    assert.equal(window._transformDragging, true);
    assert.equal(mapControls.enabled, false);
    assert.deepEqual(order, []);

    order.length = 0;
    window._transformDragging = false;
    mapControls.enabled = true;
    window.beginStudioObjectGizmoDrag = () => false;
    listener({ value: true }, transformControl, mapControls, globalThis.window, { now: () => 1 });
    assert.equal(window._transformDragging, false);
    assert.equal(mapControls.enabled, true);
    assert.deepEqual(order, ["detach"]);
  });

if (checks === 0) {
  console.error("NO CHECKS EXECUTED (check --only= filter)");
  process.exit(1);
}
console.log(`\nPLACED_OBJECT_GIZMO_NODE_TESTS_PASS ${checks}`);

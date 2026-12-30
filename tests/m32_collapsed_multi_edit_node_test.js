/* Executed behaviour for the collapsed multi-edit section (M3.2 §5.2).
 *
 * Loads the REAL frontend/modules/placement_group_ops.js (the command logic
 * behind Move / Rotate / Align / Distribute / Duplicate / Array) with a stub
 * window + document and drives each command.  No source greps: a broken
 * validation, a wrong payload, a missing selection sync or a swallowed
 * backend refusal fails here.
 */
"use strict";

const assert = require("assert");
const path = require("path");
const { pathToFileURL } = require("url");
const { createNodeTestRunner } = require("./node_test_harness.js");

const { check, finish } = createNodeTestRunner();

const OPS_URL = pathToFileURL(
  path.join(__dirname, "..", "frontend", "modules", "placement_group_ops.js"),
).href;

const BASE_OBJECTS = [
  { id: "a", group: "g1" },
  { id: "b", group: "g1" },
  { id: "c", group: "g1" },
];

let win;
let elements;
let state;
let modPromise = null;

function bootstrap() {
  // Minimal stubs so the module's top-level window.* bindings work before
  // any test resets the fuller stub.
  globalThis.window = {
    showStudioToast() {},
    renderPlaced3DObjectsOnMap() {},
    recordPlacedObjectHistory() {},
    effectiveSelectedPlacedIds: () => [],
    placedDeltaValues: () => [0, 0, 0],
    postPlacementAction: async () => ({ ok: true }),
    placedGroupEntryUI: () => ({ visible: true, locked: false }),
    studioBackendError: (res) => (res && res.error) || "backend error",
  };
  globalThis.document = { getElementById: () => null };
}

function getOps() {
  if (!modPromise) {
    bootstrap();
    modPromise = import(OPS_URL);
  }
  return modPromise;
}

function reset(opts) {
  const o = opts || {};
  state = {
    posts: [],
    toasts: [],
    history: [],
    renders: 0,
    objects: o.objects ? o.objects.slice() : BASE_OBJECTS.slice(),
    response: o.response || null,
  };
  win = {
    currentLevel: o.level || "promzona",
    placedStudioObjects: state.objects,
    selectedStudioObjectIds: [],
    selectedStudioObjectId: null,
    effectiveSelectedPlacedIds: () => o.ids || ["a", "b", "c"],
    placedDeltaValues: () => o.delta || [1, 0, 0],
    postPlacementAction: async (payload) => {
      state.posts.push(payload);
      if (state.response) return state.response;
      return {
        ok: true,
        changed: true,
        changed_count: payload.ids ? payload.ids.length : 1,
        selected_count: payload.ids ? payload.ids.length : 1,
        angle_deg: 45,
        step: 1,
        target: 0,
        objects: state.objects,
      };
    },
    showStudioToast: (msg, isError) => state.toasts.push([msg, isError]),
    renderPlaced3DObjectsOnMap: () => { state.renders += 1; },
    recordPlacedObjectHistory: (msg) => state.history.push(msg),
    placedGroupEntryUI: () => ({ visible: true, locked: false }),
    studioBackendError: (res) => (res && res.error) || "backend error",
  };
  globalThis.window = win;
  elements = {
    inpPlacedRotateDeg: { value: o.rotateValue === undefined ? "45" : o.rotateValue },
    inpPlacedArrayCount: { value: o.arrayCount === undefined ? "3" : o.arrayCount },
    selPlacedAlignAxis: { value: o.axis || "x" },
    selPlacedAlignMode: { value: o.mode || "mean" },
  };
  globalThis.document = {
    getElementById: (id) => elements[id] || null,
  };
}

function lastToast(state, needle) {
  return state.toasts.some(([msg]) => msg.includes(needle));
}

function assertNoPost(state, label) {
  assert.strictEqual(state.posts.length, 0,
    `${label}: expected no POST, got ${JSON.stringify(state.posts)}`);
}

// ---------------------------------------------------------------------------
// Move
// ---------------------------------------------------------------------------
check("move posts group_move with the delta and syncs objects/history", async () => {
  const m = await getOps();
  reset({ delta: [2, 3, 4] });
  const synced = BASE_OBJECTS.map((o) => ({ ...o, x: 1 }));
  state.response = { ok: true, changed: true, changed_count: 3, objects: synced };
  const res = await m.moveSelectedPlacedGroup();
  assert.strictEqual(res.ok, true);
  assert.deepStrictEqual(state.posts[0], {
    op: "group_move",
    level: "promzona",
    ids: ["a", "b", "c"],
    dx: 2,
    dy: 3,
    dz: 4,
  });
  assert.strictEqual(state.renders, 1);
  assert.ok(lastToast(state, "Moved 3 object(s) by (2, 3, 4)"));
  assert.ok(state.history.some((h) => h.includes("Move 3 placed object(s) by (2, 3, 4)")));
  // The response objects replace the local list (no optimistic drift).
  assert.strictEqual(win.placedStudioObjects, synced);
});

check("move refuses a non-numeric delta and posts nothing", async () => {
  const m = await getOps();
  reset({ delta: ["2", "", "0"] });
  const res = await m.moveSelectedPlacedGroup();
  assert.strictEqual(res.ok, false);
  assertNoPost(state, "non-numeric move");
  assert.ok(lastToast(state, "must be numbers"));
});

check("move refuses 0/0/0 and posts nothing", async () => {
  const m = await getOps();
  reset({ delta: [0, 0, 0] });
  const res = await m.moveSelectedPlacedGroup();
  assert.strictEqual(res.ok, false);
  assertNoPost(state, "zero move");
  assert.ok(lastToast(state, "nothing to move"));
});

// ---------------------------------------------------------------------------
// Rotate
// ---------------------------------------------------------------------------
check("rotate posts group_rotate with the parsed angle", async () => {
  const m = await getOps();
  reset({ rotateValue: "45", delta: [0, 0, 0] });
  const res = await m.rotateSelectedPlacedGroup();
  assert.strictEqual(res.ok, true);
  assert.deepStrictEqual(state.posts[0], {
    op: "group_rotate",
    level: "promzona",
    ids: ["a", "b", "c"],
    angle_deg: 45,
  });
  assert.ok(lastToast(state, "Rotated 3 object(s) by 45°"));
});

check("rotate rejects a full turn and a non-number, posting nothing", async () => {
  const m = await getOps();
  for (const bad of ["360", "720", ""]) {
    reset({ rotateValue: bad });
    const res = await m.rotateSelectedPlacedGroup();
    assert.strictEqual(res.ok, false, `rotate(${bad}) should refuse`);
    assertNoPost(state, `rotate(${bad})`);
  }
});

// ---------------------------------------------------------------------------
// Align / Distribute (arity + axis/mode plumbing)
// ---------------------------------------------------------------------------
check("align requires 2 ids and distribute requires 3", async () => {
  const m = await getOps();
  reset({ ids: ["a"] });
  assert.strictEqual((await m.alignSelectedPlacedGroup()).ok, false);
  assertNoPost(state, "align with 1 id");
  reset({ ids: ["a", "b"] });
  assert.strictEqual((await m.distributeSelectedPlacedGroup()).ok, false);
  assertNoPost(state, "distribute with 2 ids");
});

check("align posts group_align with axis+mode and distribute posts group_distribute", async () => {
  const m = await getOps();
  reset({ ids: ["a", "b"], axis: "y", mode: "max" });
  assert.strictEqual((await m.alignSelectedPlacedGroup()).ok, true);
  assert.deepStrictEqual(state.posts[0], {
    op: "group_align",
    level: "promzona",
    ids: ["a", "b"],
    axis: "y",
    mode: "max",
  });
  reset({ ids: ["a", "b", "c"], axis: "z" });
  assert.strictEqual((await m.distributeSelectedPlacedGroup()).ok, true);
  assert.deepStrictEqual(state.posts[0], {
    op: "group_distribute",
    level: "promzona",
    ids: ["a", "b", "c"],
    axis: "z",
  });
});

// ---------------------------------------------------------------------------
// Duplicate
// ---------------------------------------------------------------------------
check("duplicate posts group_duplicate with the copy offset and selects the copies", async () => {
  const m = await getOps();
  reset({ delta: [1.5, 0, -2] });
  state.response = {
    ok: true,
    changed: true,
    changed_count: 3,
    duplicated_ids: ["d1", "d2"],
    objects: state.objects,
  };
  const res = await m.duplicateSelectedPlacedGroup();
  assert.strictEqual(res.ok, true);
  assert.deepStrictEqual(state.posts[0], {
    op: "group_duplicate",
    level: "promzona",
    ids: ["a", "b", "c"],
    dx: 1.5,
    dy: 0,
    dz: -2,
  });
  assert.deepStrictEqual(win.selectedStudioObjectIds, ["d1", "d2"]);
  assert.strictEqual(win.selectedStudioObjectId, "d1");
  assert.ok(lastToast(state, "Duplicated 3 object(s) by (1.5, 0, -2)"));
});

// ---------------------------------------------------------------------------
// Array (the breakage this file is meant to catch)
// ---------------------------------------------------------------------------
check("array rejects non-integer counts (2.5 / 3.0 / 1e2 / blank) and posts nothing", async () => {
  const m = await getOps();
  for (const bad of ["2.5", "3.0", "1e2", "  "]) {
    reset({ arrayCount: bad });
    const res = await m.arraySelectedPlacedGroup();
    assert.strictEqual(res.ok, false, `array(${JSON.stringify(bad)}) should refuse`);
    assertNoPost(state, `array(${JSON.stringify(bad)})`);
  }
});

check("array accepts 1..100 and posts group_array with the step", async () => {
  const m = await getOps();
  for (const good of ["1", "100"]) {
    reset({ arrayCount: good, delta: [0.5, 0, 0] });
    assert.strictEqual((await m.arraySelectedPlacedGroup()).ok, true, `array(${good}) should run`);
    assert.strictEqual(state.posts[0].op, "group_array");
    assert.strictEqual(state.posts[0].count, Number(good));
    assert.deepStrictEqual(
      [state.posts[0].dx, state.posts[0].dy, state.posts[0].dz],
      [0.5, 0, 0],
    );
  }
});

check("array rejects 0/101/-1 and a zero step, posting nothing", async () => {
  const m = await getOps();
  for (const bad of ["0", "101", "-1"]) {
    reset({ arrayCount: bad, delta: [1, 0, 0] });
    assert.strictEqual((await m.arraySelectedPlacedGroup()).ok, false, `array(${bad}) should refuse`);
    assertNoPost(state, `array(${bad})`);
  }
  reset({ arrayCount: "3", delta: [0, 0, 0] });
  assert.strictEqual((await m.arraySelectedPlacedGroup()).ok, false);
  assertNoPost(state, "array zero step");
});

// ---------------------------------------------------------------------------
// Honest backend refusal: no optimistic mutation, no fake success
// ---------------------------------------------------------------------------
check("backend refusal is honest, changes nothing and toasts the error", async () => {
  const m = await getOps();
  reset({ delta: [1, 0, 0], response: { ok: false, error: "group locked" } });
  const res = await m.moveSelectedPlacedGroup();
  assert.strictEqual(res.ok, false);
  assert.strictEqual(state.renders, 1);
  assert.strictEqual(state.history.length, 0);
  assert.deepStrictEqual(win.placedStudioObjects, BASE_OBJECTS);
  assert.ok(lastToast(state, "Move selected failed"));
  assert.ok(lastToast(state, "group locked"));
});

finish("M32_COLLAPSED_MULTI_EDIT_EXECUTED_PASS");
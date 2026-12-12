"use strict";

const assert = require("assert");
const regApi = require("../frontend/studio_asset_registry.js");

function testMoveDoesNotDuplicate() {
  const reg = regApi.createRegistry();
  const created = regApi.upsertAsset(reg, "obj_1", {
    pose: { x: 1, y: 2, z: 3, rotY: 0, scale: 1 },
    kind: "placed",
    mesh: "box.ogf"
  });
  assert.strictEqual(created.created, true);
  assert.strictEqual(regApi.countById(reg, "obj_1"), 1);

  const moved = regApi.moveInPlace(reg, "obj_1", { x: 9, y: 4, z: -2, rotY: 45, scale: 1.5 });
  assert.strictEqual(moved.ok, true);
  assert.strictEqual(moved.copies, 1);
  assert.strictEqual(reg.ids.length, 1);
  assert.strictEqual(reg.byId.obj_1.pose.x, 9);
  assert.strictEqual(reg.byId.obj_1.pose.scale, 1.5);
  assert.strictEqual(reg.byId.obj_1.revision, 2);

  const again = regApi.upsertAsset(reg, "obj_1", { pose: { x: 9, y: 4, z: -2 } });
  assert.strictEqual(again.created, false);
  assert.strictEqual(regApi.countById(reg, "obj_1"), 1);
  assert.strictEqual(reg.ids.length, 1);
}

function testSyncRemovesGhosts() {
  const reg = regApi.createRegistry();
  regApi.upsertAsset(reg, "spawn:0", { pose: { x: 0, y: 0, z: 0 }, kind: "spawn" });
  regApi.upsertAsset(reg, "spawn:1", { pose: { x: 2, y: 0, z: 2 }, kind: "spawn" });
  const diff = regApi.syncToIds(reg, ["spawn:1"]);
  assert.deepStrictEqual(diff.removed, ["spawn:0"]);
  assert.strictEqual(regApi.countById(reg, "spawn:0"), 0);
  assert.strictEqual(regApi.countById(reg, "spawn:1"), 1);
  assert.strictEqual(reg.ids.length, 1);
}

function testLoadGeneration() {
  const state = regApi.createLoadState();
  const first = regApi.nextGeneration(state);
  const firstAbort = state.abort;
  const second = regApi.nextGeneration(state);
  assert.strictEqual(firstAbort.signal.aborted, true);
  assert.strictEqual(regApi.isCurrentGeneration(state, first), false);
  assert.strictEqual(regApi.isCurrentGeneration(state, second), true);
  assert.notStrictEqual(first, second);
}

function testMoveMissingIsNotCreated() {
  const reg = regApi.createRegistry();
  const moved = regApi.moveInPlace(reg, "missing", { x: 1, y: 1, z: 1 });
  assert.strictEqual(moved.ok, false);
  assert.strictEqual(moved.copies, 0);
  assert.strictEqual(reg.ids.length, 0);
}

testMoveDoesNotDuplicate();
testSyncRemovesGhosts();
testLoadGeneration();
testMoveMissingIsNotCreated();
console.log("asset registry tests passed");

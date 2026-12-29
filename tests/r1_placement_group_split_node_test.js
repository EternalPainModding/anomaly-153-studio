/* Node wiring test for the placement_group R1 split (frontend/modules/placement_group.js).
 * The shell must stay thin and re-export the owning modules; ESM exports and
 * window.* globals must be the same function objects, and each new module
 * must stay under the 450-line new-file cap.
 */
"use strict";
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const { pathToFileURL } = require("url");

const MODULES = path.join(__dirname, "..", "frontend", "modules");
const load = (name) => import(pathToFileURL(path.join(MODULES, name)).href);
const lines = (name) =>
  fs.readFileSync(path.join(MODULES, name), "utf8").split("\n").length;

(async () => {
  globalThis.window = globalThis;

  const shell = await load("placement_group.js");
  const state = await load("placement_group_state.js");
  const ops = await load("placement_group_ops.js");
  const clipboard = await load("placement_group_clipboard.js");
  const list = await load("placement_group_list.js");

  const publicNames = [
    "syncPlacedGroupState",
    "placedGroupStateTarget",
    "refreshPlacedGroupStateControls",
    "setPlacedGroupState",
    "setPlacedObjectVisibility",
    "setSelectedPlacedGroup",
    "rotateSelectedPlacedGroup",
    "moveSelectedPlacedGroup",
    "alignSelectedPlacedGroup",
    "distributeSelectedPlacedGroup",
    "duplicateSelectedPlacedGroup",
    "arraySelectedPlacedGroup",
    "copySelectedPlacedGroup",
    "pastePlacedClipboard",
    "selectAllPlacedObjects",
    "deleteSelectedPlacedGroup",
    "refreshPlacedGroupOptions",
  ];
  for (const name of publicNames) {
    assert.strictEqual(typeof shell[name], "function", `shell export ${name}`);
    assert.strictEqual(typeof window[name], "function", `window global ${name}`);
  }

  // Identity with the owning modules: no duplicated implementations.
  assert.strictEqual(shell.syncPlacedGroupState, state.syncPlacedGroupState);
  assert.strictEqual(shell.placedGroupStateTarget, state.placedGroupStateTarget);
  assert.strictEqual(
    shell.refreshPlacedGroupStateControls,
    state.refreshPlacedGroupStateControls,
  );
  assert.strictEqual(shell.setPlacedGroupState, state.setPlacedGroupState);
  assert.strictEqual(
    shell.setPlacedObjectVisibility,
    state.setPlacedObjectVisibility,
  );
  assert.strictEqual(shell.setSelectedPlacedGroup, ops.setSelectedPlacedGroup);
  assert.strictEqual(
    shell.rotateSelectedPlacedGroup,
    ops.rotateSelectedPlacedGroup,
  );
  assert.strictEqual(shell.moveSelectedPlacedGroup, ops.moveSelectedPlacedGroup);
  assert.strictEqual(
    shell.alignSelectedPlacedGroup,
    ops.alignSelectedPlacedGroup,
  );
  assert.strictEqual(
    shell.distributeSelectedPlacedGroup,
    ops.distributeSelectedPlacedGroup,
  );
  assert.strictEqual(
    shell.duplicateSelectedPlacedGroup,
    ops.duplicateSelectedPlacedGroup,
  );
  assert.strictEqual(shell.arraySelectedPlacedGroup, ops.arraySelectedPlacedGroup);
  assert.strictEqual(
    shell.copySelectedPlacedGroup,
    clipboard.copySelectedPlacedGroup,
  );
  assert.strictEqual(
    shell.pastePlacedClipboard,
    clipboard.pastePlacedClipboard,
  );
  assert.strictEqual(
    shell.selectAllPlacedObjects,
    clipboard.selectAllPlacedObjects,
  );
  assert.strictEqual(
    shell.deleteSelectedPlacedGroup,
    clipboard.deleteSelectedPlacedGroup,
  );
  assert.strictEqual(
    shell.refreshPlacedGroupOptions,
    list.refreshPlacedGroupOptions,
  );
  assert.strictEqual(typeof ops.placedGroupOp, "function");

  // The shell is a wiring file, not a moved implementation.
  const shellSrc = fs.readFileSync(
    path.join(MODULES, "placement_group.js"),
    "utf8",
  );
  assert.ok(shellSrc.split("\n").length < 450, "shell must stay thin");
  for (const forbidden of [
    "async function setSelectedPlacedGroup",
    "postPlacementAction(",
    "document.getElementById",
    "async function refreshPlacedGroupOptions",
  ]) {
    assert.ok(!shellSrc.includes(forbidden), `shell must not contain ${forbidden}`);
  }

  // New-file cap and single-owner tokens.
  for (const name of [
    "placement_group.js",
    "placement_group_state.js",
    "placement_group_ops.js",
    "placement_group_clipboard.js",
    "placement_group_list.js",
  ]) {
    assert.ok(lines(name) <= 450, `${name} exceeds 450 lines`);
  }
  const opsSrc = fs.readFileSync(
    path.join(MODULES, "placement_group_ops.js"),
    "utf8",
  );
  const clipSrc = fs.readFileSync(
    path.join(MODULES, "placement_group_clipboard.js"),
    "utf8",
  );
  const listSrc = fs.readFileSync(
    path.join(MODULES, "placement_group_list.js"),
    "utf8",
  );
  const stateSrc = fs.readFileSync(
    path.join(MODULES, "placement_group_state.js"),
    "utf8",
  );
  for (const token of [
    '"group_assign"', '"group_move"', '"group_rotate"',
    '"group_align"', '"group_distribute"', '"group_duplicate"',
    '"group_array"',
  ]) {
    assert.ok(opsSrc.includes(token), `ops owns ${token}`);
  }
  for (const token of [
    '"group_paste"', '"group_delete"', "ai_ids_missing",
    "cross_level", "survives a restart",
  ]) {
    assert.ok(clipSrc.includes(token), `clipboard owns ${token}`);
  }
  for (const token of [
    "btnArrayPlacedGroup", "Scale is editor-only", "still exported",
  ]) {
    assert.ok(listSrc.includes(token), `list owns ${token}`);
  }
  for (const token of [
    "setPlacedGroupState", "setPlacedObjectVisibility",
    'op: "object_visibility"',
  ]) {
    assert.ok(stateSrc.includes(token), `state owns ${token}`);
  }

  console.log("PLACEMENT_GROUP_SPLIT_NODE_TESTS_PASS");
})().catch((err) => {
  console.error(err && err.stack ? err.stack : err);
  process.exit(1);
});
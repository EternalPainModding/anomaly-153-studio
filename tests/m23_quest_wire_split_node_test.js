/* Quest wire split (R1): thin shell + focused compile/kinds/placed modules.
 *
 * Proves the 693-line frontend/studio_quest_wire.js monolith was replaced by
 * a thin facade that delegates live to three focused ES modules, that every
 * public export is the SAME function object (no duplicated logic), and that
 * the wired surface still behaves (compile/retract, kind sync, placed list).
 *
 * Run: node tests/m23_quest_wire_split_node_test.js
 */
"use strict";
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const { pathToFileURL } = require("url");

const ROOT = path.join(__dirname, "..");
const MODULES = path.join(ROOT, "frontend", "modules");
const loadModule = (name) =>
  import(pathToFileURL(path.join(MODULES, name)).href);
const loadShell = () =>
  import(pathToFileURL(path.join(ROOT, "frontend", "studio_quest_wire.js")).href);
const read = (rel) =>
  fs.readFileSync(path.join(ROOT, rel), "utf8");

(async () => {
  globalThis.window = globalThis;

  const shell = await loadShell();
  const api = shell.default;
  assert.ok(api && typeof api === "object", "shell default export is the api");

  // 1. The shell is a thin facade, not the old monolith.
  const shellSrc = read("frontend/studio_quest_wire.js");
  const shellLines = shellSrc.split("\n").length;
  assert.ok(shellLines < 200, `shell is thin (${shellLines} lines)`);
  for (const monolithMarker of [
    "function compileWire(",
    "function retractWires(",
    "function syncKindCompiles(",
    "function placedListSelectionClick(",
    "done_token_added",
    "compiled_into",
    "condition_expr",
  ]) {
    assert.ok(!shellSrc.includes(monolithMarker),
      `shell must not inline: ${monolithMarker}`);
  }

  // 2. The shell delegates to the three focused modules.
  for (const dep of [
    "quest_wire_compile.js",
    "quest_wire_kinds.js",
    "quest_wire_placed.js",
  ]) {
    assert.ok(shellSrc.includes(dep), `shell imports ${dep}`);
  }

  // 3. Every public export is the identical function/object from its module
  //    (no copied logic in the shell).
  const compile = await loadModule("quest_wire_compile.js");
  const kinds = await loadModule("quest_wire_kinds.js");
  const placed = await loadModule("quest_wire_placed.js");

  const identityPairs = [
    ["edgePinType", compile.edgePinType],
    ["compileWire", compile.compileWire],
    ["retractWires", compile.retractWires],
    ["removeToken", compile.removeToken],
    ["collapseSpaces", compile.collapseSpaces],
    ["nodeKind", kinds.nodeKind],
    ["isKindNode", kinds.isKindNode],
    ["kindAllowsPin", kinds.kindAllowsPin],
    ["KIND_PINS", kinds.KIND_PINS],
    ["normalizeConditionExpr", kinds.normalizeConditionExpr],
    ["normalizeActionExpr", kinds.normalizeActionExpr],
    ["conditionGroups", kinds.conditionGroups],
    ["actionTokens", kinds.actionTokens],
    ["desiredKindCompiles", kinds.desiredKindCompiles],
    ["syncKindCompiles", kinds.syncKindCompiles],
    ["placedListSelectionClick", placed.placedListSelectionClick],
    ["filterPlacedObjects", placed.filterPlacedObjects],
    ["placedGroups", placed.placedGroups],
    ["boundQuestNodes", placed.boundQuestNodes],
    ["placedGroupEntry", placed.placedGroupEntry],
    ["isPlacedObjectHidden", placed.isPlacedObjectHidden],
    ["isPlacedObjectLocked", placed.isPlacedObjectLocked],
    ["placedObjectsShownIn3D", placed.placedObjectsShownIn3D],
  ];
  for (const [name, fn] of identityPairs) {
    assert.strictEqual(api[name], fn, `api.${name} must be the module export`);
  }

  // 4. Focused modules are within the new-file cap and export their surface.
  for (const [name, mod, expected] of [
    ["quest_wire_compile.js", compile, [
      "edgePinType", "compileWire", "retractWires", "nodeKind", "isKindNode",
    ]],
    ["quest_wire_kinds.js", kinds, [
      "KIND_PINS", "kindAllowsPin", "desiredKindCompiles", "syncKindCompiles",
    ]],
    ["quest_wire_placed.js", placed, [
      "placedListSelectionClick", "filterPlacedObjects", "boundQuestNodes",
    ]],
  ]) {
    const lines = read(`frontend/modules/${name}`).split("\n").length;
    assert.ok(lines <= 450, `${name} is ${lines} lines (<= 450)`);
    for (const key of expected) {
      assert.ok(key in mod, `${name} must export ${key}`);
    }
  }

  // 5. index.html loads the shell as a module (so its imports resolve).
  const html = read("frontend/index.html");
  assert.ok(
    html.includes('type="module" src="studio_quest_wire.js"'),
    "index.html must load studio_quest_wire.js as a module");

  // 6. The shell installs the global the live quest/placement modules read.
  assert.strictEqual(globalThis.StudioQuestWire, api,
    "window.StudioQuestWire must be the composed api");

  // 7. Behaviour through the wired surface (compile/retract/kinds/placed).
  const nodes = [
    { id: "a", on_complete: "" },
    { id: "b", cond_0: "complete" },
  ];
  const compiled = api.compileWire(nodes, "a", "b", "event");
  assert.strictEqual(compiled.ok, true);
  assert.strictEqual(nodes[0].on_complete, "+a_done");
  assert.strictEqual(nodes[1].cond_0, "{+a_done} complete");
  assert.strictEqual(compiled.compiled.done_token_added, true);

  const retracted = api.retractWires(nodes, [], [
    { from: "a", to: "b", pin_type: "event", compiled: compiled.compiled },
  ]);
  assert.deepStrictEqual(retracted.slice().sort(),
    ["+a_done", "{+a_done}"]);

  const sel = api.placedListSelectionClick({
    visibleIds: ["a", "b", "c", "d"],
    currentIds: ["a"],
    clickedId: "c",
    anchorId: "a",
    shiftKey: true,
    ctrlOrMeta: false,
  });
  assert.deepStrictEqual(sel.ids, ["a", "b", "c"]);
  assert.strictEqual(sel.primary, "c");

  const norm = api.normalizeConditionExpr("+a +b");
  assert.strictEqual(norm.ok, true);
  assert.strictEqual(norm.canonical, "{+a +b}");

  const synced = api.syncKindCompiles(
    [
      { id: "q1", cond_0: "complete", on_complete: "" },
      { id: "cond1", node_kind: "condition", condition_expr: "{+flag}" },
      { id: "q2", cond_0: "complete", on_complete: "" },
    ],
    [{ from: "cond1", to: "q1", pin_type: "condition" }],
  );
  assert.ok(synced.desired.some((r) =>
    r.node_id === "q1" && r.field === "cond_0" && r.token === "{+flag}"));

  console.log("m23_quest_wire_split_node_test: split surface OK");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
/* Node logic tests for frontend/studio_history.js (the ONE undo history).
 * Run by tests/test_studio_history.py; also runnable directly:
 *   node tests/history_node_test.js
 * Exits non-zero on the first failed assertion. */
"use strict";
const assert = require("assert");
const { createStudioHistory } = require("../frontend/studio_history.js");

let passed = 0;
function check(name, fn) {
  return Promise.resolve()
    .then(fn)
    .then(() => {
      passed += 1;
      console.log(`ok - ${name}`);
    });
}

function snapshotWorld(history, kind, label, world) {
  history.recordSnapshot({
    kind,
    label,
    before: JSON.stringify(world.value),
    capture: () => JSON.stringify(world.value),
    restore: (snap) => {
      world.value = JSON.parse(snap);
    },
  });
}

(async () => {
  await check("interleaved spawn/graph/placed undo in exact reverse order", async () => {
    const h = createStudioHistory({});
    const spawns = { value: ["a"] };
    const graph = { value: ["n0"] };
    const placed = { value: [] };
    snapshotWorld(h, "spawn", "Delete spawn", spawns);
    spawns.value = [];
    h.recordCommand({
      kind: "placed",
      label: "Place box",
      undo: () => { placed.value = []; },
      redo: () => { placed.value = ["box"]; },
    });
    placed.value = ["box"];
    snapshotWorld(h, "graph", "Connect n0->n1", graph);
    graph.value = ["n0", "n1"];

    assert.strictEqual(h.state().undoCount, 3);
    assert.strictEqual(h.state().undoLabel, "Connect n0->n1");

    let r = await h.undo();
    assert.deepStrictEqual([r.ok, r.kind, graph.value], [true, "graph", ["n0"]]);
    r = await h.undo();
    assert.deepStrictEqual([r.ok, r.kind, placed.value], [true, "placed", []]);
    r = await h.undo();
    assert.deepStrictEqual([r.ok, r.kind, spawns.value], [true, "spawn", ["a"]]);
    r = await h.undo();
    assert.deepStrictEqual([r.ok, r.reason], [false, "empty"]);

    // Redo replays in original order.
    await h.redo(); await h.redo(); await h.redo();
    assert.deepStrictEqual(spawns.value, []);
    assert.deepStrictEqual(placed.value, ["box"]);
    assert.deepStrictEqual(graph.value, ["n0", "n1"]);
    assert.strictEqual(h.state().redoCount, 0);
  });

  await check("identical consecutive snapshots dedupe (inspector focus)", async () => {
    const h = createStudioHistory({});
    const world = { value: [1] };
    snapshotWorld(h, "spawn", "Spawn edit", world);
    snapshotWorld(h, "spawn", "Spawn edit", world);
    snapshotWorld(h, "spawn", "Transform (translate)", world);
    assert.strictEqual(h.state().undoCount, 1);
    assert.strictEqual(h.state().undoLabel, "Transform (translate)");
    world.value = [2];
    snapshotWorld(h, "spawn", "Spawn edit", world);
    assert.strictEqual(h.state().undoCount, 2);
  });

  await check("new edit after undo clears redo", async () => {
    const h = createStudioHistory({});
    const world = { value: 0 };
    snapshotWorld(h, "spawn", "edit1", world); world.value = 1;
    await h.undo();
    assert.strictEqual(h.state().redoCount, 1);
    snapshotWorld(h, "graph", "other edit", world);
    assert.strictEqual(h.state().redoCount, 0);
    const r = await h.redo();
    assert.strictEqual(r.ok, false);
  });

  await check("inspector burst coalesces into one entry with summed steps", async () => {
    let clock = 1000;
    const h = createStudioHistory({ now: () => clock });
    const undoneSteps = [];
    for (let i = 0; i < 5; i += 1) {
      clock += 100;
      h.recordCommand({
        kind: "placed",
        label: `Edit placed object (keystroke ${i})`,
        coalesceKey: "placed-inspector:obj1",
        undo: (entry) => { undoneSteps.push(entry.steps); },
        redo: (entry) => { undoneSteps.push(-entry.steps); },
      });
    }
    assert.strictEqual(h.state().undoCount, 1);
    await h.undo();
    assert.deepStrictEqual(undoneSteps, [5]);
    await h.redo();
    assert.deepStrictEqual(undoneSteps, [5, -5]);
    // A burst after the window is a new entry.
    clock += 10000;
    h.recordCommand({
      kind: "placed", label: "later edit", coalesceKey: "placed-inspector:obj1",
      undo: () => {}, redo: () => {},
    });
    assert.strictEqual(h.state().undoCount, 2);
  });

  await check("rapid double undo during async command is rejected (no double-undo)", async () => {
    const h = createStudioHistory({});
    let undoCalls = 0;
    let release;
    h.recordCommand({
      kind: "placed",
      label: "Place box",
      undo: () => new Promise((resolve) => { undoCalls += 1; release = () => resolve(true); }),
      redo: () => {},
    });
    const first = h.undo();
    const second = await h.undo();
    assert.deepStrictEqual([second.ok, second.reason], [false, "busy"]);
    release();
    const r1 = await first;
    assert.strictEqual(r1.ok, true);
    assert.strictEqual(undoCalls, 1);
    assert.strictEqual(h.state().undoCount, 0);
    assert.strictEqual(h.state().redoCount, 1);
  });

  await check("rejected/throwing undo keeps the entry", async () => {
    const h = createStudioHistory({});
    h.recordCommand({ kind: "placed", label: "x", undo: () => false, redo: () => {} });
    let r = await h.undo();
    assert.deepStrictEqual([r.ok, h.state().undoCount], [false, 1]);
    const h2 = createStudioHistory({});
    const world = { value: 1 };
    h2.recordSnapshot({
      kind: "visual", label: "move visual", before: { x: 0 },
      capture: () => ({ x: world.value }),
      restore: () => { throw new Error("visual no longer selected"); },
    });
    r = await h2.undo();
    assert.deepStrictEqual([r.ok, r.reason, h2.state().undoCount], [false, "error", 1]);
    assert.match(r.message, /no longer selected/);
  });

  await check("clearKinds drops level-bound entries, keeps graph", async () => {
    const h = createStudioHistory({});
    const w = { value: 0 };
    snapshotWorld(h, "spawn", "spawn edit", w);
    snapshotWorld(h, "graph", "graph edit", w);
    h.recordCommand({ kind: "placed", label: "place", undo: () => {}, redo: () => {} });
    h.clearKinds(["spawn", "placed", "visual"]);
    assert.deepStrictEqual(h.state().undoEntries, [{ kind: "graph", label: "graph edit" }]);
  });

  await check("seed only into empty history, labels preserved", async () => {
    const h = createStudioHistory({});
    const mk = (label) => ({ kind: "placed", label, undo: () => {}, redo: () => {} });
    assert.strictEqual(h.seed({ undo: [mk("Place a"), mk("Place b")], redo: [mk("Delete c")] }), true);
    assert.strictEqual(h.state().undoLabel, "Place b");
    assert.strictEqual(h.state().redoLabel, "Delete c");
    assert.strictEqual(h.seed({ undo: [mk("late")] }), false);
    assert.strictEqual(h.state().undoCount, 2);
  });

  await check("limit trims oldest entries", async () => {
    const h = createStudioHistory({ limit: 3 });
    const w = { value: 0 };
    for (let i = 0; i < 5; i += 1) {
      w.value = i;
      snapshotWorld(h, "spawn", `edit ${i}`, w);
    }
    assert.deepStrictEqual(
      h.state().undoEntries.map((e) => e.label),
      ["edit 2", "edit 3", "edit 4"]
    );
  });

  await check("snapshot restore is synchronous (QA graph flow)", async () => {
    const h = createStudioHistory({});
    const graph = { value: ["a"] };
    snapshotWorld(h, "graph", "disconnect", graph);
    graph.value = [];
    const pending = h.undo(); // deliberately not awaited first
    assert.deepStrictEqual(graph.value, ["a"]);
    await pending;
  });

  await check("jump undoes/redoes several steps in order (Paket AF)", async () => {
    const h = createStudioHistory({});
    const w = { value: 0 };
    for (let i = 1; i <= 4; i += 1) {
      snapshotWorld(h, "spawn", `edit ${i}`, w);
      w.value = i;
    }
    let r = await h.jump("undo", 3);
    assert.deepStrictEqual([r.ok, r.applied, r.requested, w.value], [true, 3, 3, 1]);
    assert.strictEqual(r.label, "edit 2");
    r = await h.jump("redo", 2);
    assert.deepStrictEqual([r.ok, r.applied, w.value], [true, 2, 3]);
    assert.deepStrictEqual(
      [h.state().undoCount, h.state().redoCount], [3, 1]);
  });

  await check("jump stops at first refusal, reports partial honestly", async () => {
    const h = createStudioHistory({});
    const order = [];
    const mk = (label, ok) => h.recordCommand({
      kind: "placed", label,
      undo: () => { order.push(label); return ok; },
      redo: () => {},
    });
    mk("a", true); mk("b", false); mk("c", true);
    const r = await h.jump("undo", 3);
    // c undone, b refuses, a is never touched/skipped over.
    assert.deepStrictEqual(order, ["c", "b"]);
    assert.deepStrictEqual([r.ok, r.partial, r.applied, r.requested, r.label],
      [false, true, 1, 3, "b"]);
    assert.deepStrictEqual(
      [h.state().undoCount, h.state().redoCount], [2, 1]);
  });

  await check("jump rejects bad direction/steps without mutation", async () => {
    const h = createStudioHistory({});
    h.recordCommand({ kind: "placed", label: "x", undo: () => {}, redo: () => {} });
    for (const [dir, steps] of [["sideways", 1], ["undo", 0], ["undo", -1],
        ["undo", 1.5], ["undo", "2"], ["undo", null]]) {
      const r = await h.jump(dir, steps);
      assert.deepStrictEqual([r.ok, r.applied], [false, 0], `${dir}/${steps}`);
    }
    assert.strictEqual(h.state().undoCount, 1);
    const r = await h.jump("undo", 5); // more than available: partial, honest
    assert.deepStrictEqual([r.ok, r.applied, r.requested, r.reason],
      [false, 1, 5, "empty"]);
  });

  console.log(`HISTORY_NODE_TESTS_PASS ${passed}`);
})().catch((err) => {
  console.error(err);
  process.exit(1);
});

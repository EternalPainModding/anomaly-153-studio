/* Node logic tests for frontend/modules/graph_layout.js (M2.3 slice 4).
 *
 * The layout is a pure ES module with no DOM/fetch/localStorage, so its
 * hierarchical DAG auto-layout logic is executed for real under Node,
 * not string-matched. Run directly: `node tests/m23_graph_layout_node_test.js`
 * Exits non-zero on any failed assertion. */
"use strict";
const assert = require("assert");
const {
  computeHierarchicalGraphLayout,
  snapCoordToGrid,
  snapWithToggle,
  GRAPH_GRID_SIZE,
  createStudioGraphLayout,
} = require("../frontend/modules/graph_layout.js");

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
function deepEqual(a, b, msg) {
  assert.deepStrictEqual(a, b, msg);
}

// ---------------------------------------------------------------------------
// snapCoordToGrid (pure default grid snap)
// ---------------------------------------------------------------------------

check("GRAPH_GRID_SIZE is 24", () => {
  assert.strictEqual(GRAPH_GRID_SIZE, 24);
});

check("snapCoordToGrid snaps to grid with minimum cell", () => {
  assert.strictEqual(snapCoordToGrid(10), 24); // round(10/24)*24 = 0 -> min 24
  assert.strictEqual(snapCoordToGrid(30), 24); // round(30/24)*24 = 24
  assert.strictEqual(snapCoordToGrid(50), 48); // round(50/24)*24 = 48
  assert.strictEqual(snapCoordToGrid(100, 10), 100); // custom grid
});

check("snapCoordToGrid handles zero and negatives", () => {
  assert.strictEqual(snapCoordToGrid(0), 24);
  assert.strictEqual(snapCoordToGrid(-5), 24);
});

// ---------------------------------------------------------------------------
// snapWithToggle (checkbox-aware snap adapter)
// ---------------------------------------------------------------------------

check("snapWithToggle snaps to grid when the flag is on", () => {
  assert.strictEqual(snapWithToggle(true, 10), 24); // round(10/24)*24 = 0 -> min 24
  assert.strictEqual(snapWithToggle(true, 30), 24); // round(30/24)*24 = 24
  assert.strictEqual(snapWithToggle(true, 50), 48); // round(50/24)*24 = 48
  assert.strictEqual(snapWithToggle(true, 50, 10), 50); // custom grid
  assert.strictEqual(snapWithToggle(true, 0), 24);
});

check("snapWithToggle rounds only when the flag is off", () => {
  assert.strictEqual(snapWithToggle(false, 10), 10);
  assert.strictEqual(snapWithToggle(false, 30), 30);
  assert.strictEqual(snapWithToggle(false, 50), 50);
  assert.strictEqual(snapWithToggle(false, 50, 10), 50);
  assert.strictEqual(snapWithToggle(false, -5), -5);
});

check("snapWithToggle treats falsy flags as snap-off", () => {
  assert.strictEqual(snapWithToggle(undefined, 30), 30);
  assert.strictEqual(snapWithToggle(null, 30), 30);
  assert.strictEqual(snapWithToggle(0, 30), 30);
  assert.strictEqual(snapWithToggle("", 30), 30);
  assert.strictEqual(snapWithToggle(false, 0), 0);
});

// ---------------------------------------------------------------------------
// computeHierarchicalGraphLayout (mutates nodes in place)
// ---------------------------------------------------------------------------

function freshNodes(ids) {
  return ids.map((id) => ({ id, x: NaN, y: NaN, depth_col: NaN }));
}

check("empty node list is a no-op", () => {
  const nodes = [];
  computeHierarchicalGraphLayout(nodes, []);
  assert.deepStrictEqual(nodes, []);
});

check("null node list does not throw", () => {
  assert.doesNotThrow(() => computeHierarchicalGraphLayout(null, []));
  assert.doesNotThrow(() => computeHierarchicalGraphLayout(undefined, []));
});

check("single node gets a position and depth column", () => {
  const nodes = freshNodes(["a"]);
  computeHierarchicalGraphLayout(nodes, []);
  assert.strictEqual(nodes.length, 1);
  assert.ok(Number.isFinite(nodes[0].x));
  assert.ok(Number.isFinite(nodes[0].y));
  assert.strictEqual(nodes[0].depth_col, 0);
});

check("two connected nodes lay out left-to-right (root at depth 0)", () => {
  const nodes = freshNodes(["a", "b"]);
  const edges = [{ from: "a", to: "b" }];
  computeHierarchicalGraphLayout(nodes, edges);
  const [a, b] = nodes;
  assert.strictEqual(a.depth_col, 0);
  assert.strictEqual(b.depth_col, 1);
  assert.ok(b.x > a.x, "child should be to the right of its root");
  assert.ok(Math.abs(a.y - b.y) <= 168, "siblings in a chain stay in the same band");
});

check("edges to unknown nodes are ignored", () => {
  const nodes = freshNodes(["a"]);
  const edges = [{ from: "a", to: "ghost" }, { from: "ghost", to: "a" }, { from: "a", to: "a" }];
  assert.doesNotThrow(() => computeHierarchicalGraphLayout(nodes, edges));
  assert.strictEqual(nodes[0].depth_col, 0);
});

check("cycle nodes do not break layout (depth defaults to 0)", () => {
  const nodes = freshNodes(["a", "b", "c"]);
  const edges = [{ from: "a", to: "b" }, { from: "b", to: "c" }, { from: "c", to: "a" }];
  assert.doesNotThrow(() => computeHierarchicalGraphLayout(nodes, edges));
  assert.ok(nodes.every((n) => Number.isFinite(n.x) && Number.isFinite(n.y)));
});

check("largest connected component sorts to the top", () => {
  const nodes = freshNodes(["solo", "a", "b", "c"]);
  const edges = [{ from: "a", to: "b" }, { from: "b", to: "c" }];
  computeHierarchicalGraphLayout(nodes, edges);
  // solo is standalone; a-b-c chain (size 3) comes first at top.
  const solo = nodes.find((n) => n.id === "solo");
  const chain = nodes.filter((n) => n.id !== "solo");
  assert.ok(solo.y >= chain[0].y, "standalone node is laid out below the chain");
});

check("standalone nodes are gridded below connected chains", () => {
  const nodes = freshNodes(["x", "y", "z"]);
  computeHierarchicalGraphLayout(nodes, []);
  assert.ok(nodes.every((n) => Number.isFinite(n.x) && Number.isFinite(n.y)));
  const xs = nodes.map((n) => n.x);
  // standalone nodes share x positions from the grid (3 columns).
  assert.ok(xs.every((x) => x === xs[0] || x === xs[0] + 312 || x === xs[0] + 624));
});

check("tree mode does not throw and lays out nodes", () => {
  const nodes = freshNodes(["a", "b", "c", "d"]);
  const edges = [{ from: "a", to: "b" }, { from: "a", to: "c" }, { from: "c", to: "d" }];
  computeHierarchicalGraphLayout(nodes, edges, "tree");
  assert.ok(nodes.every((n) => Number.isFinite(n.x) && Number.isFinite(n.y)));
});

// ---------------------------------------------------------------------------
// snap injection (callers supply their own snap callback)
// ---------------------------------------------------------------------------

check("injected snap callback is honored", () => {
  const nodes = freshNodes(["a", "b"]);
  const edges = [{ from: "a", to: "b" }];
  const calls = [];
  computeHierarchicalGraphLayout(
    nodes, edges, "serpentine",
    (v) => { calls.push(v); return 1000; });
  assert.ok(calls.length > 0, "snap callback was invoked");
  assert.ok(nodes.every((n) => n.x === 1000 || n.y === 1000 || n.x === 0 || n.y === 0),
    "injected snap values applied to node positions");
});

// ---------------------------------------------------------------------------
// factory returns a fresh instance with the same pure functions
// ---------------------------------------------------------------------------

check("createStudioGraphLayout returns a usable instance", () => {
  const gl = createStudioGraphLayout();
  assert.strictEqual(typeof gl.computeHierarchicalGraphLayout, "function");
  assert.strictEqual(typeof gl.snapCoordToGrid, "function");
  assert.strictEqual(gl.GRAPH_GRID_SIZE, 24);
  const nodes = freshNodes(["p", "q"]);
  const edges = [{ from: "p", to: "q" }];
  gl.computeHierarchicalGraphLayout(nodes, edges);
  assert.ok(Number.isFinite(nodes[0].x) && Number.isFinite(nodes[1].x));
});

if (failed > 0) {
  console.error(`\n${failed} of ${passed + failed} checks FAILED`);
  process.exit(1);
}
console.log(`\nGRAPH_LAYOUT_NODE_TESTS_PASS ${passed}`);

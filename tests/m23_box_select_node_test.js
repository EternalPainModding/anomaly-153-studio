/* Node logic tests for frontend/modules/box_select.js (M2.3 slice 11).
 *
 * The box select is a plain ES module: all browser access goes through
 * injected getters/callbacks, so its shift+drag marquee + screen-space
 * projection behaviour runs for real under Node with a fake window +
 * THREE stub, not string-matched.
 *   `node tests/m23_box_select_node_test.js`
 * Exits non-zero on any failed assertion.
 */
"use strict";
const assert = require("assert");

// ---------------- global fake window + THREE stub (installed before require) ----------------

class FakeVector3 {
  constructor() { this.x = 0; this.y = 0; this.z = 0; }
  set(x, y, z) { this.x = x; this.y = y; this.z = z; return this; }
  // Simple deterministic world->NDC projection: always in front of camera.
  project() {
    this.z = 0.5;
    this.x = this.x / 200;   // world x = 0 -> NDC 0, x = 200 -> NDC 1
    this.y = -this.y / 150;  // world y = 0 -> NDC 0
    return this;
  }
}

const receivedHits = [];
const spawns = [
  { x: 0, y: 0, z: 0, index: 10 },   // projects to px=400, py=300 (800x600)
  { x: 200, y: 0, z: 0, index: 20 }, // projects to px=800, py=300
  { x: 0, y: 150, z: 0, index: 30 }, // projects to px=400, py=600
];

const winListeners = [];
const vpListeners = [];
const vp = {
  id: "mapCanvas",
  style: {},
  children: [],
  getBoundingClientRect: () => ({ left: 0, top: 0, width: 800, height: 600 }),
  addEventListener(t, fn) { vpListeners.push([t, fn]); },
  removeEventListener() {},
  appendChild(o) { if (o) { o.parentElement = vp; vp.children.push(o); } },
  removeChild(o) { vp.children = vp.children.filter((c) => c !== o); if (o) o.parentElement = null; },
};
// document.createElement returns the shared overlay so tests can inspect the
// element the module creates during attach().
const overlay = { id: null, style: {}, parentElement: null, children: [] };

global.window = {
  addEventListener(t, fn) { winListeners.push([t, fn]); },
  removeEventListener(t, fn) {
    const i = winListeners.findIndex((l) => l[0] === t && l[1] === fn);
    if (i >= 0) winListeners.splice(i, 1);
  },
  THREE: { Vector3: FakeVector3 },
  mapCamera: {},
  getMarqueeSpawnPositions: () => spawns,
  applyMarqueeSpawnSelection: (hits) => { receivedHits.push(hits); },
};
global.document = {
  getElementById(id) { return id === "mapCanvas" ? vp : null; },
  createElement() { return overlay; },
};
global.window.document = global.document;

const { createStudioBoxSelect } = require("../frontend/modules/box_select.js");

function reset() {
  receivedHits.length = 0;
  winListeners.length = 0;
  vpListeners.length = 0;
  vp.children.length = 0;
  vp.style = {};
  overlay.id = null; overlay.style = {}; overlay.parentElement = null; overlay.children.length = 0;
}

function findWin(type) {
  for (const [t, fn] of winListeners) if (t === type) return fn;
  return null;
}
function findVp(type) {
  for (const [t, fn] of vpListeners) if (t === type) return fn;
  return null;
}

let passed = 0;
let failed = 0;
let _chain = Promise.resolve();
function check(name, fn) {
  _chain = _chain.then(async () => {
    try {
      await fn();
      passed += 1;
      console.log(`ok - ${name}`);
    } catch (err) {
      failed += 1;
      console.error(`FAIL - ${name}: ${err && err.stack ? err.stack : String(err)}`);
    }
  });
}

check("factory exposes attach/detach/isActive", () => {
  const tool = createStudioBoxSelect({ viewportId: "mapCanvas" });
  assert.strictEqual(typeof tool.attach, "function");
  assert.strictEqual(typeof tool.detach, "function");
  assert.strictEqual(typeof tool.isActive, "function");
  assert.strictEqual(tool.isActive(), false);
});

check("attach with no viewport is a no-op (no listeners, not active)", () => {
  reset();
  const orig = global.document.getElementById;
  global.document.getElementById = () => null;
  const tool = createStudioBoxSelect({ viewportId: "mapCanvas" });
  tool.attach();
  assert.strictEqual(winListeners.length, 0);
  assert.strictEqual(tool.isActive(), false);
  assert.strictEqual(vp.children.length, 0);
  global.document.getElementById = orig;
});

check("attach creates overlay, sets viewport relative, registers listeners", () => {
  reset();
  const tool = createStudioBoxSelect({ viewportId: "mapCanvas" });
  tool.attach();
  assert.strictEqual(vp.style.position, "relative");
  assert.strictEqual(overlay.parentElement, vp);
  assert.strictEqual(vp.children[0], overlay);
  const winTypes = winListeners.map(([t]) => t);
  assert.ok(winTypes.includes("mousemove"), "mousemove listener registered on window");
  assert.ok(winTypes.includes("mouseup"), "mouseup listener registered on window");
  const vpTypes = vpListeners.map(([t]) => t);
  assert.ok(vpTypes.includes("mousedown"), "mousedown listener registered on viewport");
});

check("shift+mousedown starts a drag and shows the overlay", () => {
  reset();
  const tool = createStudioBoxSelect({ viewportId: "mapCanvas" });
  tool.attach();
  const downFn = findVp("mousedown");
  downFn({ shiftKey: true, button: 0, clientX: 300, clientY: 200 });
  assert.strictEqual(tool.isActive(), true);
  assert.strictEqual(overlay.style.display, "block");
  assert.strictEqual(overlay.style.left, "300px");
  assert.strictEqual(overlay.style.top, "200px");
});

check("non-shift or right-button mousedown does not start a drag", () => {
  reset();
  const tool = createStudioBoxSelect({ viewportId: "mapCanvas" });
  tool.attach();
  const downFn = findVp("mousedown");
  downFn({ shiftKey: false, button: 0, clientX: 300, clientY: 200 });
  assert.strictEqual(tool.isActive(), false);
  downFn({ shiftKey: true, button: 2, clientX: 300, clientY: 200 });
  assert.strictEqual(tool.isActive(), false);
});

check("mousemove while dragging resizes the overlay", () => {
  reset();
  const tool = createStudioBoxSelect({ viewportId: "mapCanvas" });
  tool.attach();
  const downFn = findVp("mousedown");
  const moveFn = findWin("mousemove");
  downFn({ shiftKey: true, button: 0, clientX: 100, clientY: 100 });
  moveFn({ clientX: 250, clientY: 180 });
  assert.strictEqual(overlay.style.left, "100px");
  assert.strictEqual(overlay.style.top, "100px");
  assert.strictEqual(overlay.style.width, "150px");
  assert.strictEqual(overlay.style.height, "80px");
});

check("mouseup on a box covering one spawn reports its index (real hit test)", () => {
  reset();
  const tool = createStudioBoxSelect({ viewportId: "mapCanvas" });
  tool.attach();
  const downFn = findVp("mousedown");
  const upFn = findWin("mouseup");
  // Box from (300,200) to (500,400) covers spawn 10 at screen (400,300).
  downFn({ shiftKey: true, button: 0, clientX: 300, clientY: 200 });
  upFn({ clientX: 500, clientY: 400 });
  assert.strictEqual(tool.isActive(), false);
  assert.strictEqual(overlay.style.display, "none");
  assert.deepStrictEqual(receivedHits, [[10]]);
});

check("box covering no spawn reports an empty hit list", () => {
  reset();
  const tool = createStudioBoxSelect({ viewportId: "mapCanvas" });
  tool.attach();
  const downFn = findVp("mousedown");
  const upFn = findWin("mouseup");
  // Box from (100,100) to (200,200) covers no projected spawn (400/300,
  // 800/300, 400/600) and is large enough to pass the 4px gate.
  downFn({ shiftKey: true, button: 0, clientX: 100, clientY: 100 });
  upFn({ clientX: 200, clientY: 200 });
  assert.deepStrictEqual(receivedHits, [[]]);
});

check("box smaller than 4px reports nothing (no spurious selection)", () => {
  reset();
  const tool = createStudioBoxSelect({ viewportId: "mapCanvas" });
  tool.attach();
  const downFn = findVp("mousedown");
  const upFn = findWin("mouseup");
  downFn({ shiftKey: true, button: 0, clientX: 100, clientY: 100 });
  upFn({ clientX: 102, clientY: 102 });
  assert.deepStrictEqual(receivedHits, []);
});

check("detach removes listeners and the overlay", () => {
  reset();
  const tool = createStudioBoxSelect({ viewportId: "mapCanvas" });
  tool.attach();
  assert.ok(winListeners.length > 0);
  assert.strictEqual(vp.children.length, 1);
  tool.detach();
  assert.strictEqual(winListeners.length, 0);
  assert.strictEqual(vp.children.length, 0);
  assert.strictEqual(tool.isActive(), false);
  assert.strictEqual(overlay.parentElement, null);
});

check("window.createStudioBoxSelect factory is registered on window", () => {
  reset();
  assert.strictEqual(typeof global.window.createStudioBoxSelect, "function");
  const tool = global.window.createStudioBoxSelect({ viewportId: "mapCanvas" });
  assert.strictEqual(typeof tool.attach, "function");
});

_chain.then(() => {
  console.log(`\n${passed} passed, ${failed} failed`);
  if (failed > 0) process.exit(1);
  console.log("BOX_SELECT_NODE_TESTS_PASS 11");
});

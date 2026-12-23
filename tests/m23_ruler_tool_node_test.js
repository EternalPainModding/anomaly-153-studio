/* Node logic tests for frontend/modules/ruler_tool.js (M2.3 slice 10).
 *
 * The ruler is a plain ES module: all browser access goes through injected
 * getters/callbacks, so its arm / two-click measure / clear behaviour runs
 * for real under Node with a fake window + minimal THREE stub, not
 * string-matched.
 *   `node tests/m23_ruler_tool_node_test.js`
 * Exits non-zero on any failed assertion.
 */
"use strict";
const assert = require("assert");

// ---------------- global fake window + THREE stub (installed before require) ----------------

class FakeClassList {
  constructor() { this._s = new Set(); }
  add(...a) { a.forEach((x) => this._s.add(x)); }
  remove(...a) { a.forEach((x) => this._s.delete(x)); }
  toggle(x, force) {
    if (force === undefined) force = !this._s.has(x);
    force ? this._s.add(x) : this._s.delete(x);
    return force;
  }
  contains(x) { return this._s.has(x); }
}

function pt(x, y, z) {
  const me = { x, y, z };
  me.clone = function () {
    const c = { x: me.x, y: me.y, z: me.z };
    c.distanceTo = (o) => Math.sqrt((me.x - o.x) ** 2 + (me.y - o.y) ** 2 + (me.z - o.z) ** 2);
    return c;
  };
  return me;
}

let hitList = [];
let hitIndex = 0;
const scene = {
  children: [],
  add(o) { this.children.push(o); },
  remove(o) { this.children = this.children.filter((c) => c !== o); },
};

function newEl(id) {
  const e = {
    id, tagName: "DIV", classList: new FakeClassList(), textContent: "",
    style: {}, children: [],
    getBoundingClientRect: () => ({ left: 0, top: 0, width: 800, height: 600 }),
  };
  return e;
}

let nullGetElementById = false;
global.window = {
  document: {
    _els: {},
    getElementById(id) {
      if (nullGetElementById) return null;
      if (!this._els[id]) this._els[id] = newEl(id);
      return this._els[id];
    },
  },
  THREE: {
    Vector2: class Vector2 { constructor(x, y) { this.x = x; this.y = y; } },
    Raycaster: class Raycaster {
      setFromCamera() { /* no-op */ }
      intersectObjects() {
        const hit = hitList[hitIndex];
        hitIndex += 1;
        return hit ? [ { point: hit } ] : [];
      }
    },
    Group: class Group {
      constructor() { this.children = []; }
      add(o) { this.children.push(o); }
    },
    BufferGeometry: class BufferGeometry { setFromPoints() { return this; } },
    LineBasicMaterial: class LineBasicMaterial { constructor(o) { this.o = o; } },
    Line: class Line { constructor(g, m) { this.geometry = g; this.material = m; } },
  },
  mapCamera: {},
  mapScene: scene,
  addEventListener() {},
  removeEventListener() {},
};
global.document = global.window.document;

const { createStudioRulerTool } = require("../frontend/modules/ruler_tool.js");

function resetWindow({ hits, nullGEB } = {}) {
  hitList = Array.isArray(hits) ? hits : [];
  hitIndex = 0;
  scene.children = [];
  nullGetElementById = nullGEB === true;
  global.window.document._els = {};
}

function ev() {
  return { clientX: 100, clientY: 100, currentTarget: global.window.document.getElementById("mapCanvas") };
}

/* ---------------- checks ---------------- */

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

check("factory exposes toggle/isActive/handleCanvasClick/clear/dispose", () => {
  const tool = createStudioRulerTool({
    getCamera: () => ({}),
    getScene: () => ({ children: [], add() {}, remove() {} }),
  });
  assert.strictEqual(typeof tool.toggle, "function");
  assert.strictEqual(typeof tool.isActive, "function");
  assert.strictEqual(typeof tool.handleCanvasClick, "function");
  assert.strictEqual(typeof tool.clear, "function");
  assert.strictEqual(typeof tool.dispose, "function");
});

check("toggle arms the ruler: Click point 1..., primary button class", () => {
  resetWindow();
  const tool = createStudioRulerTool({
    getCamera: () => global.window.mapCamera,
    getScene: () => global.window.mapScene,
    distTextId: "rulerDistText",
    btnId: "btn3DRuler",
  });
  const active = tool.toggle();
  assert.strictEqual(active, true);
  assert.strictEqual(tool.isActive(), true);
  assert.strictEqual(global.window.document.getElementById("rulerDistText").textContent, "Click point 1...");
  assert.strictEqual(global.window.document.getElementById("btn3DRuler").classList.contains("primary"), true);
});

check("toggle disarms: Off, primary class removed", () => {
  resetWindow();
  const tool = createStudioRulerTool({
    getCamera: () => global.window.mapCamera,
    getScene: () => global.window.mapScene,
    distTextId: "rulerDistText",
    btnId: "btn3DRuler",
  });
  tool.toggle();
  const active = tool.toggle();
  assert.strictEqual(active, false);
  assert.strictEqual(tool.isActive(), false);
  assert.strictEqual(global.window.document.getElementById("rulerDistText").textContent, "Off");
  assert.strictEqual(global.window.document.getElementById("btn3DRuler").classList.contains("primary"), false);
});

check("canvas click while disarmed does nothing", () => {
  resetWindow({ hits: [ pt(3, 4, 0) ] });
  let measured = null;
  const tool = createStudioRulerTool({
    getCamera: () => global.window.mapCamera,
    getScene: () => global.window.mapScene,
    distTextId: "rulerDistText",
    btnId: "btn3DRuler",
    onDistanceMeters: (dist) => { measured = dist; },
  });
  tool.handleCanvasClick(ev());
  assert.strictEqual(measured, null);
  assert.strictEqual(scene.children.length, 0);
});

check("canvas click armed but no camera / no THREE does not crash", () => {
  resetWindow({ hits: [ pt(3, 4, 0) ] });
  const tool = createStudioRulerTool({
    getCamera: () => undefined,
    getScene: () => global.window.mapScene,
    distTextId: "rulerDistText",
    btnId: "btn3DRuler",
  });
  const e = ev();
  tool.toggle();
  assert.strictEqual(tool.isActive(), true);
  tool.handleCanvasClick(e);
  assert.strictEqual(scene.children.length, 0);
  tool.clear();
});

check("first click on a hit shows Click point 2... and records the point", () => {
  resetWindow({ hits: [ pt(0, 0, 0) ] });
  let pointOne = false;
  const tool = createStudioRulerTool({
    getCamera: () => global.window.mapCamera,
    getScene: () => global.window.mapScene,
    distTextId: "rulerDistText",
    btnId: "btn3DRuler",
    onPointOne: () => { pointOne = true; },
  });
  tool.toggle();
  tool.handleCanvasClick(ev());
  assert.strictEqual(pointOne, true);
  assert.strictEqual(global.window.document.getElementById("rulerDistText").textContent, "Click point 2...");
  assert.strictEqual(scene.children.length, 0);
  tool.clear();
});

check("two-click sequence measures p1(0,0,0) -> p2(3,4,0): 5.00 m, dY 4.0 m, line drawn once", () => {
  resetWindow({ hits: [ pt(0, 0, 0), pt(3, 4, 0) ] });
  let got = null;
  let drawCount = 0;
  const origAdd = scene.add.bind(scene);
  scene.add = (o) => { drawCount += 1; return origAdd(o); };
  const tool = createStudioRulerTool({
    getCamera: () => global.window.mapCamera,
    getScene: () => scene,
    distTextId: "rulerDistText",
    btnId: "btn3DRuler",
    onDistanceMeters: (dist, dx, dy, dz) => { got = { dist, dx, dy, dz }; },
  });
  tool.toggle();
  tool.handleCanvasClick(ev());
  assert.strictEqual(global.window.document.getElementById("rulerDistText").textContent, "Click point 2...");
  assert.strictEqual(scene.children.length, 0);
  tool.handleCanvasClick(ev());
  assert.deepStrictEqual(got, { dist: 5, dx: "3.0", dy: "4.0", dz: "0.0" });
  assert.strictEqual(global.window.document.getElementById("rulerDistText").textContent, "5.00 m (\u0394Y: 4.0 m)");
  assert.strictEqual(drawCount, 1);
  assert.strictEqual(scene.children.length, 1);
  tool.clear();
});

check("third click measures p2(3,4,0) -> p3(3,4,10): 10.00 m, replaces the drawn line", () => {
  resetWindow({ hits: [ pt(0, 0, 0), pt(3, 4, 0), pt(3, 4, 10) ] });
  let last = null;
  let drawCount = 0;
  const origAdd = scene.add.bind(scene);
  scene.add = (o) => { drawCount += 1; return origAdd(o); };
  const tool = createStudioRulerTool({
    getCamera: () => global.window.mapCamera,
    getScene: () => scene,
    distTextId: "rulerDistText",
    btnId: "btn3DRuler",
    onDistanceMeters: (dist, dx, dy, dz) => { last = { dist, dx, dy, dz }; },
  });
  tool.toggle();
  tool.handleCanvasClick(ev());
  tool.handleCanvasClick(ev());
  tool.handleCanvasClick(ev());
  assert.deepStrictEqual(last, { dist: 10, dx: "0.0", dy: "0.0", dz: "10.0" });
  assert.strictEqual(global.window.document.getElementById("rulerDistText").textContent, "10.00 m (\u0394Y: 0.0 m)");
  assert.strictEqual(drawCount, 2);
  assert.strictEqual(scene.children.length, 1); // replaced, not accumulated
  tool.clear();
});

check("canvas click with no hits: no points, no line", () => {
  resetWindow({ hits: [] });
  let got = null;
  const tool = createStudioRulerTool({
    getCamera: () => global.window.mapCamera,
    getScene: () => global.window.mapScene,
    distTextId: "rulerDistText",
    btnId: "btn3DRuler",
    onDistanceMeters: (dist) => { got = dist; },
  });
  tool.toggle();
  tool.handleCanvasClick(ev());
  assert.strictEqual(got, null);
  assert.strictEqual(scene.children.length, 0);
  tool.clear();
});

check("clear() disarms, resets points, shows Off, removes line, calls onClear", () => {
  resetWindow({ hits: [ pt(1, 2, 3) ] });
  let cleared = false;
  const tool = createStudioRulerTool({
    getCamera: () => global.window.mapCamera,
    getScene: () => global.window.mapScene,
    distTextId: "rulerDistText",
    btnId: "btn3DRuler",
    onClear: () => { cleared = true; },
  });
  tool.toggle();
  tool.handleCanvasClick(ev());
  tool.clear();
  assert.strictEqual(tool.isActive(), false);
  assert.strictEqual(global.window.document.getElementById("rulerDistText").textContent, "Off");
  assert.strictEqual(cleared, true);
  assert.strictEqual(scene.children.length, 0);
});

check("dispose() removes the drawn line", () => {
  resetWindow({ hits: [ pt(1, 2, 3) ] });
  const tool = createStudioRulerTool({
    getCamera: () => global.window.mapCamera,
    getScene: () => global.window.mapScene,
    distTextId: "rulerDistText",
    btnId: "btn3DRuler",
  });
  tool.toggle();
  tool.handleCanvasClick(ev());
  tool.dispose();
  assert.strictEqual(scene.children.length, 0);
  assert.strictEqual(tool.isActive(), false);
});

check("toggle / handleCanvasClick never throw when the DOM ids are missing", () => {
  resetWindow({ nullGEB: true });
  const tool = createStudioRulerTool({
    getCamera: () => global.window.mapCamera,
    getScene: () => global.window.mapScene,
    distTextId: "rulerDistText",
    btnId: "btn3DRuler",
  });
  assert.doesNotThrow(() => tool.toggle());
  assert.doesNotThrow(() => tool.clear());
  assert.doesNotThrow(() => tool.dispose());
  assert.doesNotThrow(() => tool.handleCanvasClick({
    clientX: 1, clientY: 1,
    currentTarget: { getBoundingClientRect: () => ({ left: 0, top: 0, width: 10, height: 10 }) },
  }));
});

check("window.createStudioRulerTool factory is registered on window", () => {
  resetWindow();
  assert.strictEqual(typeof global.window.createStudioRulerTool, "function");
  const tool = global.window.createStudioRulerTool({ getCamera: () => global.window.mapCamera, getScene: () => global.window.mapScene });
  assert.strictEqual(typeof tool.toggle, "function");
});

_chain.then(() => {
  console.log(`\n${passed} passed, ${failed} failed`);
  if (failed > 0) process.exit(1);
  console.log("RULER_TOOL_NODE_TESTS_PASS 13");
});

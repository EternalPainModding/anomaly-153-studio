/* Node logic tests for frontend/modules/quest_inspector.js (M2.3 slice 20).
 *
 * The inspector is a plain ES module: all browser access goes through
 * injected callbacks (`document`, `storageGet`, `storageSet`), so the
 * splitter build, drag geometry and width clamping execute for real under
 * Node with a fake DOM — not string-matched.
 *   `node tests/m23_quest_inspector_node_test.js`
 * Exits non-zero on any failed assertion.
 */
"use strict";
const assert = require("assert");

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

/* ---------------- minimal fake window + document ----------------
   Set before require() so the module's browser wiring
   (window.createStudioQuestInspector / window.studioQuestInspector)
   is exercised too. */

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

class FakeEl {
  constructor(tagName = "DIV", doc) {
    this.tagName = tagName;
    this.doc = doc;
    this.id = "";
    this.style = {};
    this.dataset = {};
    this.classList = new FakeClassList();
    this.disabled = false;
    this.textContent = "";
    this.innerHTML = "";
    this.children = [];
    this._listeners = {};
  }
  appendChild(c) { c.parentNode = this; this.children.push(c); if (c.id) this.doc.register(c); return c; }
  setAttribute(k, v) { this[k] = v; }
  getAttribute(k) { return k in this ? this[k] : null; }
  addEventListener(t, fn) { (this._listeners[t] = this._listeners[t] || []).push(fn); }
  removeEventListener(t, fn) {
    if (t in this._listeners) this._listeners[t] = this._listeners[t].filter((f) => f !== fn);
  }
  dispatchEvent(ev) {
    (this._listeners[ev.type] || []).forEach((fn) => fn(ev));
    return !ev.defaultPrevented;
  }
  querySelector(sel) {
    if (sel === ".sidebar-right") return this.doc.els["sidebar-right"] || null;
    if (typeof sel === "string" && sel.startsWith("#")) return this.doc.els[sel.slice(1)] || null;
    return null;
  }
  querySelectorAll() { return []; }
  getBoundingClientRect() { return { width: 100, height: 400 }; }
}

class FakeDoc {
  constructor() {
    this.els = {};
    this.created = [];
    this.body = new FakeEl("BODY", this);
    this.body.style = {};
    this.body.classList = new FakeClassList();
  }
  createElement(tag) {
    const el = new FakeEl(tag, this);
    this.created.push(el);
    if (el.id) this.els[el.id] = el;
    return el;
  }
  register(el) { if (el.id) this.els[el.id] = el; return el; }
  getElementById(id) { return this.els[id] || null; }
  addEventListener(t, fn) { (this._listeners = this._listeners || {}); (this._listeners[t] = this._listeners[t] || []).push(fn); }
  removeEventListener(t, fn) { if (this._listeners && t in this._listeners) this._listeners[t] = this._listeners[t].filter((f) => f !== fn); }
  dispatchEvent(ev) { (this._listeners[ev.type] || []).forEach((fn) => fn(ev)); return !ev.defaultPrevented; }
}

class FakeEvent {
  constructor(type, init) {
    this.type = type;
    this.clientX = (init && init.clientX) || 0;
    this.clientY = (init && init.clientY) || 0;
    this.defaultPrevented = false;
  }
  preventDefault() { this.defaultPrevented = true; }
}

const storage = {
  d: {},
  calls: [],
  get(k, def) { return k in this.d ? this.d[k] : def; },
  set(k, v) { this.calls.push(["set", k, String(v)]); this.d[k] = String(v); },
  boomGet() { throw new Error("storage blocked"); },
};

global.window = {
  document: null, // filled per test below
  studioStorageGet: (k, def) => storage.get(k, def),
  studioStorageSet: (k, v) => storage.set(k, v),
};

const { createStudioQuestInspector } = require("../frontend/modules/quest_inspector.js");

function mkDoc() {
  const doc = new FakeDoc();
  global.window.document = doc;
  return doc;
}

function resetStorage() {
  storage.d = {};
  storage.calls = [];
}

function registerTabAndSidebar(doc) {
  const tab = doc.createElement("DIV");
  tab.id = "tab-quests";
  doc.register(tab);
  const sidebar = doc.createElement("DIV");
  sidebar.id = "sidebar-right";
  doc.register(sidebar);
  tab.appendChild(sidebar);
  return { tab, sidebar };
}

/* ---------------- factory / no-window safety ---------------- */

check("factory is exported and returns an object with an init function", async () => {
  resetStorage();
  const doc = mkDoc();
  const insp = createStudioQuestInspector({
    document: doc,
    storageGet: (k, d) => storage.get(k, d),
    storageSet: (k, v) => storage.set(k, v),
  });
  assert.ok(insp);
  assert.strictEqual(typeof insp.init, "function");
  assert.strictEqual(Object.keys(insp).length, 1);
  // Browser wiring present (module self-registers when window exists).
  assert.strictEqual(typeof window.createStudioQuestInspector, "function");
  assert.strictEqual(typeof window.studioQuestInspector.init, "function");
});

check("init without a document is a silent no-op", async () => {
  resetStorage();
  const insp = createStudioQuestInspector({ document: undefined, storageGet: storage.get.bind(storage), storageSet: storage.set.bind(storage) });
  assert.doesNotThrow(() => insp.init());
});

/* ---------------- init guards ---------------- */

check("init with no #tab-quests creates nothing", async () => {
  resetStorage();
  const doc = mkDoc();
  const insp = createStudioQuestInspector({ document: doc, storageGet: storage.get.bind(storage), storageSet: storage.set.bind(storage) });
  assert.doesNotThrow(() => insp.init());
  assert.strictEqual(doc.getElementById("qInspectorSplitter"), null);
});

check("init with #tab-quests but no .sidebar-right creates nothing", async () => {
  resetStorage();
  const doc = mkDoc();
  doc.createElement("DIV").id = "tab-quests"; // no sidebar inside
  const insp = createStudioQuestInspector({ document: doc, storageGet: storage.get.bind(storage), storageSet: storage.set.bind(storage) });
  assert.doesNotThrow(() => insp.init());
  assert.strictEqual(doc.getElementById("qInspectorSplitter"), null);
});

/* ---------------- width clamp & styling ---------------- */

check("init clamps a missing storage width to the 420 default", async () => {
  resetStorage();
  const doc = mkDoc();
  const { sidebar } = registerTabAndSidebar(doc);
  const insp = createStudioQuestInspector({ document: doc, storageGet: storage.get.bind(storage), storageSet: storage.set.bind(storage) });
  insp.init();
  const splitter = doc.getElementById("qInspectorSplitter");
  assert.ok(splitter);
  assert.strictEqual(splitter.id, "qInspectorSplitter");
  assert.strictEqual(splitter.title, "Drag to resize Quest/Dialog Inspector (280px - 780px)");
  assert.ok(splitter.innerHTML.includes("#8ab8b8"));
  // Missing storage -> the 420 default (clamped into [280, 780]).
  assert.strictEqual(sidebar.style.width, "420px");
  assert.strictEqual(sidebar.style.minWidth, "280px");
  assert.strictEqual(sidebar.style.maxWidth, "780px");
  assert.strictEqual(sidebar.style.position, "relative");
  assert.strictEqual(sidebar.style.flexShrink, "0");
});

check("init clamps an undersized storage width to 280", async () => {
  resetStorage();
  storage.d["anomaly_qinspector_width"] = "100";
  const doc = mkDoc();
  const { sidebar } = registerTabAndSidebar(doc);
  createStudioQuestInspector({ document: doc, storageGet: storage.get.bind(storage), storageSet: storage.set.bind(storage) }).init();
  assert.strictEqual(sidebar.style.width, "280px");
});

check("init clamps an oversized storage width to 780", async () => {
  resetStorage();
  storage.d["anomaly_qinspector_width"] = "900";
  const doc = mkDoc();
  const { sidebar } = registerTabAndSidebar(doc);
  createStudioQuestInspector({ document: doc, storageGet: storage.get.bind(storage), storageSet: storage.set.bind(storage) }).init();
  assert.strictEqual(sidebar.style.width, "780px");
});

check("init falls back to 420 when storage returns garbage", async () => {
  resetStorage();
  storage.d["anomaly_qinspector_width"] = "not-a-number";
  const doc = mkDoc();
  const { sidebar } = registerTabAndSidebar(doc);
  createStudioQuestInspector({ document: doc, storageGet: storage.get.bind(storage), storageSet: storage.set.bind(storage) }).init();
  assert.strictEqual(sidebar.style.width, "420px");
});

check("throwing storageGet falls back to default without crashing", async () => {
  resetStorage();
  const doc = mkDoc();
  const { sidebar } = registerTabAndSidebar(doc);
  const insp = createStudioQuestInspector({
    document: doc,
    storageGet: () => { throw new Error("blocked"); },
    storageSet: storage.set.bind(storage),
  });
  assert.doesNotThrow(() => insp.init());
  assert.strictEqual(sidebar.style.width, "420px");
});

/* ---------------- drag geometry + persistence ---------------- */

check("drag start records origin; mousemove clamps and persists width", async () => {
  resetStorage();
  const doc = mkDoc();
  const { sidebar, tab } = registerTabAndSidebar(doc);
  const insp = createStudioQuestInspector({ document: doc, storageGet: storage.get.bind(storage), storageSet: storage.set.bind(storage) });
  insp.init();
  // Missing storage -> 420 default (rect width only matters at drag start).
  assert.strictEqual(sidebar.style.width, "420px");
  const splitter = doc.getElementById("qInspectorSplitter");
  const startX = 500;
  const startY = 300;
  splitter.dispatchEvent(new FakeEvent("mousedown", { clientX: startX, clientY: startY }));
  assert.ok(splitter._listeners.mousedown.length > 0);
  assert.strictEqual(doc._listeners.mousemove.length, 1);
  assert.strictEqual(doc._listeners.mouseup.length, 1);
  // Drag left by 400 px: startW(100) - (100 - 500) = 500 -> width 500px, persisted rounded.
  doc.dispatchEvent(new FakeEvent("mousemove", { clientX: startX - 400, clientY: startY }));
  assert.strictEqual(sidebar.style.width, "500px");
  assert.deepStrictEqual(storage.calls, [["set", "anomaly_qinspector_width", "500"]]);
  // Drag right past the max: 100 - 600 = -500 -> clamped to 280.
  doc.dispatchEvent(new FakeEvent("mousemove", { clientX: startX + 600, clientY: startY }));
  assert.strictEqual(sidebar.style.width, "280px");
  assert.strictEqual(storage.calls[storage.calls.length - 1][2], "280");
});

check("mouseup detaches the drag listeners", async () => {
  resetStorage();
  const doc = mkDoc();
  registerTabAndSidebar(doc);
  const insp = createStudioQuestInspector({ document: doc, storageGet: storage.get.bind(storage), storageSet: storage.set.bind(storage) });
  insp.init();
  const splitter = doc.getElementById("qInspectorSplitter");
  splitter.dispatchEvent(new FakeEvent("mousedown", { clientX: 10, clientY: 10 }));
  assert.ok(doc._listeners.mousemove.length > 0);
  assert.ok(doc._listeners.mouseup.length > 0);
  doc.dispatchEvent(new FakeEvent("mouseup", { clientX: 10, clientY: 10 }));
  assert.strictEqual(doc._listeners.mousemove.length, 0);
  assert.strictEqual(doc._listeners.mouseup.length, 0);
});

check("re-init is a no-op: no duplicate splitter", async () => {
  resetStorage();
  const doc = mkDoc();
  registerTabAndSidebar(doc);
  const insp = createStudioQuestInspector({ document: doc, storageGet: storage.get.bind(storage), storageSet: storage.set.bind(storage) });
  insp.init();
  insp.init();
  insp.init();
  const n = doc.created.filter((e) => e.id === "qInspectorSplitter").length;
  assert.strictEqual(n, 1);
});

/* ---------------- per-instance isolation ---------------- */

check("each factory instance owns its own state (no module-level leakage)", async () => {
  resetStorage();
  const doc = mkDoc();
  registerTabAndSidebar(doc);
  const a = createStudioQuestInspector({ document: doc, storageGet: storage.get.bind(storage), storageSet: storage.set.bind(storage) });
  const b = createStudioQuestInspector({ document: doc, storageGet: storage.get.bind(storage), storageSet: storage.set.bind(storage) });
  assert.notStrictEqual(a, b);
  assert.strictEqual(typeof a.init, "function");
  assert.strictEqual(typeof b.init, "function");
});

/* ---------------- finish ---------------- */

_chain.then(() => {
  console.log(`QUEST_INSPECTOR_NODE_TESTS_PASS ${passed}` + (failed ? ` / ${failed} FAILED` : ""));
  process.exit(failed ? 1 : 0);
});

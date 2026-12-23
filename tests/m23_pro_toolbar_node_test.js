/* Node logic tests for frontend/modules/pro_toolbar.js (M2.3 slice 14).
 *
 * The 3D Pro toolbar is a plain ES module: all browser access goes through
 * injected getters/callbacks, so toolbar mounting, ruler arming and camera
 * bookmark save/delete/apply behaviour runs for real under Node with a fake
 * window + DOM, not string-matched.
 *   `node tests/m23_pro_toolbar_node_test.js`
 * Exits non-zero on any failed assertion.
 */
"use strict";
const assert = require("assert");

// ---------------- global fake window + DOM (installed before require) ----------------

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

function newEl(tag) {
  return {
    tagName: String(tag).toUpperCase(),
    id: null,
    className: "",
    attributes: {},
    classList: new FakeClassList(),
    textContent: "",
    style: {},
    children: [],
    parentElement: null,
    value: "",
    maxLength: -1,
    placeholder: "",
    disabled: false,
    checked: false,
    _listeners: {},
    getAttribute(k) { return k in this.attributes ? this.attributes[k] : null; },
    setAttribute(k, v) {
      this.attributes[k] = String(v);
      if (k === "id") docEls[String(v)] = this;
    },
    addEventListener(t, fn) {
      if (!this._listeners[t]) this._listeners[t] = [];
      this._listeners[t].push(fn);
    },
    removeEventListener() {},
    appendChild(c) {
      if (c) { this.children.push(c); c.parentElement = this; }
    },
    removeChild(c) {
      this.children = this.children.filter((x) => x !== c);
      if (c) c.parentElement = null;
    },
    getBoundingClientRect: () => ({ left: 0, top: 0, width: 800, height: 600 }),
    focus() {},
  };
}

const BTN_RULER_ID = "btn3DRuler";
const DIST_TEXT_ID = "rulerDistText";
const BOOKMARK_SELECT_ID = "camBookmarkSelect";
const BOOKMARK_NAME_INPUT_ID = "inpCamBookmarkName";
const BTN_SAVE_ID = "btnSaveCamBookmark";
const BTN_DELETE_ID = "btnDeleteCamBookmark";

const toasts = [];
const storage = {};
storage.getItem = () => null;
storage.setItem = (k, v) => { storage._last = [k, v]; };
storage.clear = () => { storage._last = null; };

const docEls = {};
const container = newEl("div");
container.setAttribute("id", "viewport-toolbar");
const vp = newEl("div");
vp.setAttribute("id", "mapCanvas");

const doc = {
  _els: docEls,
  // Only elements that explicitly called setAttribute("id", ...) are
  // found -- mirrors real document.getElementById after the toolbar builds
  // its DOM via setAttribute("id", ...).
  getElementById(id) {
    return docEls[id] || null;
  },
  querySelector(sel) {
    if (sel === "#tab-map .viewport-toolbar") return container;
    return null;
  },
  createElement(tag) {
    return newEl(tag);
  },
};
global.window = {
  document: doc,
  localStorage: storage,
  showStudioToast: (msg, isWarn) => { toasts.push([String(msg), Boolean(isWarn)]); },
  addEventListener() {},
  removeEventListener() {},
};
global.document = doc;

const { createStudioPro3DToolbar } = require("../frontend/modules/pro_toolbar.js");

function reset() {
  toasts.length = 0;
  storage.clear();
  Object.keys(docEls).forEach((k) => delete docEls[k]);
  container.children.length = 0;
  container.style = {};
  vp.children.length = 0;
  vp.style = {};
  Object.keys(vp._listeners).forEach((k) => delete vp._listeners[k]);
}

function elWithId(id) {
  return doc.getElementById(id);
}

function click(el) {
  (el._listeners["click"] || []).forEach((fn) => fn({}));
}

function change(el) {
  (el._listeners["change"] || []).forEach((fn) => fn({}));
}

function keydownEnter(el) {
  (el._listeners["keydown"] || []).forEach((fn) => fn({ key: "Enter", preventDefault: () => {} }));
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

check("factory exposes inject/dispose/isMounted/getRulerTool/getCameraBookmarks", () => {
  reset();
  const tb = createStudioPro3DToolbar({
    containerEl: () => container,
    getCamera: () => ({}),
    getScene: () => ({ children: [], add() {}, remove() {} }),
    getControls: () => ({ target: { set() {} }, update() {} }),
  });
  assert.strictEqual(typeof tb.inject, "function");
  assert.strictEqual(typeof tb.dispose, "function");
  assert.strictEqual(typeof tb.isMounted, "function");
  assert.strictEqual(typeof tb.getRulerTool, "function");
  assert.strictEqual(typeof tb.getCameraBookmarks, "function");
  assert.strictEqual(tb.isMounted(), false);
});

check("inject with no container returns false and mounts nothing", () => {
  reset();
  const tb = createStudioPro3DToolbar({
    containerEl: () => null,
    getCamera: () => ({}),
    getScene: () => ({ children: [] }),
    getControls: () => ({}),
  });
  assert.strictEqual(tb.inject(), false);
  assert.strictEqual(container.children.length, 0);
  assert.strictEqual(tb.isMounted(), false);
});

check("inject builds the ruler + bookmark toolbar DOM once (idempotent)", () => {
  reset();
  const tb = createStudioPro3DToolbar({
    containerEl: () => container,
    viewportEl: () => vp,
    getCamera: () => ({}),
    getScene: () => ({ children: [] }),
    getControls: () => ({}),
  });
  assert.strictEqual(tb.inject(), true);
  assert.strictEqual(tb.isMounted(), true);
  assert.strictEqual(container.children.length, 1);
  const rulerBtn = elWithId(BTN_RULER_ID);
  const distText = elWithId(DIST_TEXT_ID);
  const select = elWithId(BOOKMARK_SELECT_ID);
  const nameInput = elWithId(BOOKMARK_NAME_INPUT_ID);
  const saveBtn = elWithId(BTN_SAVE_ID);
  const deleteBtn = elWithId(BTN_DELETE_ID);
  assert.ok(rulerBtn, "btn3DRuler exists");
  assert.ok(distText, "rulerDistText exists");
  assert.strictEqual(distText.textContent, "Off");
  assert.ok(select, "camBookmarkSelect exists");
  assert.ok(nameInput, "inpCamBookmarkName exists");
  assert.ok(saveBtn, "btnSaveCamBookmark exists");
  assert.ok(deleteBtn, "btnDeleteCamBookmark exists");
  assert.strictEqual(deleteBtn.disabled, true);
  // Idempotent: a second inject does not duplicate the toolbar.
  assert.strictEqual(tb.inject(), true);
  assert.strictEqual(container.children.length, 1);
  // The wrap is the toolbar root and holds all five controls.
  const wrap = container.children[0];
  assert.strictEqual(wrap.children.length, 5);
});

check("ruler button click arms the ruler and toggles the primary class", () => {
  reset();
  const tb = createStudioPro3DToolbar({
    containerEl: () => container,
    viewportEl: () => vp,
    getCamera: () => ({}),
    getScene: () => ({ children: [] }),
    getControls: () => ({}),
  });
  tb.inject();
  const rulerBtn = elWithId(BTN_RULER_ID);
  const distText = elWithId(DIST_TEXT_ID);
  const tool = tb.getRulerTool();
  assert.ok(tool, "ruler tool created");
  click(rulerBtn);
  assert.strictEqual(tool.isActive(), true);
  assert.strictEqual(rulerBtn.classList.contains("primary"), true);
  assert.strictEqual(distText.textContent, "Click point 1...");
  click(rulerBtn);
  assert.strictEqual(tool.isActive(), false);
  assert.strictEqual(rulerBtn.classList.contains("primary"), false);
  assert.strictEqual(distText.textContent, "Off");
});

check("canvas click is wired to the ruler tool (no crash without THREE)", () => {
  reset();
  const tb = createStudioPro3DToolbar({
    containerEl: () => container,
    viewportEl: () => vp,
    getCamera: () => ({ position: { set() {} } }),
    getScene: () => ({ children: [] }),
    getControls: () => ({ target: { set() {} }, update() {} }),
  });
  tb.inject();
  const clickFns = vp._listeners["click"] || [];
  assert.strictEqual(clickFns.length, 1, "canvas click listener registered");
  // Armed ruler + canvas click: handleCanvasClick runs (early-return without THREE).
  const tool = tb.getRulerTool();
  tool.toggle();
  assert.doesNotThrow(() => clickFns[0]({
    clientX: 100, clientY: 100,
    currentTarget: { getBoundingClientRect: () => ({ left: 0, top: 0, width: 800, height: 600 }) },
  }));
  tool.clear();
});

check("camera bookmark save persists + toasts + resets the name input", () => {
  reset();
  const tb = createStudioPro3DToolbar({
    containerEl: () => container,
    viewportEl: () => vp,
    getCamera: () => ({ position: { set() {} } }),
    getScene: () => ({ children: [] }),
    getControls: () => ({ target: { set() {} }, update() {} }),
    storage,
    toast: (msg, isWarn) => { toasts.push([String(msg), Boolean(isWarn)]); },
  });
  tb.inject();
  const nameInput = elWithId(BOOKMARK_NAME_INPUT_ID);
  nameInput.value = "My View";
  click(elWithId(BTN_SAVE_ID));
  assert.ok(toasts.some((t) => t[0].includes('"My View" saved')), `saved toast missing: ${JSON.stringify(toasts)}`);
  assert.strictEqual(storage._last && storage._last[0], "anomaly_cam_bookmarks_v1");
  assert.ok(JSON.parse(storage._last[1]).some((b) => b.name === "My View"), "bookmark persisted");
  assert.strictEqual(nameInput.value, "View 2", "name input reset after save");
  const cb = tb.getCameraBookmarks();
  assert.ok(cb, "camera bookmarks instance created");
  assert.strictEqual(cb.getBookmarks().length, 1);
});

check("Enter key on the bookmark name input commits the save", () => {
  reset();
  const tb = createStudioPro3DToolbar({
    containerEl: () => container,
    viewportEl: () => vp,
    getCamera: () => ({ position: { set() {} } }),
    getScene: () => ({ children: [] }),
    getControls: () => ({ target: { set() {} }, update() {} }),
    storage,
    toast: (msg, isWarn) => { toasts.push([String(msg), Boolean(isWarn)]); },
  });
  tb.inject();
  const nameInput = elWithId(BOOKMARK_NAME_INPUT_ID);
  nameInput.value = "Enter View";
  keydownEnter(nameInput);
  assert.ok(toasts.some((t) => t[0].includes('"Enter View" saved')), `enter-save toast missing: ${JSON.stringify(toasts)}`);
  assert.strictEqual(nameInput.value, "View 2");
});

check("delete selected bookmark removes it and toasts", () => {
  reset();
  const tb = createStudioPro3DToolbar({
    containerEl: () => container,
    viewportEl: () => vp,
    getCamera: () => ({ position: { set() {} } }),
    getScene: () => ({ children: [] }),
    getControls: () => ({ target: { set() {} }, update() {} }),
    storage,
    toast: (msg, isWarn) => { toasts.push([String(msg), Boolean(isWarn)]); },
  });
  tb.inject();
  const sel = elWithId(BOOKMARK_SELECT_ID);
  const cb = tb.getCameraBookmarks();
  const nameInput = elWithId(BOOKMARK_NAME_INPUT_ID);
  nameInput.value = "Old View";
  click(elWithId(BTN_SAVE_ID));
  assert.strictEqual(cb.getBookmarks().length, 1);
  sel.value = "0";
  click(elWithId(BTN_DELETE_ID));
  assert.ok(toasts.some((t) => t[0].includes('"Old View" deleted')), `deleted toast missing: ${JSON.stringify(toasts)}`);
  assert.strictEqual(cb.getBookmarks().length, 0);
  assert.strictEqual(storage._last && storage._last[0], "anomaly_cam_bookmarks_v1");
});

check("bookmark select change refreshes dropdown and applies the selection", () => {
  reset();
  const tb = createStudioPro3DToolbar({
    containerEl: () => container,
    viewportEl: () => vp,
    getCamera: () => ({ position: { set() {} } }),
    getScene: () => ({ children: [] }),
    getControls: () => ({ target: { set() {} }, update() {} }),
    storage,
    onChange: () => {},
  });
  tb.inject();
  const cb = tb.getCameraBookmarks();
  const nameInput = elWithId(BOOKMARK_NAME_INPUT_ID);
  nameInput.value = "View A";
  click(elWithId(BTN_SAVE_ID));
  assert.strictEqual(cb.getBookmarks().length, 1);
  assert.strictEqual(storage._last && storage._last[0], "anomaly_cam_bookmarks_v1");
  const select = elWithId(BOOKMARK_SELECT_ID);
  select.value = "0";
  change(select);
  // applySelected moves the camera + controls and refreshes the dropdown;
  // the bookmark list stays intact (one entry).
  assert.strictEqual(cb.getBookmarks().length, 1);
});

check("dispose removes the toolbar and clears instance state", () => {
  reset();
  const tb = createStudioPro3DToolbar({
    containerEl: () => container,
    viewportEl: () => vp,
    getCamera: () => ({}),
    getScene: () => ({ children: [] }),
    getControls: () => ({}),
  });
  tb.inject();
  assert.strictEqual(container.children.length, 1);
  assert.strictEqual(tb.isMounted(), true);
  const wrap = container.children[0];
  tb.dispose();
  assert.strictEqual(container.children.length, 0);
  assert.strictEqual(wrap.parentElement, null, "toolbar wrap detached from its container");
  assert.strictEqual(tb.isMounted(), false);
});

check("window.createStudioPro3DToolbar factory is registered on window", () => {
  reset();
  assert.strictEqual(typeof global.window.createStudioPro3DToolbar, "function");
  const tb = global.window.createStudioPro3DToolbar({
    containerEl: () => container,
    getCamera: () => ({}),
    getScene: () => ({ children: [] }),
    getControls: () => ({}),
  });
  assert.strictEqual(typeof tb.inject, "function");
});

_chain.then(() => {
  console.log(`\n${passed} passed, ${failed} failed`);
  if (failed > 0) process.exit(1);
  console.log("PRO_TOOLBAR_NODE_TESTS_PASS 11");
});

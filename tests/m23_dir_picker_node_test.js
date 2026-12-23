/* Node logic tests for frontend/modules/dir_picker.js (M2.3 slice 9).
 *
 * The picker is a plain ES module: all browser access goes through a
 * captured `win`, so it loads headless under Node and every behaviour is
 * driven for real under Node, not string-matched.
 *   `node tests/m23_dir_picker_node_test.js`
 * Exits non-zero on any failed assertion.
 */
"use strict";
const assert = require("assert");
const { createStudioDirPicker } = require("../frontend/modules/dir_picker.js");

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

/* ---------------- minimal fake window + DOM ---------------- */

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
    this.readOnly = false;
    this.placeholder = "";
    this.title = "";
    this.textContent = "";
    this.value = "";
    this.innerHTML = "";
    this.children = [];
    this._listeners = {};
    this.focused = false;
    this.selected = false;
    this.clicked = false;
    this.href = null;
    this.download = null;
  }
  appendChild(c) { c.parentNode = this; this.children.push(c); return c; }
  setAttribute(k, v) { this[k] = v; }
  getAttribute(k) { return k in this ? this[k] : null; }
  addEventListener(t, fn) { (this._listeners[t] = this._listeners[t] || []).push(fn); }
  removeEventListener() { /* no-op */ }
  querySelector(sel) {
    if (typeof sel === "string" && sel.startsWith("#")) return this.doc.els[sel.slice(1)] || null;
    return null;
  }
  querySelectorAll() { return []; }
  getBoundingClientRect() { return { height: 132, width: 100 }; }
  focus() { this.focused = true; }
  select() { this.selected = true; }
  click() { this.clicked = true; }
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
  querySelector() { return null; }
  addEventListener() { /* no-op */ }
  removeEventListener() { /* no-op */ }
}

function el(doc, id) {
  let e = doc.els[id];
  if (!e) {
    e = new FakeEl("DIV", doc);
    e.id = id;
    doc.register(e);
  }
  return e;
}

/* The picker sets element ids after createElement, so doc.els may not know
   them yet; fall back to the doc.created log (every createElement lands
   there) so tests can still address dynamic elements by id. */
function byId(doc, id) {
  return doc.els[id] || doc.created.find((e) => e.id === id) || null;
}

function mkWindow(fetchRes) {
  const doc = new FakeDoc();
  const calls = [];
  let customFetch = null;
  const win = {
    document: doc,
    studioFetchJson: async (url, opts) => {
      calls.push({ url, method: (opts && opts.method) || "GET", body: opts && opts.body });
      if (typeof customFetch === "function") return customFetch(url, opts);
      if (typeof fetchRes === "function") return fetchRes(url, opts);
      return fetchRes;
    },
    setFetch(res) { customFetch = async () => res; },
    setFetchFail() { customFetch = async () => { throw new Error("backend down"); }; },
  };
  return { win, doc, calls, el: (id) => el(doc, id) };
}

/* ---------------- no window ---------------- */

check("loads without a window and exposes the factory API", async () => {
  const p = createStudioDirPicker({});
  assert.ok(p);
  assert.strictEqual(typeof p.open, "function");
  assert.strictEqual(typeof p.close, "function");
  assert.strictEqual(await p.open(), false); // no document -> nothing to open, no throw
});

/* ---------------- open() with a document ---------------- */

function dirListing(overrides) {
  return Object.assign({
    current_path: "/home/nils/anomaly",
    parent_path: "/home/nils",
    roots: ["C:", "/", "/mnt/data"],
    subdirs: [
      { name: "gamedata", path: "/home/nils/anomaly/gamedata", is_anomaly_candidate: true },
      { name: "mods", path: "/home/nils/anomaly/mods" },
    ],
    truncated: false,
    total_subdirs: 2,
  }, overrides);
}

check("open() builds the picker once, shows title/roots/input, reuses instance, close hides", async () => {
  const { win, doc, calls, el } = mkWindow(dirListing());
  const target = el("inpAnomalyPath");
  target.value = "/home/nils/anomaly";
  const p = createStudioDirPicker({ window: win });
  assert.strictEqual(await p.open("inpAnomalyPath", "Pick S.T.A.L.K.E.R. root"), true);
  const picker = byId(doc, "v010CrossDirPickerModal");
  assert.ok(picker);
  assert.strictEqual(picker.style.display, "flex");
  // Title bar.
  const title = doc.created.filter((e) => String(e.tagName).toUpperCase() === "STRONG")[0];
  assert.ok(title);
  assert.ok(title.textContent.includes("Pick S.T.A.L.K.E.R. root"));
  // Roots rendered as buttons.
  const rootBtns = doc.created.filter((e) => e.className === "btn-dir-root");
  assert.strictEqual(rootBtns.length, 3);
  assert.strictEqual(rootBtns[0].textContent, "C:");
  assert.strictEqual(rootBtns[1].textContent, "/");
  assert.strictEqual(rootBtns[2].textContent, "/mnt/data");
  // Path input mirrors the target input.
  const inp = byId(doc, "inpDirPickerCurrent");
  assert.ok(inp);
  assert.strictEqual(inp.value, "/home/nils/anomaly");
  // Subdir rows.
  const rows = doc.created.filter((e) => e.className === "dir-row-item");
  assert.strictEqual(rows.length, 2);
  assert.strictEqual(rows[0].dataset.path, "/home/nils/anomaly/gamedata");
  assert.strictEqual(rows[1].dataset.path, "/home/nils/anomaly/mods");
  assert.strictEqual(rows[0].children[0].textContent, "[DIR] gamedata");
  assert.strictEqual(rows[0].children[1].textContent, "[db/*.db0 detected]");
  // Reopening reuses the same picker instance (no duplicates) and re-renders.
  const first = picker;
  assert.strictEqual(await p.open(), true);
  assert.strictEqual(byId(doc, "v010CrossDirPickerModal"), first);
  assert.strictEqual(first.style.display, "flex");
  assert.strictEqual(calls.length, 2);
  assert.deepStrictEqual(JSON.parse(calls[0].body), { path: "/home/nils/anomaly" });
  assert.deepStrictEqual(JSON.parse(calls[1].body), { path: "" }); // re-open with no target input
  p.close();
  assert.strictEqual(first.style.display, "none");
});

check("clicking a subdirectory re-renders into that folder", async () => {
  let secondPath = null;
  const { win, doc, calls, el } = mkWindow((url, opts) => {
    const body = JSON.parse(opts.body);
    if (!body.path || body.path === "/home/nils/anomaly") return dirListing();
    secondPath = body.path;
    return dirListing({ current_path: body.path, subdirs: [], roots: [], parent_path: "/home/nils" });
  });
  const target = el("inpX");
  target.value = "/home/nils/anomaly";
  const p = createStudioDirPicker({ window: win });
  await p.open("inpX", "t");
  const row = doc.created.filter((e) => e.className === "dir-row-item")[0];
  row._listeners.click[0]();
  assert.strictEqual(secondPath, "/home/nils/anomaly/gamedata");
  assert.strictEqual(calls.length, 2);
});

check("a drive root button re-renders that root", async () => {
  let rootPath = null;
  const { win, doc, calls, el } = mkWindow((url, opts) => {
    rootPath = JSON.parse(opts.body).path;
    return dirListing({ current_path: rootPath, subdirs: [], parent_path: "/" });
  });
  const target = el("inpY");
  target.value = "/home/nils/anomaly";
  const p = createStudioDirPicker({ window: win });
  await p.open("inpY", "t");
  const rootBtns = doc.created.filter((e) => e.className === "btn-dir-root");
  assert.strictEqual(rootBtns.length, 3);
  const rootBtn = rootBtns[1];
  rootBtn._listeners.click[0]();
  assert.strictEqual(rootPath, "/");
  assert.strictEqual(calls.length, 2);
});

check("Up One Level re-renders with parent_path", async () => {
  let upPath = null;
  const { win, doc, calls, el } = mkWindow((url, opts) => {
    upPath = JSON.parse(opts.body).path;
    return dirListing({ current_path: upPath, subdirs: [], roots: [], parent_path: "/home/nils" });
  });
  const target = el("inpZ");
  target.value = "/home/nils/anomaly";
  const p = createStudioDirPicker({ window: win });
  await p.open("inpZ", "t");
  const btnUp = byId(doc, "btnDirUp");
  assert.ok(btnUp);
  btnUp._listeners.click[0]();
  assert.strictEqual(upPath, "/home/nils");
  assert.strictEqual(calls.length, 2);
});

check("Go re-renders from the path input", async () => {
  let goPath = null;
  const { win, doc, calls, el } = mkWindow((url, opts) => {
    goPath = JSON.parse(opts.body).path;
    return dirListing({ current_path: goPath, subdirs: [], roots: [], parent_path: "/" });
  });
  const target = el("inpW");
  target.value = "/home/nils/anomaly";
  const p = createStudioDirPicker({ window: win });
  await p.open("inpW", "t");
  const goInp = byId(doc, "inpDirPickerCurrent");
  goInp.value = "/custom/path";
  const btnGo = byId(doc, "btnDirGo");
  assert.ok(btnGo);
  btnGo._listeners.click[0]();
  assert.strictEqual(goPath, "/custom/path");
  assert.strictEqual(calls.length, 2);
});

check("Use This Folder writes the chosen path into the target input and closes", async () => {
  const { win, doc, calls, el } = mkWindow(dirListing({ subdirs: [], roots: [] }));
  const target = el("inpTarget");
  target.value = "/preset/path";
  const p = createStudioDirPicker({ window: win });
  await p.open("inpTarget", "t");
  const goInp = byId(doc, "inpDirPickerCurrent");
  goInp.value = "/chosen/path";
  const btnSelect = byId(doc, "btnSelectThisFolder");
  assert.ok(btnSelect);
  btnSelect._listeners.click[0]();
  assert.strictEqual(target.value, "/chosen/path");
  assert.strictEqual(byId(doc, "v010CrossDirPickerModal").style.display, "none");
  assert.strictEqual(calls.length, 1); // no re-render on select
});

check("empty subdir list shows the empty message", async () => {
  const { win, doc, el } = mkWindow(dirListing({ subdirs: [], roots: [] }));
  el("inpE");
  const p = createStudioDirPicker({ window: win });
  await p.open("inpE", "t");
  assert.ok(doc.created.some((e) => e.textContent === "No subdirectories in this folder."));
});

/* ---------------- error handling ---------------- */

check("backend failure renders the error UI and Retry re-renders", async () => {
  const { win, doc, calls, el } = mkWindow(dirListing());
  win.setFetchFail();
  el("inpF");
  const p = createStudioDirPicker({ window: win });
  await p.open("inpF", "t");
  assert.ok(doc.created.some((e) => e.id === "btnRetryDirPicker"));
  assert.ok(doc.created.some((e) => e.id === "btnCloseDirPickerErr"));
  assert.ok(doc.created.some((e) => e.textContent && e.textContent.includes("Folder list could not be loaded: backend down")));
  const retry = byId(doc, "btnRetryDirPicker");
  retry._listeners.click[0]();
  assert.strictEqual(calls.length, 2);
  const closeErr = byId(doc, "btnCloseDirPickerErr");
  closeErr._listeners.click[0]();
  assert.strictEqual(byId(doc, "v010CrossDirPickerModal").style.display, "none");
});

check("missing studioFetchJson shows an honest error instead of crashing", async () => {
  const { win, doc, el } = mkWindow(dirListing());
  delete win.studioFetchJson;
  el("inpG");
  const p = createStudioDirPicker({ window: win });
  assert.strictEqual(await p.open("inpG", "t"), true);
  assert.ok(doc.created.some((e) => e.textContent && e.textContent.includes("studioFetchJson not available")));
});

_chain.then(() => {
  console.log(`\n${passed} passed, ${failed} failed`);
  console.log(`DIR_PICKER_NODE_TESTS_PASS ${passed}`);
  process.exit(failed === 0 ? 0 : 1);
});

/* Node logic tests for the VFS search/model-load "latest request wins" guards.
 *
 * Typing in the OGF / LTX search boxes fires one request per keystroke and each
 * request performs two fetches (list + browse). Without sequencing, a slower
 * older response overwrote the newer query's results, and the lazy tree's
 * `loading` guard silently dropped the newest query entirely.
 *
 *   node tests/m23_vfs_search_race_node_test.js
 * Exits non-zero on any failed assertion.
 */
"use strict";
const assert = require("assert");
const { createDocument, createWindow } = require("./m23_dom_fakes.js");

const doc = createDocument();
const win = createWindow(doc);
win.showStudioToast = function (msg) { toasts.push(String(msg)); };
let toasts = [];

global.document = doc;
global.window = win;
global.THREE = global.THREE; // not needed: failure paths only

function deferred() {
  let resolve, reject;
  const promise = new Promise((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

const pending = [];
global.fetch = function (url) {
  const d = deferred();
  pending.push({ url: String(url), d });
  return d.promise;
};

function takePending(part) {
  const idx = pending.findIndex((e) => e.url.includes(part));
  assert.ok(idx >= 0, `expected a pending fetch containing "${part}", have: `
    + pending.map((e) => e.url).join(", "));
  return pending.splice(idx, 1)[0];
}

function jsonResponse(payload, ok = true, status = 200) {
  return { ok, status, json: async () => payload };
}

function flush() {
  return new Promise((r) => setImmediate(r));
}

const { createVfsLazyTree } = require("../frontend/modules/vfs_lazy_tree.js");
const ogf = require("../frontend/modules/ogf_viewer_tab.js");
require("../frontend/modules/ltx_editor_tab.js");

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

function mkEl(id, tag = "div") {
  const el = doc.createElement(tag);
  el.id = id;
  return el;
}

check("lazy tree: an older search response never overwrites a newer one", async () => {
  pending.length = 0;
  const container = mkEl("testTreeContainer", "div");
  const tree = createVfsLazyTree({
    apiBrowse: "/api/test_browse",
    container,
    onPickFile: () => {},
  });

  const pOld = tree.load("a");
  const pNew = tree.load("ab");

  const fNew = takePending("q=ab");
  fNew.d.resolve(jsonResponse({ total: 1, returned: 1, truncated: false, matches: ["new_result.ogf"] }));
  await pNew;

  const fOld = takePending("q=a&");
  fOld.d.resolve(jsonResponse({ total: 1, returned: 1, truncated: false, matches: ["old_result.ogf"] }));
  await pOld;

  const head = container.children[0];
  assert.ok(head && String(head.textContent).includes('for "ab"'),
    "newest query result header must stay on screen");
  const text = container.children.map((c) => c.innerHTML).join(" ");
  assert.ok(text.includes("new_result.ogf"), "newest match must be shown");
  assert.ok(!text.includes("old_result.ogf"), "stale match must not appear");
});

check("lazy tree: a stale failure does not replace newer results with an error", async () => {
  pending.length = 0;
  const container = mkEl("testTreeContainer2", "div");
  const tree = createVfsLazyTree({
    apiBrowse: "/api/test_browse",
    container,
    onPickFile: () => {},
  });

  const pOld = tree.load("x");
  const pNew = tree.load("xy");

  const fNew = takePending("q=xy");
  fNew.d.resolve(jsonResponse({ total: 1, returned: 1, truncated: false, matches: ["xy_ok.ogf"] }));
  await pNew;

  const fOld = takePending("q=x&");
  fOld.d.reject(new Error("late stale failure"));
  await pOld;

  const text = container.children.map((c) => c.innerHTML).join(" ");
  assert.ok(text.includes("xy_ok.ogf"), "newer results must remain");
  assert.ok(!String(container.innerHTML).includes("Could not load file tree"));
  assert.ok(!text.includes("Could not load file tree"));
});

check("lazy tree: the newest query is not dropped while a previous fetch is in flight", async () => {
  pending.length = 0;
  const container = mkEl("testTreeContainer3", "div");
  const tree = createVfsLazyTree({
    apiBrowse: "/api/test_browse",
    container,
    onPickFile: () => {},
  });
  const p1 = tree.load("first");
  const p2 = tree.load("second");
  assert.strictEqual(pending.length, 2, "both loads must issue a request");
  const f2 = takePending("q=second");
  f2.d.resolve(jsonResponse({ total: 1, returned: 1, truncated: false, matches: ["second.ogf"] }));
  await p2;
  const f1 = takePending("q=first");
  f1.d.resolve(jsonResponse({ total: 1, returned: 1, truncated: false, matches: ["first.ogf"] }));
  await p1;
  const text = container.children.map((c) => c.innerHTML).join(" ");
  assert.ok(text.includes("second.ogf"));
  assert.ok(!text.includes("first.ogf"));
});

check("ogf search: older response cannot overwrite the newer query", async () => {
  pending.length = 0;
  const search = mkEl("ogfSearch", "input");
  const list = mkEl("ogfList", "div");
  search.value = "ak";
  const pOld = win.searchOgfList();
  search.value = "ak74";
  const pNew = win.searchOgfList();
  await flush();

  const fNewList = takePending("q=ak74");
  fNewList.d.resolve(jsonResponse({
    ok: true, total: 1, matches: ["dynamics/wpn/wpn_ak74.ogf"],
  }));
  await flush();
  const fNewBrowse = takePending("ogf_browse");
  assert.ok(fNewBrowse.url.includes("q=ak74"));
  fNewBrowse.d.resolve(jsonResponse({
    ok: true, total: 1, returned: 1, truncated: false,
    matches: ["dynamics/wpn/wpn_ak74.ogf"],
  }));
  await pNew;

  const fOldList = takePending("q=ak");
  fOldList.d.resolve(jsonResponse({
    ok: true, total: 1, matches: ["stale/wpn_ak_stale.ogf"],
  }));
  await pOld;
  await flush();

  const rows = list.children.map((c) => c.innerHTML).join(" ");
  assert.ok(rows.includes("wpn_ak74.ogf"), "newer query row must remain");
  assert.ok(!rows.includes("wpn_ak_stale.ogf"), "stale row must not be injected");
  assert.ok(String(list.children[0].textContent).includes('for "ak74"'));
});

check("ltx search: older response cannot overwrite the newer query", async () => {
  pending.length = 0;
  const search = mkEl("ltxSearch", "input");
  const list = mkEl("ltxList", "div");
  mkEl("ltxFilesHeader", "span");
  search.value = "w_ak";
  const pOld = win.searchLtxList();
  search.value = "w_ak74";
  const pNew = win.searchLtxList();
  await flush();

  const fNewList = takePending("ltx_list?q=w_ak74");
  fNewList.d.resolve(jsonResponse({
    ok: true, total: 1, matches: ["items/weapons/w_ak74.ltx"],
  }));
  await flush();
  const fNewBrowse = takePending("ltx_browse");
  assert.ok(fNewBrowse.url.includes("q=w_ak74"));
  fNewBrowse.d.resolve(jsonResponse({
    ok: true, total: 1, returned: 1, truncated: false,
    matches: ["items/weapons/w_ak74.ltx"],
  }));
  await pNew;

  const fOldList = takePending("ltx_list?q=w_ak");
  fOldList.d.resolve(jsonResponse({
    ok: true, total: 1, matches: ["stale/w_ak_old.ltx"],
  }));
  await pOld;
  await flush();

  const rows = list.children.map((c) => c.innerHTML).join(" ");
  assert.ok(rows.includes("w_ak74.ltx"));
  assert.ok(!rows.includes("w_ak_old.ltx"));
});

check("ogf model load: a stale failure does not override the newer load result", async () => {
  pending.length = 0;
  toasts = [];
  const title = mkEl("ogfTitle", "strong");
  const insp = mkEl("ogfInspector", "div");

  const pOld = win.loadOgfModel("old/bad.ogf");
  const pNew = win.loadOgfModel("new/bad.ogf", null, { silent: true });
  assert.ok(String(title.textContent).includes("Loading"), "loading state must show");
  assert.ok(String(title.textContent).includes("new/bad.ogf"));

  const fNew = takePending("new%2Fbad.ogf");
  fNew.d.resolve(jsonResponse({ error: "OGF not found" }));
  const rNew = await pNew;
  assert.strictEqual(rNew, false);
  assert.strictEqual(title.textContent, "No model loaded");
  const inspAfterNew = insp.innerHTML;

  const fOld = takePending("old%2Fbad.ogf");
  fOld.d.resolve(jsonResponse({ error: "OGF not found" }));
  await pOld;

  assert.strictEqual(title.textContent, "No model loaded",
    "stale failure must not overwrite the newer state");
  assert.strictEqual(insp.innerHTML, inspAfterNew);
  assert.ok(!toasts.some((t) => t.includes("old/bad.ogf")),
    "stale failure must not toast for the old model");
});

check("ogf texture header discloses backend truncation", () => {
  assert.strictEqual(
    ogf.ogfTextureHeader({ textures: [{}, {}], textures_total: 42, textures_truncated: true }),
    "Textures (.dds) & Shaders (showing first 2 of 42)");
  assert.strictEqual(
    ogf.ogfTextureHeader({ textures: [{}, {}], textures_total: 2, textures_truncated: false }),
    "Textures (.dds) & Shaders (2)");
  assert.strictEqual(ogf.ogfTextureHeader({}), "Textures (.dds) & Shaders (0)");
});

_chain.then(() => {
  console.log(`\n${passed} passed, ${failed} failed`);
  if (failed > 0) process.exit(1);
  console.log("VFS_SEARCH_RACE_NODE_TESTS_PASS " + passed);
});

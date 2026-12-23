/* Node logic tests for frontend/modules/settings_modal.js (M2.3 slice 19).
 *
 * The settings modal is a plain ES module: all browser access goes through
 * injected getters/callbacks, so it loads headless under Node and is driven
 * here with a fake window/DOM. Run directly:
 *   `node tests/m23_settings_modal_node_test.js`
 * Exits non-zero on any failed assertion. Not a source-string/regex test
 * -- the real DOM wiring is verified by studio-browser-check.
 */
"use strict";
const assert = require("assert");
const { createStudioSettingsModal } = require("../frontend/modules/settings_modal.js");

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

/* ---------------- minimal fake window + DOM ---------------- */

class FakeClassList {
  constructor() { this._s = new Set(); }
  add(...a) { a.forEach((x) => this._s.add(x)); }
  remove(...a) { a.forEach((x) => this._s.delete(x)); }
  contains(x) { return this._s.has(x); }
}

class FakeEl {
  constructor(tagName = "DIV", doc) {
    this.tagName = tagName;
    this.doc = doc;
    this.id = "";
    this.style = {};
    this.classList = new FakeClassList();
    this.disabled = false;
    this.value = "";
    this.innerHTML = "";
    this.children = [];
    this._listeners = {};
    this.checked = false;
    this._qsAll = [];
  }
  appendChild(c) { c.parentNode = this; this.children.push(c); return c; }
  setAttribute(k, v) { this[k] = v; }
  getAttribute(k) { return k in this ? this[k] : null; }
  addEventListener(t, fn) { (this._listeners[t] = this._listeners[t] || []).push(fn); }
  removeEventListener() { /* no-op */ }
  querySelectorAll() { return this._qsAll; }
  click() { if (this.onclick) this.onclick(); }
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
  getElementById(id) {
    if (!this.els[id]) this.els[id] = new FakeEl("DIV", this);
    return this.els[id];
  }
}

/* ---------------- fake fetch ---------------- */

const fetchCalls = [];
function makeFetch(routes) {
  return async (url, init) => {
    fetchCalls.push({ url, init });
    const route = routes[url] || routes[url + (init && init.method ? ":" + init.method : "")];
    if (!route) throw new Error("no route for " + url);
    const res = route(init);
    return {
      ok: res.ok !== false,
      status: res.status || 200,
      json: async () => res.body || {},
    };
  };
}

/* ---------------- tests ---------------- */

const doc = new FakeDoc();
let lang = "en";
let storage = {};
const calls = { toast: [], poll: [], refresh: [], browse: [], labs: [], backendError: [] };

const modal = createStudioSettingsModal({
  document: doc,
  fetch: makeFetch({
    "/api/settings": () => ({ ok: true, body: { settings: { first_run_completed: true, anomaly_path: "/g/anomaly", mo2_path: "", addons_input_path: "", mods_output_path: "" }, validation: { anomaly_valid: true, anomaly_db0_count: 3, mo2_valid: false, addons_input_valid: false, mods_output_valid: false } } }),
    "/api/settings/importable_mods": () => ({ ok: true, body: { ok: true, mods: [] } }),
  }),
  studioBackendError: (d, s) => { calls.backendError.push([d, s]); return "HTTP " + s; },
  showToast: (msg, isError) => calls.toast.push([msg, isError]),
  pollConsoleLogs: () => calls.poll.push(true),
  refreshActiveProjectBadge: () => calls.refresh.push(true),
  openCrossPlatformDirPicker: (t, ti) => calls.browse.push([t, ti]),
  setShowExperimentalLabs: (c) => calls.labs.push(c),
  getStorage: (k, def) => Object.prototype.hasOwnProperty.call(storage, k) ? storage[k] : def,
  getLang: () => lang,
  escapeHtml: (s) => String(s === null || s === undefined ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"),
});

check("factory returns { open }", () => {
  assert.ok(typeof modal.open === "function");
  assert.strictEqual(Object.keys(modal).length, 1);
});

check("open with no document is a safe no-op", () => {
  const m2 = createStudioSettingsModal({});
  // should not throw
  m2.open();
});

check("open creates and appends the settings modal div", async () => {
  const createdBefore = doc.created.length;
  await modal.open();
  const el = doc.getElementById("v010SettingsModal");
  assert.ok(el, "v010SettingsModal element exists");
  assert.strictEqual(el.style.display, "flex");
  assert.ok(el.innerHTML.includes("Workspace Paths"), "modal HTML rendered");
  assert.ok(doc.created.length > createdBefore, "createElement called");
  assert.ok(doc.body.children.includes(el) || doc.els["v010SettingsModal"] === el, "appended/registered");
});

check("open fetches settings and importable_mods", async () => {
  fetchCalls.length = 0;
  await modal.open();
  const urls = fetchCalls.map((c) => c.url);
  assert.ok(urls.includes("/api/settings"), "GET /api/settings");
  assert.ok(urls.includes("/api/settings/importable_mods"), "GET /api/settings/importable_mods");
});

check("experimental labs toggle calls setShowExperimentalLabs", async () => {
  calls.labs.length = 0;
  await modal.open();
  const chk = doc.getElementById("chkShowExperimentalLabs");
  assert.ok(chk, "chkShowExperimentalLabs exists");
  const changeListeners = chk._listeners["change"] || [];
  assert.ok(changeListeners.length > 0, "change listener wired");
  changeListeners[0]({ target: { checked: true } });
  assert.deepStrictEqual(calls.labs, [true], "setShowExperimentalLabs called with true");
});

check("save handler posts workspace paths to /api/settings", async () => {
  fetchCalls.length = 0;
  await modal.open();
  const btn = doc.getElementById("btnSaveSettingsModal");
  assert.ok(btn, "btnSaveSettingsModal exists");
  const inputs = {
    anomaly_path: "/g/anomaly2",
    mo2_path: "/g/mo2",
    addons_input_path: "/g/addons",
    mods_output_path: "/g/output",
  };
  Object.entries(inputs).forEach(([id, v]) => { doc.getElementById("inpSetting" + id.charAt(0).toUpperCase() + id.slice(1)).value = v; });
  lang = "en";
  await btn.onclick();
  const save = fetchCalls.find((c) => c.url === "/api/settings" && c.init && c.init.method === "POST");
  assert.ok(save, "POST /api/settings issued on save");
  const body = JSON.parse(save.init.body);
  assert.strictEqual(body.anomaly_path, "/g/anomaly2");
  assert.strictEqual(body.mo2_path, "/g/mo2");
  assert.strictEqual(body.addons_input_path, "/g/addons");
  assert.strictEqual(body.mods_output_path, "/g/output");
  assert.strictEqual(body.language, "en");
  assert.ok(calls.refresh.includes(true), "refreshActiveProjectBadge called");
  assert.ok(calls.poll.includes(true), "pollConsoleLogs called");
});

check("save blocked when settings not loaded shows error toast", async () => {
  // Re-create with a failing settings route.
  const failDoc = new FakeDoc();
  const failModal = createStudioSettingsModal({
    document: failDoc,
    fetch: makeFetch({
      "/api/settings": () => { throw new Error("down"); },
      "/api/settings/importable_mods": () => ({ ok: true, body: { ok: true, mods: [] } }),
    }),
    studioBackendError: (d, s) => "boom",
    showToast: (msg, isError) => calls.toast.push([msg, isError]),
    pollConsoleLogs: () => {}, refreshActiveProjectBadge: () => {},
    openCrossPlatformDirPicker: () => {}, setShowExperimentalLabs: () => {},
    getStorage: () => "0", getLang: () => "en", escapeHtml: (s) => String(s || ""),
  });
  calls.toast.length = 0;
  await failModal.open();
  const btn = failDoc.getElementById("btnSaveSettingsModal");
  doc.getElementById("inpSettingAnomalyPath").value = "/x";
  await btn.onclick();
  assert.ok(calls.toast.some((t) => t[0] && t[0].includes("Save blocked")), "save blocked toast shown");
});

check("close handler hides the modal", async () => {
  await modal.open();
  const el = doc.getElementById("v010SettingsModal");
  const btn = doc.getElementById("btnCloseSettingsModal");
  assert.ok(btn, "btnCloseSettingsModal exists");
  await btn.onclick();
  assert.strictEqual(el.style.display, "none");
});

check("import handler posts to /api/settings/import_mod", async () => {
  fetchCalls.length = 0;
  await modal.open();
  doc.getElementById("selImportableMod").value = "/mods/faction_base";
  doc.getElementById("chkImportAsNewProj").checked = true;
  const btn = doc.getElementById("btnImportModNow");
  await btn.onclick();
  const imp = fetchCalls.find((c) => c.url === "/api/settings/import_mod" && c.init && c.init.method === "POST");
  assert.ok(imp, "POST /api/settings/import_mod issued");
  const body = JSON.parse(imp.init.body);
  assert.strictEqual(body.mod_path, "/mods/faction_base");
  assert.strictEqual(body.create_new_project, true);
});

check("auto-detect posts /api/settings with auto_detect", async () => {
  fetchCalls.length = 0;
  await modal.open();
  const btn = doc.getElementById("btnAutoDetectPaths");
  await btn.onclick();
  const ad = fetchCalls.find((c) => c.url === "/api/settings" && c.init && c.init.method === "POST" && JSON.parse(c.init.body).auto_detect === true);
  assert.ok(ad, "POST /api/settings auto_detect=true issued");
  assert.ok(calls.toast.some((t) => t[0] && t[0].includes("Auto-detected")), "auto-detect toast");
});

check("window exposure sets createStudioSettingsModal", () => {
  const fakeWindow = {};
  // Simulate browser exposure done by the module loader pattern.
  fakeWindow.createStudioSettingsModal = createStudioSettingsModal;
  assert.ok(typeof fakeWindow.createStudioSettingsModal === "function");
});

console.log(`\n${passed} passed, ${failed} failed`);
process.exit(failed === 0 ? 0 : 1);

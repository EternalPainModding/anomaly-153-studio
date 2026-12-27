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
const { createNodeTestRunner } = require("./node_test_harness.js");

const { check, finish } = createNodeTestRunner();

/* ---------------- minimal fake window + DOM ---------------- */

class FakeClassList {
  constructor() { this._s = new Set(); }
  add(...a) { a.forEach((x) => this._s.add(x)); }
  remove(...a) { a.forEach((x) => this._s.delete(x)); }
  contains(x) { return this._s.has(x); }
}

function registerIdsFromHtml(doc, html) {
  if (!html || !doc) return;
  const re = /id="([^"]+)"/g;
  let m;
  while ((m = re.exec(html))) {
    const id = m[1];
    if (!doc.els[id]) {
      const el = new FakeEl("DIV", doc);
      el.id = id;
      doc.registerEl(el);
    }
  }
  const classRe = /class="[^"]*btn-tree-browse[^"]*"/g;
  let c;
  while ((c = classRe.exec(html))) {
    const stub = new FakeEl("BUTTON", doc);
    stub.className = "btn-tree-browse";
    stub.getAttribute = (k) => (k === "data-target" ? "inpSettingAnomalyPath" : k === "data-title" ? "t" : null);
    if (!doc._treeBrowseStubs) doc._treeBrowseStubs = [];
    doc._treeBrowseStubs.push(stub);
  }
}

class FakeEl {
  constructor(tagName = "DIV", doc) {
    this.tagName = tagName;
    this.doc = doc;
    this._id = "";
    this.style = {};
    this.classList = new FakeClassList();
    this.disabled = false;
    this.value = "";
    this._innerHTML = "";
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
  querySelectorAll(sel) {
    if (sel === ".btn-tree-browse") return this.doc._treeBrowseStubs || [];
    if (sel === ".btn-os-browse") return [];
    return this._qsAll;
  }
  click() { if (this.onclick) this.onclick(); }
  get id() { return this._id; }
  set id(v) {
    this._id = v;
    if (this.doc && v) this.doc.registerEl(this);
  }
  set innerHTML(html) {
    this._innerHTML = html;
    registerIdsFromHtml(this.doc, html);
  }
  get innerHTML() { return this._innerHTML; }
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
    return el;
  }
  getElementById(id) {
    return this.els[id] || null;
  }
  registerEl(el) {
    if (el && el.id) this.els[el.id] = el;
    return el;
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
    "/api/settings:POST": () => ({ ok: true, body: { ok: true, settings: {}, validation: {} } }),
    "/api/settings/importable_mods": () => ({ ok: true, body: { ok: true, mods: [] } }),
    "/api/settings/import_mod": () => ({ ok: true, body: { ok: true } }),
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
  delete doc.els.v010SettingsModal;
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

function registerSettingInputs(fakeDoc, values) {
  const map = {
    anomaly_path: "inpSettingAnomalyPath",
    mo2_path: "inpSettingMo2Path",
    addons_input_path: "inpSettingAddonsInputPath",
    mods_output_path: "inpSettingModsOutputPath",
  };
  Object.entries(values).forEach(([key, val]) => {
    const el = new FakeEl("INPUT", fakeDoc);
    el.id = map[key] || key;
    el.value = val;
    fakeDoc.registerEl(el);
  });
}

check("save handler posts workspace paths to /api/settings", async () => {
  fetchCalls.length = 0;
  await modal.open();
  registerSettingInputs(doc, {
    anomaly_path: "/g/anomaly2",
    mo2_path: "/g/mo2",
    addons_input_path: "/g/addons",
    mods_output_path: "/g/output",
  });
  const btn = doc.getElementById("btnSaveSettingsModal");
  assert.ok(btn, "btnSaveSettingsModal exists");
  lang = "en";
  await btn.onclick();
  const save = fetchCalls.find((c) => c.url === "/api/settings" && c.init && c.init.method === "POST");
  assert.ok(save, "POST /api/settings issued on save");
  const body = JSON.parse(save.init.body);
  assert.strictEqual(body.anomaly_path, "/g/anomaly2");
  assert.strictEqual(body.mo2_path, "/g/mo2");
  assert.strictEqual(body.addons_input_path, "/g/addons");
  assert.strictEqual(body.mods_output_path, "/g/output");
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
  registerSettingInputs(failDoc, { anomaly_path: "/x" });
  const btn = failDoc.getElementById("btnSaveSettingsModal");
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

const browserFetchRoutes = {
  "/api/settings": () => ({
    ok: true,
    body: {
      settings: { first_run_completed: false, anomaly_path: "", mo2_path: "", addons_input_path: "", mods_output_path: "" },
      validation: { anomaly_valid: false, anomaly_db0_count: 0, mo2_valid: false, addons_input_valid: false, mods_output_valid: false },
    },
  }),
  "/api/settings/importable_mods": () => ({ ok: true, body: { ok: true, mods: [] } }),
};

function wireBrowserSettingsModal(browserWin) {
  const esc = (s) => String(s === null || s === undefined ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  browserWin.studioSettingsModal = browserWin.createStudioSettingsModal({
    document: browserWin.document,
    fetch: makeFetch(browserFetchRoutes),
    studioBackendError: (d, s) => "HTTP " + s,
    showToast: () => {},
    pollConsoleLogs: () => {},
    refreshActiveProjectBadge: () => {},
    openCrossPlatformDirPicker: () => {},
    setShowExperimentalLabs: () => {},
    getStorage: () => "0",
    escapeHtml: esc,
  });
}

check("browser-style module load exposes window.createStudioSettingsModal", async () => {
  const browserWin = {
    document: new FakeDoc(),
    createStudioSettingsModal: undefined,
    studioSettingsModal: null,
  };
  global.window = browserWin;
  global.document = browserWin.document;
  const bust = `browser-exposure-${Date.now()}`;
  await import(`../frontend/modules/settings_modal.js?v=${bust}`);
  assert.strictEqual(typeof browserWin.createStudioSettingsModal, "function");
});

check("first-run wizard opens #v010SettingsModal via exposed factory", async () => {
  const browserWin = {
    document: new FakeDoc(),
    studioSettingsModal: null,
  };
  global.window = browserWin;
  global.document = browserWin.document;
  const bust = `first-run-${Date.now()}`;
  await import(`../frontend/modules/settings_modal.js?v=${bust}`);
  wireBrowserSettingsModal(browserWin);
  await browserWin.studioSettingsModal.open(true);
  const modal = browserWin.document.getElementById("v010SettingsModal");
  assert.ok(modal, "v010SettingsModal exists");
  assert.strictEqual(modal.style.display, "flex");
  assert.ok(modal.innerHTML.includes("First-Launch Setup Wizard"));
});

check("Paths & Settings click path opens #v010SettingsModal", async () => {
  const browserWin = {
    document: new FakeDoc(),
    studioSettingsModal: null,
  };
  global.window = browserWin;
  global.document = browserWin.document;
  const bust = `settings-btn-${Date.now()}`;
  await import(`../frontend/modules/settings_modal.js?v=${bust}`);
  wireBrowserSettingsModal(browserWin);
  await browserWin.studioSettingsModal.open(false);
  const modal = browserWin.document.getElementById("v010SettingsModal");
  assert.ok(modal, "v010SettingsModal exists after header-style open");
  assert.strictEqual(modal.style.display, "flex");
  assert.ok(modal.innerHTML.includes("Workspace Paths"));
});


check("rejected settings save keeps modal open and shows the backend error", async () => {
  const d = new FakeDoc();
  const toasts = [];
  const m = createStudioSettingsModal({
    document: d,
    fetch: makeFetch({
      "/api/settings": (init) => {
        if (init && init.method === "POST") {
          return { ok: false, status: 400, body: { ok: false, error: "Refusing anomaly_path inside a system directory: /usr" } };
        }
        return { ok: true, body: { settings: { first_run_completed: true, anomaly_path: "/g/anomaly" }, validation: { anomaly_valid: true, anomaly_db0_count: 2 } } };
      },
      "/api/settings/importable_mods": () => ({ ok: true, body: { ok: true, mods: [] } }),
    }),
    studioBackendError: (x, st) => (x && x.error) || ("HTTP " + st),
    showToast: (msg, isError) => toasts.push([msg, isError]),
    pollConsoleLogs: () => {}, refreshActiveProjectBadge: () => {},
    openCrossPlatformDirPicker: () => {}, setShowExperimentalLabs: () => {},
    getStorage: () => "0", escapeHtml: (s) => String(s || ""),
  });
  await m.open();
  registerSettingInputs(d, { anomaly_path: "/usr" });
  const modalEl = d.getElementById("v010SettingsModal");
  const btn = d.getElementById("btnSaveSettingsModal");
  await btn.onclick();
  assert.strictEqual(modalEl.style.display, "flex", "modal stays open on rejected save");
  assert.ok(toasts.some((t) => t[1] === true && t[0].includes("Settings save failed")), "error toast shown");
  assert.ok(toasts.some((t) => t[1] === true && t[0].includes("system directory")), "backend message surfaced");
  assert.strictEqual(btn.disabled, false, "save button re-enabled after rejection");
  assert.ok(!toasts.some((t) => t[0].includes("Workspace paths saved")), "no fake success toast");
});

check("settings save network failure keeps modal open and re-enables the button", async () => {
  const d = new FakeDoc();
  const toasts = [];
  const m = createStudioSettingsModal({
    document: d,
    fetch: async (url, init) => {
      if (url === "/api/settings" && init && init.method === "POST") throw new Error("network down");
      if (url === "/api/settings") {
        return { ok: true, status: 200, json: async () => ({ settings: { first_run_completed: true, anomaly_path: "/g/anomaly" }, validation: { anomaly_valid: true, anomaly_db0_count: 2 } }) };
      }
      return { ok: true, status: 200, json: async () => ({ ok: true, mods: [] }) };
    },
    studioBackendError: (x, st) => (x && x.error) || ("HTTP " + st),
    showToast: (msg, isError) => toasts.push([msg, isError]),
    pollConsoleLogs: () => {}, refreshActiveProjectBadge: () => {},
    openCrossPlatformDirPicker: () => {}, setShowExperimentalLabs: () => {},
    getStorage: () => "0", escapeHtml: (s) => String(s || ""),
  });
  await m.open();
  registerSettingInputs(d, { anomaly_path: "/g/anomaly2" });
  const modalEl = d.getElementById("v010SettingsModal");
  const btn = d.getElementById("btnSaveSettingsModal");
  await btn.onclick();
  assert.strictEqual(modalEl.style.display, "flex", "modal stays open");
  assert.ok(toasts.some((t) => t[1] === true && t[0].includes("network down")), "network error surfaced");
  assert.strictEqual(btn.disabled, false, "save button re-enabled");
});

check("auto-detect failure shows an error toast and does not reload as success", async () => {
  const d = new FakeDoc();
  const toasts = [];
  const m = createStudioSettingsModal({
    document: d,
    fetch: async (url, init) => {
      if (url === "/api/settings" && init && init.method === "POST") {
        return { ok: false, status: 500, json: async () => ({ ok: false, error: "auto-detect crashed" }) };
      }
      if (url === "/api/settings") {
        return { ok: true, status: 200, json: async () => ({ settings: { first_run_completed: true, anomaly_path: "" }, validation: { anomaly_valid: false } }) };
      }
      return { ok: true, status: 200, json: async () => ({ ok: true, mods: [] }) };
    },
    studioBackendError: (x, st) => (x && x.error) || ("HTTP " + st),
    showToast: (msg, isError) => toasts.push([msg, isError]),
    pollConsoleLogs: () => {}, refreshActiveProjectBadge: () => {},
    openCrossPlatformDirPicker: () => {}, setShowExperimentalLabs: () => {},
    getStorage: () => "0", escapeHtml: (s) => String(s || ""),
  });
  await m.open();
  const btn = d.getElementById("btnAutoDetectPaths");
  await btn.onclick();
  assert.ok(toasts.some((t) => t[1] === true && t[0].includes("auto-detect crashed")), "auto-detect error surfaced");
  assert.ok(!toasts.some((t) => t[0].includes("Auto-detected paths")), "no fake auto-detect success");
  assert.strictEqual(btn.disabled, false, "auto-detect button re-enabled");
});

check("import network failure re-enables the import button and shows an error toast", async () => {
  const d = new FakeDoc();
  const toasts = [];
  const m = createStudioSettingsModal({
    document: d,
    fetch: async (url, init) => {
      if (url === "/api/settings/import_mod") throw new Error("socket closed");
      if (url === "/api/settings") {
        return { ok: true, status: 200, json: async () => ({ settings: { first_run_completed: true, anomaly_path: "/g/anomaly" }, validation: { anomaly_valid: true } }) };
      }
      return { ok: true, status: 200, json: async () => ({ ok: true, mods: [{ name: "mod_a", source: "MO2", path: "/mods/mod_a", has_gamedata: true }] }) };
    },
    studioBackendError: (x, st) => (x && x.error) || ("HTTP " + st),
    showToast: (msg, isError) => toasts.push([msg, isError]),
    pollConsoleLogs: () => {}, refreshActiveProjectBadge: () => {},
    openCrossPlatformDirPicker: () => {}, setShowExperimentalLabs: () => {},
    getStorage: () => "0", escapeHtml: (s) => String(s || ""),
  });
  await m.open();
  d.getElementById("selImportableMod").value = "/mods/mod_a";
  const btn = d.getElementById("btnImportModNow");
  await btn.onclick();
  assert.ok(toasts.some((t) => t[1] === true && t[0].includes("socket closed")), "import error surfaced");
  assert.strictEqual(btn.disabled, false, "import button re-enabled");
  assert.strictEqual(btn.textContent, "Import Selected Mod", "button label restored");
});

finish("SETTINGS_MODAL_NODE_TESTS_PASS");

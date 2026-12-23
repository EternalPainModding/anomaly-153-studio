/* Node logic tests for frontend/modules/sdk07_tab.js (M2.3 slice 16).
 *
 * The SDK 0.7 preview tab is a plain ES module: all browser access goes
 * through injected getters/callbacks, so loading, sub-tab switching, item
 * inspection and validation behaviour runs for real under Node with a fake
 * window + DOM, not string-matched.
 *   `node tests/m23_sdk07_tab_node_test.js`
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
    innerHTML: "",
    style: {},
    children: [],
    parentElement: null,
    value: "",
    maxLength: -1,
    placeholder: "",
    disabled: false,
    checked: false,
    title: "",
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

const docEls = {};
const doc = {
  _els: docEls,
  getElementById(id) { return docEls[id] || null; },
  createElement(tag) { return newEl(tag); },
};
global.window = {
  document: doc,
  addEventListener() {},
  removeEventListener() {},
};
global.document = doc;

// Identity escapeHtml keeps assertions simple; the module also works with
// the real one from studio_utils.js.
function escapeHtml(v) { return String(v); }
function backendError(data, status) { return status ? `HTTP ${status}` : "Request failed"; }

// ---------------- SDK07 overview fixture ----------------

const overviewData = {
  ok: true,
  shaders_xrlc: {
    entries: [{ name: "test_shader", vert_translucency: false }],
  },
  shader_files_hlsl: {
    sample: [{ name: "test.fx", renderer: "dx10", rel_path: "shaders/test.fx", size: 1234 }],
    count: 1,
  },
  postprocess_ppe: {
    files: [{ name: "pp_anomaly.ppe", rel_path: "postprocess/pp_anomaly.ppe", size: 5678 }],
    count: 1,
  },
  lanims_xr: {
    entries: [{ name: "lanim_test", fps: 30, frame_count: 90, keys: [] }],
    count: 1,
  },
  senvironment_xr: { environments: ["env_test"] },
  actor_motions_omf: {
    sample: [{ name: "test.omf", rel_path: "anims/test.omf", size: 9000 }],
    count: 1,
  },
  sdk07_parity_matrix: { Shaders: { sdk_exe: "xrLC.exe", studio_tab: "OGF & Shaders" } },
};

function overviewFetch() {
  return { ok: true, status: 200, json: async () => ({ ...overviewData }) };
}

function failFetch(status) {
  return { ok: false, status: status || 503, json: async () => null };
}

function inspectFetch(d) {
  return { ok: true, status: 200, json: async () => ({ ...d }) };
}

// Flush microtasks so async fetch chains (runValidator, inspectItem) settle.
async function flush() { await new Promise((r) => setTimeout(r, 0)); }

const { createStudioSdk07Tab } = require("../frontend/modules/sdk07_tab.js");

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

function resetEls() {
  Object.keys(docEls).forEach((k) => delete docEls[k]);
  ["sdk07MainContent", "sdk07ItemList", "sdk07SearchInput",
   "sdkSubShaders", "sdkSubPpe", "sdkSubOmf", "sdkSubDiag"].forEach((id) => {
    const el = newEl("div");
    el.setAttribute("id", id);
    if (id === "sdk07SearchInput") el.value = "";
  });
}

function sdk07(opts = {}) {
  resetEls();
  return createStudioSdk07Tab({
    doc,
    fetch: opts.fetch || overviewFetch,
    escapeHtml,
    studioBackendError: backendError,
    switchTab: opts.switchTab || ((mode) => { sdk07.switchTabCalls.push(mode); }),
  });
}
sdk07.switchTabCalls = [];

check("factory exposes load/switchSub/renderList/inspectItem/renderOverviewDashboard/runValidator", () => {
  const t = sdk07();
  assert.strictEqual(typeof t.load, "function");
  assert.strictEqual(typeof t.switchSub, "function");
  assert.strictEqual(typeof t.renderList, "function");
  assert.strictEqual(typeof t.inspectItem, "function");
  assert.strictEqual(typeof t.renderOverviewDashboard, "function");
  assert.strictEqual(typeof t.runValidator, "function");
});

check("load: backend 503 shows honest message and disables controls", async () => {
  let calls = 0;
  const t = sdk07({ fetch: async () => { calls += 1; return failFetch(503); } });
  await t.load();
  const main = doc.getElementById("sdk07MainContent");
  assert.ok(main.textContent.includes("not available in this build"), main.textContent);
  assert.ok(main.textContent.includes("HTTP 503"), main.textContent);
  ["sdkSubShaders", "sdkSubPpe", "sdkSubOmf", "sdkSubDiag", "sdk07SearchInput"].forEach((id) => {
    const el = doc.getElementById(id);
    assert.strictEqual(el.disabled, true, id + " disabled");
    assert.strictEqual(el.title, "Not available in this build (backend 503)", id + " title");
  });
  assert.strictEqual(calls, 1, "overview fetched once");
});

check("load: network exception shows retry hint and does not crash", async () => {
  const t = sdk07({ fetch: async () => { throw new Error("ENETDOWN"); } });
  await t.load();
  const main = doc.getElementById("sdk07MainContent");
  assert.ok(main.textContent.includes("SDK 0.7 preview index could not be loaded"), main.textContent);
  assert.ok(main.textContent.includes("reopen the tab to retry"), main.textContent);
});

check("load: success renders list + dashboard and caches data (no refetch)", async () => {
  let calls = 0;
  const t = sdk07({ fetch: async () => { calls += 1; return overviewFetch(); } });
  await t.load();
  const main = doc.getElementById("sdk07MainContent").innerHTML;
  const list = doc.getElementById("sdk07ItemList").innerHTML;
  assert.ok(main.includes("Monolith Engine Assets"), main);
  assert.ok(list.includes("[xrLC] test_shader"), list);
  assert.ok(list.includes("shaders/test.fx"), list);
  await t.load(); // cached: no second fetch
  assert.strictEqual(calls, 1, "second load does not refetch");
});

check("switchSub toggles primary class on mode buttons and renders list", async () => {
  const t = sdk07();
  await t.load(); // shaders mode first
  t.switchSub("ppe");
  const shadersBtn = doc.getElementById("sdkSubShaders");
  const ppeBtn = doc.getElementById("sdkSubPpe");
  assert.strictEqual(shadersBtn.classList.contains("primary"), false);
  assert.strictEqual(ppeBtn.classList.contains("primary"), true);
  const list = doc.getElementById("sdk07ItemList").innerHTML;
  assert.ok(list.includes("pp_anomaly.ppe"), list);
});

check("switchSub diag without data reports validator missing (no crash)", () => {
  // sdk07Data is null (load never called), so switchSub("diag") must not crash
  // and must report the validator as missing.
  const t = sdk07();
  t.switchSub("diag");
  const main = doc.getElementById("sdk07MainContent");
  assert.ok(main.textContent.includes("Validator is not in this build (backend 503)."), main.textContent);
});

check("switchSub diag with data runs validator", async () => {
  let validateCalls = 0;
  const t = sdk07({ fetch: async (url) => {
    if (url === "/api/sdk07/overview") return overviewFetch();
    if (url === "/api/sdk07/validate") { validateCalls += 1; return { ok: true, status: 200, json: async () => ({ ok: true }) }; }
    return failFetch(404);
  }});
  await t.load();
  t.switchSub("diag");
  await flush(); await flush();
  assert.strictEqual(validateCalls, 1, "validator invoked");
});

check("renderList: search filter narrows results", () => {
  const t = sdk07();
  // load synchronously-ish: set data directly is not possible; instead drive via
  // renderList after a successful load. Use the overview fetch + load.
  return t.load().then(() => {
    doc.getElementById("sdk07SearchInput").value = "test.fx";
    t.renderList();
    const list = doc.getElementById("sdk07ItemList").innerHTML;
    assert.ok(list.includes("shaders/test.fx"), list);
    assert.ok(!list.includes("[xrLC]"), "non-matching shader entry filtered out");
  });
});

check("renderList: 250-entry cap shows 'Showing first N of M' notice", () => {
  const many = { ok: true,
    shader_files_hlsl: { sample: Array.from({ length: 300 }, (_, i) => ({ name: `s${i}.fx`, renderer: "dx10", rel_path: `shaders/s${i}.fx`, size: i })), count: 300 },
    postprocess_ppe: { files: [], count: 0 },
    lanims_xr: { entries: [], count: 0 },
    senvironment_xr: { environments: [], count: 0 },
    actor_motions_omf: { sample: [], count: 0 },
    shaders_xrlc: { entries: [] },
    sdk07_parity_matrix: {},
  };
  let calls = 0;
  const t = sdk07({ fetch: async () => { calls += 1; return { ok: true, status: 200, json: async () => ({ ...many }) }; } });
  return t.load().then(() => {
    const list = doc.getElementById("sdk07ItemList").innerHTML;
    assert.ok(list.includes("Showing first 250 of 300 entries"), list);
  });
});

check("renderList: empty result shows 'No entries match the search in this mode.'", () => {
  const empty = { ok: true,
    shader_files_hlsl: { sample: [], count: 0 },
    postprocess_ppe: { files: [], count: 0 },
    lanims_xr: { entries: [], count: 0 },
    senvironment_xr: { environments: [] },
    actor_motions_omf: { sample: [], count: 0 },
    shaders_xrlc: { entries: [] },
    sdk07_parity_matrix: {},
  };
  const t = sdk07({ fetch: async () => ({ ok: true, status: 200, json: async () => ({ ...empty }) }) });
  return t.load().then(() => {
    const list = doc.getElementById("sdk07ItemList").innerHTML;
    assert.ok(list.includes("No entries match the search in this mode."), list);
  });
});

check("inspectItem: file (.PPE) renders panel from /api/sdk07/inspect", async () => {
  const ppe = { type: "ppe", path: "postprocess/pp_anomaly.ppe", size: 5678, version: 1,
    float_preview: [0.1, 0.2], hex_head: "41 42 43" };
  let inspectUrl = null;
  const t = sdk07({ fetch: async (url) => {
    if (url === "/api/sdk07/overview") return overviewFetch();
    if (url.startsWith("/api/sdk07/inspect")) { inspectUrl = url; return inspectFetch(ppe); }
    return failFetch(404);
  }});
  await t.load();
  doc.getElementById("sdk07SearchInput").value = "";
  t.renderList(); // shaders mode: index 0 = xrlc, index 1 = file test.fx
  await t.inspectItem(1);
  assert.ok(inspectUrl && inspectUrl.includes("/api/sdk07/inspect?path="), inspectUrl);
  assert.ok(inspectUrl.includes("shaders%2Ftest.fx"), inspectUrl);
  const main = doc.getElementById("sdk07MainContent").innerHTML;
  assert.ok(main.includes("Postprocess Effector (.PPE)"), main);
  assert.ok(main.includes("pp_anomaly.ppe"), main);
});

check("inspectItem: file network failure shows retry hint (no unhandled rejection)", async () => {
  const t = sdk07({ fetch: async (url) => {
    if (url === "/api/sdk07/overview") return overviewFetch();
    throw new Error("inspect down");
  }});
  await t.load();
  doc.getElementById("sdk07SearchInput").value = "";
  t.renderList(); // index 1 = file test.fx -> fetch throws
  await assert.doesNotReject(async () => { await t.inspectItem(1); });
  const main = doc.getElementById("sdk07MainContent").textContent;
  assert.ok(main.includes("SDK07 inspect unavailable:"), main);
  assert.ok(main.includes("click it again to retry"), main);
});

check("inspectItem: lanim renders frame swatches", async () => {
  const lanim = { name: "lanim_test", fps: 30, frame_count: 90,
    keys: [{ frame: 0, rgba: [255, 0, 0] }, { frame: 30, rgba: [0, 255, 0] }] };
  const lanData = { ok: true,
    shader_files_hlsl: { sample: [], count: 0 },
    postprocess_ppe: { files: [], count: 0 },
    lanims_xr: { entries: [lanim], count: 1 },
    senvironment_xr: { environments: [] },
    actor_motions_omf: { sample: [], count: 0 },
    shaders_xrlc: { entries: [] },
    sdk07_parity_matrix: {},
  };
  const t = sdk07({ fetch: async () => ({ ok: true, status: 200, json: async () => ({ ...lanData }) }) });
  await t.load();
  doc.getElementById("sdk07SearchInput").value = "";
  t.switchSub("ppe"); // index 0 = lanim_test in ppe mode
  await t.inspectItem(0);
  const main = doc.getElementById("sdk07MainContent").innerHTML;
  assert.ok(main.includes("Light Animation (lanims.xr)"), main);
  assert.ok(main.includes("lanim_test"), main);
  assert.ok(main.includes("Frame 0: rgb(255,0,0)"), main);
});

check("inspectItem: goto_pack calls switchTab('pack')", async () => {
  const t = sdk07();
  await t.load();
  t.switchSub("diag"); // runs validator (404 -> handled gracefully, no throw)
  await flush(); await flush();
  doc.getElementById("sdk07SearchInput").value = "";
  await t.inspectItem(1); // diag_run is index 0, goto_pack is index 1
  assert.deepStrictEqual(sdk07.switchTabCalls, ["pack"]);
});

check("inspectItem: diag_run calls runValidator (/api/sdk07/validate)", async () => {
  let validateCalls = 0;
  const t = sdk07({ fetch: async (url) => {
    if (url === "/api/sdk07/overview") return overviewFetch();
    if (url === "/api/sdk07/validate") { validateCalls += 1; return { ok: true, status: 200, json: async () => ({ ok: true }) }; }
    return failFetch(404);
  }});
  await t.load();
  t.switchSub("diag"); // validateCalls -> 1 via runValidator
  await flush(); await flush();
  doc.getElementById("sdk07SearchInput").value = "";
  await t.inspectItem(0); // diag_run -> validateCalls -> 2
  await flush(); await flush();
  assert.strictEqual(validateCalls, 2, "validator invoked via diag_run");
});

check("runValidator: failure shows 'Validator unavailable'", async () => {
  const t = sdk07({ fetch: async (url) => {
    if (url === "/api/sdk07/overview") return overviewFetch();
    if (url === "/api/sdk07/validate") return failFetch(503);
    return failFetch(404);
  }});
  await t.load();
  await t.runValidator();
  const main = doc.getElementById("sdk07MainContent").innerHTML;
  assert.ok(main.includes("Validator unavailable"), main);
  assert.ok(main.includes("HTTP 503"), main);
});

check("window.createStudioSdk07Tab factory is registered on window", () => {
  assert.strictEqual(typeof global.window.createStudioSdk07Tab, "function");
});

_chain.then(() => {
  console.log(`\n${passed} passed, ${failed} failed`);
  if (failed > 0) process.exit(1);
  console.log("SDK07_TAB_NODE_TESTS_PASS 16");
});

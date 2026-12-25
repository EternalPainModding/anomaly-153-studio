/* Node logic tests for frontend/modules/project_actions.js (M2.3 slice 18).
 *
 * The module is a plain ES module: all browser access goes through injected
 * getters/callbacks, so the Lua placer simulation + .db0 export behaviour
 * runs for real under Node with a fake fetch + fake DOM, not string-matched.
 *   `node tests/m23_project_actions_node_test.js`
 * Exits non-zero on any failed assertion.
 */
"use strict";
const assert = require("assert");

// ---------------- global fake window + document (installed before require) ----------------

global.window = {
  fetch: undefined,
  pollConsoleLogs: undefined,
  showToast: undefined,
  currentLang: "en",
  activeStudioProjectId: "default",
  studioBackendError: undefined,
  document: { getElementById: () => null },
};
global.document = global.window.document;

const { createStudioProjectActions } = require("../frontend/modules/project_actions.js");

// ---------------- helpers ----------------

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

class FakeResponse {
  constructor(body, status) {
    this.ok = status >= 200 && status < 300;
    this.status = status;
    this._body = body;
  }
  json() { return Promise.resolve(this._body); }
}

function jsonResponse(body, status = 200) {
  return new FakeResponse(body, status);
}

function makeBadge() {
  return { style: {}, textContent: "" };
}

function makeOpts(overrides = {}) {
  const badge = overrides.badge || makeBadge();
  const toasts = [];
  let pollCalls = 0;
  let lastFetch = null;
  let lastLang = null;
  let lastProjId = null;
  const fetch = overrides.fetch || (async (url, init) => {
    lastFetch = { url, init };
    return overrides.okBody !== undefined
      ? jsonResponse(overrides.okBody, overrides.okStatus || 200)
      : jsonResponse({ ok: true, lua_vm: "VM", spawned_first_update: 3, expected_count: 3, script_rel: "gamedata/scripts/x.script", warnings: [] });
  });
  fetch.captured = () => lastFetch;
  fetch.toasts = () => toasts;
  fetch.pollCalls = () => pollCalls;
  return {
    fetch,
    pollConsoleLogs: overrides.pollConsoleLogs || (async () => { pollCalls += 1; return undefined; }),
    showToast: overrides.showToast || ((msg, isError) => { toasts.push({ msg, isError }); }),
    getLang: overrides.getLang || (() => { lastLang = "en"; return "en"; }),
    getLangCalls: () => lastLang,
    getActiveProjectId: overrides.getActiveProjectId || (() => { lastProjId = "called"; return "default"; }),
    getActiveProjectIdCalled: () => lastProjId,
    getStatusBadgeEl: overrides.getStatusBadgeEl || (() => badge),
    badge,
    backendError: overrides.backendError || ((_d, status) => `HTTP ${status}`),
  };
}

// ---------------- tests ----------------

check("factory returns { runLuaPlacerSimulation, openExportDb0Modal }", () => {
  const api = createStudioProjectActions({});
  assert.strictEqual(typeof api.runLuaPlacerSimulation, "function");
  assert.strictEqual(typeof api.openExportDb0Modal, "function");
});

check("browser wiring registers factory + singleton on window", () => {
  assert.strictEqual(typeof global.window.createStudioProjectActions, "function");
  assert.strictEqual(typeof global.window.studioProjectActions, "object");
  assert.strictEqual(typeof global.window.studioProjectActions.runLuaPlacerSimulation, "function");
});

check("runLuaPlacerSimulation: posts to simulate_lua_spawns with project_id, updates badge + EN toast", async () => {
  const o = makeOpts();
  const api = createStudioProjectActions(o);
  const res = await api.runLuaPlacerSimulation("cordon_story");
  const f = o.fetch.captured();
  assert.strictEqual(f.url, "/api/projects/simulate_lua_spawns");
  assert.strictEqual(JSON.parse(f.init.body).project_id, "cordon_story");
  assert.strictEqual(f.init.method, "POST");
  assert.strictEqual(res.lua_vm, "VM");
  assert.strictEqual(o.badge.style.display, "block");
  assert.ok(o.badge.textContent.includes("PASS: 3/3"));
  assert.ok(o.badge.textContent.includes("-> gamedata/scripts/x.script"));
  assert.strictEqual(o.fetch.pollCalls(), 1);
  const t = o.fetch.toasts().find((t) => t.msg.includes("Lua Placer ["));
  assert.ok(t, "EN PASS toast shown");
  assert.strictEqual(t.isError, false);
});

check("runLuaPlacerSimulation: ok:false body throws before PASS badge (no fake pass)", async () => {
  const o = makeOpts({ okBody: { ok: false, lua_vm: "VM" } });
  const api = createStudioProjectActions(o);
  const res = await api.runLuaPlacerSimulation();
  assert.strictEqual(res.ok, false);
  assert.ok(res.error.includes("HTTP 200"));
  const t = o.fetch.toasts().find((t) => t.msg.includes("Lua Placer error"));
  assert.ok(t, "error toast shown");
  assert.strictEqual(t.isError, true);
  // Badge shows the failure, never a PASS line.
  assert.ok(o.badge.textContent.includes("No PASS result"));
  assert.ok(!o.badge.textContent.includes("PASS: "));
});

check("runLuaPlacerSimulation: missing badge does not crash, toast still shows", async () => {
  const o = makeOpts({ getStatusBadgeEl: () => null });
  const api = createStudioProjectActions(o);
  const res = await api.runLuaPlacerSimulation();
  assert.strictEqual(res.lua_vm, "VM");
  assert.ok(o.fetch.toasts().some((t) => t.msg.includes("Lua Placer [")));
});

check("runLuaPlacerSimulation: network error is caught and reported honestly", async () => {
  const o = makeOpts({ fetch: async () => { throw new TypeError("network down"); } });
  const api = createStudioProjectActions(o);
  const res = await api.runLuaPlacerSimulation();
  assert.strictEqual(res.ok, false);
  assert.ok(res.error.includes("network down"));
  assert.ok(o.fetch.toasts().some((t) => t.msg.includes("Lua Placer error: network down")));
});

check("runLuaPlacerSimulation: falls back to getActiveProjectId when no arg", async () => {
  const o = makeOpts();
  const api = createStudioProjectActions(o);
  await api.runLuaPlacerSimulation();
  assert.strictEqual(o.getActiveProjectIdCalled(), "called");
  assert.strictEqual(JSON.parse(o.fetch.captured().init.body).project_id, "default");
});

check("openExportDb0Modal: header call (no args) only switches to Export tab", async () => {
  let switchTabArg = null;
  global.window.switchTab = (tab) => { switchTabArg = tab; };
  const o = makeOpts();
  const api = createStudioProjectActions(o);
  const res = await api.openExportDb0Modal();
  assert.strictEqual(res.navigated, true);
  assert.strictEqual(res.tab, "pack");
  assert.strictEqual(switchTabArg, "pack");
  assert.strictEqual(o.fetch.captured(), null, "header export must not preflight or pack");
  assert.ok(o.fetch.toasts().some((t) => t.msg.includes("Opened Export tab") && !t.isError));
});

check("openExportDb0Modal: posts to export_db0 with project/mod_name/archive_name/deploy_target", async () => {
  const o = makeOpts({ okBody: { ok: true, archive_name: "zzz_my.db0", size_bytes: 123, verified_toc_count: 5 } });
  const api = createStudioProjectActions(o);
  const res = await api.openExportDb0Modal("my_mod", "zzz_my.db0");
  const f = o.fetch.captured();
  assert.strictEqual(f.url, "/api/export_db0");
  assert.strictEqual(f.init.method, "POST");
  const body = JSON.parse(f.init.body);
  assert.strictEqual(body.project, "my_mod");
  assert.strictEqual(body.mod_name, "Anomaly_Studio_my_mod");
  assert.strictEqual(body.archive_name, "zzz_my.db0");
  assert.strictEqual(body.deploy_target, "exports");
  assert.strictEqual(res.archive_name, "zzz_my.db0");
  assert.strictEqual(o.fetch.pollCalls(), 1);
  assert.ok(o.fetch.toasts().some((t) => t.msg.includes("Exported zzz_my.db0") && !t.isError));
});

check("openExportDb0Modal: defaults projId + archiveName from getActiveProjectId", async () => {
  const o = makeOpts();
  const api = createStudioProjectActions(o);
  await api.openExportDb0Modal(undefined, undefined);
  assert.strictEqual(o.getActiveProjectIdCalled(), "called");
  const body = JSON.parse(o.fetch.captured().init.body);
  assert.strictEqual(body.project, "default");
  assert.strictEqual(body.archive_name, "zzz_default.db0");
});

check("openExportDb0Modal: EN locale shows EN toast", async () => {
  const o = makeOpts({ getLang: () => "en" });
  const api = createStudioProjectActions(o);
  await api.openExportDb0Modal("m", "a.db0");
  assert.ok(o.fetch.toasts().some((t) => t.msg.includes("Exported") && !t.isError));
});

check("openExportDb0Modal: preflight blocker shows blocked toast", async () => {
  const o = makeOpts({ okBody: { ok: false, summary: { error_count: 2 } } });
  const api = createStudioProjectActions(o);
  const res = await api.openExportDb0Modal("m", "a.db0");
  assert.strictEqual(res.ok, false);
  assert.strictEqual(res.error, "preflight_blocked");
  assert.ok(o.fetch.toasts().some((t) => t.msg.includes("Export blocked by pre-flight") && t.isError));
});

check("openExportDb0Modal: export ok:false after passing preflight", async () => {
  let n = 0;
  const o = makeOpts({
    fetch: async (url) => {
      n += 1;
      if (url.includes("preflight")) {
        return jsonResponse({ ok: true, summary: { checks_passed: 1, checks_run: 1, error_count: 0 } });
      }
      return jsonResponse({ ok: false, error: "index corrupt" }, 400);
    },
  });
  const api = createStudioProjectActions(o);
  const res = await api.openExportDb0Modal("m", "a.db0");
  assert.strictEqual(res.ok, false);
  assert.ok(n >= 2, "preflight then export");
  assert.ok(o.fetch.toasts().some((t) => t.msg.includes("index corrupt") && t.isError));
});

check("openExportDb0Modal: no-JSON response reports HTTP error honestly", async () => {
  const o = makeOpts({ fetch: async () => ({ ok: true, status: 200, json: async () => null }) });
  const api = createStudioProjectActions(o);
  const res = await api.openExportDb0Modal("m", "a.db0");
  assert.strictEqual(res.ok, false);
  assert.ok(res.error.includes("no JSON response"));
});

check("openExportDb0Modal: network error on export is caught honestly", async () => {
  const o = makeOpts({
    fetch: async (url) => {
      if (url.includes("preflight")) {
        return jsonResponse({ ok: true, summary: { checks_passed: 1, checks_run: 1, error_count: 0 } });
      }
      throw new Error("export blew up");
    },
  });
  const api = createStudioProjectActions(o);
  const res = await api.openExportDb0Modal("m", "a.db0");
  assert.strictEqual(res.ok, false);
  assert.ok(res.error.includes("export blew up"));
  assert.ok(o.fetch.toasts().some((t) => t.msg.includes(".db0 export failed: export blew up")));
});

_chain.then(() => {
  console.log(`\n${passed} passed, ${failed} failed`);
  if (failed > 0) process.exit(1);
  console.log(`PROJECT_ACTIONS_NODE_TESTS_PASS ${passed}`);
});

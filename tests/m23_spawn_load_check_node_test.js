/* Node logic tests for frontend/modules/spawn_load_check.js (M2.3 slice 21).
 *
 * Spawn & Load Check is a plain ES module: all browser access goes through
 * injected getters/callbacks, so its /api/spawn_load_check fetch, toast,
 * console-panel reveal and pack-log write run for real under Node with a
 * fake window, not string-matched.
 *
 *   node tests/m23_spawn_load_check_node_test.js
 * Exits non-zero on any failed assertion.
 */
"use strict";
const assert = require("assert");

let toasts = [];
let backendErrorCalls = [];
let consoleExpanded = false;
let pollCalls = 0;
let fetchCalls = [];

class FakeResponse {
  constructor(ok, status, jsonPayload) {
    this.ok = ok;
    this.status = status;
    this._json = jsonPayload;
  }
  async json() { return this._json; }
}

function fakeEl(id, overrides = {}) {
  const e = { id, textContent: "", ...overrides };
  if (overrides.isCollapsed === undefined) e.isCollapsed = () => true;
  return e;
}

const document = {
  _els: {
    qCampaignSelect: fakeEl("qCampaignSelect", { value: "tm_escape.ltx" }),
    studioConsolePanel: fakeEl("studioConsolePanel", { isCollapsed: () => true }),
    packResultLog: fakeEl("packResultLog"),
  },
  getElementById(id) { return this._els[id] || null; },
};

global.window = {
  document,
  studioConsolePanel: { isCollapsed: () => true },
  showStudioToast(msg, isErr) { toasts.push([String(msg), !!isErr]); },
  studioBackendError(res, status) { backendErrorCalls.push([res, status]); return `ERR ${status}`; },
  pollConsoleLogs() { pollCalls += 1; return Promise.resolve(); },
  setStudioConsoleCollapsed() { consoleExpanded = true; },
  addEventListener() {},
};
global.document = document;

function reset() {
  toasts = [];
  backendErrorCalls = [];
  consoleExpanded = false;
  pollCalls = 0;
  fetchCalls = [];
  document._els.packResultLog.textContent = "";
  document._els.studioConsolePanel._collapsed = true;
}

const { createStudioSpawnLoadCheck } = require("../frontend/modules/spawn_load_check.js");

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

check("factory returns an object with a run function", () => {
  reset();
  const tool = createStudioSpawnLoadCheck({});
  assert.strictEqual(typeof tool, "object");
  assert.strictEqual(typeof tool.run, "function");
});

check("factory + singleton are registered on window", () => {
  reset();
  assert.strictEqual(typeof global.window.createStudioSpawnLoadCheck, "function");
  assert.strictEqual(typeof global.window.studioSpawnLoadCheck, "object");
  assert.strictEqual(typeof global.window.studioSpawnLoadCheck.run, "function");
});

check("run() posts {level, campaign, dialog} to /api/spawn_load_check with defaults", async () => {
  reset();
  const payload = { ok: true, pass_count: 3, warn_count: 1, fail_count: 0,
                    checks: [{ status: "PASS", code: "OK", msg_en: "level geometry fine" }] };
  const fetchJson = async (input, init) => {
    fetchCalls.push([input, init]);
    return new FakeResponse(true, 200, payload);
  };
  const tool = createStudioSpawnLoadCheck({ fetchJson });
  const res = await tool.run();
  assert.strictEqual(fetchCalls.length, 1);
  assert.strictEqual(fetchCalls[0][0], "/api/spawn_load_check");
  const body = JSON.parse(fetchCalls[0][1].body);
  assert.deepStrictEqual(body, { level: "l01_escape", campaign: "tm_escape.ltx",
                                 dialog: "inf_trader_buy_transitions" });
  assert.strictEqual(res, payload);
  assert.strictEqual(pollCalls, 1);
  assert.strictEqual(consoleExpanded, true);
  assert.strictEqual(toasts.length, 1);
  assert.strictEqual(toasts[0][0], "Spawn & Load Check complete: 3 PASS, 1 WARN, 0 FAIL");
  assert.strictEqual(toasts[0][1], false);
  const log = document._els.packResultLog.textContent;
  assert.ok(log.startsWith("Spawn & Load Check complete: 3 PASS, 1 WARN, 0 FAIL"));
  assert.ok(log.includes("[PASS] (OK) level geometry fine"));
});

check("run() uses custom getters for level / campaign / dialog", async () => {
  reset();
  let seenBody = null;
  const fetchJson = async (input, init) => {
    seenBody = JSON.parse(init.body);
    return new FakeResponse(true, 200, { ok: true, pass_count: 0, warn_count: 0, fail_count: 0 });
  };
  const tool = createStudioSpawnLoadCheck({
    fetchJson,
    getLevel: () => "l03_agroprom",
    getCampaign: () => "tm_agroprom.ltx",
    getDialog: () => "dialog_custom",
  });
  await tool.run();
  assert.deepStrictEqual(seenBody, { level: "l03_agroprom", campaign: "tm_agroprom.ltx", dialog: "dialog_custom" });
});

check("run() fails on ok:false without crashing (Paket AM regression guard)", async () => {
  reset();
  let failToast = null;
  const fetchJson = async () => new FakeResponse(false, 400, { ok: false, error: "bad level" });
  const tool = createStudioSpawnLoadCheck({ fetchJson,
    showToast: (msg, isErr) => { failToast = [msg, isErr]; } });
  await tool.run();
  assert.strictEqual(failToast[0].startsWith("Spawn & Load Check error:"), true);
  assert.strictEqual(failToast[1], true);
  assert.ok(document._els.packResultLog.textContent.startsWith("Spawn & Load Check failed:"));
  assert.ok(document._els.packResultLog.textContent.includes("not a PASS."));
});

check("run() fails when pass_count is missing (not a number)", async () => {
  reset();
  const fetchJson = async () => new FakeResponse(true, 200, { ok: true, checks: [] });
  const tool = createStudioSpawnLoadCheck({ fetchJson });
  await tool.run();
  assert.ok(document._els.packResultLog.textContent.includes("not a PASS."));
  assert.strictEqual(toasts.length, 1);
  assert.strictEqual(toasts[0][1], true);
});

check("run() maps res.checks into pack-log lines [status] (code) msg_en", async () => {
  reset();
  const fetchJson = async () => new FakeResponse(true, 200, {
    ok: true, pass_count: 1, warn_count: 0, fail_count: 0,
    checks: [
      { status: "PASS", code: "GEOM_OK", msg_en: "level geometry loads" },
      { status: "WARN", code: "", msg_en: "missing ai nodes" },
    ],
  });
  const tool = createStudioSpawnLoadCheck({ fetchJson });
  await tool.run();
  const log = document._els.packResultLog.textContent;
  assert.ok(log.includes("[PASS] (GEOM_OK) level geometry loads"));
  assert.ok(log.includes("[WARN] () missing ai nodes"));
});

check("run() network exception degrades honestly (no throw, error toast)", async () => {
  reset();
  const fetchJson = async () => { throw new TypeError("network down"); };
  const tool = createStudioSpawnLoadCheck({ fetchJson });
  await tool.run(); // must not throw
  assert.ok(document._els.packResultLog.textContent.startsWith("Spawn & Load Check failed:"));
  assert.ok(document._els.packResultLog.textContent.includes("network down"));
  assert.strictEqual(toasts.length, 1);
  assert.strictEqual(toasts[0][1], true);
  assert.strictEqual(consoleExpanded, false); // console never revealed on failure
});

check("run() uses injected studioBackendError in the failure message", async () => {
  reset();
  const fetchJson = async () => new FakeResponse(false, 500, { error: "boom" });
  const tool = createStudioSpawnLoadCheck({ fetchJson });
  await tool.run();
  assert.deepStrictEqual(backendErrorCalls[0][0], { error: "boom" });
  assert.strictEqual(backendErrorCalls[0][1], 500);
  assert.ok(toasts[0][0].includes("ERR 500"));
});

check("run() never throws when pack-log / console panel DOM is missing", async () => {
  reset();
  const fetchJson = async () => new FakeResponse(true, 200, {
    ok: true, pass_count: 0, warn_count: 0, fail_count: 0,
  });
  const tool = createStudioSpawnLoadCheck({ fetchJson });
  const savedPack = document._els.packResultLog;
  document._els.packResultLog = null; // pack log absent: default setPackLog is a no-op
  try {
    await tool.run(); // console panel present but window.studioConsolePanel undefined -> no-op
  } finally {
    document._els.packResultLog = savedPack;
  }
  assert.strictEqual(toasts.length, 1);
  assert.ok(toasts[0][0].startsWith("Spawn & Load Check complete:"));
});

check("fetchJson injection is honoured (not window.fetch)", async () => {
  reset();
  let sawInit = null;
  const fetchJson = async (input, init) => {
    sawInit = init;
    return new FakeResponse(true, 200, { ok: true, pass_count: 0, warn_count: 0, fail_count: 0 });
  };
  const tool = createStudioSpawnLoadCheck({ fetchJson });
  await tool.run();
  assert.strictEqual(sawInit.method, "POST");
  assert.strictEqual(sawInit.headers["Content-Type"], "application/json");
});

_chain.then(() => {
  console.log(`\n${passed} passed, ${failed} failed`);
  if (failed > 0) process.exit(1);
  console.log("SPAWN_LOAD_CHECK_NODE_TESTS_PASS 11");
});

/* Node logic tests for frontend/modules/db0_packer_tab.js (M3.5 slice 3 / P0 review fix).
 *
 * Regression guard for the `ReferenceError: res is not defined` bug: `buildMo2Zip()`
 * declared `const res` inside its `try` block but read `res` outside it at the
 * `if (!res.ok || ...)` check, so every MO2 .zip click after a passed pre-flight
 * crashed before the download anchor was ever created.
 *
 * Executes `buildMo2Zip` for real under Node with a fake window + fake fetch,
 * asserting `res` stays in scope (no ReferenceError) and the download is triggered.
 *
 *   node tests/m35_mo2_zip_build_node_test.js
 * Exits non-zero on any failed assertion.
 */
"use strict";
const assert = require("assert");

let fetchCalls = [];
let toasts = [];
let downloadAnchors = [];
let preflightPayload = null;
let exportModPayload = null;
let exportDb0Payload = null;

class FakeResponse {
  constructor(ok, status, jsonPayload) {
    this.ok = ok;
    this.status = status;
    this._json = jsonPayload;
  }
  async json() { return this._json; }
}

const document = {
  _els: {
    packModNameInput: { value: "MyTestMod" },
    packOutputName: { value: "out.zip" },
    packDeployTarget: { value: "exports" },
    packMo2Version: { value: "1.0.0" },
    packMo2Author: { value: "Tester" },
    packResultLog: { textContent: "" },
    preflightSummaryPanel: { textContent: "" },
  },
  getElementById(id) { return this._els[id] || null; },
  createElement(tag) {
    if (tag === "a") {
      const a = { href: "", download: "", clicked: false, removed: false };
      a.click = () => { a.clicked = true; downloadAnchors.push(a); };
      a.remove = () => { a.removed = true; };
      return a;
    }
    return {};
  },
  body: { appendChild() {} },
};

global.window = {
  document,
  activeStudioProjectId: "my_proj",
  currentLevel: "l02_garbage",
  showStudioToast(msg, isErr) { toasts.push([String(msg), !!isErr]); },
};
global.document = document;

function reset() {
  fetchCalls = [];
  toasts = [];
  downloadAnchors = [];
  preflightPayload = null;
  exportModPayload = null;
  exportDb0Payload = null;
  document._els.packResultLog.textContent = "";
  document._els.preflightSummaryPanel.textContent = "";
}

let fetchOk = true;
let exportModResult = { ok: true, download_url: "/exports/zzz_mytestmod.zip", zip_filename: "zzz_mytestmod.zip", size_bytes: 1234, included_files: [] };
let exportDb0Ok = true;
let exportDb0Result = { ok: true, output_db0: "/tmp/out.db0", size_bytes: 4321, verified_toc_count: 3, verified_files: ["configs/a.ltx"] };

async function fakeFetch(input, init) {
  fetchCalls.push([input, init]);
  const body = JSON.parse(init.body || "{}");
  if (input === "/api/preflight") {
    preflightPayload = body;
    return new FakeResponse(true, 200, { ok: true, summary: { checks_passed: 4, checks_run: 4, error_count: 0, warn_count: 0 } });
  }
  if (input === "/api/quests/export_mod") {
    exportModPayload = body;
    if (!fetchOk) return new FakeResponse(false, 500, {});
    return new FakeResponse(true, 200, exportModResult);
  }
  if (input === "/api/export_db0") {
    exportDb0Payload = body;
    if (!exportDb0Ok) return new FakeResponse(false, 400, { ok: false, code: "INVALID_MOD_NAME", error: "mod_name must be at most 128 characters; nothing was exported" });
    return new FakeResponse(true, 200, exportDb0Result);
  }
  return new FakeResponse(false, 404, {});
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

check("buildMo2Zip is registered on window after module import", async () => {
  reset();
  await import("../frontend/modules/db0_packer_tab.js");
  assert.strictEqual(typeof global.window.buildMo2Zip, "function");
});

check("buildMo2Zip runs pre-flight then export_mod without ReferenceError (res in scope) and triggers download", async () => {
  reset();
  globalThis.fetch = fakeFetch;
  fetchOk = true;
  exportModResult = { ok: true, download_url: "/exports/zzz_mytestmod.zip", zip_filename: "zzz_mytestmod.zip", size_bytes: 1234, included_files: ["gamedata/configs/test.ltx"] };
  await import("../frontend/modules/db0_packer_tab.js");
  await global.window.buildMo2Zip(); // must not throw ReferenceError: res is not defined
  assert.strictEqual(fetchCalls.length, 2, `expected 2 fetch calls, got ${fetchCalls.length}`);
  assert.strictEqual(fetchCalls[0][0], "/api/preflight");
  assert.strictEqual(fetchCalls[1][0], "/api/quests/export_mod");
  assert.deepStrictEqual(exportModPayload, {
    mod_name: "MyTestMod",
    version: "1.0.0",
    author: "Tester",
    description: "Created with S.T.A.L.K.E.R. Anomaly 1.5.3 Studio",
    include_loadscreen: true,
    level: "l02_garbage",
  });
  assert.strictEqual(preflightPayload.level, "l02_garbage");
  assert.strictEqual(downloadAnchors.length, 1, "expected a download anchor to be clicked (res must be in scope, no ReferenceError)");
  assert.strictEqual(downloadAnchors[0].clicked, true);
  assert.strictEqual(downloadAnchors[0].href, "/exports/zzz_mytestmod.zip");
  const log = document._els.packResultLog.textContent;
  assert.ok(log.includes("SUCCESS!"), "success log should be written");
  assert.ok(log.includes("zzz_mytestmod.zip"));
  assert.ok(document._els.preflightSummaryPanel.textContent.startsWith("BUILD OK"),
    `success should write BUILD OK to the summary, got: ${document._els.preflightSummaryPanel.textContent}`);
  const successToast = toasts.find(([m]) => m.startsWith("MO2 .zip exported:"));
  assert.ok(successToast, "expected a success MO2 .zip exported toast");
});

check("buildMo2Zip handles a failed export_mod response without ReferenceError or crash", async () => {
  reset();
  globalThis.fetch = fakeFetch;
  fetchOk = true;
  exportModResult = { ok: false, error: "mod name too long" };
  await import("../frontend/modules/db0_packer_tab.js");
  await global.window.buildMo2Zip(); // must not throw ReferenceError: res is not defined
  assert.strictEqual(fetchCalls.length, 2);
  assert.strictEqual(downloadAnchors.length, 0, "no download should be triggered on a failed export");
  const log = document._els.packResultLog.textContent;
  assert.ok(log.includes("mod name too long"), "error should be surfaced in the log");
  assert.ok(document._els.preflightSummaryPanel.textContent.startsWith("BLOCKED"),
    `failed MO2 export must replace the stale PASS summary, got: ${document._els.preflightSummaryPanel.textContent}`);
  const errToast = toasts.find(([m]) => m.startsWith("MO2 .zip export failed:"));
  assert.ok(errToast, "expected an export-failed toast");
});

check("buildMo2Zip handles a network exception on export_mod without ReferenceError or crash", async () => {
  reset();
  globalThis.fetch = async (input, init) => {
    if (input === "/api/quests/export_mod") throw new TypeError("network down");
    return new FakeResponse(true, 200, { ok: true, summary: { checks_passed: 4, checks_run: 4, error_count: 0, warn_count: 0 } });
  };
  await import("../frontend/modules/db0_packer_tab.js");
  await global.window.buildMo2Zip(); // must not throw ReferenceError: res is not defined
  const errToast = toasts.find(([m]) => m.startsWith("MO2 .zip export failed:"));
  assert.ok(errToast, "expected an export-failed toast on network error");
  assert.ok(errToast[0].includes("network down"), "network error should be surfaced in the toast");
});

check("buildDbArchive writes BUILD OK and a success toast on success", async () => {
  reset();
  document._els.packModNameInput.value = "MyTestMod";
  document._els.packOutputName.value = "out.db0";
  document._els.preflightSummaryPanel.textContent = "PASS — 4/4 checks, 0 error(s)";
  exportDb0Ok = true;
  exportDb0Result = { ok: true, output_db0: "/tmp/out.db0", size_bytes: 4321, verified_toc_count: 3, verified_files: ["configs/a.ltx"] };
  globalThis.fetch = fakeFetch;
  await import("../frontend/modules/db0_packer_tab.js");
  await global.window.buildDbArchive();
  assert.strictEqual(fetchCalls.filter(c => c[0] === "/api/export_db0").length, 1);
  assert.ok(document._els.packResultLog.textContent.includes("SUCCESS!"), "success log should be written");
  assert.ok(document._els.preflightSummaryPanel.textContent.startsWith("BUILD OK"),
    `success should write BUILD OK, got: ${document._els.preflightSummaryPanel.textContent}`);
  const successToast = toasts[toasts.length - 1];
  assert.ok(successToast && successToast[0].startsWith(".db0 exported and verified"),
    "expected a success .db0 toast as the last toast");
});

check("buildDbArchive replaces a stale PASS summary when the backend rejects the build", async () => {
  reset();
  document._els.packModNameInput.value = "MyTestMod";
  document._els.packOutputName.value = "out.db0";
  document._els.preflightSummaryPanel.textContent = "PASS — 4/4 checks, 0 error(s)";
  exportDb0Ok = false;
  globalThis.fetch = fakeFetch;
  await import("../frontend/modules/db0_packer_tab.js");
  await global.window.buildDbArchive();
  assert.ok(document._els.preflightSummaryPanel.textContent.startsWith("BLOCKED"),
    `failed build must replace the stale PASS summary, got: ${document._els.preflightSummaryPanel.textContent}`);
  assert.ok(document._els.packResultLog.textContent.includes("mod_name must be at most 128"),
    "backend reason should be in the log");
  const errToast = toasts.find(([m]) => m.includes("mod_name must be at most 128"));
  assert.ok(errToast, "expected an error toast with the backend reason");
});

check("buildDbArchive rejects an empty mod name before any export request", async () => {
  reset();
  document._els.packModNameInput.value = "   ";
  document._els.packOutputName.value = "out.db0";
  globalThis.fetch = async (input) => {
    fetchCalls.push([input, {}]);
    return new FakeResponse(true, 200, { ok: true });
  };
  await import("../frontend/modules/db0_packer_tab.js");
  await global.window.buildDbArchive();
  assert.strictEqual(fetchCalls.filter(c => c[0] === "/api/export_db0").length, 0,
    "no export request should be sent for an empty mod name");
  assert.ok(document._els.preflightSummaryPanel.textContent.startsWith("BLOCKED"));
  assert.ok(toasts.some(([m]) => m.includes("mod name")), "expected an empty-mod-name toast");
});

check("buildDbArchive rejects an empty archive name before any export request", async () => {
  reset();
  document._els.packModNameInput.value = "MyTestMod";
  document._els.packOutputName.value = "  ";
  globalThis.fetch = async (input) => {
    fetchCalls.push([input, {}]);
    return new FakeResponse(true, 200, { ok: true });
  };
  await import("../frontend/modules/db0_packer_tab.js");
  await global.window.buildDbArchive();
  assert.strictEqual(fetchCalls.filter(c => c[0] === "/api/export_db0").length, 0,
    "no export request should be sent for an empty archive name");
  assert.ok(document._els.preflightSummaryPanel.textContent.startsWith("BLOCKED"));
  assert.ok(toasts.some(([m]) => m.includes("archive name")), "expected an empty-archive-name toast");
});

check("buildMo2Zip rejects an empty mod name before pre-flight", async () => {
  reset();
  document._els.packModNameInput.value = "";
  globalThis.fetch = async (input) => {
    fetchCalls.push([input, {}]);
    return new FakeResponse(true, 200, { ok: true, summary: { checks_passed: 4, checks_run: 4, error_count: 0, warn_count: 0 } });
  };
  await import("../frontend/modules/db0_packer_tab.js");
  await global.window.buildMo2Zip();
  assert.strictEqual(fetchCalls.length, 0, "no pre-flight or export request should be sent for an empty mod name");
  assert.ok(document._els.preflightSummaryPanel.textContent.startsWith("BLOCKED"));
  assert.ok(toasts.some(([m]) => m.includes("mod name")), "expected an empty-mod-name toast");
});

check("buildMo2Zip falls back to default version/author when those fields are empty or whitespace", async () => {
  reset();
  document._els.packModNameInput.value = "MyTestMod";
  document._els.packMo2Version.value = "   ";
  document._els.packMo2Author.value = "";
  exportModResult = { ok: true, download_url: "/exports/zzz_mytestmod.zip", zip_filename: "zzz_mytestmod_v1.0.0.zip", size_bytes: 1234, included_files: [] };
  globalThis.fetch = fakeFetch;
  await import("../frontend/modules/db0_packer_tab.js");
  await global.window.buildMo2Zip();
  assert.strictEqual(exportModPayload.version, "1.0.0",
    "empty version must fall back to 1.0.0 instead of being sent empty");
  assert.strictEqual(exportModPayload.author, "EternalPain / Anomaly Studio 1.5.3",
    "empty author must fall back to the default author instead of being sent empty");
  assert.strictEqual(downloadAnchors.length, 1, "download should still be triggered");
  assert.ok(document._els.packResultLog.textContent.includes("zzz_mytestmod_v1.0.0.zip"),
    "the archive name/UI must stay consistent with the defaulted version");
  assert.ok(document._els.preflightSummaryPanel.textContent.startsWith("BUILD OK"));
});

_chain.then(() => {
  console.log(`\n${passed} passed, ${failed} failed`);
  if (failed > 0) process.exit(1);
  console.log(`MO2_ZIP_BUILD_NODE_TESTS_PASS ${passed}`);
});

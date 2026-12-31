/* Node logic tests for frontend/modules/project_manager.js (M2.3 slice 15).
 *
 * The project manager is a plain ES module: all browser access goes through
 * injected getters/callbacks, so its manifest/list/create/switch/snapshot/
 * export behaviour runs for real under Node with a fake window + DOM,
 * not string-matched.
 *   `node tests/m23_project_manager_node_test.js`
 * Exits non-zero on any failed assertion.
 */
"use strict";
const assert = require("assert");

// ---------------- global fake window + DOM (installed before require) ----------------

class FakeEl {
  constructor(id) {
    this.id = id;
    this.style = {};
    this.value = "";
    this.innerHTML = "";
    this.textContent = "";
    this.onclick = null;
    this.children = [];
    this.parentElement = null;
    this.attributes = {};
  }
  appendChild(c) {
    if (c) { c.parentElement = this; this.children.push(c); if (c.id) els[c.id] = c; }
    return c;
  }
  setAttribute(k, v) { this.attributes[k] = String(v); }
  getAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attributes, k) ? this.attributes[k] : null; }
}

// querySelectorAll result is controllable from tests (used for the switch
// button loop the module wires after rendering).
let qaResults = [];
FakeEl.prototype.querySelectorAll = function () { return qaResults; };

const els = {};
const fakeBody = new FakeEl("body");
global.document = {
  getElementById(id) { return (els[id] = els[id] || new FakeEl(id)); },
  createElement() { return new FakeEl("created"); },
  body: fakeBody,
};
global.window = {
  addEventListener() {},
  removeEventListener() {},
};
global.window.document = global.document;

const { createStudioProjectManager } = require("../frontend/modules/project_manager.js");

// ---------------- test harness ----------------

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

function reset() {
  calls.length = 0;
  toasts.length = 0;
  pollCalls = 0;
  badgeCalls = 0;
  flushCalls = 0;
  resetCalls = 0;
  fetchJsonCreateResult = null;
  refreshPlacedCalls.length = 0;
  exportModalArgs = null;
  currentLevel = "l01_escape";
  lang = "en";
  for (const k of Object.keys(els)) delete els[k];
  qaResults = [];
  fakeBody.children.length = 0;
  fakeBody.style = {};
}

const calls = [];
let fetchJsonResult = null;
let fetchJsonCreateResult = null;
let fetchJsonShouldThrow = null;
async function fetchJson(url, options) {
  calls.push({ url, options });
  if (fetchJsonShouldThrow) throw new Error(fetchJsonShouldThrow);
  if (url === "/api/projects/create" && fetchJsonCreateResult) return fetchJsonCreateResult;
  return fetchJsonResult;
}

const toasts = [];
function showToast(msg, isError) { toasts.push({ msg, isError }); }
let pollCalls = 0;
async function pollConsoleLogs() { pollCalls += 1; }
let badgeCalls = 0;
async function refreshActiveProjectBadge() { badgeCalls += 1; }
let flushCalls = 0;
async function flushQuestGraphPersistence() { flushCalls += 1; }
let resetCalls = 0;
async function resetQuestGraphForProjectSwitch() { resetCalls += 1; }
let refreshPlacedCalls = [];
async function refreshPlacedObjectsForLevel(lvl) { refreshPlacedCalls.push(lvl); }
let simRes = null;
async function runLuaPlacerSimulation(pid) { return simRes; }
let exportModalArgs = null;
async function openExportDb0Modal(pid, arch) { exportModalArgs = [pid, arch]; }
let currentLevel = "l01_escape";
let lang = "en";

function mgr(optsOverride = {}) {
  return createStudioProjectManager({
    doc: global.document,
    fetchJson,
    showToast,
    pollConsoleLogs,
    refreshActiveProjectBadge,
    runLuaPlacerSimulation,
    openExportDb0Modal,
    flushQuestGraphPersistence,
    resetQuestGraphForProjectSwitch,
    refreshPlacedObjectsForLevel,
    getCurrentLevel: () => currentLevel,
    escapeHtml: (s) => String(s),
    copyText: async (code) => ({ ok: true }),
    getLang: () => lang,
    ...optsOverride,
  });
}

const projectData = {
  ok: true,
  active_summary: {
    project_id: "default",
    manifest: { title: "My Mod", version: "1.0.0", archive_name: "zzz_my.db0", description: "A test mod" },
  },
  lua_spawn_script: {
    script_rel: "gamedata/scripts/mymod.script",
    entity_count: 7,
    lua_code: "function spawn_project_entities()\n  alife_create(\"stalker_sim_ecolog\", {-145.75, -19.81, -144.25}, 0, 0)\nend\n",
  },
  projects: [],
};

// ---------------- tests ----------------

check("factory returns { open } and registers window.createStudioProjectManager", () => {
  reset();
  const m = mgr();
  assert.strictEqual(typeof m.open, "function");
  assert.strictEqual(typeof global.window.createStudioProjectManager, "function");
  assert.strictEqual(global.window.createStudioProjectManager, createStudioProjectManager);
});

check("open() without fetchJson degrades honestly to an error modal (no fake success)", async () => {
  reset();
  const m = createStudioProjectManager({
    doc: global.document,
    showToast, pollConsoleLogs, refreshActiveProjectBadge,
    runLuaPlacerSimulation, openExportDb0Modal,
    flushQuestGraphPersistence, resetQuestGraphForProjectSwitch,
    refreshPlacedObjectsForLevel, getCurrentLevel: () => currentLevel,
    escapeHtml: (s) => String(s),
    copyText: async (code) => ({ ok: true }),
    getLang: () => lang,
    // no fetchJson -- the module must not crash or fake a success
  });
  await m.open(); // resolves, no throw
  const modal = global.document.getElementById("v010ProjectModal");
  assert.strictEqual(modal.style.display, "flex");
  assert.ok(modal.innerHTML.includes("could not be loaded"), "error modal shown");
  assert.ok(modal.innerHTML.includes("fetchJson is not a function"), "underlying error surfaced");
});

check("open() renders the modal with project data and Lua preview", async () => {
  reset();
  fetchJsonResult = projectData;
  fetchJsonShouldThrow = null;
  const m = mgr();
  await m.open();
  const modal = global.document.getElementById("v010ProjectModal");
  assert.strictEqual(modal.style.display, "flex");
  assert.ok(modal.innerHTML.includes("Project Workspace Manager"), "title present");
  assert.ok(modal.innerHTML.includes("Available Projects (0)"), "project count present");
  assert.ok(modal.innerHTML.includes("zzz_my.db0"), "archive name present");
  assert.ok(modal.innerHTML.includes("My Mod"), "title present");
  const ta = global.document.getElementById("txtLuaSpawnPreview");
  assert.ok(ta, "textarea element exists");
  assert.ok(modal.innerHTML.includes("alife_create"), "lua preview populated in rendered HTML");
  assert.strictEqual(calls[0].url, "/api/projects");
  assert.strictEqual(calls[0].options, undefined);
});

check("open() fetch failure shows an honest error modal and retry re-fetches", async () => {
  reset();
  fetchJsonShouldThrow = "backend down";
  const m = mgr();
  await m.open();
  const modal = global.document.getElementById("v010ProjectModal");
  assert.ok(modal.innerHTML.includes("could not be loaded"), "error shown");
  assert.ok(modal.innerHTML.includes("backend down"), "error message included");
  const retry = global.document.getElementById("btnRetryProjectModal");
  assert.strictEqual(typeof retry.onclick, "function");
  const closeErr = global.document.getElementById("btnCloseProjectModalErr");
  assert.strictEqual(typeof closeErr.onclick, "function");
  closeErr.onclick();
  assert.strictEqual(modal.style.display, "none", "close hides modal");

  // Retry recovers once the backend responds.
  fetchJsonShouldThrow = null;
  fetchJsonResult = projectData;
  await retry.onclick();
  assert.ok(global.document.getElementById("v010ProjectModal").innerHTML.includes("Project Workspace Manager"), "retry renders");
  assert.strictEqual(calls.filter((c) => c.url === "/api/projects").length, 2, "re-fetched on retry");
});

check("btnSaveProjManifest POSTs the manifest payload and updates the Lua preview", async () => {
  reset();
  fetchJsonResult = projectData;
  const m = mgr();
  await m.open();
  const titleEl = global.document.getElementById("inpProjTitle");
  const archEl = global.document.getElementById("inpProjArchive");
  titleEl.value = "Renamed Mod";
  archEl.value = "zzz_renamed.db0";
  fetchJsonResult = { ok: true, lua_spawn_script: { lua_code: "updated lua code" } };
  const saveBtn = global.document.getElementById("btnSaveProjManifest");
  assert.strictEqual(typeof saveBtn.onclick, "function");
  await saveBtn.onclick();
  const saveCall = calls.find((c) => c.url === "/api/projects/save");
  assert.ok(saveCall, "POST /api/projects/save called");
  const payload = JSON.parse(saveCall.options.body);
  assert.strictEqual(payload.project_id, "default");
  assert.strictEqual(payload.title, "Renamed Mod");
  assert.strictEqual(payload.archive_name, "zzz_renamed.db0");
  assert.strictEqual(payload.create_snapshot, false);
  assert.strictEqual(pollCalls, 1);
  assert.strictEqual(badgeCalls, 1);
  assert.strictEqual(toasts[toasts.length - 1].msg, "Saved project.anomaly & updated Lua spawn script!");
  assert.strictEqual(toasts[toasts.length - 1].isError, false);
  assert.strictEqual(global.document.getElementById("txtLuaSpawnPreview").value, "updated lua code");
});

check("btnCreateNewProj with empty id shows a validation toast and does not fetch", async () => {
  reset();
  fetchJsonResult = projectData;
  const m = mgr();
  await m.open();
  const createBtn = global.document.getElementById("btnCreateNewProj");
  await createBtn.onclick();
  assert.ok(toasts.some((t) => t.msg === "Please enter a Project ID" && t.isError === true), "validation toast");
  assert.strictEqual(calls.filter((c) => c.url === "/api/projects/create").length, 0, "no create fetch");
});

check("btnCreateNewProj creates, switches, refreshes and re-opens", async () => {
  reset();
  currentLevel = "cordon_story";
  fetchJsonResult = projectData;
  const m = mgr();
  await m.open();
  const idEl = global.document.getElementById("inpNewProjId");
  const titleEl = global.document.getElementById("inpNewProjTitle");
  idEl.value = "cordon_story";
  titleEl.value = "Cordon Story";
  fetchJsonResult = { ok: true };
  const createBtn = global.document.getElementById("btnCreateNewProj");
  await createBtn.onclick();
  const createCall = calls.find((c) => c.url === "/api/projects/create");
  assert.ok(createCall, "POST /api/projects/create called");
  const payload = JSON.parse(createCall.options.body);
  assert.strictEqual(payload.project_id, "cordon_story");
  assert.strictEqual(payload.title, "Cordon Story");
  assert.strictEqual(payload.switch_to, true);
  assert.strictEqual(flushCalls, 1);
  assert.strictEqual(resetCalls, 1);
  assert.strictEqual(badgeCalls, 1);
  assert.deepStrictEqual(refreshPlacedCalls, ["cordon_story"]);
  // open() re-rendered -> another /api/projects fetch
  assert.strictEqual(calls.filter((c) => c.url === "/api/projects").length, 2);
});

check("btnCreateNewProj does not claim success when the create/switch response is ok:false", async () => {
  reset();
  fetchJsonResult = projectData;
  const m = mgr();
  await m.open();
  const idEl = global.document.getElementById("inpNewProjId");
  const titleEl = global.document.getElementById("inpNewProjTitle");
  idEl.value = "emoji_mod";
  titleEl.value = "Cordon 😀 Story";
  // A real backend answer when the new project's cp1251 Lua script cannot
  // be generated (e.g. an unencodable title): the manifest may exist, but
  // the switch was aborted and the project is NOT active.
  fetchJsonCreateResult = {
    ok: false,
    code: "LUA_ENCODING_NOT_REPRESENTABLE",
    http_status: 400,
    error: "Lua spawn script is not representable in cp1251",
    project_id: "emoji_mod",
  };
  const createBtn = global.document.getElementById("btnCreateNewProj");
  await createBtn.onclick();
  assert.ok(toasts.some((t) => t.isError === true
    && t.msg.includes("Project create failed")
    && t.msg.includes("not representable in cp1251")),
    "backend failure must be surfaced as an error, not a success");
  assert.ok(!toasts.some((t) => t.msg.includes("Created & switched")),
    "must not fake a successful create/switch");
  assert.strictEqual(resetCalls, 0,
    "failed create must not reset the quest graph");
  assert.deepStrictEqual(refreshPlacedCalls, [],
    "failed create must not refresh the new project's placed objects");
  assert.strictEqual(badgeCalls, 0,
    "failed create must not refresh the active-project badge");
});

check("btnSwitch-proj switches project (wired via querySelectorAll)", async () => {
  reset();
  currentLevel = "cordon";
  fetchJsonResult = { ...projectData, projects: [{ project_id: "cordon", is_active: false, manifest: { title: "C", version: "0.1.0" }, stats: {} }] };
  const switchBtn = new FakeEl("switch");
  switchBtn.setAttribute("data-pid", "cordon");
  qaResults = [switchBtn];
  const m = mgr();
  await m.open();
  assert.strictEqual(typeof switchBtn.onclick, "function", "switch handler wired");
  fetchJsonResult = { ok: true };
  await switchBtn.onclick();
  const switchCall = calls.find((c) => c.url === "/api/projects/switch");
  assert.ok(switchCall, "POST /api/projects/switch called");
  assert.strictEqual(JSON.parse(switchCall.options.body).project_id, "cordon");
  assert.strictEqual(resetCalls, 1);
  assert.deepStrictEqual(refreshPlacedCalls, ["cordon"]);
});

check("btnSwitch-proj refuses to apply a failed switch response", async () => {
  reset();
  fetchJsonResult = { ...projectData, projects: [{ project_id: "cordon", is_active: false, manifest: { title: "C", version: "0.1.0" }, stats: {} }] };
  const switchBtn = new FakeEl("switch");
  switchBtn.setAttribute("data-pid", "cordon");
  qaResults = [switchBtn];
  const m = mgr();
  await m.open();
  fetchJsonResult = {
    ok: false,
    code: "LUA_ENCODING_NOT_REPRESENTABLE",
    error: "Lua spawn script is not representable in cp1251",
  };
  await switchBtn.onclick();
  const switchCall = calls.find((c) => c.url === "/api/projects/switch");
  assert.ok(switchCall, "POST /api/projects/switch called");
  assert.strictEqual(resetCalls, 0,
    "failed switch must not reset the quest graph");
  assert.deepStrictEqual(refreshPlacedCalls, [],
    "failed switch must not refresh the target project");
  assert.ok(toasts.some((t) => t.isError
    && t.msg.includes("Project switch failed")
    && t.msg.includes("Lua spawn script is not representable in cp1251")),
    "failure toast must surface the backend error");
});

check("btnSimLuaSpawnModal runs the simulation and updates the preview", async () => {
  reset();
  fetchJsonResult = projectData;
  simRes = { lua_code: "simulated lua code", lua_vm: "Lua VM" };
  const m = mgr();
  await m.open();
  const simBtn = global.document.getElementById("btnSimLuaSpawnModal");
  await simBtn.onclick();
  assert.strictEqual(global.document.getElementById("txtLuaSpawnPreview").value, "simulated lua code");
});

check("btnRegenLuaSpawn regenerates the Lua script preview", async () => {
  reset();
  fetchJsonResult = projectData;
  const m = mgr();
  await m.open();
  fetchJsonResult = { script_rel: "gamedata/scripts/regenerated.script", entity_count: 12, lua_code: "regenerated code" };
  const regenBtn = global.document.getElementById("btnRegenLuaSpawn");
  await regenBtn.onclick();
  const regenCall = calls.find((c) => c.url === "/api/projects/generate_lua_spawns");
  assert.ok(regenCall, "POST /api/projects/generate_lua_spawns called");
  assert.strictEqual(global.document.getElementById("txtLuaSpawnPreview").value, "regenerated code");
  assert.ok(global.document.getElementById("lblLuaScriptRelPath").textContent.includes("regenerated.script"));
  assert.ok(toasts.some((t) => t.msg.includes("regenerated.script (12 entities)")));
});

check("btnCopyLuaSpawn copies the preview via the injected copyText", async () => {
  reset();
  fetchJsonResult = projectData;
  let captured = null;
  const capturingCopy = async (code) => { captured = code; return { ok: true }; };
  const m = mgr({ copyText: capturingCopy });
  await m.open();
  global.document.getElementById("txtLuaSpawnPreview").value = "preview code to copy";
  await global.document.getElementById("btnCopyLuaSpawn").onclick();
  assert.strictEqual(captured, "preview code to copy");
  assert.ok(toasts.some((t) => t.msg === "Copied Lua spawn script to clipboard!"));
});

check("btnExportProjDb0Now delegates to openExportDb0Modal", async () => {
  reset();
  fetchJsonResult = projectData;
  const m = mgr();
  await m.open();
  // The archive input is rendered from the manifest; set its value as the
  // real browser would have it after parsing the template.
  global.document.getElementById("inpProjArchive").value = "zzz_my.db0";
  await global.document.getElementById("btnExportProjDb0Now").onclick();
  assert.deepStrictEqual(exportModalArgs, ["default", "zzz_my.db0"]);
});

check("btnSnapProjManifest snapshots and re-opens", async () => {
  reset();
  fetchJsonResult = projectData;
  const m = mgr();
  await m.open();
  // open() already consumed /api/projects; now the save returns a snapshot.
  fetchJsonResult = { ok: true, snapshot_created: "snap_1" };
  await global.document.getElementById("btnSnapProjManifest").onclick();
  const snapCall = calls.find((c) => c.url === "/api/projects/save");
  assert.ok(snapCall, "POST /api/projects/save (snapshot) called");
  assert.strictEqual(JSON.parse(snapCall.options.body).create_snapshot, true);
  assert.ok(toasts.some((t) => t.msg === "Snapshot saved: snap_1"));
  // snapshot re-opens -> another /api/projects fetch
  assert.strictEqual(calls.filter((c) => c.url === "/api/projects").length, 2);
});

check("EN-only language renders English strings", async () => {
  reset();
  lang = "ru";
  fetchJsonResult = projectData;
  const m = mgr();
  await m.open();
  const modal = global.document.getElementById("v010ProjectModal");
  assert.ok(modal.innerHTML.includes("Project Workspace Manager"), "EN title");
  assert.ok(modal.innerHTML.includes("Base Anomaly 1.5.3 .db0 archives"), "EN notice");
  lang = "en";
});

check("btnSaveProjManifest failure shows an error toast and re-enables the button", async () => {
  reset();
  fetchJsonResult = projectData;
  const m = mgr();
  await m.open();
  fetchJsonShouldThrow = "save denied";
  const saveBtn = global.document.getElementById("btnSaveProjManifest");
  await saveBtn.onclick();
  assert.ok(toasts.some((t) => t.isError === true && t.msg.includes("save denied")), "error toast");
  assert.strictEqual(saveBtn.disabled, false, "save button re-enabled");
});

check("btnSimLuaSpawnModal catches a rejecting simulation and re-enables the button", async () => {
  reset();
  fetchJsonShouldThrow = null;
  fetchJsonResult = projectData;
  const m = mgr({ runLuaPlacerSimulation: async () => { throw new Error("vm boom"); } });
  await m.open();
  const simBtn = global.document.getElementById("btnSimLuaSpawnModal");
  await simBtn.onclick();
  assert.ok(toasts.some((t) => t.isError === true && t.msg.includes("vm boom")), "simulation error surfaced");
  assert.strictEqual(simBtn.disabled, false, "simulate button re-enabled");
});

check("btnExportProjDb0Now catches a rejecting export and re-enables the button", async () => {
  reset();
  fetchJsonShouldThrow = null;
  fetchJsonResult = projectData;
  const m = mgr({ openExportDb0Modal: async () => { throw new Error("export boom"); } });
  await m.open();
  const exportBtn = global.document.getElementById("btnExportProjDb0Now");
  await exportBtn.onclick();
  assert.ok(toasts.some((t) => t.isError === true && t.msg.includes("export boom")), "export error surfaced");
  assert.strictEqual(exportBtn.disabled, false, "export button re-enabled");
});

function finish() {
  _chain.then(() => {
    console.log(`\n${passed} passed, ${failed} failed`);
    if (failed > 0) process.exit(1);
    console.log(`PROJECT_MANAGER_NODE_TESTS_PASS ${passed}`);
  });
}
finish();

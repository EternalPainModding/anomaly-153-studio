/* R1: studio_v010_alpha.js split regression test (endless-v02-014-refactor). */
"use strict";

const assert = require("assert");
const fs = require("fs");
const path = require("path");

const ROOT = path.join(__dirname, "..");
const FE = path.join(ROOT, "frontend");
const read = (p) => fs.readFileSync(p, "utf8");

const v010 = read(path.join(FE, "studio_v010_alpha.js"));
const ui = read(path.join(FE, "modules/studio_v010_ui.js"));
const history = read(path.join(FE, "modules/studio_v010_history.js"));
const badge = read(path.join(FE, "modules/studio_v010_project_badge.js"));
const qa = read(path.join(FE, "modules/studio_v010_qa.js"));
const indexHtml = read(path.join(FE, "index.html"));

// --- the monolith is now a thin shell ---------------------------------
const shellLines = v010.split("\n").length;
assert.ok(shellLines < 450, `shell should be thin, got ${shellLines} lines`);
assert.ok(shellLines < 783, "shell must not grow past the pre-round size");

for (const token of [
  "async function backendHistorySteps",
  "function setupTopControlsAndTabOrder",
  "function refreshV010Labels",
  "function tr(key)",
  "window.refreshActiveProjectBadge = async function",
  "window.runFullMultiTabBrowserQA = async function",
]) {
  assert.ok(!v010.includes(token), `shell still contains moved implementation: ${token}`);
}

// The shell keeps the live delegates it must keep.
for (const token of [
  "window.openStudioSettingsModal",
  "window.openProjectManagerModal",
  "window.openExportDb0Modal",
  "window.runLuaPlacerSimulation",
  "window.runStudioSpawnLoadCheck",
  "window.openCrossPlatformDirPicker",
  "window.computePlacementSnapPoint",
  "ensureStudioAutosaveUIBound",
  "setupResizableQuestInspector",
  "initV010Alpha",
]) {
  assert.ok(v010.includes(token), `shell missing delegate: ${token}`);
}

// --- each module owns its moved group -----------------------------------
assert.ok(ui.includes("function tr(key)"));
assert.ok(ui.includes("function setupTopControlsAndTabOrder()"));
assert.ok(ui.includes("function refreshV010Labels()"));
assert.ok(ui.includes("window.setupTopControlsAndTabOrder = setupTopControlsAndTabOrder;"));
assert.ok(ui.includes("window.refreshV010Labels = refreshV010Labels;"));
assert.ok(ui.includes("window.studioV010Tr = tr;"));

assert.ok(history.includes("async function backendHistorySteps"));
assert.ok(history.includes("window.recordPlacedObjectHistory = function"));
assert.ok(history.includes("window.seedPlacedObjectHistory = async function"));
assert.ok(history.includes("window.triggerStudioUndo"));
assert.ok(history.includes("window.triggerStudioRedo"));
assert.ok(history.includes("window.jumpStudioHistory = async function"));

assert.ok(badge.includes("window.refreshActiveProjectBadge = async function"));
assert.ok(badge.includes("data.project_generation"));
assert.ok(qa.includes("window.runFullMultiTabBrowserQA = async function runFullMultiTabBrowserQA"));

// --- index loads the new modules before the classic shell ----------------
const uiIdx = indexHtml.indexOf("/modules/studio_v010_ui.js");
const histIdx = indexHtml.indexOf("/modules/studio_v010_history.js");
const badgeIdx = indexHtml.indexOf("/modules/studio_v010_project_badge.js");
const qaIdx = indexHtml.indexOf("/modules/studio_v010_qa.js");
const v010Idx = indexHtml.indexOf('src="/studio_v010_alpha.js');
assert.ok(uiIdx >= 0 && histIdx >= 0 && badgeIdx >= 0 && qaIdx >= 0, "index must load all new modules");
assert.ok(uiIdx < v010Idx && histIdx < v010Idx && badgeIdx < v010Idx && qaIdx < v010Idx,
  "new modules must load before the v010 shell");

// --- runtime behaviour of the moved history wiring -------------------------
global.window = global;
global.localStorage = { getItem: () => null, setItem: () => {} };
require(path.join(FE, "modules/studio_v010_ui.js"));
require(path.join(FE, "modules/studio_v010_history.js"));
require(path.join(FE, "modules/studio_v010_project_badge.js"));
require(path.join(FE, "modules/studio_v010_qa.js"));

assert.strictEqual(typeof window.setupTopControlsAndTabOrder, "function");
assert.strictEqual(typeof window.refreshV010Labels, "function");
assert.strictEqual(typeof window.studioV010Tr, "function");
assert.strictEqual(typeof window.refreshActiveProjectBadge, "function");
assert.strictEqual(typeof window.runFullMultiTabBrowserQA, "function");
assert.strictEqual(typeof window.recordPlacedObjectHistory, "function");
assert.strictEqual(typeof window.seedPlacedObjectHistory, "function");
assert.strictEqual(typeof window.triggerStudioUndo, "function");
assert.strictEqual(typeof window.triggerStudioRedo, "function");
assert.strictEqual(typeof window.jumpStudioHistory, "function");

window.currentLang = "en";
window.I18N_V010 = { en: { btn_undo: "Undo", tab_quests: "Quests" } };
assert.strictEqual(window.studioV010Tr("btn_undo"), "Undo");
assert.strictEqual(window.studioV010Tr("missing"), "missing");

const toasts = [];
const calls = { undo: 0, redo: 0, seed: 0, jump: 0, render: 0, sync: 0, poll: 0 };
let historyState = { undoCount: 0 };
let lastCommand = null;
let lastSeed = null;
let lastJumpArgs = null;
let undoResult = { ok: true, label: "Move", partial: false, message: null };
let jumpResult = { ok: true, applied: 1, requested: 2, label: "Move", message: null };

window.studioHistory = {
  state: () => historyState,
  recordCommand: (cmd) => { lastCommand = cmd; return true; },
  seed: (payload) => { lastSeed = payload; calls.seed += 1; return true; },
  undo: async () => { calls.undo += 1; return undoResult; },
  redo: async () => { calls.redo += 1; return undoResult; },
  jump: async (...args) => { lastJumpArgs = args; calls.jump += 1; return jumpResult; },
};
window.showStudioToast = (msg, isError) => toasts.push({ msg, isError });
window.pollConsoleLogs = async () => { calls.poll += 1; };
window.captureProjectSwitchEpoch = () => 1;
window.rejectIfStaleProjectResponse = () => null;
window.studioBackendError = (data, status) => `backend ${status}`;
window.renderPlaced3DObjectsOnMap = () => { calls.render += 1; };
window.syncInspectorToStudioObject = () => { calls.sync += 1; };
window.placedStudioObjects = [];
window.selectedStudioObjectIds = [];
window.selectedStudioObjectId = null;
window.currentLevel = "l01_escape";
window.placedGroupState = null;

(async () => {
  // recordPlacedObjectHistory forwards a coalesced placed command.
  assert.strictEqual(window.recordPlacedObjectHistory("Move", { steps: 2, coalesceKey: "k" }), true);
  assert.ok(lastCommand);
  assert.strictEqual(lastCommand.kind, "placed");
  assert.strictEqual(lastCommand.label, "Move");
  assert.strictEqual(lastCommand.steps, 2);
  assert.strictEqual(lastCommand.coalesceKey, "k");
  assert.strictEqual(typeof lastCommand.undo, "function");
  assert.strictEqual(typeof lastCommand.redo, "function");

  // triggerStudioUndo surfaces the honest partial result.
  undoResult = { ok: true, label: "Move", partial: true, message: "Only 1/2" };
  const undone = await window.triggerStudioUndo();
  assert.strictEqual(undone.ok, true);
  assert.strictEqual(toasts.at(-1).msg, "Undo: Move (Only 1/2)");
  assert.strictEqual(toasts.at(-1).isError, true);

  // busy / empty reasons are honest and do not fake success.
  undoResult = { ok: false, reason: "busy" };
  assert.deepStrictEqual(await window.triggerStudioUndo(), { ok: false, message_en: "Undo already in progress" });
  undoResult = { ok: false, reason: "empty" };
  toasts.length = 0;
  await window.triggerStudioUndo();
  assert.strictEqual(toasts.at(-1).msg, "Nothing to undo");
  assert.strictEqual(toasts.at(-1).isError, true);

  // jump reports applied/requested and stops honestly mid-burst.
  jumpResult = { ok: false, applied: 1, requested: 2, label: "Move", message: "backend said no" };
  const jumped = await window.jumpStudioHistory("undo", 2);
  assert.deepStrictEqual(lastJumpArgs, ["undo", 2]);
  assert.strictEqual(jumped.ok, false);
  assert.strictEqual(toasts.at(-1).msg, "Undo stopped after 1/2 steps at: Move — backend said no");
  assert.strictEqual(toasts.at(-1).isError, true);

  // backendHistorySteps through the recorded undo applies one step per call,
  // persists the returned state, syncs the inspector and re-renders.
  let fetchCount = 0;
  window.studioFetchJson = async (url, init) => {
    fetchCount += 1;
    assert.ok(url === "/api/undo" || url === "/api/redo");
    assert.strictEqual(init.method, "POST");
    assert.strictEqual(init.body, "{}");
    if (url === "/api/undo" && fetchCount > 1) return { ok: false, message_en: "backend stack dry" };
    return {
      ok: true,
      state: {
        placed_objects: [
          { id: "o1", level: "l01_escape" },
          { id: "o2", level: "other" },
        ],
        placed_group_state: { g1: true },
      },
    };
  };
  const entry = { steps: 2 };
  const res = await lastCommand.undo(entry);
  assert.strictEqual(fetchCount, 2);
  assert.strictEqual(res.ok, true);
  assert.strictEqual(res.partial, true);
  assert.strictEqual(entry.steps, 1); // first step applied, second backend call was dry
  assert.deepStrictEqual(window.placedStudioObjects.map((o) => o.id), ["o1"]);
  assert.deepStrictEqual(window.placedGroupState, { g1: true });
  assert.strictEqual(calls.render, 1);
  assert.strictEqual(calls.poll, 1); // one poll after the step burst

  // stale selection is cleared when the selected object no longer exists.
  window.selectedStudioObjectId = "gone";
  window.placedStudioObjects = [{ id: "o1", level: "l01_escape" }];
  await lastCommand.redo({ steps: 1 });
  assert.strictEqual(window.selectedStudioObjectId, null);

  // seedPlacedObjectHistory only seeds an empty history and maps commands.
  historyState = { undoCount: 0 };
  let seedFetch = 0;
  global.fetch = async () => { seedFetch += 1; return { ok: true, json: async () => ({ ok: true, undo_commands: [{ action_en: "Place" }], redo_commands: [] }) }; };
  assert.strictEqual(await window.seedPlacedObjectHistory(), true);
  assert.strictEqual(seedFetch, 1);
  assert.ok(lastSeed);
  assert.strictEqual(lastSeed.undo.length, 1);
  assert.strictEqual(lastSeed.undo[0].kind, "placed");
  assert.strictEqual(lastSeed.undo[0].label, "Place");

  // non-empty history is not reseeded.
  historyState = { undoCount: 3 };
  assert.strictEqual(await window.seedPlacedObjectHistory(), false);
  assert.strictEqual(seedFetch, 1);

  console.log("R1_STUDIO_V010_SPLIT_NODE_TESTS_PASS");
})().catch((err) => {
  console.error(err);
  process.exit(1);
});

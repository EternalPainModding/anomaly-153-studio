/**
 * tests/ltx_project_switch_node_test.js
 *
 * Node logic tests for frontend/modules/ltx_project_switch.js.
 *
 * The module keeps the LTX editor bound to the active project: when the
 * frontend project-sync coordinator fires "studio-project-switch", it must
 * reload the open file from the new project, or clear the editor (never
 * leave the old project's buffer saveable under the new one).  The module
 * is a plain ES module with injected window/DOM access, so its real
 * handler is driven here with a fake DOM, not string-matched.
 *
 * Run directly: `node tests/ltx_project_switch_node_test.js`
 * Exits non-zero on any failed assertion.
 */
import assert from "node:assert/strict";
import { initLtxProjectSwitch } from "../frontend/modules/ltx_project_switch.js";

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

function makeEl(text = "") {
  return { textContent: text, value: "", style: { display: "" } };
}

// One harness with mutable scenario state; the module binds its handler once.
const state = {
  rel: "alife.ltx",
  dirty: false,
  confirmResult: true,
  reloadCalls: [],
  reloadStatus: "",
  reloadThrows: false,
  confirmCalls: [],
  clears: 0,
  resets: [],
  overrideRefreshes: 0,
  statusMessages: [],
  dirtyUi: 0,
};

const elements = {
  currentLtxPath: makeEl(state.rel),
  ltxEditor: makeEl("old-project-buffer"),
  ltxDirtyBadge: makeEl(""),
  ltxSaveStatus: makeEl(""),
};
elements.ltxDirtyBadge.style.display = state.dirty ? "" : "none";

const fakeWindow = {
  __ltxProjectSwitchBound: false,
  __handler: null,
  addEventListener(type, handler) {
    assert.equal(type, "studio-project-switch");
    fakeWindow.__handler = handler;
  },
  setLtxLoadedForTesting(rel) { state.resets.push(rel); },
  refreshLtxDirtyUi() { state.dirtyUi += 1; },
  setLtxOverrideStatus(msg) { state.statusMessages.push(msg); },
  refreshLtxOverrides() { state.overrideRefreshes += 1; },
  async studioConfirm(opts) {
    state.confirmCalls.push(opts);
    return state.confirmResult;
  },
};

globalThis.window = fakeWindow;
globalThis.document = {
  getElementById(id) { return elements[id] || null; },
};

function resetScenario() {
  state.reloadCalls = [];
  state.confirmCalls = [];
  state.clears = 0;
  state.resets = [];
  state.overrideRefreshes = 0;
  state.statusMessages = [];
  state.dirtyUi = 0;
  state.reloadStatus = "";
  state.reloadThrows = false;
  state.confirmResult = true;
  state.dirty = false;
  elements.ltxEditor.value = "old-project-buffer";
  elements.currentLtxPath.textContent = state.rel;
  elements.ltxDirtyBadge.style.display = "none";
  elements.ltxSaveStatus.textContent = "";
}

async function fireSwitch() {
  await fakeWindow.__handler({ detail: { projectId: "alpha", generation: 2 } });
}

function makeReload() {
  return async (rel) => {
    state.reloadCalls.push(rel);
    if (state.reloadThrows) throw new Error("reload exploded");
    elements.ltxSaveStatus.textContent = state.reloadStatus;
    elements.currentLtxPath.textContent = rel;
    elements.ltxEditor.value = state.reloadStatus ? "" : "new-project-content";
  };
}

initLtxProjectSwitch({
  isDirty: () => state.dirty,
  reload: makeReload(),
});

// 1. No file open: only the override list is refreshed, nothing reloaded.
resetScenario();
elements.currentLtxPath.textContent = "";
await fireSwitch();
check("no open file refreshes overrides without reloading", () => {
  assert.equal(state.reloadCalls.length, 0);
  assert.equal(state.overrideRefreshes, 1);
});

// 2. Clean file: reloaded from the new project and overrides refreshed.
resetScenario();
await fireSwitch();
check("clean file reloads from the new project", () => {
  assert.deepEqual(state.reloadCalls, ["alife.ltx"]);
  assert.equal(state.overrideRefreshes, 1);
  assert.equal(state.resets.length, 0);
});

// 3. Dirty file, user confirms: reload and discard.
resetScenario();
state.dirty = true;
elements.ltxDirtyBadge.style.display = "";
await fireSwitch();
check("dirty file with confirmation reloads and discards", () => {
  assert.equal(state.confirmCalls.length, 1);
  assert.equal(state.confirmCalls[0].confirmLabel, "Reload and discard");
  assert.deepEqual(state.reloadCalls, ["alife.ltx"]);
  assert.equal(state.resets.length, 0);
});

// 4. Dirty file, user cancels: editor is cleared and internal state reset.
resetScenario();
state.dirty = true;
elements.ltxDirtyBadge.style.display = "";
state.confirmResult = false;
await fireSwitch();
check("dirty file cancel clears the editor and resets state", () => {
  assert.equal(state.reloadCalls.length, 0);
  assert.deepEqual(state.resets, [""]);
  assert.equal(elements.ltxEditor.value, "");
  assert.equal(elements.currentLtxPath.textContent, "");
  assert.equal(elements.ltxDirtyBadge.style.display, "none");
  assert.ok(state.statusMessages.some((m) => /unsaved LTX changes/i.test(m)));
});

// 5. Reload fails because the new project lacks the file: clear, never keep
//    the old buffer.
resetScenario();
state.reloadStatus = "LTX load failed (alife.ltx): LTX_NOT_FOUND";
await fireSwitch();
check("failed reload clears the editor instead of keeping the old buffer", () => {
  assert.deepEqual(state.reloadCalls, ["alife.ltx"]);
  assert.deepEqual(state.resets, [""]);
  assert.equal(elements.ltxEditor.value, "");
  assert.equal(elements.currentLtxPath.textContent, "");
  assert.ok(state.statusMessages.some((m) => /LTX load failed/i.test(m)));
});

// 6. Reload throws: clear and report.
resetScenario();
state.reloadThrows = true;
await fireSwitch();
check("throwing reload clears the editor", () => {
  assert.equal(state.reloadCalls.length, 1);
  assert.deepEqual(state.resets, [""]);
  assert.equal(elements.ltxEditor.value, "");
  assert.ok(state.statusMessages.some((m) => /LTX reload failed/i.test(m)));
});

// 7. Binding is idempotent: a second init does not register a second handler.
const handlerBefore = fakeWindow.__handler;
initLtxProjectSwitch({ isDirty: () => false, reload: makeReload() });
check("project-switch binding is idempotent", () => {
  assert.equal(fakeWindow.__handler, handlerBefore);
});

console.log(`\nLTX_PROJECT_SWITCH_NODE_TESTS_PASS ${passed}`);
if (failed > 0) {
  console.error(`${failed} CHECK(S) FAILED`);
  process.exitCode = 1;
}
/* Node logic tests for frontend/modules/ltx_editor_tab.js (M3.4 conflict-warning UI).
 *
 * The LTX editor is an ES module whose browser access goes through
 * document/fetch/window globals, so validateLtx / renderLtxValidation /
 * saveCurrentLtx run for real under Node with a fake window + DOM + fetch,
 * not string-matched.
 *
 *   node tests/m34_ltx_conflict_ui_node_test.js
 * Exits non-zero on any failed assertion.
 */
"use strict";
const assert = require("assert");

let fetchCalls = [];
let fetchResult = null; // {status, ok, json} keyed by url
let toastCalls = [];
let refreshCalls = 0;
let hideDiffCalls = 0;

const els = {};
function getElementById(id) {
  if (!els[id]) els[id] = {
    id, textContent: "", value: "", style: {}, innerHTML: "", dataset: {},
    addEventListener(type, fn) { (this._listeners ||= {})[type] = fn; },
    dispatchEvent(ev) { if (ev && ev.type === "input" && this._listeners.input) this._listeners.input(ev); },
  };
  return els[id];
}
function setElValue(id, value) {
  if (!els[id]) els[id] = { id, textContent: "", value: "", style: {}, innerHTML: "", dataset: {} };
  els[id].value = value;
}
function typeEditor(value) {
  setElValue("ltxEditor", value);
  getElementById("ltxEditor").dispatchEvent({ type: "input" });
}

global.escapeHtml = function (value) {
  if (value === null || value === undefined) return "";
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
};

const mockFetch = async (url, init) => {
  fetchCalls.push([url, init]);
  const match = fetchResult && fetchResult[url];
  if (!match) {
    return { ok: false, status: 404, json: async () => ({ error: "not mocked" }) };
  }
  return { ok: match.ok, status: match.status, json: async () => match.json };
};

global.window = {
  document: { getElementById },
  showStudioToast(msg, isErr) {
    toastCalls.push([String(msg), !!isErr]);
  },
  fetch: mockFetch,
  addEventListener() {},
  removeEventListener() {},
};
// `ltx_editor_tab.js` calls bare `fetch(...)`, which resolves to the global,
// so the global must be mocked too (as window.fetch is in the browser).
global.fetch = mockFetch;
global.document = global.window.document;

const {
  validateLtx,
  renderLtxValidation,
  saveCurrentLtx,
  loadLtxFile,
  formatLtxWarningLine,
  isLtxDirty,
  refreshLtxDirtyUi,
  trackLtxEditorInput,
  setLtxLoadedForTesting,
} = require("../frontend/modules/ltx_editor_tab.js");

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
  fetchCalls = [];
  fetchResult = null;
  toastCalls = [];
  refreshCalls = 0;
  hideDiffCalls = 0;
  Object.keys(els).forEach(k => { delete els[k]; });
  setLtxLoadedForTesting("misc/simulation.ltx");
  // Pre-create the elements the editor touches so tests can read them.
  getElementById("ltxEditor");
  getElementById("ltxSaveStatus");
  getElementById("ltxValidationPanel");
  getElementById("currentLtxPath");
  getElementById("ltxDirtyBadge");
  getElementById("btnSaveLtx");
  trackLtxEditorInput();
  delete window.studioConfirm;
}

// ---------------- validateLtx ----------------

check("validateLtx returns conflict payload for a plain duplicate section", async () => {
  reset();
  fetchResult = {
    "/api/ltx/validate": { ok: true, status: 200, json: { ok: false, conflicts: [{ line_no: 3, section: "prom_9" }], warnings: [], sections: [], base_section_count: 1 } },
  };
  const data = await validateLtx("misc/simulation.ltx", "[prom_9]\nx = 1\n");
  assert.strictEqual(data.ok, false);
  assert.strictEqual(data.conflicts[0].section, "prom_9");
  assert.strictEqual(fetchCalls[0][0], "/api/ltx/validate");
  assert.strictEqual(fetchCalls[0][1].method, "POST");
  const body = JSON.parse(fetchCalls[0][1].body);
  assert.strictEqual(body.path, "misc/simulation.ltx");
  assert.strictEqual(body.content, "[prom_9]\nx = 1\n");
});

check("validateLtx returns ok true for a clean new section", async () => {
  reset();
  fetchResult = {
    "/api/ltx/validate": { ok: true, status: 200, json: { ok: true, conflicts: [], warnings: [], sections: [], base_section_count: 0 } },
  };
  const data = await validateLtx("misc/new.ltx", "[prom_11]\nx = 1\n");
  assert.strictEqual(data.ok, true);
  assert.deepStrictEqual(data.conflicts, []);
});

check("validateLtx returns null and toasts on validation failure", async () => {
  reset();
  fetchResult = {
    "/api/ltx/validate": { ok: false, status: 500, json: { ok: false, error: "boom" } },
  };
  const data = await validateLtx("x.ltx", "[x]\n");
  assert.strictEqual(data, null);
  assert.strictEqual(toastCalls.length, 1);
  assert.ok(String(toastCalls[0][0]).includes("could not run"));
  assert.strictEqual(toastCalls[0][1], true);
});

// ---------------- renderLtxValidation ----------------

check("renderLtxValidation shows conflicts and hides on empty", () => {
  reset();
  renderLtxValidation([{ line_no: 3, section: "prom_9" }], []);
  const panel = getElementById("ltxValidationPanel");
  assert.ok(panel.style.display === "" || panel.style.display === "block");
  assert.ok(panel.innerHTML.includes("Conflicts"));
  assert.ok(panel.innerHTML.includes("prom_9"));
  assert.ok(panel.innerHTML.includes("override marker"));
  renderLtxValidation([], []);
  assert.strictEqual(panel.style.display, "none");
  assert.strictEqual(panel.innerHTML, "");
});

check("renderLtxValidation uses server warning message when provided", () => {
  reset();
  const msg = "Base config section scan stopped after 3129 mounted .ltx files.";
  renderLtxValidation([], [{
    line_no: 0,
    section: "",
    code: "LTX_BASE_SCAN_TRUNCATED",
    message: msg,
  }]);
  const panel = getElementById("ltxValidationPanel");
  assert.ok(panel.innerHTML.includes(msg), panel.innerHTML);
  assert.ok(!panel.innerHTML.includes("absent from the base config"));
  assert.strictEqual(
    formatLtxWarningLine({ line_no: 0, section: "", message: msg }),
    `Line 0: ${msg}`,
  );
});

check("renderLtxValidation shows warnings (amber) without conflicts", () => {
  reset();
  renderLtxValidation([], [{ line_no: 2, section: "prom_99" }]);
  const panel = getElementById("ltxValidationPanel");
  assert.ok(panel.innerHTML.includes("Warnings"));
  assert.ok(panel.innerHTML.includes("prom_99"));
  assert.ok(panel.innerHTML.includes("absent from the base config"));
  assert.strictEqual(panel.style.display, "");
});

check("renderLtxValidation tolerates missing panel (no throw)", () => {
  reset();
  delete getElementById("ltxValidationPanel");
  assert.doesNotThrow(() => renderLtxValidation([{ line_no: 1, section: "x" }], []));
});

// ---------------- saveCurrentLtx ----------------

check("saveCurrentLtx is blocked on conflict and does not call save_ltx", async () => {
  reset();
  setElValue("ltxEditor", "[prom_9]\nx = 1\n");
  fetchResult = {
    "/api/ltx/validate": { ok: true, status: 200, json: { ok: false, conflicts: [{ line_no: 1, section: "prom_9" }], warnings: [], sections: [], base_section_count: 1 } },
    "/api/save_ltx": { ok: true, status: 200, json: { ok: true, bytes: 10, export_path: "gamedata/configs/misc/simulation.ltx" } },
  };
  const status = getElementById("ltxSaveStatus");
  await saveCurrentLtx();
  assert.ok(fetchCalls.some(c => c[0] === "/api/ltx/validate"), "validate endpoint called");
  assert.ok(!fetchCalls.some(c => c[0] === "/api/save_ltx"), "save endpoint NOT called on conflict");
  assert.ok(String(status.textContent).includes("blocked"), "status says blocked");
  assert.strictEqual(status.style.color, "#d29a86");
  assert.strictEqual(refreshCalls, 0);
});

check("saveCurrentLtx proceeds on clean validation and clears the panel", async () => {
  reset();
  setElValue("ltxEditor", "[prom_11]\nx = 1\n");
  fetchResult = {
    "/api/ltx/validate": { ok: true, status: 200, json: { ok: true, conflicts: [], warnings: [], sections: [], base_section_count: 0 } },
    "/api/save_ltx": { ok: true, status: 200, json: { ok: true, bytes: 10, export_path: "gamedata/configs/misc/new.ltx" } },
  };
  await saveCurrentLtx();
  assert.ok(fetchCalls.some(c => c[0] === "/api/save_ltx"), "save endpoint called on clean");
  const panel = getElementById("ltxValidationPanel");
  assert.strictEqual(panel.style.display, "none");
  assert.strictEqual(panel.innerHTML, "");
});

check("saveCurrentLtx proceeds on warnings only (warnings never block)", async () => {
  reset();
  setElValue("ltxEditor", "![prom_99]\nx = 1\n");
  fetchResult = {
    "/api/ltx/validate": { ok: true, status: 200, json: { ok: true, conflicts: [], warnings: [{ line_no: 1, section: "prom_99" }], sections: [], base_section_count: 0 } },
    "/api/save_ltx": { ok: true, status: 200, json: { ok: true, bytes: 5, export_path: "gamedata/configs/misc/new.ltx" } },
  };
  await saveCurrentLtx();
  assert.ok(fetchCalls.some(c => c[0] === "/api/save_ltx"), "save endpoint called despite warnings");
  const panel = getElementById("ltxValidationPanel");
  assert.ok(panel.innerHTML.includes("Warnings"), "warning panel shown");
});

check("saveCurrentLtx is blocked when validation cannot run (null)", async () => {
  reset();
  setElValue("ltxEditor", "[x]\n");
  fetchResult = {
    "/api/ltx/validate": { ok: false, status: 500, json: { ok: false, error: "down" } },
  };
  const status = getElementById("ltxSaveStatus");
  await saveCurrentLtx();
  assert.ok(!fetchCalls.some(c => c[0] === "/api/save_ltx"), "save NOT called when validation fails");
  assert.ok(String(status.textContent).includes("could not run"), "honest validation-failure message");
});

check("loadLtxFile clears validation panel after successful open", async () => {
  reset();
  renderLtxValidation([{ line_no: 1, section: "prom_9" }], []);
  const panel = getElementById("ltxValidationPanel");
  assert.ok(panel.innerHTML.includes("prom_9"));
  getElementById("currentLtxPath");
  fetchResult = {
    "/api/ltx/other.ltx": {
      ok: true,
      status: 200,
      json: { content: "[other]\nx = 1\n", source: "mounted" },
    },
  };
  await loadLtxFile("other.ltx");
  assert.strictEqual(panel.style.display, "none");
  assert.strictEqual(panel.innerHTML, "");
  assert.strictEqual(getElementById("ltxEditor").value, "[other]\nx = 1\n");
});

check("saveCurrentLtx blocked when no file loaded (unchanged guard)", async () => {
  reset();
  setLtxLoadedForTesting("");
  setElValue("ltxEditor", "[x]\n");
  await saveCurrentLtx();
  assert.ok(!fetchCalls.some(c => c[0] === "/api/ltx/validate"), "no validation when nothing loaded");
  assert.ok(!fetchCalls.some(c => c[0] === "/api/save_ltx"), "no save when nothing loaded");
});

// ---------------- dirty-state guard (R1 workflow polish) ----------------

check("loadLtxFile refuses to discard unsaved changes when the user cancels", async () => {
  reset();
  typeEditor("[main]\ndirty = 1\n");
  window.studioConfirm = async () => false;
  fetchResult = {
    "/api/ltx/other.ltx": { ok: true, status: 200, json: { content: "[other]\n", source: "mounted" } },
  };
  const status = getElementById("ltxSaveStatus");
  await loadLtxFile("other.ltx");
  assert.ok(!fetchCalls.some(c => c[0] === "/api/ltx/other.ltx"), "no load while cancellation pending");
  assert.ok(String(status.textContent).includes("kept"), "status explains the unsaved changes were kept");
  assert.strictEqual(getElementById("ltxEditor").value, "[main]\ndirty = 1\n");
  assert.strictEqual(isLtxDirty(), true);
  assert.ok(String(getElementById("currentLtxPath").textContent).endsWith(" *"), "dirty marker stays on the path");
});

check("loadLtxFile discards unsaved changes only after confirmation", async () => {
  reset();
  typeEditor("[main]\ndirty = 1\n");
  window.studioConfirm = async () => true;
  fetchResult = {
    "/api/ltx/other.ltx": { ok: true, status: 200, json: { content: "[other]\n", source: "mounted" } },
  };
  await loadLtxFile("other.ltx");
  assert.ok(fetchCalls.some(c => c[0] === "/api/ltx/other.ltx"), "new file loaded after confirmation");
  assert.strictEqual(getElementById("ltxEditor").value, "[other]\n");
  assert.strictEqual(isLtxDirty(), false);
  assert.strictEqual(getElementById("ltxDirtyBadge").style.display, "none");
  assert.strictEqual(getElementById("currentLtxPath").textContent, "other.ltx");
});

check("loadLtxFile skips the dirty prompt after a confirmed delete/undo restore", async () => {
  reset();
  typeEditor("[main]\ndirty = 1\n");
  // No studioConfirm: the delete/undo flow already asked the user and passes
  // skipDirtyPrompt, so loading the restored/deleted file must not double-prompt.
  fetchResult = {
    "/api/ltx/other.ltx": { ok: true, status: 200, json: { content: "[other]\n", source: "mounted" } },
  };
  await loadLtxFile("other.ltx", { skipDirtyPrompt: true });
  assert.strictEqual(getElementById("ltxEditor").value, "[other]\n");
  assert.strictEqual(isLtxDirty(), false);
});

check("saveCurrentLtx ignores concurrent clicks and re-enables the button", async () => {
  reset();
  setElValue("ltxEditor", "[x]\n");
  fetchResult = {
    "/api/ltx/validate": { ok: true, status: 200, json: { ok: true, conflicts: [], warnings: [], sections: [], base_section_count: 0 } },
    "/api/save_ltx": { ok: true, status: 200, json: { ok: true, bytes: 3, export_path: "gamedata/configs/misc/x.ltx" } },
  };
  const saveBtn = getElementById("btnSaveLtx");
  const first = saveCurrentLtx();
  assert.strictEqual(saveBtn.disabled, true, "save button disabled while in flight");
  assert.strictEqual(saveBtn.textContent, "Saving...");
  const second = saveCurrentLtx();
  await Promise.all([first, second]);
  assert.strictEqual(fetchCalls.filter(c => c[0] === "/api/save_ltx").length, 1, "only one save request");
  assert.strictEqual(saveBtn.disabled, false, "save button re-enabled after completion");
  assert.strictEqual(saveBtn.textContent, "Save LTX File");
  assert.strictEqual(getElementById("ltxDirtyBadge").style.display, "none");
  assert.strictEqual(getElementById("currentLtxPath").textContent, "misc/simulation.ltx");
});

check("saveCurrentLtx clears the dirty badge and re-arms it on the next edit", async () => {
  reset();
  setElValue("ltxEditor", "[x]\n");
  fetchResult = {
    "/api/ltx/validate": { ok: true, status: 200, json: { ok: true, conflicts: [], warnings: [], sections: [], base_section_count: 0 } },
    "/api/save_ltx": { ok: true, status: 200, json: { ok: true, bytes: 3, export_path: "gamedata/configs/misc/x.ltx" } },
  };
  await saveCurrentLtx();
  assert.strictEqual(getElementById("ltxDirtyBadge").style.display, "none");
  assert.strictEqual(getElementById("currentLtxPath").textContent, "misc/simulation.ltx");
  typeEditor("[x]\nchanged = 1\n");
  assert.strictEqual(isLtxDirty(), true);
  refreshLtxDirtyUi();
  assert.notStrictEqual(getElementById("ltxDirtyBadge").style.display, "none");
  assert.ok(String(getElementById("currentLtxPath").textContent).endsWith(" *"));
});

_chain.then(() => {
  console.log(`\n${passed} passed, ${failed} failed`);
  if (failed > 0) process.exit(1);
  console.log("LTX_CONFLICT_UI_NODE_TESTS_PASS 18");
});

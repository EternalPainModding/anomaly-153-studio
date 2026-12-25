/* Node logic tests for frontend/modules/autosave_ui.js (M2.3 slice 12).
 *
 * The autosave UI is a plain ES module: all browser access goes through
 * injected getters/callbacks, so its badge / manual save / toggle /
 * 15s periodic behaviour runs for real under Node with a fake window +
 * fake localStorage, not string-matched.
 *   `node tests/m23_autosave_ui_node_test.js`
 * Exits non-zero on any failed assertion.
 */
"use strict";
const assert = require("assert");

// ---------------- fake window + DOM + localStorage (installed before require) ----------------

class FakeEl {
  constructor(id) {
    this.id = id;
    this.textContent = "";
    this.style = {};
    this.classList = { add() {}, remove() {}, contains() { return false; } };
  }
}

const els = {};
function getElementById(id) {
  if (!els[id]) els[id] = new FakeEl(id);
  return els[id];
}

const storage = {};
const fakeStorage = {
  getItem(k) { return Object.prototype.hasOwnProperty.call(storage, k) ? storage[k] : null; },
  setItem(k, v) { storage[k] = String(v); },
  removeItem(k) { delete storage[k]; },
};

let levelLoading = false;
let currentLevel = "l01_escape";
let campaignValue = "tm_escape.ltx";

let fetchCalls = [];
let fetchResult = { ok: true };

let toastCalls = [];
function showToast(msg, isError) {
  toastCalls.push({ msg, isError });
}

// Realistic EN translate mirroring the shared I18N_V010 autosave keys.
const EN_T = {
  autosave_ready: "Meta-Autosave: ON (Level/Campaign)",
  autosave_saved: "Meta saved (Level/Campaign)",
  autosave_error: "Meta-Autosave: ERROR",
  autosave_off: "Meta-Autosave: OFF",
};
function tEn(key) {
  return Object.prototype.hasOwnProperty.call(EN_T, key) ? EN_T[key] : key;
}

global.window = {
  document: { getElementById },
  currentLevel: () => currentLevel,
  __levelLoading: false,
  showStudioToast: showToast,
  setInterval: setInterval,
  clearInterval: clearInterval,
  addEventListener() {},
  removeEventListener() {},
};
global.document = global.window.document;

const { createStudioAutosaveUI } = require("../frontend/modules/autosave_ui.js");

function resetWindow() {
  Object.keys(els).forEach((k) => { delete els[k]; });
  Object.keys(storage).forEach((k) => { delete storage[k]; });
  fetchCalls = [];
  fetchResult = { ok: true };
  toastCalls = [];
  levelLoading = false;
  currentLevel = "l01_escape";
  campaignValue = "tm_escape.ltx";
}

function makeUI(overrides = {}) {
  return createStudioAutosaveUI({
    storage: fakeStorage,
    getBadgeEl: () => getElementById("v010AutosaveBadge"),
    getCampaignSelect: () => ({ value: campaignValue }),
    getCurrentLevel: () => currentLevel,
    isLevelLoading: () => levelLoading,
    fetchJson: async (url, init) => {
      fetchCalls.push({ url, init });
      return fetchResult;
    },
    showToast,
    t: tEn,
    lang: () => "en",
    intervalMs: 15000,
    ...overrides,
  });
}

/* ---------------- checks ---------------- */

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

check("factory exposes isEnabled/syncBadgeUI/runAutosaveNow/toggleAutosave/startPeriodic/stopPeriodic", () => {
  resetWindow();
  const ui = makeUI();
  assert.strictEqual(typeof ui.isEnabled, "function");
  assert.strictEqual(typeof ui.syncBadgeUI, "function");
  assert.strictEqual(typeof ui.runAutosaveNow, "function");
  assert.strictEqual(typeof ui.toggleAutosave, "function");
  assert.strictEqual(typeof ui.startPeriodic, "function");
  assert.strictEqual(typeof ui.stopPeriodic, "function");
  assert.strictEqual(typeof ui.enabled, "boolean");
});

check("enabled defaults to true; storage 'false' disables", () => {
  resetWindow();
  assert.strictEqual(makeUI().isEnabled(), true);
  storage["anomaly_studio_autosave_enabled"] = "false";
  assert.strictEqual(makeUI().isEnabled(), false);
  delete storage["anomaly_studio_autosave_enabled"];
  // localStorage that throws -> stays enabled.
  const throwingStorage = { getItem() { throw new Error("blocked"); } };
  assert.strictEqual(createStudioAutosaveUI({ storage: throwingStorage }).isEnabled(), true);
});

check("syncBadgeUI enabled shows ready / saved", () => {
  resetWindow();
  const ui = makeUI();
  ui.syncBadgeUI();
  const b = getElementById("v010AutosaveBadge");
  assert.strictEqual(b.textContent, "Meta-Autosave: ON (Level/Campaign)");
  ui.syncBadgeUI("14:32:01");
  assert.strictEqual(b.textContent, "Meta saved (Level/Campaign) (14:32:01)");
});

check("syncBadgeUI disabled shows off", () => {
  resetWindow();
  storage["anomaly_studio_autosave_enabled"] = "false";
  const ui = makeUI();
  ui.syncBadgeUI();
  const b = getElementById("v010AutosaveBadge");
  assert.strictEqual(b.textContent, "Meta-Autosave: OFF");
  assert.strictEqual(b.style.color, "#a3a49b");
  assert.strictEqual(b.style.background, "#303438");
  delete storage["anomaly_studio_autosave_enabled"];
});

check("syncBadgeUI error shows error styling", () => {
  resetWindow();
  const ui = makeUI();
  ui.syncBadgeUI(null, true);
  const b = getElementById("v010AutosaveBadge");
  assert.strictEqual(b.textContent, "Meta-Autosave: ERROR");
  assert.strictEqual(b.style.color, "#d29a86");
  assert.strictEqual(b.style.background, "#5b332a");
  assert.strictEqual(b.style.borderColor, "#8a4a3a");
});

check("runAutosaveNow success posts payload and updates badge", async () => {
  resetWindow();
  const ui = makeUI();
  const ok = await ui.runAutosaveNow();
  assert.strictEqual(ok, true);
  assert.strictEqual(fetchCalls.length, 1);
  assert.strictEqual(fetchCalls[0].url, "/api/autosave");
  assert.strictEqual(fetchCalls[0].init.method, "POST");
  const body = JSON.parse(fetchCalls[0].init.body);
  assert.strictEqual(body.record_undo, false);
  assert.strictEqual(body.active_level, "l01_escape");
  assert.strictEqual(body.active_campaign, "tm_escape.ltx");
  // badge should contain the saved token and the current time.
  assert.ok(getElementById("v010AutosaveBadge").textContent.startsWith("Meta saved (Level/Campaign) ("));
  // backup written to storage.
  assert.ok(storage["anomaly_studio_autosave_backup"]);
});

check("runAutosaveNow while level loading: no fetch, returns false", async () => {
  resetWindow();
  levelLoading = true;
  const ui = makeUI();
  const ok = await ui.runAutosaveNow();
  assert.strictEqual(ok, false);
  assert.strictEqual(fetchCalls.length, 0);
});

check("runAutosaveNow non-ok response: badge error, returns false", async () => {
  resetWindow();
  fetchResult = { ok: false, status: 500, error: "boom" };
  const ui = makeUI();
  const ok = await ui.runAutosaveNow();
  assert.strictEqual(ok, false);
  const b = getElementById("v010AutosaveBadge");
  assert.strictEqual(b.textContent, "Meta-Autosave: ERROR");
});

check("toggleAutosave flips state, persists, shows EN toast", () => {
  resetWindow();
  const ui = makeUI();
  assert.strictEqual(ui.isEnabled(), true);
  const next = ui.toggleAutosave();
  assert.strictEqual(next, false);
  assert.strictEqual(ui.isEnabled(), false);
  assert.strictEqual(storage["anomaly_studio_autosave_enabled"], "false");
  assert.strictEqual(toastCalls.length, 1);
  assert.ok(toastCalls[0].msg.includes("Meta-Autosave disabled"));
  assert.strictEqual(toastCalls[0].isError, false);
  // toggle back on -> saves immediately (runAutosaveNow would fetch; here fetch ok).
  const next2 = ui.toggleAutosave();
  assert.strictEqual(next2, true);
  assert.strictEqual(ui.isEnabled(), true);
  assert.strictEqual(storage["anomaly_studio_autosave_enabled"], "true");
});

check("toggleAutosave with lang en and identity t shows EN toast", () => {
  resetWindow();
  const ui = createStudioAutosaveUI({
    storage: fakeStorage,
    getBadgeEl: () => getElementById("v010AutosaveBadge"),
    getCampaignSelect: () => ({ value: campaignValue }),
    getCurrentLevel: () => currentLevel,
    isLevelLoading: () => levelLoading,
    fetchJson: async () => fetchResult,
    showToast,
    t: (key) => key,
    lang: () => "en",
    intervalMs: 15000,
  });
  ui.toggleAutosave();
  assert.ok(toastCalls[0].msg.includes("Meta-Autosave disabled"));
});

check("toggleAutosave when storage throws: not persisted, session-only note", () => {
  resetWindow();
  const throwing = {
    getItem() { return null; },
    setItem() { throw new Error("blocked"); },
  };
  const ui = createStudioAutosaveUI({ storage: throwing, showToast, t: (k) => k, lang: () => "en" });
  assert.doesNotThrow(() => ui.toggleAutosave());
  assert.strictEqual(toastCalls[0].isError, true);
  assert.ok(toastCalls[0].msg.includes("session only"));
});

check("startPeriodic schedules runAutosaveNow; stopPeriodic clears it", () => {
  resetWindow();
  let scheduled = 0;
  let cleared = false;
  const realSI = global.setInterval;
  const realCI = global.clearInterval;
  global.setInterval = (fn, ms) => { scheduled += 1; return 42; };
  global.clearInterval = (id) => { cleared = true; };
  try {
    const ui = makeUI();
    ui.startPeriodic();
    assert.strictEqual(scheduled, 1);
    ui.stopPeriodic();
    assert.strictEqual(cleared, true);
  } finally {
    global.setInterval = realSI;
    global.clearInterval = realCI;
  }
});

check("periodic interval does not fetch when disabled", () => {
  resetWindow();
  storage["anomaly_studio_autosave_enabled"] = "false";
  let scheduled = 0;
  const realSI = global.setInterval;
  global.setInterval = (fn, ms) => { scheduled += 1; try { fn(); } catch (e) {} return 7; };
  try {
    const ui = makeUI();
    ui.startPeriodic();
    assert.strictEqual(scheduled, 1);
    assert.strictEqual(fetchCalls.length, 0); // disabled -> no fetch
  } finally {
    global.setInterval = realSI;
  }
  delete storage["anomaly_studio_autosave_enabled"];
});

check("window.createStudioAutosaveUI factory is registered on window", () => {
  resetWindow();
  assert.strictEqual(typeof global.window.createStudioAutosaveUI, "function");
});

_chain.then(() => {
  console.log(`\n${passed} passed, ${failed} failed`);
  if (failed > 0) process.exit(1);
  console.log("AUTOSAVE_UI_NODE_TESTS_PASS 14");
});

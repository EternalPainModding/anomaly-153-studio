/* R1 bug hunt — endless-v02-059-bughunt (quest overview failure/recovery).
 *
 * Target: frontend/modules/quest_graph_overview.js + quest_graph_error_state.js
 * + quest_graph_validation.js.
 *
 * Bug: a backend blip on GET /api/quests/overview paints the graph validation
 * panel with "Validation could not run".  When the overview recovers and the
 * graph content is unchanged, the validation signature still matches the last
 * successful run, so scheduleLiveGraphValidation() skips the re-run and the
 * stale "Validation could not run" panel survives a successful reload.
 *
 * The test drives the real loader/real validation (no source greps, no mocked
 * logic under test).  Run: node tests/r1_quest_overview_error_recovery_node_test.js
 */
"use strict";
const assert = require("assert");

/* ---------------- minimal DOM ---------------- */
class FakeEl {
  constructor(tag = "div") {
    this.tagName = tag;
    this.id = "";
    this.style = {};
    this.dataset = {};
    this.disabled = false;
    this.value = "";
    this.title = "";
    this.options = [];
    this.children = [];
    this._listeners = {};
    this.classList = { add() {}, remove() {}, toggle() {}, contains: () => false };
  }
  // Keep the fake DOM's text/innerHTML in sync like a real element, so
  // renderer output (innerHTML) is visible to textContent assertions.
  get innerHTML() { return this._innerHTML || ""; }
  set innerHTML(v) {
    this._innerHTML = String(v);
    this._textContent = String(v).replace(/<[^>]*>/g, "");
  }
  get textContent() { return this._textContent || ""; }
  set textContent(v) {
    this._textContent = String(v);
    this._innerHTML = String(v);
  }
  setAttribute(k, v) { this[k] = v; }
  getAttribute(k) { return k in this ? this[k] : null; }
  appendChild(c) { this.children.push(c); return c; }
  addEventListener(t, fn) { (this._listeners[t] = this._listeners[t] || []).push(fn); }
  dispatchEvent(ev) { (this._listeners[ev.type] || []).forEach((fn) => fn(ev)); }
  querySelector() { return null; }
  querySelectorAll() { return []; }
}

function makeDoc() {
  const els = {};
  const el = (id, tag = "div") => {
    const e = new FakeEl(tag);
    e.id = id;
    els[id] = e;
    return e;
  };
  el("qGraphBadge", "div");
  el("qValidationBadge", "div");
  el("qValidationPanel", "div");
  el("qCampaignSelect", "select");
  el("qItemList", "div");
  el("qSearchInput", "input");
  el("loadscreenTipsGrid", "div");
  el("qCampaignSelect").options = [new FakeEl("option")];
  return {
    els,
    getElementById: (id) => els[id] || null,
    querySelector: () => null,
    querySelectorAll: () => [],
    createElement: (tag) => new FakeEl(tag),
    body: new FakeEl("body"),
  };
}

const doc = makeDoc();
global.document = doc;
const window = {
  document: doc,
  placedStudioObjects: [],
  currentSpawns: [],
  studioBackendError: (body, status) =>
    `HTTP ${status}${body && body.error ? `: ${body.error}` : ""}`,
};
global.window = window;

/* ---------------- real modules under test ---------------- */
const { state } = require("../frontend/modules/quest_graph_state.js");
const { loadQuestsAndTipsOverview } = require("../frontend/modules/quest_graph_overview.js");
const { validateCurrentStudioGraph } = require("../frontend/modules/quest_graph_validation.js");
window.validateCurrentStudioGraph = validateCurrentStudioGraph;

/* ---------------- fetch stub ---------------- */
let overviewMode = "ok";
let invalidGraph = false;
const VALID_RESULT = {
  ok: true,
  error_count: 0,
  warn_count: 0,
  info_count: 0,
  issues: [],
  simulation: { fired: [], blocked: [], playthrough: [] },
  reference_count: 0,
  unresolved_reference_count: 0,
  reference_registry: { available: false, code: "no all.spawn" },
  pin_migration: null,
  node_kinds: {},
};
const INVALID_RESULT = {
  ...VALID_RESULT,
  error_count: 1,
  issues: [{ severity: "ERROR", code: "TEST_ERR", message_en: "fresh graph error after recovery" }],
};

global.fetch = async (url) => {
  if (url === "/api/quests/overview") {
    if (overviewMode === "fail") {
      return { ok: false, status: 503, json: async () => ({ ok: false, error: "overview backend down" }) };
    }
    return {
      ok: true,
      status: 200,
      json: async () => ({
        ok: true,
        total_tasks: 1,
        total_dialogs: 1,
        campaigns: [{ file: "base", label: "Base", count: 1 }],
        dialogs: [],
        loadscreen_tips: [],
      }),
    };
  }
  if (url === "/api/quests/validate_graph") {
    return {
      ok: true,
      status: 200,
      json: async () => (invalidGraph ? INVALID_RESULT : VALID_RESULT),
    };
  }
  throw new Error(`unexpected fetch: ${url}`);
};

/* ---------------- helpers ---------------- */
function resetUi() {
  for (const e of Object.values(doc.els)) {
    e.textContent = "";
    e.innerHTML = "";
    e.style = {};
    e.disabled = false;
    e.value = "";
    e.title = "";
  }
  doc.els["qCampaignSelect"].options = [new FakeEl("option")];
  state.currentGraph = { nodes: [{ id: "n1", node_kind: "task", title_en: "T" }], edges: [] };
  state._graphIdentity = { kind: "quest", graph_id: "custom" };
  state.activeSubTab = "story";
  state.questsOverviewError = false;
  state._validationSignature = "";
  state._validationPanelOpen = false;
  window.placedStudioObjects = [];
  window.currentSpawns = [];
  invalidGraph = false;
}

let passed = 0;
let failed = 0;
let chain = Promise.resolve();
function check(name, fn) {
  chain = chain.then(async () => {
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
function finish() {
  return chain.then(() => {
    console.log(`\n${passed} passed, ${failed} failed`);
    process.exit(failed === 0 ? 0 : 1);
  });
}

async function waitFor(predicate, timeoutMs, label) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (predicate()) return;
    await new Promise((r) => setTimeout(r, 25));
  }
  throw new Error(`timed out waiting for ${label}`);
}

/* The bug: failure paints the validation panel, recovery with an unchanged
 * graph must not leave that stale panel standing. */
check("recovered overview clears the stale validation-error panel", async () => {
  resetUi();
  // 1. Graph validated successfully before the blip.
  await validateCurrentStudioGraph();
  assert.strictEqual(state._validationSignature !== "", true, "prime a successful validation signature");
  assert.doesNotMatch(doc.els["qValidationPanel"].textContent, /could not run/i);

  // 2. Real overview failure through the real loader (backend blip).
  overviewMode = "fail";
  await loadQuestsAndTipsOverview();
  assert.strictEqual(state.questsOverviewError, true, "overview failure must be recorded");
  const panel = doc.els["qValidationPanel"];
  assert.match(panel.textContent, /could not run/i, "failure path paints the validation panel");
  assert.strictEqual(panel.style.display, "block", "failure path opens the validation panel");

  // 3. Backend recovers; the graph content is unchanged.  The failure
  //    invalidated the cached validation, so the reload must re-run it
  //    and replace the stale failure panel.
  overviewMode = "ok";
  await loadQuestsAndTipsOverview();
  assert.strictEqual(state.questsOverviewError, false, "recovered overview must clear the error state");
  assert.match(doc.els["qGraphBadge"].textContent, /Quests/, "badge refreshed with live counts");
  assert.doesNotMatch(doc.els["qGraphBadge"].textContent, /Validation: unavailable/);
  await waitFor(
    () => !/could not run/i.test(panel.textContent) && panel.style.display !== "block",
    3000, "stale validation panel to be replaced after recovery",
  );
  assert.doesNotMatch(
    panel.textContent,
    /could not run/i,
    "stale 'Validation could not run' must not survive a successful overview reload",
  );
  assert.notStrictEqual(panel.style.display, "block", "stale validation panel must not stay open");
});

finish();
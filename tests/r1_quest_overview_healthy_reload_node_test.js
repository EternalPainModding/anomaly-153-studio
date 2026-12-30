/* R1 bug hunt — quest overview: a healthy reload must not invalidate or
 * re-run a good cached validation (regression guard against over-eager
 * revalidation on every overview reload).
 *
 * Run: node tests/r1_quest_overview_healthy_reload_node_test.js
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
    this.textContent = "";
    this.innerHTML = "";
    this.disabled = false;
    this.value = "";
    this.title = "";
    this.options = [];
    this.children = [];
    this._listeners = {};
    this.classList = { add() {}, remove() {}, toggle() {}, contains: () => false };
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
global.window = {
  document: doc,
  placedStudioObjects: [],
  currentSpawns: [],
  studioBackendError: (body, status) =>
    `HTTP ${status}${body && body.error ? `: ${body.error}` : ""}`,
};

/* ---------------- real modules under test ---------------- */
const { state } = require("../frontend/modules/quest_graph_state.js");
const { loadQuestsAndTipsOverview } = require("../frontend/modules/quest_graph_overview.js");
const { validateCurrentStudioGraph } = require("../frontend/modules/quest_graph_validation.js");
window.validateCurrentStudioGraph = validateCurrentStudioGraph;

let validateCalls = 0;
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

global.fetch = async (url) => {
  if (url === "/api/quests/overview") {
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
    validateCalls += 1;
    return { ok: true, status: 200, json: async () => VALID_RESULT };
  }
  throw new Error(`unexpected fetch: ${url}`);
};

(async () => {
  state.currentGraph = { nodes: [{ id: "n1", node_kind: "task", title_en: "T" }], edges: [] };
  state._graphIdentity = { kind: "quest", graph_id: "custom" };
  state.activeSubTab = "story";
  state.questsOverviewError = false;
  state._validationSignature = "";
  state._validationPanelOpen = false;
  window.placedStudioObjects = [];
  window.currentSpawns = [];

  // Prime a good validation, then perform the first successful overview
  // reload with an unchanged graph.
  await validateCurrentStudioGraph();
  const signature = state._validationSignature;
  assert.notStrictEqual(signature, "", "prime a successful validation signature");
  assert.strictEqual(validateCalls, 1, "prime should validate once");

  await loadQuestsAndTipsOverview();
  assert.strictEqual(
    state._validationSignature, signature,
    "healthy reload must not invalidate a good validation",
  );
  assert.strictEqual(
    validateCalls, 1,
    "healthy reload must not revalidate an unchanged graph immediately",
  );

  // Give any debounced revalidation time to fire; there must be none.
  await new Promise((r) => setTimeout(r, 800));
  assert.strictEqual(
    state._validationSignature, signature,
    "healthy reload must not invalidate the signature after the debounce",
  );
  assert.strictEqual(
    validateCalls, 1,
    "healthy reload must not revalidate an unchanged graph",
  );
  assert.doesNotMatch(
    doc.els["qValidationPanel"].textContent,
    /could not run|unavailable/i,
    "healthy reload must not paint a validation failure",
  );

  console.log("ok - healthy reload keeps a good validation result (no revalidation)");
  console.log("\n1 passed, 0 failed");
  process.exit(0);
})().catch((err) => {
  console.error("FAIL -", err && err.stack ? err.stack : String(err));
  process.exit(1);
});
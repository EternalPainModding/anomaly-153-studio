/* R1 bug hunt — endless-v02-059-bughunt (quest overview recovery, revalidation).
 *
 * Companion to r1_quest_overview_error_recovery_node_test.js.  Fresh process so
 * the module's overview promise cache is empty.  Proves that after an overview
 * failure and a successful reload with a changed graph, the validation panel
 * shows the NEW validation result (not the old failure copy and not a stale OK).
 *
 * Run: node tests/r1_quest_overview_revalidation_node_test.js
 */
"use strict";
const assert = require("assert");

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

const { state } = require("../frontend/modules/quest_graph_state.js");
const { loadQuestsAndTipsOverview } = require("../frontend/modules/quest_graph_overview.js");
const { validateCurrentStudioGraph } = require("../frontend/modules/quest_graph_validation.js");
global.window.validateCurrentStudioGraph = validateCurrentStudioGraph;

let overviewMode = "ok";
let invalidGraph = false;
const baseResult = {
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
      json: async () => (invalidGraph
        ? { ...baseResult, error_count: 1, issues: [{ severity: "ERROR", code: "TEST_ERR", message_en: "fresh graph error after recovery" }] }
        : baseResult),
    };
  }
  throw new Error(`unexpected fetch: ${url}`);
};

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

check("recovery revalidates a changed graph and shows the fresh error", async () => {
  state.currentGraph = { nodes: [{ id: "n1", node_kind: "task", title_en: "T" }], edges: [] };
  state._graphIdentity = { kind: "quest", graph_id: "custom" };
  state.activeSubTab = "story";
  state.questsOverviewError = false;
  state._validationSignature = "";
  state._validationPanelOpen = false;
  window.placedStudioObjects = [];
  window.currentSpawns = [];
  invalidGraph = false;

  // Prime a successful validation, then a real overview blip.
  await validateCurrentStudioGraph();
  assert.strictEqual(state._validationSignature !== "", true);
  overviewMode = "fail";
  await loadQuestsAndTipsOverview();
  assert.match(doc.els["qValidationPanel"].textContent, /could not run/i);

  // Graph becomes invalid (a node is added, so the validation
  // signature changes) and the backend recovers: the reload must rerun
  // validation, not replay the old failure copy and not hide the new error.
  state.currentGraph = {
    nodes: [
      { id: "n1", node_kind: "task", title_en: "T" },
      { id: "n2", node_kind: "quest", title_en: "Broken", cond_0: "{+missing}" },
    ],
    edges: [],
  };
  invalidGraph = true;
  overviewMode = "ok";
  await loadQuestsAndTipsOverview();
  await waitFor(
    () => /fresh graph error after recovery/.test(doc.els["qValidationPanel"].innerHTML),
    3000, "fresh validation error after recovery");
  const panelHtml = doc.els["qValidationPanel"].innerHTML;
  assert.match(
    panelHtml,
    /fresh graph error after recovery/,
    "recovery must revalidate and surface the new graph error",
  );
  assert.doesNotMatch(panelHtml, /could not run/i);
});

finish();
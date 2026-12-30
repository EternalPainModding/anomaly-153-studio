/* Node test: R1 loadscreen-tips workflow validation (Tab 5 → Loadscreen Tips).
 *
 * Real workflow exercised under Node with the shared DOM/window fakes:
 *   - "+ New Loadscreen Tip" must generate a collision-free id (max numeric
 *     suffix + 1) after the highest id was deleted/renamed. The old code used
 *     the list length, so deleting ls_tip_3 made the button propose ls_tip_3
 *     again and overwrite it on save.
 *   - Saving a tip under an id owned by a DIFFERENT tip must be blocked before
 *     any request: the old code overwrote that tip in the XML/override and
 *     desynced the in-memory list (the edited object was not pushed, so the
 *     list kept the old text while the file had the new text).
 *   - Empty id / empty ENG+RUS must be blocked client-side with a clear
 *     message instead of a silent backend round trip.
 *   - A unique id (and an unchanged id) must still save and refresh the list
 *     without creating a duplicate entry.
 *
 * Run: node tests/r1_loadscreen_tips_validation_node_test.js
 * Exits non-zero on any failed assertion.
 */
"use strict";

const assert = require("assert");
const path = require("path");
const { pathToFileURL } = require("url");
const { createDocument, createWindow, createThreeStub } = require("./m23_dom_fakes.js");

const REPO = path.join(__dirname, "..");
const MOD = (name) => pathToFileURL(path.join(REPO, "frontend", "modules", name)).href;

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
      console.error(`FAIL - ${name}:`, err && err.stack ? err.stack : String(err));
    }
  });
}

const dom = createDocument();
const win = createWindow(dom);
globalThis.window = win;
globalThis.document = dom;
globalThis.THREE = createThreeStub();
globalThis.localStorage = {
  getItem: () => null,
  setItem: () => {},
  removeItem: () => {},
};
win.localStorage = globalThis.localStorage;

const QUEST_IDS = [
  "qSubTabStory", "qSubTabDialogs", "qSubTabTips", "bpViewport",
  "loadscreenTipsPanel", "loadscreenTipsGrid", "qCampaignBox", "qItemList",
  "btnNewDialog", "btnAddQuestNode", "btnAddConditionNode", "btnAddActionNode",
  "qInspectorTitle", "qInspectorBody", "bpNodesContainer", "qCampaignSelect",
  "qSearchInput", "btnResetGraph", "btnGraphResetCancel", "btnGraphResetConfirm",
  "qGraphResetModal", "btnNewLoadscreenTip",
];

async function setupQuestTab() {
  for (const id of QUEST_IDS) {
    const el = dom.createElement("div");
    el.id = id;
    dom.body.appendChild(el);
  }
  const { state } = await import(MOD("quest_graph_state.js"));
  state.activeSubTab = "story";
  state.selectedQuestNode = null;
  state.selectedTip = null;
  state.loadscreenTips = [];
  state.currentGraph = { nodes: [], edges: [], campaign: "" };
  const { wireQuestTabEvents } = await import(MOD("quest_graph_events.js"));
  wireQuestTabEvents();
  return { state };
}

const el = (id) => dom.getElementById(id);

function stubFetch(handler) {
  const calls = [];
  win.studioFetchJson = async (url, opts) => {
    calls.push({ url, body: JSON.parse(opts.body) });
    return handler ? handler(opts) : { ok: true };
  };
  return calls;
}

const tick = () => new Promise((r) => setTimeout(r, 0));

check("nextLoadscreenTipId uses the max numeric suffix (not the list length)", async () => {
  const { nextLoadscreenTipId } = await import(MOD("quest_graph_inspector_tips.js"));
  assert.strictEqual(nextLoadscreenTipId([]), 1);
  assert.strictEqual(nextLoadscreenTipId(undefined), 1);
  assert.strictEqual(nextLoadscreenTipId([{ id: "ls_tip_1" }, { id: "ls_tip_3" }]), 4,
    "deleted/renamed ls_tip_2 must not make the next id reuse 3");
  assert.strictEqual(nextLoadscreenTipId([{ id: "ls_tip_12" }, { id: "ls_tip_x" }, { id: "other" }]), 13);
  assert.strictEqual(nextLoadscreenTipId([{ id: "ls_tip_007" }]), 8);
});

check("New Loadscreen Tip after deleting the highest id generates a collision-free id", async () => {
  const { state } = await setupQuestTab();
  state.loadscreenTips = [{ id: "ls_tip_1", eng: "One" }, { id: "ls_tip_3", eng: "Three" }];
  el("btnNewLoadscreenTip").click();
  assert.strictEqual(el("lsTipId").value, "ls_tip_4",
    "New Tip must propose max+1 (4), not the old count-based 3");
});

check("saving under an id owned by a different tip is blocked before any request", async () => {
  const { state } = await setupQuestTab();
  const keep = { id: "ls_tip_9", eng: "Old English", rus: "Stary" };
  const other = { id: "ls_tip_10", eng: "Other", rus: "Drugoi" };
  state.loadscreenTips = [keep, other];
  const { inspectLoadscreenTip } = await import(MOD("quest_graph_inspector_tips.js"));
  inspectLoadscreenTip(keep);

  el("lsTipId").value = "ls_tip_10";
  el("lsTipEng").value = "New English";
  el("lsTipRus").value = "Novyj";
  const calls = stubFetch();
  el("btnSaveLsTip").click();
  await tick();

  assert.strictEqual(calls.length, 0, "duplicate id must not POST /api/save_loadscreen_tip");
  assert.ok(el("lsSaveStatus").textContent.includes("already used"),
    `duplicate-id error missing, got: ${el("lsSaveStatus").textContent}`);
  assert.strictEqual(keep.id, "ls_tip_9", "tip must not be mutated before a successful save");
  assert.strictEqual(other.eng, "Other", "the other tip must not be overwritten");
});

check("empty id or empty ENG/RUS text is blocked with a clear message", async () => {
  const { state } = await setupQuestTab();
  const tip = { id: "ls_tip_9", eng: "Old English", rus: "Stary" };
  state.loadscreenTips = [tip];
  const { inspectLoadscreenTip } = await import(MOD("quest_graph_inspector_tips.js"));
  inspectLoadscreenTip(tip);
  const calls = stubFetch();

  el("lsTipId").value = "";
  el("lsTipEng").value = "Some English";
  el("lsTipRus").value = "Some Russian";
  el("btnSaveLsTip").click();
  await tick();
  assert.strictEqual(calls.length, 0, "empty id must not POST");
  assert.ok(el("lsSaveStatus").textContent.includes("must not be empty"));

  el("lsTipId").value = "ls_tip_9";
  el("lsTipEng").value = "   ";
  el("lsTipRus").value = "";
  el("btnSaveLsTip").click();
  await tick();
  assert.strictEqual(calls.length, 0, "empty ENG+RUS must not POST");
  assert.ok(el("lsSaveStatus").textContent.includes("must not be empty"));
});

check("a unique id still saves, updates the tip and keeps exactly one list entry", async () => {
  const { state } = await setupQuestTab();
  const tip = { id: "ls_tip_9", eng: "Old English", rus: "Stary" };
  state.loadscreenTips = [tip];
  const { inspectLoadscreenTip } = await import(MOD("quest_graph_inspector_tips.js"));
  inspectLoadscreenTip(tip);

  el("lsTipId").value = "ls_tip_11";
  el("lsTipEng").value = "New English";
  el("lsTipRus").value = "Novyj";
  const calls = stubFetch();
  el("btnSaveLsTip").click();
  await tick();

  assert.strictEqual(calls.length, 1, "unique id must POST once");
  assert.deepStrictEqual(calls[0], {
    url: "/api/save_loadscreen_tip",
    body: {
      id: "ls_tip_11",
      eng: "New English",
      rus: "Novyj",
      previousId: "ls_tip_9",
    },
  });
  assert.strictEqual(tip.id, "ls_tip_11");
  assert.strictEqual(state.loadscreenTips.filter((t) => t.id === "ls_tip_11").length, 1,
    "saving must not duplicate the list entry");
  assert.ok(el("lsSaveStatus").textContent.includes("Saved directly"),
    "success status missing");
});

check("saving with the unchanged id is allowed (no false duplicate)", async () => {
  const { state } = await setupQuestTab();
  const tip = { id: "ls_tip_9", eng: "Old English", rus: "Stary" };
  state.loadscreenTips = [tip];
  const { inspectLoadscreenTip } = await import(MOD("quest_graph_inspector_tips.js"));
  inspectLoadscreenTip(tip);

  el("lsTipId").value = "ls_tip_9";
  el("lsTipEng").value = "Edited English";
  el("lsTipRus").value = "Stary";
  const calls = stubFetch();
  el("btnSaveLsTip").click();
  await tick();

  assert.strictEqual(calls.length, 1, "unchanged id must POST (current tip is not a conflict)");
  assert.strictEqual(tip.eng, "Edited English");
  assert.ok(el("lsSaveStatus").textContent.includes("Saved directly"));
});

check("save button is re-enabled after a failed request", async () => {
  const { state } = await setupQuestTab();
  const tip = { id: "ls_tip_9", eng: "Old English", rus: "Stary" };
  state.loadscreenTips = [tip];
  const { inspectLoadscreenTip } = await import(MOD("quest_graph_inspector_tips.js"));
  inspectLoadscreenTip(tip);
  el("lsTipId").value = "ls_tip_12";
  el("lsTipEng").value = "New English";
  el("lsTipRus").value = "Novyj";
  stubFetch(() => { throw new Error("network down"); });
  el("btnSaveLsTip").click();
  await tick();
  assert.strictEqual(el("btnSaveLsTip").disabled, false, "button must be re-enabled after failure");
  assert.ok(el("lsSaveStatus").textContent.includes("Tip NOT saved"));
});

chain.then(() => {
  console.log(`\n${passed} passed, ${failed} failed`);
  if (failed === 0) console.log("LOADSCREEN_TIPS_VALIDATION_NODE_TESTS_PASS");
  else console.error("LOADSCREEN_TIPS_VALIDATION_NODE_TESTS_FAILED");
  process.exit(failed === 0 ? 0 : 1);
});
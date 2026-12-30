/* Node test: EXECUTED behaviour for the Quest sub-tab wiring and the
 * camera-bookmark bridge.
 *
 * The previous version of this file only regex-matched source text: 52 lines,
 * 4 checks, 3 of them plain `includes` over module source and 1 an export-type
 * check, so it passed while the sub-tab reset and the bookmark bridge could
 * be broken in behaviour.  This version loads the real ES modules under Node
 * with the shared DOM/THREE fakes and executes them:
 *
 *   - clicking Story / Dialogs / Tips through the real wireQuestTabEvents()
 *     and resetQuestInspectorForSubTab(), asserting the inspector title/body,
 *     panel visibility, button visibility, quest-list clearing and the
 *     .bp-node deselection + inline-style reset;
 *   - the tips sub-tab clearing the quest list and re-rendering the real
 *     loadscreen-tip grid from state;
 *   - inspectLoadscreenTip() selecting the tip, rendering its real editor and
 *     having the Save button post the edited tip through window.studioFetchJson;
 *   - the inspector shell re-exporting the focused M3b modules as the SAME
 *     function objects (identity, not source text);
 *   - ensureMapCameraBookmarks() creating/caching the real manager, loading a
 *     seeded bookmark from localStorage, rendering the bookmark menu, and
 *     preferring a global factory override with the live storage/getters.
 *
 * Run: node tests/m23_quest_subtab_node_test.js
 * Exits non-zero on any failed assertion.
 */
"use strict";

const assert = require("assert");
const path = require("path");
const { pathToFileURL } = require("url");
const { createDocument, createWindow, createThreeStub } = require("./m23_dom_fakes.js");

const REPO = path.join(__dirname, "..");
const MOD = (name) => pathToFileURL(path.join(REPO, "frontend", "modules", name)).href;

// Sequential async-safe runner: the PASS line is printed only when every
// check passed, so a failing run can never masquerade as green.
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

function memoryStorage(initial = {}) {
  const data = new Map(Object.entries(initial));
  return {
    getItem: (k) => (data.has(k) ? data.get(k) : null),
    setItem: (k, v) => { data.set(k, String(v)); },
    removeItem: (k) => { data.delete(k); },
  };
}
globalThis.localStorage = memoryStorage();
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
  // A selected blueprint node and a stale tip to prove the reset clears them.
  const node = dom.createElement("div");
  node.className = "bp-node selected";
  node.style.zIndex = "1";
  node.style.borderColor = "rgb(1, 1, 1)";
  node.style.boxShadow = "0 0 0 red";
  dom.getElementById("bpNodesContainer").appendChild(node);

  const { state } = await import(MOD("quest_graph_state.js"));
  state.activeSubTab = "story";
  state.selectedQuestNode = null;
  state.selectedTip = { id: "stale_tip" };
  state.loadscreenTips = [];
  state.currentGraph = { nodes: [], edges: [], campaign: "" };

  const { wireQuestTabEvents } = await import(MOD("quest_graph_events.js"));
  wireQuestTabEvents();
  return { state, node };
}

function el(id) { return dom.getElementById(id); }

// ---------------------------------------------------------------------------
// Behavioural checks
// ---------------------------------------------------------------------------
check("dialogs sub-tab click resets the inspector, clears both selections and deselects the canvas node", async () => {
  const { state, node } = await setupQuestTab();
  // Seed a stale selection so the reset's state cleanup is observable,
  // not just the DOM class/style cleanup.
  state.selectedQuestNode = { id: "stale_quest_node" };
  el("qSubTabDialogs").click();

  assert.strictEqual(state.activeSubTab, "dialogs");
  assert.strictEqual(el("qInspectorTitle").textContent, "Dialog Phrase Inspector");
  assert.ok(el("qInspectorBody").innerHTML.includes("Select a dialog on the left"),
    "dialog idle copy missing");
  assert.ok(el("qInspectorBody").innerHTML.includes("phrase node"),
    "dialog idle copy missing phrase-node guidance");
  assert.strictEqual(state.selectedTip, null, "stale tip must be cleared by the reset");
  assert.strictEqual(state.selectedQuestNode, null,
    "stale quest node must be cleared by the reset");

  // Graph stays visible for dialogs; the tips panel and campaign box stay hidden.
  assert.strictEqual(el("bpViewport").style.display, "block");
  assert.strictEqual(el("loadscreenTipsPanel").style.display, "none");
  assert.strictEqual(el("qCampaignBox").style.display, "none");

  // Dialog-only controls.
  assert.strictEqual(el("btnNewDialog").style.display, "inline-block");
  for (const id of ["btnAddQuestNode", "btnAddConditionNode", "btnAddActionNode"]) {
    assert.strictEqual(el(id).style.display, "none", `${id} must hide in dialogs`);
  }

  // The selected blueprint node is deselected and its inline styles reset.
  assert.strictEqual(node.classList.contains("selected"), false,
    "selected .bp-node class must be removed");
  assert.strictEqual(node.style.zIndex, "10");
  assert.strictEqual(node.style.borderColor, "#303438");
  assert.strictEqual(node.style.boxShadow, "0 4px 12px rgba(0,0,0,0.45)");

  // Sub-tab highlight and the re-rendered dialogs list.
  assert.ok(el("qSubTabDialogs").classList.contains("primary"));
  assert.ok(!el("qSubTabStory").classList.contains("primary"));
  assert.ok(el("qItemList").innerHTML.includes("No dialogs found"),
    "dialogs sidebar must re-render");
});

check("tips sub-tab click swaps the inspector copy, hides the graph, shows the tips panel and replaces the quest list with the tips list", async () => {
  const { state } = await setupQuestTab();
  state.loadscreenTips = [{ id: "ls_tip_7", eng: "Tip English", rus: "Tip Russian" }];
  el("qSubTabTips").click();

  assert.strictEqual(state.activeSubTab, "tips");
  assert.strictEqual(el("qInspectorTitle").textContent, "Loadscreen Tip Inspector");
  assert.ok(el("qInspectorBody").innerHTML.includes("ui_st_loadscreen.xml"),
    "tips idle copy missing");
  assert.strictEqual(el("bpViewport").style.display, "none",
    "blueprint viewport must hide in tips mode");
  assert.strictEqual(el("loadscreenTipsPanel").style.display, "block");
  assert.strictEqual(el("qCampaignBox").style.display, "none");
  assert.ok(el("qItemList").innerHTML.includes('data-tid="ls_tip_7"'),
    "tips mode must replace the quest/dialog list with the tips list");
  assert.ok(el("qItemList").innerHTML.includes("Tip English"));
  assert.strictEqual(el("btnNewDialog").style.display, "none");
  for (const id of ["btnAddQuestNode", "btnAddConditionNode", "btnAddActionNode"]) {
    assert.strictEqual(el(id).style.display, "none", `${id} must hide in tips`);
  }
  assert.ok(el("qSubTabTips").classList.contains("primary"));
  assert.ok(!el("qSubTabDialogs").classList.contains("primary"));

  // The real tips grid re-rendered from state.
  assert.ok(el("loadscreenTipsGrid").innerHTML.includes("ls_tip_7"),
    "tips grid must render the seeded tip");
  assert.ok(el("loadscreenTipsGrid").innerHTML.includes("Tip English"));
});

check("story sub-tab click restores the default inspector copy, shows the campaign box and node controls", async () => {
  const { state } = await setupQuestTab();
  el("qSubTabStory").click();

  assert.strictEqual(state.activeSubTab, "story");
  assert.strictEqual(el("qInspectorTitle").textContent,
    "Quest, Logic & String Inspector");
  assert.ok(el("qInspectorBody").innerHTML.includes("Select a storyline/quest"),
    "story idle copy missing");
  assert.strictEqual(el("bpViewport").style.display, "block");
  assert.strictEqual(el("loadscreenTipsPanel").style.display, "none");
  assert.strictEqual(el("qCampaignBox").style.display, "block");
  assert.strictEqual(el("btnNewDialog").style.display, "none");
  for (const id of ["btnAddQuestNode", "btnAddConditionNode", "btnAddActionNode"]) {
    assert.strictEqual(el(id).style.display, "inline-block", `${id} must show in story`);
  }
  assert.ok(el("qSubTabStory").classList.contains("primary"));
  assert.ok(!el("qSubTabTips").classList.contains("primary"));
});

check("inspector shell re-exports the focused M3b modules as identical function objects", async () => {
  const shell = await import(MOD("quest_graph_inspector.js"));
  const tips = await import(MOD("quest_graph_inspector_tips.js"));
  const quest = await import(MOD("quest_graph_inspector_quest.js"));
  const kind = await import(MOD("quest_graph_inspector_kind.js"));

  assert.strictEqual(shell.resetQuestInspectorForSubTab, tips.resetQuestInspectorForSubTab);
  assert.strictEqual(shell.inspectLoadscreenTip, tips.inspectLoadscreenTip);
  assert.strictEqual(shell.renderLoadscreenTipsList, tips.renderLoadscreenTipsList);
  assert.strictEqual(shell.selectBlueprintNode, quest.selectBlueprintNode);
  assert.strictEqual(shell.renderKindNodeInspector, kind.renderKindNodeInspector);
  for (const fn of [
    shell.resetQuestInspectorForSubTab, shell.inspectLoadscreenTip,
    shell.renderLoadscreenTipsList, shell.selectBlueprintNode,
    shell.renderKindNodeInspector,
  ]) {
    assert.strictEqual(typeof fn, "function");
  }
});

check("inspectLoadscreenTip selects the tip, renders the real editor and Save posts the edited tip", async () => {
  const { state } = await setupQuestTab();
  const shell = await import(MOD("quest_graph_inspector.js"));
  const tip = { id: "ls_tip_9", eng: "Old English", rus: "Stary" };
  state.loadscreenTips = [tip];

  shell.inspectLoadscreenTip(tip);
  assert.strictEqual(state.selectedTip, tip, "selectedTip must be the inspected tip");
  const body = el("qInspectorBody").innerHTML;
  for (const id of ['id="lsTipId"', 'id="lsTipEng"', 'id="lsTipRus"']) {
    assert.ok(body.includes(id), `editor field ${id} missing`);
  }
  assert.ok(body.includes("Save Loadscreen Tip"));

  el("lsTipId").value = "ls_tip_10";
  el("lsTipEng").value = "New English";
  el("lsTipRus").value = "Novyj";
  let posted = null;
  win.studioFetchJson = async (url, opts) => {
    posted = { url, body: JSON.parse(opts.body) };
    return { ok: true };
  };

  el("btnSaveLsTip").click();
  await new Promise((r) => setTimeout(r, 0));

  assert.deepStrictEqual(posted, {
    url: "/api/save_loadscreen_tip",
    body: {
      id: "ls_tip_10",
      eng: "New English",
      rus: "Novyj",
      previousId: "ls_tip_9",
    },
  });
  assert.strictEqual(tip.id, "ls_tip_10");
  assert.strictEqual(tip.eng, "New English");
  assert.strictEqual(tip.rus, "Novyj");
  assert.ok(el("lsSaveStatus").textContent.includes("Saved directly"),
    "save success status missing");
});

check("ensureMapCameraBookmarks creates/caches the real manager, loads localStorage and renders the menu", async () => {
  const ui = await import(MOD("map_viewport_ui.js"));
  const iv = await import(MOD("input_validation.js"));
  const storage = memoryStorage();
  iv.cameraBookmarkSave(storage, [
    { name: "Home", pos: [1, 2, 3], target: [4, 5, 6] },
  ]);
  globalThis.localStorage = storage;
  win.localStorage = storage;
  win.mapCamera = { position: { x: 1, y: 2, z: 3, set() {} } };
  win.mapControls = { target: { x: 0, y: 0, z: 0, set() {} }, update() {} };
  delete win.studioCameraBookmarks;

  const inst = ui.ensureMapCameraBookmarks();
  assert.strictEqual(inst, win.studioCameraBookmarks,
    "instance must be cached on window.studioCameraBookmarks");
  assert.deepStrictEqual(inst.getBookmarks().map((b) => b.name), ["Home"],
    "manager must load the seeded bookmark from storage");
  assert.strictEqual(ui.ensureMapCameraBookmarks(), inst,
    "second call must return the cached instance without reloading");

  const list = dom.createElement("div");
  list.id = "cameraBookmarksList";
  dom.body.appendChild(list);
  const status = dom.createElement("div");
  status.id = "cameraBookmarksStatus";
  dom.body.appendChild(status);
  ui.refreshCameraBookmarksMenu();

  assert.strictEqual(list.children.length, 1, "menu must render one bookmark row");
  assert.ok(list.children[0].innerHTML.includes("Home"), "row must show the bookmark name");
  assert.strictEqual(list.children[0].children[0].textContent, "Apply");
  assert.strictEqual(list.children[0].children[1].textContent, "Del");
  assert.ok(status.textContent.includes("1 bookmark"),
    "menu status must report the bookmark count");
});

check("ensureMapCameraBookmarks prefers a global factory override with live storage/getters and caches it", async () => {
  const ui = await import(MOD("map_viewport_ui.js"));
  const cb = await import(MOD("camera_bookmarks.js"));
  const iv = await import(MOD("input_validation.js"));
  const storage = memoryStorage();
  iv.cameraBookmarkSave(storage, [
    { name: "Override", pos: [7, 8, 9], target: [1, 2, 3] },
  ]);
  globalThis.localStorage = storage;
  win.localStorage = storage;
  win.mapCamera = { position: { x: 7, y: 8, z: 9, set() {} } };
  win.mapControls = { target: { x: 1, y: 2, z: 3, set() {} }, update() {} };
  delete win.studioCameraBookmarks;

  const realFactory = cb.createStudioCameraBookmarks;
  const seen = [];
  win.createStudioCameraBookmarks = (opts) => { seen.push(opts); return realFactory(opts); };

  const inst = ui.ensureMapCameraBookmarks();
  assert.strictEqual(seen.length, 1, "global factory must be used exactly once");
  assert.strictEqual(seen[0].storage, storage, "storage must be passed through");
  assert.strictEqual(seen[0].getCamera(), win.mapCamera, "getCamera must be live");
  assert.strictEqual(seen[0].getControls(), win.mapControls, "getControls must be live");
  assert.strictEqual(typeof seen[0].getElements, "function");
  assert.strictEqual(typeof seen[0].toast, "function");
  assert.strictEqual(inst, win.studioCameraBookmarks);
  assert.deepStrictEqual(inst.getBookmarks().map((b) => b.name), ["Override"],
    "overridden factory must still behave like the real manager");
  assert.strictEqual(ui.ensureMapCameraBookmarks(), inst,
    "override instance must be cached");
  assert.strictEqual(seen.length, 1, "cached instance must not rebuild the factory");

  // Restore the real factory/cache so later checks start clean.
  win.createStudioCameraBookmarks = realFactory;
  delete win.studioCameraBookmarks;
});

check("Export Selected Quest with no selection refuses instead of exporting nodes[0]", async () => {
  const { state } = await setupQuestTab();
  state.selectedQuestNode = null;
  state.currentGraph = { nodes: [{ id: "node_a" }, { id: "node_b" }], edges: [], campaign: "" };
  let calls = 0;
  const origFetch = globalThis.fetch;
  globalThis.fetch = async (...args) => { calls += 1; return origFetch(...args); };
  let toast = "";
  const origToast = win.showStudioToast;
  win.showStudioToast = (msg) => { toast = String(msg); };
  let result;
  try {
    result = await win.exportSingleQuestMo2Zip();
  } finally {
    globalThis.fetch = origFetch;
    win.showStudioToast = origToast;
  }
  assert.strictEqual(result, null, "no-selection export must return null");
  assert.strictEqual(calls, 0, "no export request without a selection");
  assert.ok(/Please select a quest node first/i.test(toast), `toast: ${toast}`);
});

check("Export Selected Quest with a selection opens the panel for that node (not nodes[0])", async () => {
  const { state } = await setupQuestTab();
  const node = { id: "selected_quest", title_en: "Selected" };
  state.selectedQuestNode = node;
  state.currentGraph = { nodes: [{ id: "other_first" }, node], edges: [], campaign: "" };
  let opened = null;
  win.openSingleQuestExportPanel = (opts) => { opened = opts; return true; };
  win.location = { search: "" };
  let calls = 0;
  const origFetch = globalThis.fetch;
  globalThis.fetch = async (...args) => { calls += 1; return origFetch(...args); };
  let result;
  try {
    result = await win.exportSingleQuestMo2Zip();
  } finally {
    globalThis.fetch = origFetch;
  }
  assert.ok(result && result.panel, "selected export should open the panel");
  assert.ok(opened, "panel opener must be called");
  assert.strictEqual(opened.questId, "selected_quest",
    "must export the selected node, not the first graph node");
  assert.strictEqual(calls, 0, "panel path makes no direct export request");
});

chain.then(() => {
  console.log(`\n${passed} passed, ${failed} failed`);
  if (failed === 0) console.log("QUEST_SUBTAB_NODE_TESTS_PASS");
  else console.error("QUEST_SUBTAB_NODE_TESTS_FAILED");
  process.exit(failed === 0 ? 0 : 1);
});
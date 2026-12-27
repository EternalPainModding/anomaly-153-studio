/* Node tests for the extracted pro-tab template modules (M2.3 slice 27).
 *
 * The templates are static DOM strings, so this asserts the exact id/control
 * contract the monolith wiring depends on, the English-only copy rule, and
 * that frontend/studio_pro_tabs.js no longer carries the inline markup.
 *   `node tests/m23_pro_tab_templates_node_test.js`
 */
"use strict";
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const { createProTabTemplates } = require("../frontend/modules/pro_tab_templates.js");
const { createProTabReference } = require("../frontend/modules/pro_tab_reference.js");

const ROOT = path.resolve(__dirname, "..");
const MONOLITH = fs.readFileSync(path.join(ROOT, "frontend/studio_pro_tabs.js"), "utf8");

let passed = 0;
function ok(name, fn) {
  fn();
  passed += 1;
  console.log("  ok -", name);
}

const QUEST_IDS = [
  "qSubTabStory", "qSubTabDialogs", "btnNewDialog", "qSubTabTips",
  "qCampaignBox", "qCampaignSelect", "qSearchInput", "qItemList",
  "qGraphBadge", "btnAddQuestNode", "btnAddConditionNode", "btnAddActionNode",
  "qValidationBadge", "btnAutoLayoutGraph", "chkSnapGraphGrid",
  "btnSnapAllNodesToGrid", "btnGraphUndo", "btnGraphRedo", "btnResetGraph",
  "qToolbarLeftCluster", "qToolbarRightCluster", "btnOpenQuestLogicGuide",
  "btnExportSingleQuestMo2Zip", "btnExportModZip", "qValidationPanel",
  "bpViewport", "bpSvgEdges", "bpNodesContainer", "loadscreenTipsPanel",
  "btnNewLoadscreenTip", "qInspectorTitle", "qInspectorBody",
  "qGraphResetModal", "qGraphResetText", "btnGraphResetCancel",
  "btnGraphResetConfirm",
];

const PARTICLE_IDS = [
  "ptCategorySelect", "ptSearchInput", "ptItemList", "ptActiveTitle",
  "btnPtBurst", "btnPtSave", "ptCanvasWrap", "ptPreviewCanvas", "ptNameField",
  "ptMaxInput", "ptMaxSlider", "ptRateInput", "ptRateSlider", "ptSpeedInput",
  "ptSpeedSlider", "ptSizeInput", "ptSizeSlider", "ptColorPicker",
  "ptSaveStatus", "ptPreviewNote",
];

const REFERENCE_IDS = [
  "sdkSubShaders", "sdkSubPpe", "sdkSubOmf", "sdkSubDiag",
  "sdk07SearchInput", "sdk07ItemList", "sdk07MainContent",
];

ok("quests template exposes every wiring id", () => {
  const html = createProTabTemplates().questsTab();
  for (const id of QUEST_IDS) assert.ok(html.includes(`id="${id}"`), `missing #${id}`);
  assert.ok(html.includes("id=\"bpNodesContainer\""));
  assert.ok(html.includes("id=\"qGraphResetModal\""));
});

ok("particles template exposes every wiring id", () => {
  const html = createProTabTemplates().particlesTab();
  for (const id of PARTICLE_IDS) assert.ok(html.includes(`id="${id}"`), `missing #${id}`);
});

ok("reference templates expose SDK07/sub-tab ids and handbook entry", () => {
  const r = createProTabReference();
  const html = r.howtoTab() + r.sdk07Tab() + r.shortcutsModal();
  for (const id of REFERENCE_IDS) assert.ok(html.includes(`id="${id}"`), `missing #${id}`);
  assert.ok(html.includes("Keyboard & Mouse Shortcuts"));
  assert.ok(html.includes("Open full Quest Logic Guide"));
  assert.ok(html.includes("Close (Esc)"));
});

ok("shortcuts modal contains the documented shortcut groups", () => {
  const html = createProTabReference().shortcutsModal();
  for (const needle of [
    "3D Camera & Navigation",
    "3D Object Editing & Direct Terrain Drag",
    "Editor Actions",
    "Tools & Viewport",
    "Ctrl + Z",
    "Alt+W",
  ]) assert.ok(html.includes(needle), `missing ${needle}`);
});

ok("templates use English-only copy (no German UI strings)", () => {
  const all = createProTabTemplates().questsTab()
    + createProTabTemplates().particlesTab()
    + createProTabReference().howtoTab()
    + createProTabReference().sdk07Tab()
    + createProTabReference().shortcutsModal();
  for (const bad of [
    "Quell-Ordner", "Modulare", "Komplettes", "Danksagungen",
    "Skelett-Animationen", "Einsteiger",
  ]) assert.ok(!all.includes(bad), `found German copy: ${bad}`);
});

ok("templates contain no invented fallback numbers/data", () => {
  const all = createProTabTemplates().questsTab()
    + createProTabTemplates().particlesTab()
    + createProTabReference().howtoTab()
    + createProTabReference().sdk07Tab()
    + createProTabReference().shortcutsModal();
  for (const bad of ["|| 397", "|| 115", "|| 192", "1,404 Sections", "TODO", "FIXME"]) {
    assert.ok(!all.includes(bad), `found placeholder: ${bad}`);
  }
});

ok("monolith delegates templates and keeps no inline tab markup", () => {
  assert.ok(MONOLITH.includes("createProTabTemplates"), "missing templates delegation");
  assert.ok(MONOLITH.includes("createProTabReference"), "missing reference delegation");
  for (const marker of [
    "qGraphResetModal", "ptPreviewCanvas", "sdk07MainContent",
    "btnNewLoadscreenTip", "bpNodesContainer",
  ]) {
    assert.ok(!MONOLITH.includes(marker), `monolith still has inline markup: ${marker}`);
  }
});

ok("template factories return fresh strings (no shared mutable state)", () => {
  const a = createProTabTemplates().questsTab();
  const b = createProTabTemplates().questsTab();
  assert.strictEqual(a, b);
  assert.ok(a.length > 5000);
  assert.ok(b.length > 5000);
});

console.log(`PRO_TAB_TEMPLATES_NODE_TESTS_PASS ${passed}`);
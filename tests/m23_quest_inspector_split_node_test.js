/* Quest inspector M3b split: shell facade exports + window shim. */
"use strict";
const assert = require("assert");
const path = require("path");
const { pathToFileURL } = require("url");

const MODULES = path.join(__dirname, "..", "frontend", "modules");
const load = (name) => import(pathToFileURL(path.join(MODULES, name)).href);

(async () => {
  globalThis.window = globalThis;

  const shell = await load("quest_graph_inspector.js");
  for (const name of [
    "renderKindNodeInspector",
    "selectBlueprintNode",
    "renderLoadscreenTipsList",
    "inspectLoadscreenTip",
    "resetQuestInspectorForSubTab",
  ]) {
    assert.strictEqual(typeof shell[name], "function", `shell export ${name}`);
  }

  const tips = await load("quest_graph_inspector_tips.js");
  assert.strictEqual(
    shell.resetQuestInspectorForSubTab,
    tips.resetQuestInspectorForSubTab,
  );
  assert.strictEqual(typeof window.resetQuestInspectorForSubTab, "function");
  assert.strictEqual(
    window.resetQuestInspectorForSubTab,
    tips.resetQuestInspectorForSubTab,
  );

  const kind = await load("quest_graph_inspector_kind.js");
  assert.strictEqual(typeof kind.renderKindNodeInspector, "function");
  assert.strictEqual(shell.renderKindNodeInspector, kind.renderKindNodeInspector);

  const quest = await load("quest_graph_inspector_quest.js");
  assert.strictEqual(typeof quest.selectBlueprintNode, "function");
  assert.strictEqual(shell.selectBlueprintNode, quest.selectBlueprintNode);

  const helpers = await load("quest_graph_inspector_helpers.js");
  assert.strictEqual(typeof helpers.escapeHtml, "function");
  assert.strictEqual(typeof helpers.readRewardGoodwillField, "function");

  console.log("QUEST_INSPECTOR_SPLIT_NODE_TESTS_PASS");
})().catch((err) => {
  console.error(err && err.stack ? err.stack : err);
  process.exit(1);
});
/* Quest inspector M3b split: thin shell + focused builder/dialog modules. */
"use strict";
const assert = require("assert");
const path = require("path");
const { pathToFileURL } = require("url");

const MODULES = path.join(__dirname, "..", "frontend", "modules");
const load = (name) => import(pathToFileURL(path.join(MODULES, name)).href);
const read = (name) => require("fs").readFileSync(path.join(MODULES, name), "utf8");

(async () => {
  globalThis.window = globalThis;

  const shell = await load("quest_graph_inspector_quest.js");
  assert.strictEqual(typeof shell.selectBlueprintNode, "function", "shell selectBlueprintNode export");

  // The shell must be a thin dispatcher, not the old 697-line monolith.
  const shellSrc = read("quest_graph_inspector_quest.js");
  const shellLines = shellSrc.split("\n").length;
  assert.ok(shellLines < 200, `shell is thin (${shellLines} lines)`);
  for (const monolithMarker of [
    "Dialog Phrase Inspector",
    "Quest / Campaign Node Inspector",
    "Save Quest & Strings",
    "function rebuildXrayExpressionsFromGuided",
    "function applyQuestTemplateById",
  ]) {
    assert.ok(!shellSrc.includes(monolithMarker), `shell must not inline: ${monolithMarker}`);
  }
  for (const delegation of [
    "renderDialogPhraseInspector(n)",
    "bindDialogPhraseInspectorEvents(n)",
    "buildQuestBuilderInspector(n, presets)",
    "rebuildXrayExpressionsFromGuided(n)",
    "bindQuestBuilderInspectorEvents(n, presets",
  ]) {
    assert.ok(shellSrc.includes(delegation), `shell delegates: ${delegation}`);
  }

  const dialog = await load("quest_graph_inspector_dialog.js");
  assert.strictEqual(typeof dialog.renderDialogPhraseInspector, "function");
  assert.strictEqual(typeof dialog.bindDialogPhraseInspectorEvents, "function");
  assert.ok(read("quest_graph_inspector_dialog.js").includes("/api/quests/dialog/save"));

  const form = await load("quest_graph_inspector_builder_form.js");
  assert.strictEqual(typeof form.buildQuestBuilderInspector, "function");
  assert.strictEqual(typeof form.rebuildXrayExpressionsFromGuided, "function");
  assert.strictEqual(typeof form.applyQuestTemplateById, "function");
  const formSrc = read("quest_graph_inspector_builder_form.js");
  for (const needle of ["allBoundSpawns", "boundSpawnExtra", "Showing first 400 of", "${boundSpawnNote}"]) {
    assert.ok(formSrc.includes(needle), `form owns cap logic: ${needle}`);
  }

  const events = await load("quest_graph_inspector_builder_events.js");
  assert.strictEqual(typeof events.bindQuestBuilderInspectorEvents, "function");
  assert.ok(read("quest_graph_inspector_builder_events.js").includes("/api/quests/save_node"));

  console.log("QUEST_INSPECTOR_QUEST_SPLIT_NODE_TESTS_PASS");
})().catch((err) => {
  console.error(err && err.stack ? err.stack : err);
  process.exit(1);
});
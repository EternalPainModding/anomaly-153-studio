/* Quest sub-tab + camera bookmark helpers (Wave 3). */
"use strict";
const assert = require("assert");
const fs = require("fs");
const path = require("path");

const ROOT = path.resolve(__dirname, "..");
const evSrc = fs.readFileSync(path.join(ROOT, "frontend/modules/quest_graph_events.js"), "utf8");
const inspSrc = [
  fs.readFileSync(path.join(ROOT, "frontend/modules/quest_graph_inspector.js"), "utf8"),
  fs.readFileSync(path.join(ROOT, "frontend/modules/quest_graph_inspector_tips.js"), "utf8"),
].join("\n");
const uiSrc = fs.readFileSync(path.join(ROOT, "frontend/modules/map_viewport_ui.js"), "utf8");

let passed = 0;
let failed = 0;
function check(name, fn) {
  try {
    fn();
    passed += 1;
    console.log(`ok - ${name}`);
  } catch (err) {
    failed += 1;
    console.error(`FAIL - ${name}: ${err && err.stack ? err.stack : String(err)}`);
  }
}

check("setSubMode resets quest inspector context", () => {
  assert.ok(evSrc.includes("resetQuestInspectorForSubTab(mode)"));
});

check("inspector exposes dialog-specific idle copy", () => {
  assert.ok(inspSrc.includes("Dialog Phrase Inspector"));
  assert.ok(inspSrc.includes("Loadscreen Tip Inspector"));
});

check("inspector shell re-exports the focused M3b modules", () => {
  assert.ok(inspSrc.includes('from "./quest_graph_inspector_quest.js"'));
  assert.ok(inspSrc.includes('from "./quest_graph_inspector_kind.js"'));
  assert.ok(inspSrc.includes('from "./quest_graph_inspector_tips.js"'));
});

check("map toolbar exposes ensureMapCameraBookmarks", () => {
  assert.ok(uiSrc.includes("export function ensureMapCameraBookmarks"));
  const { createStudioCameraBookmarks } = require("../frontend/modules/camera_bookmarks.js");
  assert.strictEqual(typeof createStudioCameraBookmarks, "function");
});

if (failed === 0) {
  console.log(`QUEST_SUBTAB_NODE_TESTS_PASS ${passed}`);
} else {
  process.exit(1);
}
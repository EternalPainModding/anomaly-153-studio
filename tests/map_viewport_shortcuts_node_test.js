/* Global ? / H shortcuts: all tabs, skip editable targets. */
"use strict";

const assert = require("assert");
const fs = require("fs");
const path = require("path");

const src = fs.readFileSync(
  path.join(__dirname, "..", "frontend", "modules", "map_viewport_init.js"),
  "utf8",
);

function handleShortcutsKey(e, ctx) {
  const ae = ctx.activeElement;
  const isEditableTarget = Boolean(
    ae && (["INPUT", "TEXTAREA", "SELECT"].includes(ae.tagName) || ae.isContentEditable),
  );
  if (isEditableTarget) return { action: "ignore" };
  const mapTabActive = ctx.mapTabActive;
  if (e.ctrlKey || e.metaKey) return { action: "modifier" };
  const keyLowerGlobal = e.key.toLowerCase();
  if (keyLowerGlobal === "h" || e.key === "?") {
    return { action: "shortcuts", mapTabActive };
  }
  if (!mapTabActive) return { action: "inactive-tab" };
  return { action: "map" };
}

const handlerStart = src.indexOf("window.addEventListener('keydown'");
assert.ok(handlerStart >= 0, "keydown handler missing");
const handler = src.slice(handlerStart);
const globalIdx = handler.indexOf("keyLowerGlobal === 'h'");
const gateIdx = handler.indexOf("if (!mapTabActive) return", globalIdx);
assert.ok(globalIdx >= 0 && gateIdx > globalIdx,
  "? / H must be handled before the map-tab-only gate");

assert.strictEqual(
  handleShortcutsKey({ key: "?", ctrlKey: false, metaKey: false },
    { mapTabActive: false, activeElement: { tagName: "BODY" } }).action,
  "shortcuts",
);
assert.strictEqual(
  handleShortcutsKey({ key: "?", ctrlKey: false, metaKey: false },
    { mapTabActive: true, activeElement: { tagName: "BODY" } }).action,
  "shortcuts",
);
assert.strictEqual(
  handleShortcutsKey({ key: "?", ctrlKey: false, metaKey: false },
    { mapTabActive: false, activeElement: { tagName: "INPUT" } }).action,
  "ignore",
);

console.log("map_viewport_shortcuts_node_test: all checks passed");
/* Node checks for the M3.6 Handbook tab (frontend/modules/pro_tab_reference.js).
 *
 * Verifies the in-app shortcut handbook lists only implemented §4.6 shortcuts
 * and that the reserved v0.3 keys Q (Zone Director) and L (Landscape) are no
 * longer presented as active shortcuts. Reads the real source, not a fixture.
 * Run directly: `node tests/m36_handbook_node_test.js`
 * Exits non-zero on any failed assertion. */
"use strict";
const fs = require("fs");
const assert = require("assert");

const ROOT = require("path").resolve(__dirname, "..");
const PRO = fs.readFileSync(ROOT + "/frontend/modules/pro_tab_reference.js", "utf8");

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

// --- Handbook content (tab-howto / pHowto block) ---------------------------

check("handbook includes Studio Handbook & Logic Guide section", () => {
  assert.ok(PRO.includes("Studio Handbook &amp; Logic Guide"),
    "expected handbook logic guide section");
  assert.ok(PRO.includes("btnHowtoOpenLogicGuide"),
    "expected handbook button to open quest logic guide");
});

check("handbook intro states implemented shortcuts (no placeholder)", () => {
  assert.ok(PRO.includes("Implemented shortcuts in this build"),
    "expected 'Implemented shortcuts in this build' intro");
  assert.ok(!PRO.includes("handbook comes later"),
    "expected the 'handbook comes later' placeholder to be removed");
});

check("handbook references Q and L as reserved, not bound", () => {
  assert.ok(PRO.includes("Q (Zone Director) and L (Landscape) are reserved for v0.3"),
    "expected Q/L reserved-for-v0.3 note in handbook intro");
});

check("handbook does not list Q as an active shortcut row", () => {
  assert.ok(!PRO.includes('<span class="sc-keys">Q</span><span>Toggle Zone 3D Director'),
    "expected Q 'Toggle Zone 3D Director' row removed from handbook");
  assert.ok(!PRO.includes("<kbd>Q</kbd> Toggle Zone 3D Director"),
    "expected Q 'Toggle Zone 3D Director' entry removed from shortcuts modal");
});

check("handbook does not list L as an active shortcut row", () => {
  assert.ok(!PRO.includes('<span class="sc-keys">L</span><span>Toggle Landscape panel'),
    "expected L 'Toggle Landscape panel' row removed from handbook");
  assert.ok(!PRO.includes("<kbd>L</kbd> Toggle 3D Landscape panel"),
    "expected L 'Toggle 3D Landscape panel' entry removed from shortcuts modal");
});

const implemented = [
  ["W or 1", "Move mode"],
  ["E or 2", "Rotate mode"],
  ["R or 3", "Place mode"],
  ["S or 4", "Scale mode"],
  ["G", "Snap selection to ground"],
  ["N", "Toggle normal align"],
  ["F", "Focus camera on the selection"],
  ["Home", "Reset camera to level overview"],
  ["V", "Toggle layer menu"],
  ["Z", "Toggle AI-NavMesh layer"],
  ["M", "Toggle 3D ruler"],
  ["H or ?", "Open / close shortcut window"],
  ["Ctrl/Cmd + Z", "Undo"],
  ["Ctrl/Cmd + Y", "Redo"],
  ["Ctrl/Cmd + D", "Clone selected spawn"],
  ["Ctrl/Cmd + C", "Copy selected placed objects"],
  ["Ctrl/Cmd + V", "Paste placed objects"],
  ["Ctrl/Cmd + A", "Select all placed objects"],
  ["Ctrl/Cmd + S", "Save spawns"],
  ["Del / Backspace", "Delete selected spawn"],
];
for (const [keys, label] of implemented) {
  check(`handbook lists implemented shortcut "${keys}"`, () => {
    // "Ctrl/Cmd + Y" row is written as "Ctrl/Cmd + Y or Ctrl/Cmd + Shift + Z".
    const row = keys === "Ctrl/Cmd + Y"
      ? '<span class="sc-keys">Ctrl/Cmd + Y'
      : `<span class="sc-keys">${keys}</span>`;
    assert.ok(PRO.includes(row), `expected pHowto row for ${keys}`);
    assert.ok(PRO.includes(label),
      `expected pHowto label "${label}"`);
  });
}

check("handbook Q/E place-mode ghost rotation still listed (implemented)", () => {
  assert.ok(PRO.includes('Q / E (place mode)'),
    "expected Q/E place-mode ghost rotation still present");
});

console.log(`\nM36_HANDBOOK_NODE_TESTS_PASS ${passed}`);
process.exit(failed > 0 ? 1 : 0);

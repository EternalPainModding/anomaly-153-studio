/* Executed-behaviour harness for tests/test_shortcuts_tab.py.
 *
 * Loads the REAL frontend/modules/pro_tab_reference.js under Node and calls its
 * real generators (howtoTab() and shortcutsModal()), then checks that the two
 * generated surfaces agree on the core shortcut keys, that the reserved v0.3
 * keys Q/L are never presented as active, that the modal's Close button is
 * wired to window.toggleShortcutsModal(), and that the modal's editing rows
 * are real bindings (they are covered executed by
 * tests/map_viewport_shortcuts_node_test.js against the shipped keydown
 * handler). No source greps for behaviour: the markup is produced by calling
 * the real functions.
 *
 * Run directly: node tests/r1_shortcuts_harness.mjs
 * Exits non-zero and prints FAIL lines on any drift/broken wiring.
 */
import assert from "node:assert/strict";
import { createProTabReference } from "../frontend/modules/pro_tab_reference.js";

const ref = createProTabReference();
const handbook = ref.howtoTab();
const modal = ref.shortcutsModal();

let passed = 0;
let failed = 0;
function check(name, fn) {
  try {
    fn();
    passed += 1;
    console.log(`ok - ${name}`);
  } catch (err) {
    failed += 1;
    console.error(`FAIL - ${name}: ${err && err.message ? err.message : err}`);
  }
}

const ENTITIES = {
  "&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&#39;": "'",
  "&nbsp;": " ",
};
function clean(s) {
  return s
    .replace(/&(amp|lt|gt|quot|#39|nbsp);/g, (m) => ENTITIES[m])
    .replace(/\s+/g, " ")
    .trim()
    .toLowerCase();
}

// The handbook uses <span class="sc-keys">KEY</span>LABEL rows; the modal uses
// <kbd>KEY</kbd> tokens. Both are read from the generated markup.
const handbookKeys = [...handbook.matchAll(/<span class="sc-keys">(.*?)<\/span>/gs)]
  .map((m) => clean(m[1]));
// Rows keep their label so a repeated key in a different context (Esc) is not
// mistaken for a duplicate.
const handbookRows = [...handbook.matchAll(
  /<span class="sc-keys">(.*?)<\/span>\s*<span>(.*?)<\/span>/gs)]
  .map((m) => [clean(m[1]), clean(m[2])]);
const modalClean = clean(modal);
const modalKeys = [...modal.matchAll(/<kbd[^>]*>(.*?)<\/kbd>/gs)]
  .map((m) => clean(m[1]));

// Split a key label into atomic keys: "W or 1" -> [w, 1],
// "Ctrl/Cmd + Z" -> [ctrl, z], "Alt + W" -> [alt, w], "Del / Backspace" ->
// [del, backspace].
function atoms(label) {
  const normalized = label.replace(/ctrl\/cmd/g, "ctrl");
  return normalized
    .split(/\s+or\s+|\s*\/\s*/)
    .flatMap((part) => part.split(/\s*\+\s*/))
    .map((a) => a.replace(/\s+/g, " ").trim())
    .filter(Boolean);
}
const handbookAtoms = new Set(handbookKeys.flatMap(atoms));
const modalAtoms = new Set(modalKeys.flatMap(atoms));

// Keys documented in BOTH surfaces. Anything only in one is a deliberate
// context/mouse/extra row (e.g. N normal-align is handbook-only today) and is
// not part of the drift guard.
const SHARED_KEYS = [
  "1", "2", "3", "4", "?", "alt", "backspace", "ctrl", "d", "del", "e",
  "f", "g", "h", "home", "m", "pgdn", "pgup", "r", "s", "shift", "v",
  "w", "y", "z",
];

check("both generated surfaces are non-trivial markup", () => {
  assert.ok(handbook.length > 2000, "handbook markup unexpectedly small");
  assert.ok(modal.length > 800, "shortcuts modal markup unexpectedly small");
});

check("handbook exposes its shortcut grid and the modal exposes its grid", () => {
  assert.match(handbook, /class="sc-grid"/);
  assert.match(modal, /Keyboard Shortcuts/);
});

check("the core keys documented in both surfaces match exactly", () => {
  const missingInModal = SHARED_KEYS.filter((k) => !modalAtoms.has(k));
  const missingInHandbook = SHARED_KEYS.filter((k) => !handbookAtoms.has(k));
  assert.deepStrictEqual(missingInHandbook, [],
    "handbook is missing shared keys: " + missingInHandbook.join(", "));
  assert.deepStrictEqual(missingInModal, [],
    "modal is missing shared keys: " + missingInModal.join(", "));
});

check("the modal documents every editing row it ships (real bindings)", () => {
  // These five are all handled by the shipped keydown handler and executed by
  // tests/map_viewport_shortcuts_node_test.js.
  for (const key of ["ctrl + d", "del / backspace", "ctrl + z", "ctrl + y", "ctrl + s"]) {
    assert.ok(modalClean.includes(key),
      `modal must document "${key}"`);
  }
});

check("the modal Close button is wired to the real toggle", () => {
  assert.match(modal,
    /<button[^>]*onclick="window\.toggleShortcutsModal\(\)"[^>]*>\s*Close \(Esc\)\s*<\/button>/,
    "modal Close button must call window.toggleShortcutsModal()");
  assert.match(handbook, /btnHowtoOpenLogicGuide/,
    "handbook must keep its Logic Guide button");
});

check("both surfaces document the H or ? opener", () => {
  assert.ok(handbookAtoms.has("h") && handbookAtoms.has("?"),
    "handbook must list H or ?");
  assert.ok(modalAtoms.has("h") && modalAtoms.has("?"),
    "modal must list H or ?");
});

check("reserved v0.3 keys Q/L are never presented as active shortcuts", () => {
  for (const [label, surface] of [["handbook", handbook], ["modal", modal]]) {
    assert.ok(!surface.includes("Toggle Zone 3D Director"),
      `${label} must not present Q as an active shortcut`);
    assert.ok(!surface.includes("Toggle Landscape panel"),
      `${label} must not present L as an active shortcut`);
  }
  assert.ok(handbook.includes("Q (Zone Director) and L (Landscape) are reserved for v0.3"),
    "handbook must state Q/L are reserved for v0.3");
});

check("no key row is duplicated within a single context", () => {
  // Repeated keys are legitimate across different contexts (Esc in the gizmo
  // card and in the quest-graph card; Shift for fly vs marquee), so check
  // uniqueness per section instead of globally.
  const sections = (html, open) => html.split(new RegExp(open, "g")).slice(1);
  const dupesIn = (html, open, tokenRe, label) => {
    const out = [];
    for (const section of sections(html, open)) {
      const counts = new Map();
      for (const m of section.matchAll(tokenRe)) {
        const t = clean(m[1]);
        counts.set(t, (counts.get(t) || 0) + 1);
      }
      for (const [t, n] of counts) if (n > 1) out.push(`${label}:${t}`);
    }
    return out;
  };
  assert.deepStrictEqual(
    dupesIn(handbook, "<h3", /<span class="sc-keys">(.*?)<\/span>/gs, "handbook"),
    [], "duplicate handbook key rows inside one context");
  assert.deepStrictEqual(
    dupesIn(modal, "<h4", /<kbd[^>]*>(.*?)<\/kbd>/gs, "modal"),
    [], "duplicate modal key rows inside one context");
  // The two Esc rows must be distinct contexts, not a copy/paste accident.
  const escLabels = handbookRows.filter(([k]) => k === "esc").map(([, l]) => l);
  assert.strictEqual(escLabels.length, 2, "expected the two documented Esc rows");
  assert.notStrictEqual(escLabels[0], escLabels[1],
    "Esc rows must describe different contexts");
});

check("row counts show neither surface was truncated", () => {
  assert.ok(handbookKeys.length >= 30,
    `handbook has ${handbookKeys.length} key rows, expected >= 30`);
  assert.ok(modalKeys.length >= 20,
    `modal has ${modalKeys.length} key rows, expected >= 20`);
});

if (failed === 0) {
  console.log(`\nR1_SHORTCUTS_HARNESS_PASS ${passed} (0 failed)`);
  process.exit(0);
}
console.error(`\nR1_SHORTCUTS_HARNESS_FAILED ${failed}/${passed + failed}`);
process.exit(1);
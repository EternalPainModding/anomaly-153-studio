/* Node tests for frontend/modules/german_scrubber.js (M2.3 slice).
 *
 * The scrubber is a plain ES module with no fetch/localStorage, so its
 * DOM text-node and placeholder replacement runs for real under Node
 * with an injected document-like DOM, not string-matched.
 * Run directly: `node tests/m23_german_scrubber_node_test.js`
 * Exits non-zero on any failed assertion. */
"use strict";

// Node has no `window`/`document`/`NodeFilter`; define the browser
// globals the module touches so it loads and runs headless.
globalThis.NodeFilter = { SHOW_TEXT: 1 };

const assert = require("assert");
const {
  createStudioGermanScrubber,
  DE_TO_EN_RU,
  scrubGermanStrings,
} = require("../frontend/modules/german_scrubber.js");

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

// Minimal document-like DOM injected into the scrubber.
function makeDocument(textNodes, placeholders) {
  let next = 0;
  const changedPlaceholders = [];
  return {
    body: {},
    changedPlaceholders,
    createTreeWalker() {
      return {
        nextNode: () => (next < textNodes.length ? textNodes[next++] : null),
      };
    },
    querySelectorAll() {
      return placeholders.map((ph) => ({
        getAttribute: () => ph,
        setAttribute: (_attr, val) => {
          changedPlaceholders.push(val);
        },
      }));
    },
  };
}
function mkText(val) {
  return { nodeValue: val };
}

// 1. exports exist
check("module exports DE_TO_EN_RU + factory + scrubGermanStrings", () => {
  assert.ok(Array.isArray(DE_TO_EN_RU) && DE_TO_EN_RU.length > 0);
  assert.strictEqual(typeof createStudioGermanScrubber, "function");
  assert.strictEqual(typeof scrubGermanStrings, "function");
});

// 2. every pair is [de, en, ru] with non-empty EN/RU
check("every DE_TO_EN_RU pair is [de, en, ru] with non-empty EN/RU", () => {
  for (const pair of DE_TO_EN_RU) {
    assert.strictEqual(pair.length, 3);
    assert.ok(typeof pair[0] === "string" && pair[0].length > 0, pair);
    assert.ok(typeof pair[1] === "string" && pair[1].length > 0, pair);
    assert.ok(typeof pair[2] === "string" && pair[2].length > 0, pair);
  }
});

// 3. factory returns a scrub function bound to the pair table
check("factory returns scrub function and pairs", () => {
  const s = createStudioGermanScrubber();
  assert.strictEqual(typeof s.scrub, "function");
  assert.strictEqual(s.pairs, DE_TO_EN_RU);
  assert.strictEqual(typeof s.scrub({}, "en"), "number");
});

// 4. EN replacement in text nodes, all occurrences replaced
check("scrub replaces German text with EN by default", () => {
  const nodes = [mkText("Dialoge und Lade-Tipps, Dialoge!"), mkText("safe text")];
  const doc = makeDocument(nodes, []);
  assert.strictEqual(scrubGermanStrings(doc, undefined), 1);
  assert.strictEqual(nodes[0].nodeValue, "Dialogs und Loadscreen Tips, Dialogs!");
  assert.strictEqual(nodes[1].nodeValue, "safe text");
});

// 5. RU branch
check("scrub uses RU translations when lang === 'ru'", () => {
  const nodes = [mkText("Speichern")];
  const doc = makeDocument(nodes, []);
  assert.strictEqual(scrubGermanStrings(doc, "ru"), 1);
  assert.strictEqual(nodes[0].nodeValue, "\u0421\u043e\u0445\u0440\u0430\u043d\u0438\u0442\u044c");
});

// 6. placeholder attributes
check("scrub replaces German placeholders", () => {
  const doc = makeDocument([], ["Speichern", "L\u00f6schen", "untouched"]);
  assert.strictEqual(scrubGermanStrings(doc, "en"), 2);
  assert.deepStrictEqual(doc.changedPlaceholders, ["Save", "Delete"]);
});

// 7. nothing German -> unchanged, zero changes
check("scrub leaves non-German content untouched", () => {
  const nodes = [mkText("plain English")];
  const doc = makeDocument(nodes, ["keep me"]);
  assert.strictEqual(scrubGermanStrings(doc, "en"), 0);
  assert.strictEqual(nodes[0].nodeValue, "plain English");
  assert.deepStrictEqual(doc.changedPlaceholders, []);
});

// 8. missing root / missing document -> no crash, zero changes
check("scrub tolerates missing root and missing document", () => {
  assert.strictEqual(scrubGermanStrings(null, "en"), 0);
  assert.strictEqual(scrubGermanStrings(undefined, "en"), 0);
  const nodes = [mkText("Dialoge")];
  const doc = makeDocument(nodes, []);
  assert.strictEqual(scrubGermanStrings(doc, "en"), 1);
  assert.strictEqual(nodes[0].nodeValue, "Dialogs");
});

// 9. factory scrub delegates to the module function
check("factory scrub delegates to the module function", () => {
  const nodes = [mkText("Abbrechen")];
  const doc = makeDocument(nodes, []);
  const s = createStudioGermanScrubber();
  assert.strictEqual(s.scrub(doc, "en"), 1);
  assert.strictEqual(nodes[0].nodeValue, "Cancel");
});

console.log(`GERMAN_SCRUBBER_NODE_TESTS_PASS ${passed}`);
process.exit(failed ? 1 : 0);

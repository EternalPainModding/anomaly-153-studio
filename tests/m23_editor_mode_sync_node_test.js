/* Node regression test: World-tab editor mode has one source of truth.
 *
 * Bug (fixed): map_viewport_state_core.js kept its own module-local
 * `editorMode` ('translate') while the gizmo / toolbar / keyboard wrote
 * window.editorMode. map_viewport_interaction.js reads the core getter, so
 * Place mode never reached the pointer handlers: the ghost preview stayed
 * hidden and clicking the terrain selected static level geometry instead of
 * placing an object (and showed the read-only "static level.geom" notice).
 *
 * The getter now prefers window.editorMode (what the gizmo writes) and the
 * setter mirrors into it, so the interaction layer and the gizmo cannot
 * disagree. These checks execute the real module under Node, not a
 * source-text grep.
 *
 * Run: node tests/m23_editor_mode_sync_node_test.js
 * Exits non-zero on any failed assertion. No skips.
 */
"use strict";
const assert = require("assert");
const core = require("../frontend/modules/map_viewport_state_core.js");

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

function withWindow(win, fn) {
  const saved = globalThis.window;
  globalThis.window = win;
  try {
    return fn();
  } finally {
    globalThis.window = saved;
  }
}

check("getEditorMode follows window.editorMode (the gizmo/toolbar source)", () => {
  // Reset the local fallback to "translate" with no window, then simulate the
  // gizmo entering Place mode by writing window.editorMode. Before the fix
  // the getter returned the stale local "translate" here.
  const saved = globalThis.window;
  delete globalThis.window;
  try { core.setEditorMode("translate"); } finally { globalThis.window = saved; }
  withWindow({ editorMode: "place" }, () => {
    assert.strictEqual(core.getEditorMode(), "place");
  });
});

check("getEditorMode follows window.editorMode for every mode", () => {
  for (const mode of ["translate", "rotate", "scale", "place"]) {
    withWindow({ editorMode: mode }, () => {
      assert.strictEqual(core.getEditorMode(), mode);
    });
  }
});

check("setEditorMode mirrors into window.editorMode and the local value", () => {
  withWindow({ editorMode: "translate" }, () => {
    core.setEditorMode("place");
    assert.strictEqual(core.getEditorMode(), "place");
    assert.strictEqual(globalThis.window.editorMode, "place");
    core.setEditorMode("rotate");
    assert.strictEqual(core.getEditorMode(), "rotate");
    assert.strictEqual(globalThis.window.editorMode, "rotate");
  });
});

check("falls back to the local value when window.editorMode is not a string", () => {
  const saved = globalThis.window;
  delete globalThis.window;
  try { core.setEditorMode("scale"); } finally { globalThis.window = saved; }
  withWindow({ editorMode: 42 }, () => {
    assert.strictEqual(core.getEditorMode(), "scale");
    assert.strictEqual(globalThis.window.editorMode, 42, "read must not overwrite a non-string window value");
  });
});

check("works headless without a window (local round-trip)", () => {
  const saved = globalThis.window;
  delete globalThis.window;
  try {
    core.setEditorMode("place");
    assert.strictEqual(core.getEditorMode(), "place");
    core.setEditorMode("translate");
    assert.strictEqual(core.getEditorMode(), "translate");
  } finally {
    globalThis.window = saved;
  }
});

console.log(`\n${passed} passed, ${failed} failed`);
console.log(`EDITOR_MODE_SYNC_NODE_TESTS_PASS ${passed}`);
process.exitCode = failed === 0 ? 0 : 1;
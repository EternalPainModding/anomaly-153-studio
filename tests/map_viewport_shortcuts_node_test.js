/* Global ? / H shortcuts: all tabs, skip editable targets.
 *
 * The real keydown listener is registered inside initMap3D() in
 * frontend/modules/map_viewport_init.js.  It is extracted from that module
 * and executed here against a fake DOM; the test does not re-implement the
 * handler logic, so a change in the shipped listener fails this suite.
 */
"use strict";

const assert = require("assert");
const fs = require("fs");
const path = require("path");

const SRC_PATH = path.join(__dirname, "..", "frontend", "modules", "map_viewport_init.js");
const HANDLER_MARKER = "window.addEventListener('keydown'";
const PARAMS = [
  "e",
  "window",
  "document",
  "flyKeys",
  "FLY_CODES",
  "rmbFlyActive",
  "gizmo",
  "resetCamera",
  "toggleMapLayers",
];

function extractKeydownHandler(src) {
  const start = src.indexOf(HANDLER_MARKER);
  assert.ok(start >= 0, "keydown listener not found in map_viewport_init.js");
  const arrow = src.indexOf("(e) =>", start);
  assert.ok(arrow > start, "keydown arrow function not found");
  const open = src.indexOf("{", arrow);
  assert.ok(open > arrow, "keydown handler body not found");

  // Brace matcher that skips strings, template literals and comments so a
  // brace inside a string cannot shift the cut.
  let depth = 0;
  let quote = null;
  let inLine = false;
  let inBlock = false;
  for (let i = open; i < src.length; i += 1) {
    const c = src[i];
    const next = src[i + 1];
    if (inLine) {
      if (c === "\n") inLine = false;
      continue;
    }
    if (inBlock) {
      if (c === "*" && next === "/") {
        inBlock = false;
        i += 1;
      }
      continue;
    }
    if (quote) {
      if (c === "\\") {
        i += 1;
      } else if (c === quote) {
        quote = null;
      }
      continue;
    }
    if (c === "/" && next === "/") {
      inLine = true;
      i += 1;
      continue;
    }
    if (c === "/" && next === "*") {
      inBlock = true;
      i += 1;
      continue;
    }
    if (c === '"' || c === "'" || c === "`") {
      quote = c;
      continue;
    }
    if (c === "{") {
      depth += 1;
    } else if (c === "}") {
      depth -= 1;
      if (depth === 0) return src.slice(open, i + 1);
    }
  }
  throw new Error("unbalanced keydown handler braces");
}

function makeHandler(env) {
  const body = extractKeydownHandler(fs.readFileSync(SRC_PATH, "utf8"));
  return new Function(...PARAMS, body);
}

function makeEnv(opts = {}) {
  const calls = [];
  const mapTabActive = opts.mapTabActive !== false;
  const elements = {
    "tab-map": {
      classList: { contains: (name) => name === "active" && mapTabActive },
    },
    "chkWireframe": { checked: false },
    "chkSdkNormalAlign": { checked: false },
    "chkAI": { checked: false },
    "btn3DRuler": { click: () => calls.push("ruler") },
  };
  const window = {
    editorMode: opts.editorMode || "translate",
    toggleShortcutsModal: () => calls.push("shortcuts"),
    triggerStudioUndo: () => calls.push("undo"),
    triggerStudioRedo: () => calls.push("redo"),
    duplicateSelectedSpawn: () => calls.push("duplicate"),
    copySelectedPlacedGroup: () => calls.push("copy"),
    pastePlacedClipboard: { objects: [] },
    selectAllPlacedObjects: () => calls.push("selectAll"),
    saveCurrentSpawns: () => calls.push("save"),
    deleteSelectedSpawn: () => calls.push("delete"),
    rotateStudioGhost: (deg) => calls.push(`rotate:${deg}`),
    snapSelectedSpawnToGround: () => calls.push("snap"),
    focusStudioSelection: () => calls.push("focus"),
    toggleStudioMenu: (menu) => calls.push(`menu:${menu}`),
    studioDismissOverlays: () => calls.push("dismiss"),
    getSelection: () => "",
    effectiveSelectedPlacedIds: () => [],
    studioPlacedClipboard: { objects: [] },
  };
  const document = {
    activeElement: opts.activeTag
      ? { tagName: opts.activeTag, isContentEditable: !!opts.contentEditable }
      : { tagName: "BODY" },
    getElementById: (id) => elements[id] || null,
  };
  const flyKeys = {};
  const gizmo = { setGizmoMode: (mode) => calls.push(`gizmo:${mode}`) };
  const env = {
    window,
    document,
    flyKeys,
    FLY_CODES: [
      "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight",
      "PageUp", "PageDown",
    ],
    rmbFlyActive: false,
    gizmo,
    resetCamera: () => calls.push("resetCamera"),
    toggleMapLayers: () => calls.push("toggleMapLayers"),
  };
  return { env, calls, elements, flyKeys };
}

function press(env, init = {}) {
  let prevented = 0;
  const event = {
    key: init.key || "",
    code: init.code || init.key || "",
    ctrlKey: !!init.ctrlKey,
    metaKey: !!init.metaKey,
    altKey: !!init.altKey,
    shiftKey: !!init.shiftKey,
    preventDefault: () => { prevented += 1; },
  };
  const handler = makeHandler(env);
  handler(event, env.window, env.document, env.flyKeys, env.FLY_CODES,
    env.rmbFlyActive, env.gizmo, env.resetCamera, env.toggleMapLayers);
  return { event, prevented };
}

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

check("? opens the shortcuts modal on the map tab and prevents default", () => {
  const { env, calls } = makeEnv({ mapTabActive: true });
  const { prevented } = press(env, { key: "?" });
  assert.deepStrictEqual(calls, ["shortcuts"]);
  assert.strictEqual(prevented, 1);
});

check("H opens the shortcuts modal on the map tab", () => {
  const { env, calls } = makeEnv({ mapTabActive: true });
  press(env, { key: "h" });
  assert.deepStrictEqual(calls, ["shortcuts"]);
});

check("? is global: it opens the modal when the map tab is not active", () => {
  const { env, calls } = makeEnv({ mapTabActive: false });
  press(env, { key: "?" });
  assert.deepStrictEqual(calls, ["shortcuts"]);
});

check("? is ignored while an input/textarea/select is focused", () => {
  for (const tag of ["INPUT", "TEXTAREA", "SELECT"]) {
    const { env, calls } = makeEnv({ activeTag: tag });
    const { prevented } = press(env, { key: "?" });
    assert.deepStrictEqual(calls, [], `${tag} must not open the modal`);
    assert.strictEqual(prevented, 0, `${tag} must not preventDefault`);
  }
});

check("contentEditable targets also ignore ?", () => {
  const { env, calls } = makeEnv({ activeTag: "DIV", contentEditable: true });
  press(env, { key: "?" });
  assert.deepStrictEqual(calls, []);
});

check("Delete deletes only while the map tab is active", () => {
  const inactive = makeEnv({ mapTabActive: false });
  const inactiveResult = press(inactive.env, { key: "Delete" });
  assert.deepStrictEqual(inactive.calls, [], "Delete must be map-tab gated");
  assert.strictEqual(inactiveResult.prevented, 0);

  const active = makeEnv({ mapTabActive: true });
  const activeResult = press(active.env, { key: "Delete" });
  assert.deepStrictEqual(active.calls, ["delete"]);
  assert.strictEqual(activeResult.prevented, 1);
});

check("Backspace deletes only while the map tab is active", () => {
  const active = makeEnv({ mapTabActive: true });
  press(active.env, { key: "Backspace" });
  assert.deepStrictEqual(active.calls, ["delete"]);
});

check("Ctrl+Z / Ctrl+Y / Ctrl+Shift+Z drive undo and redo", () => {
  const undo = makeEnv({ mapTabActive: true });
  press(undo.env, { key: "z", ctrlKey: true });
  assert.deepStrictEqual(undo.calls, ["undo"]);

  const redo = makeEnv({ mapTabActive: true });
  press(redo.env, { key: "y", ctrlKey: true });
  assert.deepStrictEqual(redo.calls, ["redo"]);

  const shiftRedo = makeEnv({ mapTabActive: true });
  press(shiftRedo.env, { key: "z", ctrlKey: true, shiftKey: true });
  assert.deepStrictEqual(shiftRedo.calls, ["redo"]);
});

check("Ctrl+D / Ctrl+A / Ctrl+S act on the map tab only", () => {
  const inactive = makeEnv({ mapTabActive: false });
  press(inactive.env, { key: "d", ctrlKey: true });
  assert.deepStrictEqual(inactive.calls, [], "Ctrl+D must be map-tab gated");

  const active = makeEnv({ mapTabActive: true });
  press(active.env, { key: "d", ctrlKey: true });
  assert.deepStrictEqual(active.calls, ["duplicate"]);

  const selectAll = makeEnv({ mapTabActive: true });
  press(selectAll.env, { key: "a", ctrlKey: true });
  assert.deepStrictEqual(selectAll.calls, ["selectAll"]);

  const save = makeEnv({ mapTabActive: true });
  press(save.env, { key: "s", ctrlKey: true });
  assert.deepStrictEqual(save.calls, ["save"]);
});

check("arrow keys set fly state only while the map tab is active", () => {
  const inactive = makeEnv({ mapTabActive: false });
  const inactiveResult = press(inactive.env, { key: "ArrowUp" });
  assert.deepStrictEqual(inactive.flyKeys, {}, "inactive tab must not set fly keys");
  assert.strictEqual(inactiveResult.prevented, 0);

  const active = makeEnv({ mapTabActive: true });
  press(active.env, { key: "ArrowUp" });
  assert.strictEqual(active.flyKeys.ArrowUp, true);
  assert.strictEqual(active.calls.length, 0, "arrow keys must not dispatch a command");
});

check("Alt+W toggles the wireframe checkbox and map layers", () => {
  const { env, calls, elements } = makeEnv({ mapTabActive: true });
  const { prevented } = press(env, { key: "w", altKey: true });
  assert.strictEqual(elements["chkWireframe"].checked, true);
  assert.deepStrictEqual(calls, ["toggleMapLayers"]);
  assert.strictEqual(prevented, 1);
});

check("place-mode Q/E rotate the ghost", () => {
  const q = makeEnv({ mapTabActive: true, editorMode: "place" });
  press(q.env, { key: "q" });
  assert.deepStrictEqual(q.calls, ["rotate:-15"]);

  const e = makeEnv({ mapTabActive: true, editorMode: "place" });
  press(e.env, { key: "e" });
  assert.deepStrictEqual(e.calls, ["rotate:15"]);
});

check("W/E/R/S select translate/rotate/place/scale gizmo modes", () => {
  const cases = [
    ["w", "translate"],
    ["e", "rotate"],
    ["r", "place"],
    ["s", "scale"],
  ];
  for (const [key, mode] of cases) {
    const { env, calls } = makeEnv({ mapTabActive: true });
    press(env, { key });
    assert.deepStrictEqual(calls, [`gizmo:${mode}`], `key ${key}`);
  }
});

check("Escape dismisses overlays and Home resets the camera", () => {
  const esc = makeEnv({ mapTabActive: true });
  press(esc.env, { key: "Escape" });
  assert.deepStrictEqual(esc.calls, ["dismiss"]);

  const home = makeEnv({ mapTabActive: true });
  press(home.env, { key: "Home" });
  assert.deepStrictEqual(home.calls, ["resetCamera"]);
});

if (failed === 0) {
  console.log(`\nSHORTCUTS_NODE_TESTS_PASS ${passed}`);
} else {
  console.error(`\nSHORTCUTS_NODE_TESTS_FAILED ${failed}/${passed + failed}`);
  process.exit(1);
}
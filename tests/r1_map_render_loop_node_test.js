/* Node test: R1 idle-friendly map render loop.
 *
 * The World tab used to re-render the full 3D scene every animation frame,
 * which blocked the main thread under software WebGL (the official browser
 * check could not click the nav tabs after opening the World tab). This test
 * executes the new scheduler with fake DOM/renderer/store objects and proves:
 *   - it renders once when dirty and then stays idle (no render per frame),
 *   - it renders on canvas hover/click, OrbitControls changes, store
 *     selection/mapSpawn changes, a real canvas resize, and while interacting,
 *   - it ignores the redesign panel's periodic resize when the canvas size is
 *     unchanged (that was the resize storm),
 *   - it does not render while the map tab is inactive and renders once when
 *     the tab is returned to.
 *
 * Run: node tests/r1_map_render_loop_node_test.js
 * Exits non-zero on any failed assertion.
 */
"use strict";

const assert = require("assert");
const path = require("path");
const { pathToFileURL } = require("url");
const { createDocument, createWindow } = require("./m23_dom_fakes.js");

const REPO = path.join(__dirname, "..");
const MOD = (name) => pathToFileURL(path.join(REPO, "frontend", "modules", name)).href;

let passed = 0;
let failed = 0;
let chain = Promise.resolve();
function check(name, fn) {
  chain = chain.then(async () => {
    try {
      await fn();
      passed += 1;
      console.log(`ok - ${name}`);
    } catch (err) {
      failed += 1;
      console.error(`FAIL - ${name}:`, err && err.stack ? err.stack : String(err));
    }
  });
}

async function makeHarness(query) {
  const dom = createDocument();
  const win = createWindow(dom);
  globalThis.window = win;
  globalThis.document = dom;

  const tab = dom.createElement("div");
  tab.id = "tab-map";
  tab.classList.add("active");
  dom.body.appendChild(tab);

  const canvasListeners = {};
  const canvas = {
    width: 100,
    height: 100,
    addEventListener(type, fn) { (canvasListeners[type] = canvasListeners[type] || []).push(fn); },
    dispatchEvent(ev) { ev.target = canvas; (canvasListeners[ev.type] || []).slice().forEach((fn) => fn(ev)); return true; },
  };
  let renders = 0;
  win.mapRenderer = { domElement: canvas, render: () => { renders += 1; } };
  const controlListeners = {};
  win.mapControls = {
    addEventListener(type, fn) { (controlListeners[type] = controlListeners[type] || []).push(fn); },
  };
  let storeListener = null;
  win.studioStore = { subscribe(fn) { storeListener = fn; return () => {}; } };
  win.__loadedLevelName = "l01_escape";
  win.__cformMeshCount = 6;

  const mod = await import(MOD("map_viewport_render_loop.js") + (query ? `?v=${query}` : ""));
  mod.installMapRenderLoop();
  return {
    dom, win, canvas, controlListeners, storeListener,
    get renders() { return renders; },
    frame: () => mod.mapRenderFrame({}, {}),
  };
}

check("render loop renders when dirty, idles when clean, and reacts to input/store/resize", async () => {
  const h = await makeHarness("r1-main");
  assert.strictEqual(h.renders, 0);
  h.frame(); // initial dirty
  assert.strictEqual(h.renders, 1, "initial dirty frame must render once");
  h.frame();
  assert.strictEqual(h.renders, 1, "idle frames must not re-render");

  h.canvas.dispatchEvent({ type: "pointermove" });
  h.frame();
  assert.strictEqual(h.renders, 2, "canvas hover must mark dirty");

  h.controlListeners.change.forEach((fn) => fn({}));
  h.frame();
  assert.strictEqual(h.renders, 3, "camera controls change must mark dirty");

  h.storeListener("selection");
  h.frame();
  assert.strictEqual(h.renders, 4, "store selection change must mark dirty");

  // Same-size resize (the redesign panel's periodic dispatch) must not dirty.
  h.win.dispatchEvent({ type: "resize" });
  h.frame();
  assert.strictEqual(h.renders, 4, "same-size resize must not re-render");

  h.canvas.width = 200;
  h.win.dispatchEvent({ type: "resize" });
  h.frame();
  assert.strictEqual(h.renders, 5, "real canvas resize must mark dirty");

  h.canvas.dispatchEvent({ type: "pointerdown" });
  h.frame();
  assert.strictEqual(h.renders, 6, "pointer down must render while interacting");
  // Real pointerup bubbles from the canvas to window; the fake canvas does not bubble.
  h.win.dispatchEvent({ type: "pointerup" });
  h.frame();
  assert.strictEqual(h.renders, 7, "pointer up must render the final state");
  h.frame();
  assert.strictEqual(h.renders, 7, "idle after pointer up must not re-render");

  h.storeListener("mapSpawn");
  h.frame();
  assert.strictEqual(h.renders, 8, "store mapSpawn change must mark dirty");
});

check("render loop stays quiet while the map tab is inactive and renders on return", async () => {
  const h = await makeHarness("r1-inactive");
  h.dom.getElementById("tab-map").classList.remove("active");
  h.frame();
  assert.strictEqual(h.renders, 0, "inactive tab must not render even when dirty");
  h.dom.getElementById("tab-map").classList.add("active");
  h.frame();
  assert.strictEqual(h.renders, 1, "returning to the tab must render once");
  h.frame();
  assert.strictEqual(h.renders, 1, "idle on the map tab must not re-render");
});

chain.then(() => {
  console.log(`\n${passed} passed, ${failed} failed`);
  if (failed === 0) console.log("MAP_RENDER_LOOP_NODE_TESTS_PASS");
  else console.error("MAP_RENDER_LOOP_NODE_TESTS_FAILED");
  process.exit(failed === 0 ? 0 : 1);
});
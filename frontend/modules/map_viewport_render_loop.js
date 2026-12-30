/**
 * frontend/modules/map_viewport_render_loop.js  (R1 workflow polish)
 *
 * Idle-friendly render scheduling for the World (map) tab. The old loop
 * re-rendered the full 3D scene every animation frame, which saturated the
 * main thread under software WebGL and wasted GPU while the editor is idle.
 * This module keeps the loop alive for camera/fly/transform updates but only
 * issues a map render when something changed or the user is interacting; a
 * dirty flag is set by camera changes, canvas hover/clicks, fly keys, the
 * selection/mapSpawn store, level/resize and tab activation.
 *
 * The animate loop calls window.mapRenderFrame(scene, camera) instead of
 * rendering directly; it no-ops when the map tab is inactive and nothing is
 * dirty/interacting. All state is read from window so the module stays
 * headless-testable and the existing window.* aliases keep working.
 */
"use strict";

const FLY_KEYS = new Set([
  "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "PageUp", "PageDown",
  "KeyW", "KeyA", "KeyS", "KeyD", "KeyQ", "KeyE",
]);

let dirty = true;
let interacting = false;
let wasMapActive = false;
let lastLoadedName = null;
let lastMeshCount = -1;
let lastCanvasW = 0;
let lastCanvasH = 0;
const flyHeld = new Set();

function markDirty() { dirty = true; }
function setInteracting(on) {
  interacting = Boolean(on);
  dirty = true;
}

function isMapTabActive() {
  return Boolean(document.getElementById("tab-map")?.classList.contains("active"));
}

function wireEvents() {
  const controls = window.mapControls;
  if (controls && typeof controls.addEventListener === "function") {
    controls.addEventListener("change", markDirty);
  }
  const canvas = window.mapRenderer?.domElement;
  if (canvas) {
    lastCanvasW = canvas.width || 0;
    lastCanvasH = canvas.height || 0;
    canvas.addEventListener("pointermove", markDirty, { passive: true });
    canvas.addEventListener("pointerdown", () => setInteracting(true), { passive: true });
  }
  window.addEventListener("pointerup", () => { setInteracting(false); markDirty(); }, true);
  const onKeyDown = (e) => {
    if (!FLY_KEYS.has(e.code)) return;
    flyHeld.add(e.code);
    setInteracting(true);
  };
  const onKeyUp = (e) => {
    if (!FLY_KEYS.has(e.code)) return;
    flyHeld.delete(e.code);
    if (flyHeld.size === 0) setInteracting(false);
  };
  window.addEventListener("keydown", onKeyDown, true);
  window.addEventListener("keyup", onKeyUp, true);
  window.addEventListener("resize", () => {
    // The redesign panel re-dispatches resize every ~500ms even when the
    // viewport size is unchanged; only a real canvas size change needs a
    // re-render, otherwise this would keep the main thread busy.
    const c = window.mapRenderer?.domElement;
    const w = c?.width || 0, h = c?.height || 0;
    if (w === lastCanvasW && h === lastCanvasH) return;
    lastCanvasW = w; lastCanvasH = h;
    markDirty();
  }, { passive: true });
  const store = window.studioStore;
  if (store && typeof store.subscribe === "function") {
    store.subscribe((topic) => {
      if (topic === "selection" || topic === "mapSpawn") markDirty();
    });
  }
}

export function installMapRenderLoop() {
  if (window.__mapRenderLoopInstalled) return;
  window.__mapRenderLoopInstalled = true;
  wireEvents();
  dirty = true;
}

export function mapRenderFrame(scene, camera) {
  const active = isMapTabActive();
  if (!active) { wasMapActive = false; return; }
  if (!wasMapActive) { wasMapActive = true; dirty = true; }
  const loaded = window.__loadedLevelName || null;
  if (loaded !== lastLoadedName) { lastLoadedName = loaded; dirty = true; }
  const meshes = Number(window.__cformMeshCount || 0);
  if (meshes !== lastMeshCount) { lastMeshCount = meshes; dirty = true; }
  if (dirty || interacting || (window.studioPlayMode && window.studioPlayMode.active)) {
    if (window.mapRenderer && scene && camera) window.mapRenderer.render(scene, camera);
    dirty = false;
  }
}

if (typeof window !== "undefined") {
  window.installMapRenderLoop = installMapRenderLoop;
  window.mapRenderFrame = mapRenderFrame;
}
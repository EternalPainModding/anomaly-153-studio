/* =========================================================================
   ANOMALY STUDIO 1.5.3 — 3D RULER TOOL
   frontend/modules/ruler_tool.js  (M2.3 slice 10 of the frontend strangler split)

   Measures the distance between two points clicked on the 3D map canvas.
   Owns its own state (armed / points / drawn measurement line). All DOM and
   THREE access happens lazily at call time through injected getters and
   callbacks, so the module loads headless under Node and its deferred
   <script type="module"> tag can load after the classic-script monoliths.

   Usage:
     const ruler = createStudioRulerTool({
       getCamera: () => mapCamera,
       getScene: () => mapScene,
       distTextId: "rulerDistText",
       btnId: "btn3DRuler",
       onPointOne: () => {},
       onDistanceMeters: (dist, dx, dy, dz) => {},
       onClear: () => {},
     });
     ruler.toggle();                  // arm / disarm the ruler
     ruler.isActive();                // boolean
     ruler.handleCanvasClick(ev);     // call from the canvas 'click' listener
     ruler.clear();                   // disarm + clear points + remove line
     ruler.dispose();                 // remove the drawn line

   Exposed in the browser as `window.createStudioRulerTool` (factory) so the
   classic-script monoliths can build their configured instance at call time.
   ========================================================================= */
export function createStudioRulerTool(opts = {}) {
  const getCamera = opts.getCamera || (() => undefined);
  const getScene = opts.getScene || (() => undefined);
  const distTextId = opts.distTextId || "rulerDistText";
  const btnId = opts.btnId || "btn3DRuler";
  const onPointOne = opts.onPointOne || (() => {});
  const onDistanceMeters = opts.onDistanceMeters || (() => {});
  const onClear = opts.onClear || (() => {});

  let active = false;
  let points = [];
  let group = null;

  function three() {
    return typeof window !== "undefined" && window.THREE ? window.THREE : undefined;
  }

  function setText(id, value) {
    if (typeof document === "undefined") return;
    const el = document.getElementById(id);
    if (el) el.textContent = value;
  }

  function setButton() {
    if (typeof document === "undefined") return;
    const b = document.getElementById(btnId);
    if (b) b.classList.toggle("primary", active);
  }

  function removeLine() {
    const scene = getScene();
    if (!group || !scene) return;
    try {
      scene.remove(group);
    } catch (_e) {
      // The group may already have been removed by another consumer.
    }
    group = null;
  }

  function drawLine(p1, p2) {
    const THREE = three();
    const scene = getScene();
    if (!scene || !THREE) return;
    removeLine();
    group = new THREE.Group();
    const geom = new THREE.BufferGeometry().setFromPoints([p1, p2]);
    const mat = new THREE.LineBasicMaterial({ color: 0xc58a3a, linewidth: 3 });
    group.add(new THREE.Line(geom, mat));
    scene.add(group);
  }

  function toggle() {
    active = !active;
    points = [];
    removeLine();
    setText(distTextId, active ? "Click point 1..." : "Off");
    setButton();
    if (!active) onClear();
    return active;
  }

  function isActive() {
    return active;
  }

  function handleCanvasClick(ev) {
    if (!active) return;
    const camera = getCamera();
    const scene = getScene();
    const THREE = three();
    if (!camera || !scene || !THREE) return;
    const target = ev && ev.currentTarget;
    if (!target || !target.getBoundingClientRect) return;
    const rect = target.getBoundingClientRect();
    const mouse = new THREE.Vector2(
      ((ev.clientX - rect.left) / rect.width) * 2 - 1,
      -((ev.clientY - rect.top) / rect.height) * 2 + 1
    );
    const raycaster = new THREE.Raycaster();
    raycaster.setFromCamera(mouse, camera);
    const hits = raycaster.intersectObjects(scene.children, true);
    if (hits.length === 0) return;
    const point = hits[0].point.clone();
    points.push(point);
    if (points.length === 1) {
      setText(distTextId, "Click point 2...");
      onPointOne();
      return;
    }
    const p1 = points[points.length - 2];
    const p2 = points[points.length - 1];
    const dist = p1.distanceTo(p2);
    const dx = Math.abs(p2.x - p1.x).toFixed(1);
    const dy = Math.abs(p2.y - p1.y).toFixed(1);
    const dz = Math.abs(p2.z - p1.z).toFixed(1);
    setText(distTextId, `${dist.toFixed(2)} m (\u0394Y: ${dy} m)`);
    onDistanceMeters(dist, dx, dy, dz);
    drawLine(p1, p2);
  }

  function clear() {
    active = false;
    points = [];
    removeLine();
    setText(distTextId, "Off");
    setButton();
    onClear();
  }

  function dispose() {
    clear();
  }

  return {
    toggle,
    isActive,
    handleCanvasClick,
    clear,
    dispose,
  };
}

// Browser wiring: factory on window for the classic-script monoliths.  The
// monolith builds its configured instance at call time (the deferred module
// loads before the classic scripts; the 3D scene may not exist yet).
if (typeof window !== "undefined" && !window.createStudioRulerTool) {
  window.createStudioRulerTool = createStudioRulerTool;
}

/* =========================================================================
   ANOMALY STUDIO 1.5.3 — SHIFT+DRAG MARQUEE BOX SELECTION
   frontend/modules/box_select.js  (M2.3 slice 11 of the frontend strangler split)

   Lets the user draw a selection rectangle on the 3D map canvas (shift +
   left drag) and projects every spawn point inside it to screen space,
   handing the hit spawn indices to an injected applySelection callback.
   All DOM access happens lazily in attach(), so the module loads headless
   under Node and its deferred <script type="module"> tag can load after the
   classic-script monoliths.

   Usage:
     const boxSelect = createStudioBoxSelect({
       viewportId: "mapCanvas",
       overlayId: "boxSelectOverlay",
       getCamera: () => mapCamera,
       getSpawnPositions: () => getMarqueeSpawnPositions(),
       applySelection: (hitIndices) => applyMarqueeSpawnSelection(hitIndices),
     });
     boxSelect.attach();   // wire the overlay + pointer listeners
     boxSelect.detach();   // remove listeners and the overlay
     boxSelect.isActive(); // true while a drag is in progress

   Exposed in the browser as `window.createStudioBoxSelect` (factory) so the
   classic-script monoliths can build their configured instance at call time.
   ========================================================================= */
export function createStudioBoxSelect(opts = {}) {
  const viewportId = opts.viewportId || "mapCanvas";
  const overlayId = opts.overlayId || "boxSelectOverlay";
  const getCamera = opts.getCamera || (() => {
    if (typeof window === "undefined") return undefined;
    return window.mapCamera;
  });
  const getSpawnPositions = opts.getSpawnPositions || (() => {
    if (typeof window === "undefined" ||
        typeof window.getMarqueeSpawnPositions !== "function") return [];
    return window.getMarqueeSpawnPositions();
  });
  const applySelection = opts.applySelection || ((hits) => {
    if (typeof window !== "undefined" &&
        typeof window.applyMarqueeSpawnSelection === "function") {
      window.applyMarqueeSpawnSelection(hits);
    }
  });

  let attached = false;
  let vp = null;
  let overlay = null;
  let boxSelecting = false;
  let sx = 0, sy = 0;

  const handlers = {};

  function viewport() {
    if (typeof document === "undefined") return undefined;
    return document.getElementById(viewportId);
  }

  function attach() {
    if (attached) return;
    vp = viewport();
    if (!vp) return;
    attached = true;

    overlay = document.createElement("div");
    overlay.id = overlayId;
    vp.style.position = "relative";
    vp.appendChild(overlay);

    handlers.onMouseDown = (e) => {
      if (!e || !e.shiftKey || e.button !== 0) return;
      boxSelecting = true;
      const r = vp.getBoundingClientRect();
      sx = e.clientX - r.left;
      sy = e.clientY - r.top;
      overlay.style.left = sx + "px";
      overlay.style.top = sy + "px";
      overlay.style.width = "0px";
      overlay.style.height = "0px";
      overlay.style.display = "block";
    };

    handlers.onMouseMove = (e) => {
      if (!boxSelecting) return;
      const r = vp.getBoundingClientRect();
      const cx = e.clientX - r.left;
      const cy = e.clientY - r.top;
      overlay.style.left = Math.min(sx, cx) + "px";
      overlay.style.top = Math.min(sy, cy) + "px";
      overlay.style.width = Math.abs(cx - sx) + "px";
      overlay.style.height = Math.abs(cy - sy) + "px";
    };

    handlers.onMouseUp = (e) => {
      if (!boxSelecting) return;
      boxSelecting = false;
      overlay.style.display = "none";
      const r = vp.getBoundingClientRect();
      const x1 = Math.min(sx, e.clientX - r.left);
      const x2 = Math.max(sx, e.clientX - r.left);
      const y1 = Math.min(sy, e.clientY - r.top);
      const y2 = Math.max(sy, e.clientY - r.top);
      if (x2 - x1 < 4 || y2 - y1 < 4) return;
      const cam = getCamera();
      if (!cam || typeof window === "undefined" || !window.THREE ||
          typeof window.getMarqueeSpawnPositions !== "function") return;
      const v = new window.THREE.Vector3();
      const hits = [];
      // Project each spawn point to screen space and keep those inside
      // the drawn rectangle (real selection, no hardcoded hit counts).
      window.getMarqueeSpawnPositions().forEach((sp) => {
        v.set(sp.x, sp.y + 1.2, sp.z).project(cam);
        if (v.z > 1) return; // behind the camera
        const px = ((v.x + 1) / 2) * r.width;
        const py = ((1 - v.y) / 2) * r.height;
        if (px >= x1 && px <= x2 && py >= y1 && py <= y2) hits.push(sp.index);
      });
      applySelection(hits);
    };

    vp.addEventListener("mousedown", handlers.onMouseDown);
    window.addEventListener("mousemove", handlers.onMouseMove);
    window.addEventListener("mouseup", handlers.onMouseUp);
  }

  function detach() {
    if (vp) {
      vp.removeEventListener("mousedown", handlers.onMouseDown);
    }
    window.removeEventListener("mousemove", handlers.onMouseMove);
    window.removeEventListener("mouseup", handlers.onMouseUp);
    if (overlay && overlay.parentElement) {
      overlay.parentElement.removeChild(overlay);
    }
    vp = null;
    overlay = null;
    attached = false;
    boxSelecting = false;
  }

  function isActive() {
    return boxSelecting;
  }

  return {
    attach,
    detach,
    isActive,
  };
}

// Browser wiring: factory on window for the classic-script monoliths.  The
// monolith builds its configured instance at call time (the deferred module
// loads before the classic scripts; the 3D viewport may not exist yet).
if (typeof window !== "undefined" && !window.createStudioBoxSelect) {
  window.createStudioBoxSelect = createStudioBoxSelect;
}

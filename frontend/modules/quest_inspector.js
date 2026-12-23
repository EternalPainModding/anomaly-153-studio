/* =========================================================================
   ANOMALY STUDIO 1.5.3 — RESIZABLE QUEST / DIALOG INSPECTOR (M2.3 slice 20)
   =========================================================================
   Plain ES module: no DOM/fetch/localStorage at load time — runs headless
   under Node. All browser access goes through injected callbacks:

     document   – DOM accessor (window.document in-browser)
     storageGet – (key, defaultValue) => string | null
     storageSet – (key, value) => void

   Returns { init() }, which builds the drag splitter exactly once
   (idempotent: a second init() is a no-op). Extracted verbatim
   (behaviour-wise) from frontend/studio_v010_alpha.js
   setupResizableQuestInspector (old lines 68-109).
   ========================================================================= */
export function createStudioQuestInspector({ document, storageGet, storageSet }) {
  const STORAGE_KEY = "anomaly_qinspector_width";
  const MIN_WIDTH = 280;
  const MAX_WIDTH = 780;
  const DEFAULT_WIDTH = 420;

  function clampWidth(w) {
    const n = Number(w);
    return Number.isFinite(n) ? Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, n)) : DEFAULT_WIDTH;
  }

  function init() {
    if (!document) return;
    const qTab = document.getElementById("tab-quests");
    if (!qTab) return;
    const rightSidebar = qTab.querySelector(".sidebar-right");
    if (!rightSidebar || document.getElementById("qInspectorSplitter")) return;

    // localStorage can throw in blocked/private contexts (Paket AQ):
    // never let a throwing storage abort the inspector setup.
    let savedW = DEFAULT_WIDTH;
    try {
      savedW = clampWidth(storageGet(STORAGE_KEY, String(DEFAULT_WIDTH)));
    } catch (_e) {
      savedW = DEFAULT_WIDTH;
    }
    rightSidebar.style.width = savedW + "px";
    rightSidebar.style.minWidth = MIN_WIDTH + "px";
    rightSidebar.style.maxWidth = MAX_WIDTH + "px";
    rightSidebar.style.position = "relative";
    rightSidebar.style.flexShrink = "0";

    const splitter = document.createElement("div");
    splitter.id = "qInspectorSplitter";
    splitter.title = "Drag to resize Quest/Dialog Inspector (280px - 780px)";
    splitter.style.cssText =
      "position:absolute;left:-5px;top:0;bottom:0;width:10px;cursor:col-resize;z-index:50;background:transparent;display:flex;align-items:center;justify-content:center;";
    splitter.innerHTML = `<div style="width:2px;height:48px;background:#8ab8b8;border-radius:2px;opacity:0.65;"></div>`;
    rightSidebar.appendChild(splitter);

    let dragging = false;
    let startX = 0;
    let startW = 0;

    const onMove = (me) => {
      if (!dragging) return;
      const newW = clampWidth(startW - (me.clientX - startX));
      rightSidebar.style.width = newW + "px";
      storageSet(STORAGE_KEY, String(Math.round(newW)));
    };

    const onUp = () => {
      dragging = false;
      document.removeEventListener("mousemove", onMove);
      document.removeEventListener("mouseup", onUp);
    };

    splitter.addEventListener("mousedown", (e) => {
      e.preventDefault();
      dragging = true;
      startX = e.clientX;
      startW = rightSidebar.getBoundingClientRect().width;
      document.addEventListener("mousemove", onMove);
      document.addEventListener("mouseup", onUp);
    });
  }

  return { init };
}

// Browser wiring: the deferred module loads before the classic scripts, so
// initV010Alpha's call sites resolve window.studioQuestInspector at call
// time (zero dead inline copy; the monolith keeps only the thin delegate).
if (typeof window !== "undefined") {
  window.createStudioQuestInspector = createStudioQuestInspector;
  window.studioQuestInspector = createStudioQuestInspector({
    document: window.document,
    storageGet: (key, def) => window.studioStorageGet(key, def),
    storageSet: (key, value) => window.studioStorageSet(key, value),
  });
}

/* =========================================================================
   ANOMALY STUDIO 1.5.3 — PRO HEADER TABS + GLOBAL switchTab WRAPPER
   frontend/modules/pro_tab_nav.js  (M2.3 slice 27 of the frontend strangler split)

   Owns the 5.-8. tab buttons (Quests & Dialogs, Particle Editor, Shaders/PPE/
   Engine Assets, Handbook & Shortcuts) and the global switchTab patch that
   keeps .workspace/.nav-btn active state in sync, resizes the 3D viewport when
   the Map tab is selected, and runs the per-tab side effects (quests overview,
   particle catalog, SDK07 index).

   The classic monolith frontend/studio_pro_tabs.js keeps only the composition
   root: it builds the factory with injected getters/callbacks and calls
   install()/activate(). All DOM access goes through the injected document/window
   so the module runs headless under Node with a fake DOM.

   Usage:
     const nav = createProTabNav({
       window, document,
       onSwitch: (tabId) => { /* side effects *\/ },
       getMapCanvas: () => document.getElementById("mapCanvas"),
       getMapRenderer: () => window.mapRenderer,
       getMapCamera: () => window.mapCamera,
       getMapControls: () => window.mapControls,
       getMapScene: () => window.mapScene,
     });
     nav.install();   // idempotent: adds buttons, patches switchTab once
     nav.activate("quests");
     nav.dispose();   // restores the previous switchTab and removes buttons

   Exposed in the browser as `window.createProTabNav`.
   ========================================================================= */

export const PRO_TABS = [
  { id: "quests", btnId: "tabBtnQuests", label: "5. Quests & Dialogs" },
  { id: "particles", btnId: "tabBtnParticles", label: "6. Particle Editor" },
  { id: "sdk07", btnId: "tabBtnSdk07", label: "7. Shaders, PPE & Engine Assets" },
  { id: "howto", btnId: "tabBtnHowto", label: "8. Handbook & Shortcuts" },
];

export function createProTabNav(opts = {}) {
  const win = opts.window
    || (typeof window !== "undefined" ? window : undefined);
  const doc = opts.document
    || (typeof document !== "undefined" ? document : undefined);
  const onSwitch = opts.onSwitch || (() => {});
  const showToast = opts.showToast
    || ((msg, isWarn) => win?.showStudioToast?.(msg, isWarn));
  const warn = opts.warn || ((...args) => console.warn(...args));
  const getMapCanvas = opts.getMapCanvas
    || (() => doc?.getElementById("mapCanvas") || null);
  const getMapRenderer = opts.getMapRenderer || (() => win?.mapRenderer);
  const getMapCamera = opts.getMapCamera || (() => win?.mapCamera);
  const getMapControls = opts.getMapControls || (() => win?.mapControls);
  const getMapScene = opts.getMapScene || (() => win?.mapScene);

  let installed = false;
  let originalSwitch = null;

  function resizeMapTab() {
    const renderer = getMapRenderer();
    const camera = getMapCamera();
    const canvas = getMapCanvas();
    if (!renderer || !camera || !canvas) return;
    const mw = canvas.clientWidth || 960;
    const mh = canvas.clientHeight || 640;
    camera.aspect = mw / mh;
    camera.updateProjectionMatrix();
    renderer.setSize(mw, mh, false);
    getMapControls()?.update();
    const scene = getMapScene();
    if (scene) renderer.render(scene, camera);
  }

  function applyTabUi(tabId) {
    doc.querySelectorAll(".workspace").forEach((el) => el.classList.remove("active"));
    doc.querySelectorAll(".nav-btn").forEach((el) => el.classList.remove("active"));
    const target = doc.getElementById("tab-" + tabId);
    if (target) target.classList.add("active");
    const activeBtn = doc.querySelector(`.nav-btn[data-tab="${tabId}"]`);
    if (activeBtn) activeBtn.classList.add("active");
  }

  function patchedSwitch(tabId) {
    if (typeof originalSwitch === "function") {
      try {
        originalSwitch.call(win, tabId);
      } catch (err) {
        // A broken original handler must not fail invisibly: fall back to the
        // DOM navigation below and surface the error once.
        warn("[studio_pro_tabs] switchTab handler failed, fallback used:", err);
        if (!win._tabSwitchFallbackToastShown) {
          win._tabSwitchFallbackToastShown = true;
          showToast(
            "Tab switch handler failed -- fallback navigation used. See console.",
            true);
        }
      }
    }
    applyTabUi(tabId);
    if (tabId === "map") resizeMapTab();
    onSwitch(tabId);
    if (win.dispatchEvent && win.Event) {
      win.dispatchEvent(new win.Event("resize"));
    } else if (typeof dispatchEvent === "function") {
      dispatchEvent(new Event("resize"));
    }
  }

  function install() {
    if (!doc || !win) return false;
    if (installed) return true;
    const tabsBar = doc.querySelector(".nav-tabs");
    if (!tabsBar) return false;
    if (
      doc.getElementById("tabBtnQuests") ||
      tabsBar.querySelector('.nav-btn[data-tab="quests"]')
    ) {
      // Already installed by another boot path; keep the existing patch.
      installed = true;
      return true;
    }

    for (const t of PRO_TABS) {
      const btn = doc.createElement("button");
      btn.className = "nav-btn";
      btn.id = t.btnId;
      btn.dataset.tab = t.id;
      btn.textContent = t.label;
      btn.addEventListener("click", () => {
        if (typeof win.switchTab === "function") win.switchTab(t.id);
        else activate(t.id);
      });
      tabsBar.appendChild(btn);
    }

    originalSwitch = typeof win.switchTab === "function" ? win.switchTab : null;
    win.switchTab = patchedSwitch;
    installed = true;
    return true;
  }

  function activate(tabId) {
    if (typeof win?.switchTab === "function") win.switchTab(tabId);
  }

  function dispose() {
    if (!installed) return;
    if (originalSwitch) win.switchTab = originalSwitch;
    else delete win.switchTab;
    for (const t of PRO_TABS) {
      const btn = doc.getElementById(t.btnId);
      if (btn && btn.parentNode) btn.parentNode.removeChild(btn);
    }
    installed = false;
    originalSwitch = null;
  }

  return { install, activate, dispose, get installed() { return installed; } };
}

if (typeof window !== "undefined" && !window.createProTabNav) {
  window.createProTabNav = createProTabNav;
}
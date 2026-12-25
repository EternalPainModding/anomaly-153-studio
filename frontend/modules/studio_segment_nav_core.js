/**
 * Anomaly 1.5.3 Studio — Segment Nav Core
 *
 * Extracted from `frontend/studio_segment_nav.js` (whole-file M2.3 split).
 *
 * Owns the canonical tab strip (`TAB_DEFINITIONS`, `CORE_TABS`, `LAB_TABS`),
 * the Core/Lab segment switching, the `window.switchTab` patch, nav styles,
 * workspace creation, and the `initStudioSegmentNav()` boot that mounts the
 * quest toolbar, landscape drawer and pack-tab card. Exposes the
 * `window.StudioSegmentNav` / `window.studioSegmentNav` API.
 *
 * Tab labels (canonical v0.2 strip, docs/EDITOR_UX_GUIDELINES.md §2.2):
 * Story / World / Assets / Config / Export / Handbook & Shortcuts (?) /
 * Particles / SDK 0.7.
 *
 * The quest-item cloner, X-Ray preflight typecheck, landscape patcher and
 * pack-tab card live in their own focused modules; this module imports their
 * entry points and wires them into the API and the DOM controllers.
 * English (EN) only. Loads headless under Node (no DOM access at import time;
 * all DOM access is inside function bodies).
 */

import { triggerQuestItemCloner } from "./studio_segment_nav_cloner.js";
import { triggerXrayPreFlightTypecheck } from "./studio_segment_nav_typecheck.js";
import { ensureLandscapeDrawerButton } from "./studio_segment_nav_landscape.js";
import { ensurePackTabMo2Card } from "./studio_segment_nav_pack.js";
import { triggerPatch5Layers } from "./studio_segment_nav_landscape.js";

// Canonical v0.2 tab strip (docs/EDITOR_UX_GUIDELINES.md §2.2). One ordered
// row — no Core/Lab segment switcher splitting the header.
const TAB_BTN_IDS = {
  quests: 'tabBtnQuests',
  map: 'tabBtnMap',
  ogf: 'tabBtnOgf',
  ltx: 'tabBtnLtx',
  pack: 'tabBtnPack',
  howto: 'tabBtnHowto',
  particles: 'tabBtnParticles',
  sdk07: 'tabBtnSdk07',
};

// Canonical strip: labels come from I18N_V010 via data-i18n (numbered EN tabs).
const TAB_DEFINITIONS = [
  { tab: 'quests', segment: 'core', i18nKey: 'tab_quests' },
  { tab: 'map', segment: 'core', i18nKey: 'tab_map' },
  { tab: 'ogf', segment: 'core', i18nKey: 'tab_ogf' },
  { tab: 'ltx', segment: 'core', i18nKey: 'tab_ltx' },
  { tab: 'pack', segment: 'core', i18nKey: 'tab_pack' },
  { tab: 'howto', segment: 'core', i18nKey: 'tab_howto' },
  { tab: 'particles', segment: 'lab', i18nKey: 'tab_particles' },
  { tab: 'sdk07', segment: 'lab', i18nKey: 'tab_sdk07' },
];

const CORE_TABS = new Set(['quests', 'map', 'ogf', 'ltx', 'pack', 'howto']);
const LAB_TABS = new Set(['particles', 'sdk07']);

let currentSegment = 'core'; // 'core' | 'lab' | 'all'

function injectSegmentStyles() {
  if (document.getElementById('studio-segment-nav-styles')) return;
  const style = document.createElement('style');
  style.id = 'studio-segment-nav-styles';
  style.textContent = `
    .nav-tabs {
      display: flex;
      align-items: center;
      flex-wrap: wrap;
      gap: 6px;
    }
    .segment-switcher {
      display: inline-flex;
      align-items: center;
      gap: 3px;
      background: #202326;
      border: 1px solid #174b50;
      border-radius: 6px;
      padding: 2px;
      margin-right: 8px;
    }
    .segment-switch-btn {
      background: transparent;
      color: #bdbcb2;
      border: 1px solid transparent;
      padding: 5px 10px;
      border-radius: 4px;
      cursor: pointer;
      font-size: 11.5px;
      font-weight: 700;
      transition: all 0.15s ease;
      display: inline-flex;
      align-items: center;
      gap: 5px;
      white-space: nowrap;
    }
    .segment-switch-btn:hover {
      color: #e9e7de;
      background: rgba(255, 255, 255, 0.04);
    }
    .segment-switch-btn.active[data-segment="core"] {
      background: rgba(229, 154, 46, 0.16);
      color: #c58a3a;
      border-color: rgba(229, 154, 46, 0.55);
    }
    .segment-switch-btn.active[data-segment="lab"] {
      background: rgba(74, 158, 255, 0.16);
      color: #a9c8c4;
      border-color: rgba(74, 158, 255, 0.55);
    }
    .segment-switch-btn.active[data-segment="all"] {
      background: rgba(66, 200, 122, 0.16);
      color: #a9b287;
      border-color: rgba(66, 200, 122, 0.55);
    }
    .nav-btn {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      white-space: nowrap;
    }
    .nav-btn[data-segment="lab"] {
      border-style: dashed;
    }
    .quest-core-toolbar {
      display: flex;
      align-items: center;
      flex-wrap: wrap;
      gap: 10px;
      padding: 8px 12px;
      background: #202326;
      border-bottom: 1px solid #174b50;
    }
    .quest-core-toolbar label {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      font-size: 12px;
      font-weight: 600;
      color: #a9b287;
      cursor: pointer;
      padding: 4px 8px;
      border-radius: 4px;
      background: rgba(66, 200, 122, 0.1);
      border: 1px solid rgba(66, 200, 122, 0.3);
    }
    .studio-toast-banner {
      position: fixed;
      bottom: 18px;
      right: 18px;
      z-index: 9999;
      max-width: 520px;
      background: #202326;
      color: #e9e7de;
      border: 1px solid #c58a3a;
      border-left: 4px solid #c58a3a;
      padding: 10px 14px;
      border-radius: 6px;
      font-size: 12px;
      box-shadow: 0 8px 24px rgba(0, 0, 0, 0.65);
    }
  `;
  document.head.appendChild(style);
}

function extractTabIdFromButton(btn) {
  if (!btn) return '';
  if (btn.dataset && btn.dataset.tab) return btn.dataset.tab;
  const onclickAttr = btn.getAttribute('onclick') || '';
  const m = onclickAttr.match(/switchTab\(\s*['"]([^'"]+)['"]\s*\)/);
  return m ? m[1] : '';
}

function ensureWorkspaceExists(tabId) {
  let ws = document.getElementById('tab-' + tabId);
  if (!ws) {
    ws = document.createElement('div');
    ws.id = 'tab-' + tabId;
    ws.className = 'workspace';
    document.body.appendChild(ws);
  }
  return ws;
}

export function applyV010NavTabLabels() {
  const dict = (typeof window !== 'undefined' && window.I18N_V010 && window.I18N_V010.en)
    ? window.I18N_V010.en
    : {};
  document.querySelectorAll('.nav-tabs .nav-btn').forEach((btn) => {
    const key = btn.getAttribute('data-i18n');
    if (key && dict[key] != null) btn.textContent = String(dict[key]);
  });
}

function setupNavTabsAndSegments() {
  const navTabs = document.querySelector('.nav-tabs');
  if (!navTabs) return;

  // Remove legacy Core/Lab/Show All segment switcher if present from an older build.
  const legacySeg = document.getElementById('studioSegmentSwitcher');
  if (legacySeg) legacySeg.remove();

  // Map existing .nav-btn elements by their tab ID
  const existingButtons = Array.from(navTabs.querySelectorAll('.nav-btn'));
  const btnByTab = new Map();
  existingButtons.forEach(btn => {
    const t = extractTabIdFromButton(btn);
    if (t) btnByTab.set(t, btn);
  });

  // Ensure all 8 .nav-btn elements exist in the DOM and have updated labels/attributes
  TAB_DEFINITIONS.forEach((def) => {
    let btn = btnByTab.get(def.tab);
    if (!btn) {
      btn = document.createElement('button');
      btn.className = 'nav-btn';
      btn.setAttribute('onclick', `switchTab('${def.tab}')`);
      btnByTab.set(def.tab, btn);
    }
    btn.dataset.tab = def.tab;
    btn.dataset.segment = def.segment;
    const btnId = TAB_BTN_IDS[def.tab];
    if (btnId) btn.id = btnId;
    if (def.i18nKey) btn.setAttribute('data-i18n', def.i18nKey);
    navTabs.appendChild(btn);
  });
  applyV010NavTabLabels();

  // Patch window.switchTab so all 8 tabs activate their button accurately
  const originalSwitchTab = typeof window.switchTab === 'function' ? window.switchTab : null;
  window.switchTab = function (tab) {
    ensureWorkspaceExists(tab);
    if (originalSwitchTab) {
      try {
        originalSwitchTab(tab);
      } catch (err) {
        console.warn('[studio_segment_nav] fallback switchTab:', err);
        if (!window._tabSwitchFallbackToastShown) {
          window._tabSwitchFallbackToastShown = true;
          window.showStudioToast?.(
            'Tab switch handler failed -- fallback navigation used. See console.', true);
        }
      }
    }
    document.querySelectorAll('.workspace').forEach(el => {
      el.classList.toggle('active', el.id === 'tab-' + tab);
    });
    document.querySelectorAll('.nav-tabs .nav-btn').forEach(btn => {
      const bTab = extractTabIdFromButton(btn);
      btn.classList.toggle('active', bTab === tab);
    });
    if (tab === 'quests' && typeof window.loadQuestsAndTipsOverview === 'function') window.loadQuestsAndTipsOverview();
    if (tab === 'particles' && typeof window.loadParticlesCatalog === 'function') window.loadParticlesCatalog();
    if (tab === 'sdk07' && typeof window.loadSdk07ParityTab === 'function') window.loadSdk07ParityTab();
    window.dispatchEvent(new Event('resize'));
  };

  syncCanonicalTabStrip(false);
}

function labsEnabled() {
  if (typeof document !== 'undefined' &&
      document.body &&
      document.body.classList.contains('rd-show-experimental-labs')) {
    return true;
  }
  if (typeof window !== 'undefined' &&
      typeof window.studioStorageGet === 'function') {
    return window.studioStorageGet('anomaly_studio_show_experimental_labs', '0') === '1';
  }
  return false;
}

function syncCanonicalTabStrip(switchActiveTabIfHidden) {
  const navButtons = Array.from(document.querySelectorAll('.nav-tabs .nav-btn'));
  const showLab = labsEnabled();
  navButtons.forEach(btn => {
    const tabId = extractTabIdFromButton(btn);
    const btnSeg = btn.dataset.segment || (LAB_TABS.has(tabId) ? 'lab' : 'core');
    const isVisible = btnSeg !== 'lab' || showLab;
    btn.style.display = isVisible ? 'inline-flex' : 'none';
  });
}

// Backward-compatible hook: older code called setStudioSegment — now a no-op
// that only refreshes lab tab visibility.
function setStudioSegment(_segment, switchActiveTabIfHidden) {
  syncCanonicalTabStrip(Boolean(switchActiveTabIfHidden));
}

// -------------------------------------------------------------------------
// 2. Core Extensions in #tab-quests and #tab-map (#landscapeDrawer)
// -------------------------------------------------------------------------

function ensureQuestToolbarControls() {
  const questWorkspace = document.getElementById('tab-quests');
  if (!questWorkspace) return;

  if (
    document.getElementById('chkQuestAutoStart') &&
    document.getElementById('btnOpenItemCloner') &&
    document.getElementById('btnRunXrayTypecheck')
  ) {
    return;
  }

  // Mount directly inside #tab-quests .toolbar so it never floats over the left sidebar list!
  let toolbar =
    questWorkspace.querySelector('.toolbar') ||
    questWorkspace.querySelector('.quest-toolbar, .viewport-toolbar, .quest-core-toolbar') ||
    questWorkspace.querySelector('[data-role="quest-toolbar"]');

  if (!toolbar) {
    toolbar = document.createElement('div');
    toolbar.className = 'quest-core-toolbar';
    toolbar.setAttribute('data-role', 'quest-toolbar');
    questWorkspace.insertBefore(toolbar, questWorkspace.firstChild);
  }

  const rightCluster = document.getElementById('qToolbarRightCluster') || toolbar;

  if (!document.getElementById('chkQuestAutoStart')) {
    const lbl = document.createElement('label');
    lbl.title = 'Starts the quest immediately after game load for rapid in-game testing';
    lbl.style.cssText = 'display:inline-flex;align-items:center;gap:5px;padding:4px 8px;border-radius:5px;background:#202326;border:1px solid #3b4044;color:#bdbcb2;font-size:11px;cursor:pointer;white-space:nowrap;';
    lbl.innerHTML = `
      <input type="checkbox" id="chkQuestAutoStart" checked style="margin:0;accent-color:#8ab8b8;" />
      <span>Auto-Start</span>
    `;
    rightCluster.appendChild(lbl);
  }

  if (!document.getElementById('btnOpenItemCloner')) {
    const btnClone = document.createElement('button');
    btnClone.type = 'button';
    btnClone.id = 'btnOpenItemCloner';
    btnClone.className = 'btn';
    btnClone.style.cssText = 'padding:4px 9px;font-size:11px;border-color:#555b57;color:#e9e7de;background:#303438;white-space:nowrap;';
    btnClone.textContent = 'Item Cloner';
    btnClone.addEventListener('click', triggerQuestItemCloner);
    rightCluster.appendChild(btnClone);
  }

  if (!document.getElementById('btnRunXrayTypecheck')) {
    const btnCheck = document.createElement('button');
    btnCheck.type = 'button';
    btnCheck.id = 'btnRunXrayTypecheck';
    btnCheck.className = 'btn';
    btnCheck.style.cssText = 'padding:4px 9px;font-size:11px;border-color:#8ab8b8;color:#8ab8b8;background:rgba(138,184,184,0.08);white-space:nowrap;';
    btnCheck.textContent = 'Pre-Flight Check';
    btnCheck.addEventListener('click', triggerXrayPreFlightTypecheck);
    rightCluster.appendChild(btnCheck);
  }
}

export function initStudioSegmentNav() {
  injectSegmentStyles();
  setupNavTabsAndSegments();
  ensureQuestToolbarControls();
  ensureLandscapeDrawerButton();
  ensurePackTabMo2Card();

  // Observe dynamic DOM additions so if #tab-quests or #landscapeDrawer is replaced/injected later, controls stay mounted
  const observer = new MutationObserver(() => {
    ensureQuestToolbarControls();
    ensureLandscapeDrawerButton();
  });
  if (document.body) {
    observer.observe(document.body, { childList: true, subtree: true });
  }
}

// Expose helper API globally
const api = {
  init: initStudioSegmentNav,
  applyV010NavTabLabels,
  setSegment: setStudioSegment,
  syncCanonicalTabStrip,
  getSegment: () => currentSegment,
  triggerQuestItemCloner,
  triggerXrayPreFlightTypecheck,
  triggerPatch5Layers
};
window.StudioSegmentNav = api;
window.studioSegmentNav = api;

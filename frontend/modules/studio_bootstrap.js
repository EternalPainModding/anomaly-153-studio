/** frontend/modules/studio_bootstrap.js  (M2.3 slice 24)
 * Language, tabs, initApp, addons and level lists
 */
"use strict";

import { createStudioStore } from "./store.js";
import "./project_state_sync.js";

if (typeof window !== "undefined") {
  if (!window.createStudioStore) {
    window.createStudioStore = createStudioStore;
  }
  if (!window.studioStore) {
    window.studioStore = window.createStudioStore();
  }
}

let currentLang = 'en';

/** Legacy I18N keys with stale copy; index.html carries the current Export tab labels. */
const LEGACY_I18N_SKIP_DOM_KEYS = new Set([
  'packer_title',
  'packer_desc',
  'packer_out_lbl',
  'btn_build_db',
  'addons_title',
  'addons_desc',
]);

function setLanguage(lang) {
  lang = 'en';
  currentLang = lang;
  window.currentLang = lang;
  if (window.studioI18n) window.studioI18n.setLanguage(lang); // dictionary + state: frontend/modules/i18n.js
  window.studioStorageSet('anomaly_studio_lang', lang); // Paket AQ: session-only + toast if storage blocked
  const dict = window.studioI18n ? window.studioI18n.dictFor() : {};
  const btn = document.getElementById('langEN');
  if (btn) btn.classList.add('active');
  document.querySelectorAll('[data-i18n]').forEach(el => {
    const k = el.getAttribute('data-i18n');
    if (LEGACY_I18N_SKIP_DOM_KEYS.has(k)) return;
    if (dict[k] != null) el.textContent = String(dict[k]);
  });
  document.querySelectorAll('[data-i18n-placeholder]').forEach(el => {
    const k = el.getAttribute('data-i18n-placeholder');
    if (LEGACY_I18N_SKIP_DOM_KEYS.has(k)) return;
    if (dict[k] != null) el.placeholder = String(dict[k]);
  });
}

export function createStub() { return {}; }
if (typeof window !== "undefined") {
  window.setLanguage = setLanguage;
}
if (typeof window !== "undefined") {
  window.addEventListener("DOMContentLoaded", () => {
    if (typeof window.initApp === "function") window.initApp();
  });
}

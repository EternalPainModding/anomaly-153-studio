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

let currentLang = window.studioStorageGet('anomaly_studio_lang', 'en') === 'ru' ? 'ru' : 'en'; // Paket AQ: throwing storage must not abort the inline script
function setLanguage(lang) {
  lang = lang === 'ru' ? 'ru' : 'en';
  currentLang = lang;
  window.currentLang = lang;
  if (window.studioI18n) window.studioI18n.setLanguage(lang); // dictionary + state: frontend/modules/i18n.js
  window.studioStorageSet('anomaly_studio_lang', lang); // Paket AQ: session-only + toast if storage blocked
  const dict = window.studioI18n ? window.studioI18n.dictFor() : {};
  ['en','ru'].forEach(l => {
    const btn = document.getElementById('lang' + l.toUpperCase());
    if (btn) btn.classList.toggle('active', l === lang);
  });
  document.querySelectorAll('[data-i18n]').forEach(el => {
    const k = el.getAttribute('data-i18n');
    if (dict[k] != null) el.textContent = String(dict[k]);
  });
  document.querySelectorAll('[data-i18n-placeholder]').forEach(el => {
    const k = el.getAttribute('data-i18n-placeholder');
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

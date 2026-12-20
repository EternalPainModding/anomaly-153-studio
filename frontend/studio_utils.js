/* =========================================================================
   ANOMALY STUDIO 1.5.3 - SHARED FRONTEND UTILITIES
   Loaded in <head> before every other studio script (and before the
   inline script in index.html) so all modules share one implementation.
   ========================================================================= */
(function (global) {
  "use strict";

  /**
   * Escape a value for safe interpolation into HTML markup, including
   * double-quoted attribute values and <textarea> content.
   *
   * Use this for every piece of game/mod/file/server data that is put
   * into innerHTML. Do NOT use it for plain-text sinks (textContent,
   * alert/confirm, fetch bodies) or for generated file content
   * (Lua/LTX/XML), where escaping would corrupt the output.
   *
   * null/undefined become "" (same as the previous local copy in
   * studio_pro_tabs.js); other falsy values such as 0 or false are
   * stringified instead of being blanked.
   */
  function escapeHtml(value) {
    if (value === null || value === undefined) return "";
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  if (global) global.escapeHtml = escapeHtml;

  /** Backend-Fehlermeldung aus einer JSON-Response ziehen (nie "undefined"). */
  function studioBackendError(data, status) {
    if (data && typeof data === "object") {
      const msg = data.error || data.message_en || data.message || data.detail;
      if (msg) return String(msg);
    }
    return status ? `HTTP ${status}` : "Request failed";
  }
  if (global) global.studioBackendError = studioBackendError;

  /**
   * fetch + JSON + ok-Pruefung in einem Schritt. Wirft mit der
   * Backend-Meldung, wenn HTTP-Status oder data.ok einen Fehler melden,
   * damit Aufrufer keinen Fake-Erfolg anzeigen koennen.
   */
  async function studioFetchJson(url, options) {
    // Phase 1.6 project-generation guard: tag mutating JSON requests
    // with the generation the UI last saw, so a request composed
    // before a project switch is rejected (409) instead of writing
    // into the newly active project.  Existing fields win.
    if (global && options && String(options.method || "GET").toUpperCase() === "POST"
        && typeof options.body === "string"
        && Number.isInteger(global.activeStudioProjectGeneration)) {
      try {
        const payload = JSON.parse(options.body);
        if (payload && typeof payload === "object" && !Array.isArray(payload)
            && payload.project_generation === undefined) {
          payload.project_generation = global.activeStudioProjectGeneration;
          options = Object.assign({}, options, { body: JSON.stringify(payload) });
        }
      } catch (e) { /* non-JSON body: send unchanged */ }
    }
    const res = await fetch(url, options);
    const data = await res.json().catch(() => null);
    if (!res.ok || !data || data.ok === false) {
      throw new Error(studioBackendError(data, res.status));
    }
    return data;
  }
  if (global) global.studioFetchJson = studioFetchJson;

  /**
   * Bounded LRU cache (Phase 1.6 performance): texture/OGF caches used
   * to grow without limit over a long session (every level/model ever
   * touched stayed in RAM/GPU). get() refreshes recency; set() evicts
   * least-recently-used entries past maxEntries via onEvict(key, value)
   * so callers can dispose GPU resources.
   */
  function createLruCache(maxEntries, onEvict) {
    const max = Math.max(1, Math.floor(maxEntries || 128));
    const map = new Map();
    return {
      get(key) {
        if (!map.has(key)) return undefined;
        const value = map.get(key);
        map.delete(key);
        map.set(key, value);
        return value;
      },
      has(key) { return map.has(key); },
      set(key, value) {
        if (map.has(key)) map.delete(key);
        map.set(key, value);
        while (map.size > max) {
          const oldest = map.keys().next().value;
          const evicted = map.get(oldest);
          map.delete(oldest);
          if (typeof onEvict === "function") {
            try { onEvict(oldest, evicted); } catch (e) { /* eviction must not break loading */ }
          }
        }
        return value;
      },
      delete(key) { return map.delete(key); },
      clear() { map.clear(); },
      get size() { return map.size; },
    };
  }
  if (global) global.createLruCache = createLruCache;
  if (typeof module !== "undefined" && module.exports) {
    module.exports = { escapeHtml, studioBackendError, studioFetchJson, createLruCache };
  }
})(typeof window !== "undefined" ? window : null);

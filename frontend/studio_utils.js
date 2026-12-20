/* =========================================================================
   ANOMALY STUDIO 1.5.3 - SHARED FRONTEND UTILITIES
   Loaded in <head> before every other studio script (and before the
   inline script in index.html) so all modules share one implementation.
   ========================================================================= */
(function () {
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

  window.escapeHtml = escapeHtml;

  /** Backend-Fehlermeldung aus einer JSON-Response ziehen (nie "undefined"). */
  function studioBackendError(data, status) {
    if (data && typeof data === "object") {
      const msg = data.error || data.message_en || data.message || data.detail;
      if (msg) return String(msg);
    }
    return status ? `HTTP ${status}` : "Request failed";
  }
  window.studioBackendError = studioBackendError;

  /**
   * fetch + JSON + ok-Pruefung in einem Schritt. Wirft mit der
   * Backend-Meldung, wenn HTTP-Status oder data.ok einen Fehler melden,
   * damit Aufrufer keinen Fake-Erfolg anzeigen koennen.
   */
  async function studioFetchJson(url, options) {
    const res = await fetch(url, options);
    const data = await res.json().catch(() => null);
    if (!res.ok || !data || data.ok === false) {
      throw new Error(studioBackendError(data, res.status));
    }
    return data;
  }
  window.studioFetchJson = studioFetchJson;
})();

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
        if (payload && typeof payload === "object" && !Array.isArray(payload)) {
          if (payload.project_generation === undefined) {
            payload.project_generation = global.activeStudioProjectGeneration;
          }
          if (payload.project === undefined && payload.project_id === undefined
              && global.activeStudioProjectId) {
            payload.project = String(global.activeStudioProjectId);
          }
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

  /**
   * Copy text to the system clipboard, honestly (Paket AK).
   * Resolves {ok:true} only after the clipboard write actually
   * succeeded; a missing clipboard API (insecure context, old
   * browser) or a rejected write resolves {ok:false, error}
   * instead of letting callers toast "Copied" for a copy that
   * never happened.  Empty text is refused: copying "" would
   * silently wipe the user's clipboard.  The clipboard object
   * is injectable for tests.
   */
  async function studioCopyText(text, clipboard) {
    const value = text === null || text === undefined ? "" : String(text);
    if (!value) return { ok: false, error: "nothing to copy (empty text)" };
    const clip = clipboard !== undefined ? clipboard
      : (typeof navigator !== "undefined" ? navigator.clipboard : null);
    if (!clip || typeof clip.writeText !== "function") {
      return { ok: false,
               error: "clipboard API unavailable in this browser/context" };
    }
    try {
      await clip.writeText(value);
      return { ok: true };
    } catch (e) {
      return { ok: false, error: String((e && e.message) || e) };
    }
  }
  if (global) global.studioCopyText = studioCopyText;

  /**
   * Browser-storage access that cannot kill the UI (Paket AQ).
   * localStorage throws in blocked/private contexts and when the
   * quota is full; several top-level reads (language init) and
   * preference writes (inspector width, PIE launch prefs) were
   * unguarded, so a throwing storage aborted whole scripts or
   * silently lost the preference.  Get returns the fallback, set
   * returns false; the first failure per session toasts once that
   * preferences are session-only.  Storage is injectable for tests.
   */
  let _storageWarned = false;
  function _storageWarn(what, e) {
    if (_storageWarned) return;
    _storageWarned = true;
    const msg = "Browser storage unavailable (" + what + ": "
      + String((e && e.message) || e)
      + ") — preferences apply to this session only and will not "
      + "survive a browser restart.";
    if (typeof console !== "undefined") console.warn(msg);
    // The first failure can happen at language init, before the
    // toast system exists; retry briefly instead of losing the
    // only user-visible notice.
    let tries = 0;
    const flush = () => {
      if (global && typeof global.showStudioToast === "function") {
        global.showStudioToast(msg, true);
      } else if (++tries <= 20 && typeof setTimeout === "function") {
        setTimeout(flush, 500);
      }
    };
    flush();
  }
  function studioStorageGet(key, fallback, storage) {
    try {
      const store = storage !== undefined ? storage
        : (typeof localStorage !== "undefined" ? localStorage : null);
      if (!store) throw new Error("localStorage not available");
      const value = store.getItem(key);
      return value === null || value === undefined ? fallback : value;
    } catch (e) {
      _storageWarn("read " + key, e);
      return fallback;
    }
  }
  function studioStorageSet(key, value, storage) {
    try {
      const store = storage !== undefined ? storage
        : (typeof localStorage !== "undefined" ? localStorage : null);
      if (!store) throw new Error("localStorage not available");
      store.setItem(key, String(value));
      return true;
    } catch (e) {
      _storageWarn("write " + key, e);
      return false;
    }
  }
  if (global) {
    global.studioStorageGet = studioStorageGet;
    global.studioStorageSet = studioStorageSet;
  }

  /**
   * In-app confirmation for destructive actions (Paket AK):
   * replaces the last native confirm dialogs so the
   * wording, focus and keyboard behaviour match the rest of
   * the studio (and headless QA can drive it).  Message/title
   * go through textContent only -- object/file names in them
   * must never be parsed as HTML.  Cancel is the focused
   * default, Esc and backdrop click cancel, focus returns to
   * the element that opened it.  Concurrent calls queue
   * instead of stacking.  Without a DOM it resolves false:
   * a destructive action is never auto-confirmed.
   */
  let _confirmChain = Promise.resolve();
  function studioConfirm(options) {
    const opts = options || {};
    const run = () => new Promise((resolve) => {
      if (typeof document === "undefined" || !document.body) {
        resolve(false);
        return;
      }
      const previouslyFocused = document.activeElement;
      const overlay = document.createElement("div");
      overlay.id = "studioConfirmOverlay";
      overlay.style.cssText = "position:fixed;inset:0;z-index:100000;"
        + "background:rgba(2,6,16,0.72);display:flex;"
        + "align-items:center;justify-content:center;";
      const box = document.createElement("div");
      box.setAttribute("role", "alertdialog");
      box.setAttribute("aria-modal", "true");
      box.style.cssText = "background:#202326;border:1px solid #b96a55;"
        + "border-radius:10px;padding:16px 18px;width:min(480px,92vw);"
        + "color:#e9e7de;display:flex;flex-direction:column;gap:10px;";
      const title = document.createElement("div");
      title.id = "studioConfirmTitle";
      title.style.cssText = "font-weight:700;font-size:14px;color:#d29a86;";
      title.textContent = String(opts.title || "Are you sure?");
      const message = document.createElement("div");
      message.id = "studioConfirmMessage";
      message.style.cssText = "font-size:12px;color:#bdbcb2;"
        + "white-space:pre-wrap;word-break:break-word;";
      message.textContent = String(opts.message || "");
      const row = document.createElement("div");
      row.style.cssText = "display:flex;gap:8px;justify-content:flex-end;";
      const cancelBtn = document.createElement("button");
      cancelBtn.id = "studioConfirmCancel";
      cancelBtn.className = "btn";
      cancelBtn.textContent = String(opts.cancelLabel || "Cancel");
      const okBtn = document.createElement("button");
      okBtn.id = "studioConfirmOk";
      okBtn.className = "btn";
      okBtn.style.cssText = "border-color:#b96a55;color:#d29a86;";
      okBtn.textContent = String(opts.confirmLabel || "Confirm");
      row.appendChild(cancelBtn);
      row.appendChild(okBtn);
      box.appendChild(title);
      box.appendChild(message);
      box.appendChild(row);
      overlay.appendChild(box);
      let settled = false;
      const finish = (value) => {
        if (settled) return;
        settled = true;
        document.removeEventListener("keydown", onKey, true);
        overlay.remove();
        if (previouslyFocused
            && typeof previouslyFocused.focus === "function") {
          try { previouslyFocused.focus(); } catch (e) { /* gone */ }
        }
        resolve(value);
      };
      const onKey = (ev) => {
        if (ev.key === "Escape") {
          ev.preventDefault();
          ev.stopPropagation();
          finish(false);
        }
      };
      cancelBtn.addEventListener("click", () => finish(false));
      okBtn.addEventListener("click", () => finish(true));
      overlay.addEventListener("click", (ev) => {
        if (ev.target === overlay) finish(false);
      });
      document.addEventListener("keydown", onKey, true);
      document.body.appendChild(overlay);
      cancelBtn.focus();
    });
    const result = _confirmChain.then(run, run);
    _confirmChain = result.then(() => undefined, () => undefined);
    return result;
  }
  if (global) global.studioConfirm = studioConfirm;

  function isOverlayVisible(el) {
    if (!el) return false;
    const d = el.style && el.style.display;
    if (d === "none") return false;
    if (d === "flex" || d === "block" || d === "grid") return true;
    try {
      return typeof getComputedStyle !== "undefined"
        && getComputedStyle(el).display !== "none";
    } catch (e) {
      return false;
    }
  }

  /**
   * Close open modals, popovers, and floating panels (Esc). Returns true
   * when something visible was dismissed (confirm dialogs manage Esc themselves).
   */
  function studioDismissOverlays(options) {
    const opts = options || {};
    if (typeof document === "undefined" || !document.body) return false;
    if (document.getElementById("studioConfirmOverlay")) return false;

    let dismissed = false;
    const doc = document;

    if (!opts.skipPopovers) {
      const openPopover = doc.querySelector(".studio-popover.studio-popover--open")
        || Array.from(doc.querySelectorAll(".studio-popover")).find((m) =>
          m.style.display === "grid" || m.style.display === "block");
      if (openPopover) dismissed = true;
      if (typeof global.closeAllStudioPopovers === "function") {
        global.closeAllStudioPopovers();
      } else {
        doc.querySelectorAll(".studio-popover").forEach((m) => { m.style.display = "none"; });
      }
    }

    [
      "v010SettingsModal",
      "v010ProjectModal",
      "shortcutsModal",
      "qGraphResetModal",
      "questLogicGuideModal",
      "v010CrossDirPickerModal",
      "modArchivePanel",
    ].forEach((id) => {
      const el = doc.getElementById(id);
      if (isOverlayVisible(el)) {
        el.style.display = "none";
        dismissed = true;
      }
    });

    doc.querySelectorAll("details.rd-overflow-menu[open]").forEach((d) => {
      d.open = false;
      dismissed = true;
    });

    if (!opts.skipEditorCancel) {
      if (global.editorMode === "place" && typeof global.setGizmoMode === "function") {
        global.setGizmoMode("translate");
        dismissed = true;
      }
      if (global.transformControl && typeof global.transformControl.detach === "function") {
        global.transformControl.detach();
      }
    }

    return dismissed;
  }

  function studioInstallGlobalEscape() {
    if (typeof document === "undefined" || !document.addEventListener) return;
    if (global._studioEscapeInstalled) return;
    global._studioEscapeInstalled = true;
    document.addEventListener("keydown", (ev) => {
      if (ev.key !== "Escape" || ev.defaultPrevented) return;
      if (document.getElementById("studioConfirmOverlay")) return;
      if (studioDismissOverlays()) {
        ev.preventDefault();
        ev.stopPropagation();
      }
    }, true);
  }

  if (global) {
    global.studioDismissOverlays = studioDismissOverlays;
    global.studioInstallGlobalEscape = studioInstallGlobalEscape;
    if (typeof document !== "undefined") {
      if (document.readyState === "loading" && document.addEventListener) {
        document.addEventListener("DOMContentLoaded", () => studioInstallGlobalEscape());
      } else {
        studioInstallGlobalEscape();
      }
    }
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = { escapeHtml, studioBackendError, studioFetchJson,
                       createLruCache, studioCopyText, studioConfirm,
                       studioStorageGet, studioStorageSet,
                       studioDismissOverlays, studioInstallGlobalEscape };
  }
})(typeof window !== "undefined" ? window : null);

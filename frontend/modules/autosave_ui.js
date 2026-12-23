/**
 * frontend/modules/autosave_ui.js  (M2.3 slice 12 of the frontend strangler split)
 *
 * Studio autosave UI: toggleable badge, manual save, and a 15s periodic save.
 * Plain ES module: no DOM, no fetch, no localStorage at load time -- all browser
 * access goes through injected getters/callbacks, so it runs headless under Node.
 * In the browser it is exposed as `window.createStudioAutosaveUI`; the monolith
 * (frontend/studio_v010_alpha.js) builds the configured instance at call time and
 * keeps `window.studioAutosaveEnabled` in sync via thin call-time delegates.
 *
 *   const ui = createStudioAutosaveUI({
 *     storage: localStorage,
 *     getBadgeEl: () => document.getElementById("v010AutosaveBadge"),
 *     getCampaignSelect: () => document.getElementById("qCampaignSelect"),
 *     getCurrentLevel: () => window.currentLevel,
 *     isLevelLoading: () => !!window.__levelLoading,
 *     fetchJson: (url, init) => window.fetch(url, init).then(r => r.json().catch(() => ({}))),
 *     showToast: (msg, isError) => window.showStudioToast?.(msg, isError),
 *     t: (key) => tr(key),
 *   });
 *   ui.syncBadgeUI("14:32:01"); ui.toggleAutosave(); ui.startPeriodic();
 *
 * UI strings are English by default; RU is the experimental opt-in language
 * (read from the shared I18N_V010 dictionary via the injected `t`).
 */

"use strict";

// Default translate: identity (EN). The monolith injects `tr`, which reads the
// shared I18N_V010 dictionary (frontend/modules/i18n.js).
const DEFAULT_T = (key) => String(key);

// EN-only toast messages for the enable/disable toggle.
const TOAST_ON_EN = "Meta-Autosave enabled (level/campaign only, every 15s)";
const TOAST_OFF_EN = "Meta-Autosave disabled";
const TOAST_BACKUP_FAIL_EN = "Meta-autosave saved to the backend, but the browser backup could not be written (storage blocked/full).";

export function createStudioAutosaveUI(opts = {}) {
  const {
    storage = null,
    getBadgeEl = () => null,
    getCampaignSelect = () => null,
    getCurrentLevel = () => undefined,
    isLevelLoading = () => false,
    fetchJson = async (_url, _init) => ({ ok: false }),
    showToast = () => {},
    t = DEFAULT_T,
    intervalMs = 15000,
  } = opts;

  let enabled = true;
  try {
    enabled = storage && storage.getItem("anomaly_studio_autosave_enabled") !== "false";
  } catch (e) {
    enabled = true;
  }

  let intervalTimer = null;
  let _backupToastShown = false;

  function styleBadge(el, color, background, border) {
    el.style.color = color;
    el.style.background = background;
    el.style.borderColor = border;
  }

  function syncBadgeUI(lastTimeStr, isError) {
    const el = getBadgeEl();
    if (!el) return;
    if (isError && enabled) {
      styleBadge(el, "#d29a86", "#5b332a", "#8a4a3a");
      el.textContent = t("autosave_error");
    } else if (enabled) {
      styleBadge(el, "#a9b287", "#3e4630", "#51583b");
      el.textContent = lastTimeStr
        ? `${t("autosave_saved")} (${lastTimeStr})`
        : t("autosave_ready");
    } else {
      styleBadge(el, "#a3a49b", "#303438", "#555b57");
      el.textContent = t("autosave_off");
    }
  }

  async function runAutosaveNow() {
    if (isLevelLoading()) return false;
    const switchEpoch =
      (typeof globalThis.captureProjectSwitchEpoch === "function")
        ? globalThis.captureProjectSwitchEpoch()
        : null;
    const boundGeneration =
      (typeof globalThis.activeStudioProjectGeneration === "number")
        ? globalThis.activeStudioProjectGeneration
        : null;
    const boundLevel = getCurrentLevel() || "l01_escape";
    const campaignEl = getCampaignSelect();
    const boundCampaign = campaignEl && campaignEl.value !== undefined
      ? campaignEl.value
      : "tm_escape.ltx";
    const boundProject =
      (typeof globalThis.activeStudioProjectId === "string"
        && globalThis.activeStudioProjectId.trim())
        ? globalThis.activeStudioProjectId.trim()
        : "default";
    const payload = {
      record_undo: false,
      active_level: boundLevel,
      active_campaign: boundCampaign,
      project: boundProject,
    };
    if (boundGeneration !== null) {
      payload.project_generation = boundGeneration;
    }
    let backupFailed = false;
    try {
      storage.setItem("anomaly_studio_autosave_backup", JSON.stringify(payload));
    } catch (e) {
      backupFailed = true;
    }
    try {
      const res = await fetchJson("/api/autosave", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        throw new Error((res && res.error) || (res && res.status != null ? `HTTP ${res.status}` : "HTTP error"));
      }
      const stale = globalThis.rejectIfStaleProjectResponse?.(switchEpoch, "meta-autosave");
      if (stale) return false;
      if (boundGeneration !== null
          && globalThis.activeStudioProjectGeneration !== boundGeneration) {
        return false;
      }
      if ((getCurrentLevel() || "l01_escape") !== boundLevel) return false;
      syncBadgeUI(new Date().toLocaleTimeString(), false);
      if (backupFailed && !_backupToastShown) {
        _backupToastShown = true;
        showToast(TOAST_BACKUP_FAIL_EN, true);
      }
      return true;
    } catch (e) {
      syncBadgeUI(null, true);
      return false;
    }
  }

  function toggleAutosave(forceState) {
    enabled = typeof forceState === "boolean" ? forceState : !enabled;
    let persisted = true;
    try {
      storage.setItem("anomaly_studio_autosave_enabled", enabled ? "true" : "false");
    } catch (e) {
      persisted = false;
    }
    syncBadgeUI();
    const msg =
      (enabled ? TOAST_ON_EN : TOAST_OFF_EN)
      + (persisted ? "" : " (session only -- browser storage unavailable, this choice will not survive a restart)");
    showToast(msg, !persisted);
    if (enabled) {
      runAutosaveNow();
    }
    return enabled;
  }

  function startPeriodic() {
    stopPeriodic();
    intervalTimer = setInterval(async () => {
      if (!enabled) return;
      await runAutosaveNow();
    }, intervalMs);
  }

  function stopPeriodic() {
    if (intervalTimer) {
      clearInterval(intervalTimer);
      intervalTimer = null;
    }
  }

  return {
    get enabled() { return enabled; },
    isEnabled: () => enabled,
    syncBadgeUI,
    runAutosaveNow,
    toggleAutosave,
    startPeriodic,
    stopPeriodic,
  };
}

if (typeof window !== "undefined") {
  window.createStudioAutosaveUI = createStudioAutosaveUI;
}

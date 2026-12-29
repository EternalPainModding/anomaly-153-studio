/**
 * Placed-object undo/redo plumbing (extracted from
 * frontend/studio_v010_alpha.js in R1 -- endless-v02-014-refactor).
 *
 * Owns backendHistorySteps, recordPlacedObjectHistory, seedPlacedObjectHistory,
 * triggerHistoryDirection and jumpStudioHistory.  The classic shell keeps only
 * thin call-time delegates; this ES module is loaded before the shell and
 * publishes its window.* API at load time.  Behaviour is unchanged.
 */

// The monolith shell used to own this call-time delegate; keep it here so
// backendHistorySteps keeps polling the console exactly as before.
const pollConsoleLogs = async () => window.pollConsoleLogs?.();

  // -------------------------------------------------------------------------
  // 7. ONE UNDO / REDO HISTORY (Ctrl+Z / Ctrl+Y) + AUTOSAVE
  // Spawns, quest/dialog graph, static visuals and placed objects all
  // record into window.studioHistory (studio_history.js) in action order.
  // Placed objects keep their state on the backend stack; the history
  // entry below only pops it when its turn comes, exactly once - no
  // tab-based guessing, no double-undo fallback chain.
  // -------------------------------------------------------------------------
  async function backendHistorySteps(direction, entry) {
    const switchEpoch = window.captureProjectSwitchEpoch?.();
    const wanted = Math.max(1, Math.floor(entry.steps || 1));
    let done = 0;
    let last = null;
    for (let i = 0; i < wanted; i += 1) {
      let res;
      try {
        res = await window.studioFetchJson(
          direction === "undo" ? "/api/undo" : "/api/redo",
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({}),
          },
        );
      } catch (err) {
        res = { ok: false, message_en: String(err.message || err) };
      }
      const stale = window.rejectIfStaleProjectResponse?.(switchEpoch, `${direction} step`);
      if (stale) {
        last = stale;
        break;
      }
      if (!res.ok) {
        last = res;
        break;
      }
      done += 1;
      last = res;
      if (res.state) {
        window.placedStudioObjects = (res.state.placed_objects || []).filter(
          (o) => !o.level || o.level === (window.currentLevel || o.level)
        );
        if (res.state.placed_group_state
            && typeof res.state.placed_group_state === "object") {
          window.placedGroupState = res.state.placed_group_state;
        }
        window.selectedStudioObjectIds =
          (window.selectedStudioObjectIds || []).filter((id) =>
            window.placedStudioObjects.some((o) => o.id === id));
      }
    }
    await pollConsoleLogs();
    if (done > 0 && typeof window.renderPlaced3DObjectsOnMap === "function") {
      // B-09/B-10: list + inspector follow undo/redo immediately; a
      // selection that no longer exists must not keep stale values.
      const sel = (window.placedStudioObjects || []).find(
        (o) => o.id === window.selectedStudioObjectId
      );
      if (sel) window.syncInspectorToStudioObject?.(sel);
      else window.selectedStudioObjectId = null;
      window.renderPlaced3DObjectsOnMap();
    }
    if (done === 0) {
      return { ok: false, message: (last && last.message_en) || `Nothing to ${direction}` };
    }
    // Redo/undo of this entry must replay exactly the steps that were
    // actually applied, even if the backend stack ran dry mid-burst.
    entry.steps = done;
    return {
      ok: true,
      partial: done < wanted,
      message: done < wanted ? `Only ${done}/${wanted} placed-object steps could be ${direction === "undo" ? "undone" : "redone"}` : null,
    };
  }

  // Record one already-applied placed-object action. Callers pass the
  // backend step count (1 per placement op) and, for inspector typing, a
  // coalesceKey so a burst becomes a single undo step.
  window.recordPlacedObjectHistory = function (label, opts) {
    if (!window.studioHistory) return false;
    const o = opts || {};
    return window.studioHistory.recordCommand({
      kind: "placed",
      label: label || "Placed object edit",
      steps: o.steps || 1,
      coalesceKey: o.coalesceKey || null,
      coalesceWindowMs: o.coalesceWindowMs,
      undo: (entry) => backendHistorySteps("undo", entry),
      redo: (entry) => backendHistorySteps("redo", entry),
    });
  };

  // After a page reload the backend still holds placed-object undo state.
  // Seed it into the unified history (labels included) instead of keeping
  // a shadow fallback that Ctrl+Z would hit unpredictably. Seeding only
  // happens into an empty history, so it can never reorder fresh edits.
  window.seedPlacedObjectHistory = async function () {
    if (!window.studioHistory || window.studioHistory.state().undoCount > 0) return false;
    try {
      const res = await fetch("/api/undo_state");
      const data = await res.json().catch(() => null);
      if (!res.ok || !data || !data.ok) {
        throw new Error(window.studioBackendError(data, res.status));
      }
      const mk = (cmd) => ({
        kind: "placed",
        label: cmd.action_en || "Placed object edit",
        steps: 1,
        undo: (entry) => backendHistorySteps("undo", entry),
        redo: (entry) => backendHistorySteps("redo", entry),
      });
      return window.studioHistory.seed({
        undo: (data.undo_commands || []).map(mk),
        redo: (data.redo_commands || []).map(mk),
      });
    } catch (e) {
      // Paket AN: was silent -- Ctrl+Z then covered only new edits
      // with no hint that the backend history never seeded.
      window.showStudioToast?.(
        `Undo history could not be loaded (${(e && e.message) || e}) -- `
        + "Ctrl+Z covers new edits only until reload.", true);
      return false;
    }
  };

  async function triggerHistoryDirection(direction) {
    if (!window.studioHistory) return { ok: false, message_en: "History unavailable" };
    const res = direction === "undo" ? await window.studioHistory.undo() : await window.studioHistory.redo();
    if (res.ok) {
      window.showStudioToast?.(
        `${direction === "undo" ? "Undo" : "Redo"}: ${res.label}${res.partial ? ` (${res.message})` : ""}`,
        Boolean(res.partial)
      );
    } else if (res.reason === "busy") {
      // Rapid Ctrl+Z during an async placed-object undo: ignored on
      // purpose, that is what prevents double-undo.
      return { ok: false, message_en: "Undo already in progress" };
    } else if (res.reason === "empty") {
      window.showStudioToast?.(direction === "undo" ? "Nothing to undo" : "Nothing to redo", true);
    } else {
      window.showStudioToast?.(res.message || `Could not ${direction}: ${res.label || ""}`, true);
    }
    return { ok: res.ok, label: res.label, kind: res.kind, message_en: res.message || undefined };
  }

  window.triggerStudioUndo = () => triggerHistoryDirection("undo");
  window.triggerStudioRedo = () => triggerHistoryDirection("redo");

  // Paket AF: history-panel jump. Applies the requested steps through
  // the one history (same path as Ctrl+Z/Y) and reports honestly when
  // a step in between refuses: applied/requested, never fake success.
  window.jumpStudioHistory = async function (direction, steps) {
    if (!window.studioHistory) return { ok: false, message_en: "History unavailable" };
    const res = await window.studioHistory.jump(direction, steps);
    const verb = direction === "undo" ? "Undo" : "Redo";
    if (res.ok) {
      window.showStudioToast?.(
        `${verb}: ${res.applied} step${res.applied === 1 ? "" : "s"} (${res.label || ""})`
      );
    } else if (res.applied > 0) {
      window.showStudioToast?.(
        `${verb} stopped after ${res.applied}/${res.requested} steps` +
          (res.label ? ` at: ${res.label}` : "") +
          (res.message ? ` — ${res.message}` : ""),
        true
      );
    } else if (res.reason === "busy") {
      return { ok: false, message_en: "Undo already in progress" };
    } else {
      window.showStudioToast?.(
        res.message || `Could not ${direction}: ${res.label || "nothing to " + direction}`,
        true
      );
    }
    return res;
  };

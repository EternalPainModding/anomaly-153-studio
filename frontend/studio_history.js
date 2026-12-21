/* =========================================================================
   ANOMALY STUDIO - ONE UNDO/REDO HISTORY FOR EVERY EDITOR WORLD
   -------------------------------------------------------------------------
   Phase 1.6 hardening: spawns (index.html), quest/dialog graph
   (studio_pro_tabs.js), placed 3D objects (backend /api/undo) and static
   level visuals used to keep three parallel histories. Ctrl+Z therefore
   undid whatever the *tab* decided, not the last thing the user did, and
   interleaved edits could not be undone in order.

   This module is the single history. Every mutating action records ONE
   labelled entry here, in the order it happened:

     kind "spawn"   snapshot of currentSpawns      (recordSnapshot)
     kind "graph"   snapshot of quest/dialog graph (recordSnapshot)
     kind "visual"  legacy; static level visuals are inspect-only (no new entries)
     kind "placed"  command delegating to the backend undo stack, which
                    stays the storage for placed-object state; this
                    history only decides *when* it is popped, so a placed
                    action interleaved with spawn/graph edits undoes in
                    the correct order and exactly once.

   The core is DOM-free and loadable under Node (module.exports) so the
   ordering/dedupe/coalesce/reentrancy logic is unit-tested for real
   (tests/test_studio_history.py drives it via node), not string-matched.
   ========================================================================= */
(function (global) {
  "use strict";

  function cloneState(state) {
    if (state === null || typeof state !== "object") return state;
    return JSON.parse(JSON.stringify(state));
  }

  function createStudioHistory(options) {
    const opts = options || {};
    const limit = Math.max(1, Math.floor(opts.limit || 200));
    // Snapshot entries hold a full spawn-list/graph JSON each; 200 of
    // them on a large level would pin hundreds of MB. Cap total bytes
    // too (oldest entries drop first, at least one always stays).
    const maxBytes = Math.max(1024, Math.floor(opts.maxBytes || 32 * 1024 * 1024));
    const onChange = typeof opts.onChange === "function" ? opts.onChange : null;
    const now = typeof opts.now === "function" ? opts.now : () => Date.now();

    let undoStack = [];
    let redoStack = [];
    let busy = false;

    function state() {
      return {
        undoCount: undoStack.length,
        redoCount: redoStack.length,
        undoLabel: undoStack.length ? undoStack[undoStack.length - 1].label : null,
        redoLabel: redoStack.length ? redoStack[redoStack.length - 1].label : null,
        undoEntries: undoStack.map((e) => ({ kind: e.kind, label: e.label })),
        redoEntries: redoStack.map((e) => ({ kind: e.kind, label: e.label })),
        busy,
        snapshotBytes: undoStack.concat(redoStack)
          .reduce((sum, e) => sum + entryBytes(e), 0),
      };
    }

    function emit() {
      if (!onChange) return;
      try {
        onChange(state());
      } catch (err) {
        // A broken button-sync must never break editing itself.
        if (typeof console !== "undefined") console.error("history onChange failed", err);
      }
    }

    function entryBytes(entry) {
      if (entry.type !== "snapshot") return 0;
      let n = 0;
      for (const state of [entry.before, entry.after]) {
        if (state === null || state === undefined) continue;
        n += typeof state === "string" ? state.length : JSON.stringify(state).length;
      }
      return n;
    }

    function trim() {
      while (undoStack.length > limit) undoStack.shift();
      while (redoStack.length > limit) redoStack.shift();
      let total = 0;
      for (const e of undoStack) total += entryBytes(e);
      for (const e of redoStack) total += entryBytes(e);
      while (total > maxBytes && undoStack.length + redoStack.length > 1) {
        const dropped = undoStack.length ? undoStack.shift() : redoStack.shift();
        total -= entryBytes(dropped);
      }
    }

    function checkEntry(kind, label) {
      if (!kind || typeof kind !== "string") throw new TypeError("history entry needs a kind string");
      return { kind, label: String(label || kind), ts: now() };
    }

    /**
     * Record the state BEFORE a mutation. `before` is the snapshot taken
     * now; `capture()` must return the current snapshot at undo/redo time
     * and `restore(snapshot)` must apply one. Identical consecutive
     * snapshots of the same kind are deduped (inspector focus pushes a
     * snapshot per field; focusing without editing must not eat undo
     * steps). Returns true if an entry was recorded.
     */
    function recordSnapshot(spec) {
      if (!spec || typeof spec.capture !== "function" || typeof spec.restore !== "function") {
        throw new TypeError("recordSnapshot needs capture() and restore()");
      }
      const base = checkEntry(spec.kind, spec.label);
      const dedupeKey =
        spec.dedupeKey !== undefined ? String(spec.dedupeKey) : JSON.stringify(spec.before);
      const top = undoStack[undoStack.length - 1];
      if (top && top.kind === base.kind && top.dedupeKey === dedupeKey && redoStack.length === 0) {
        top.label = base.label;
        emit();
        return false;
      }
      const entry = Object.assign(base, {
        type: "snapshot",
        dedupeKey,
        before: cloneState(spec.before),
        after: null,
        capture: spec.capture,
        restore: spec.restore,
      });
      undoStack.push(entry);
      redoStack = [];
      trim();
      emit();
      return true;
    }

    /**
     * Record an already-applied action as undo/redo callbacks (placed
     * objects: the backend owns the state, the callbacks pop its stack).
     * `undo(entry)` / `redo(entry)` may be sync or async and must return
     * false (or {ok:false}) when nothing was applied; the entry then
     * stays put instead of silently vanishing.
     *
     * Coalescing: rapid repeats with the same coalesceKey inside the
     * window (inspector typing = one backend commit per keystroke) merge
     * into the top entry via onCoalesce(prev, next), so one Ctrl+Z undoes
     * the whole burst - the merged entry carries the accumulated backend
     * step count in entry.steps.
     */
    function recordCommand(spec) {
      if (!spec || typeof spec.undo !== "function" || typeof spec.redo !== "function") {
        throw new TypeError("recordCommand needs undo() and redo()");
      }
      const base = checkEntry(spec.kind, spec.label);
      const entry = Object.assign(base, {
        type: "command",
        undo: spec.undo,
        redo: spec.redo,
        steps: Math.max(1, Math.floor(spec.steps || 1)),
        coalesceKey: spec.coalesceKey || null,
      });
      const top = undoStack[undoStack.length - 1];
      const windowMs = spec.coalesceWindowMs === undefined ? 1500 : spec.coalesceWindowMs;
      if (
        entry.coalesceKey &&
        top &&
        top.type === "command" &&
        top.kind === entry.kind &&
        top.coalesceKey === entry.coalesceKey &&
        redoStack.length === 0 &&
        now() - top.ts <= windowMs
      ) {
        if (typeof spec.onCoalesce === "function") spec.onCoalesce(top, entry);
        else top.steps += entry.steps;
        top.label = entry.label;
        top.ts = entry.ts;
        emit();
        return false;
      }
      undoStack.push(entry);
      redoStack = [];
      trim();
      emit();
      return true;
    }

    /**
     * Seed pre-existing entries (backend placed-object stack after a page
     * reload). Only into an empty history: seeding over edits the user
     * already made in this session would corrupt the order.
     */
    function seed(spec) {
      if (undoStack.length || redoStack.length) return false;
      const mk = (list) =>
        (list || []).map((item) => {
          const base = checkEntry(item.kind, item.label);
          return Object.assign(base, {
            type: "command",
            undo: item.undo,
            redo: item.redo,
            steps: Math.max(1, Math.floor(item.steps || 1)),
            coalesceKey: null,
          });
        });
      undoStack = mk(spec && spec.undo);
      redoStack = mk(spec && spec.redo);
      trim();
      emit();
      return true;
    }

    /** Drop entries of the given kinds (level/graph reload invalidates them). */
    function clearKinds(kinds) {
      const drop = new Set(kinds || []);
      const before = undoStack.length + redoStack.length;
      undoStack = undoStack.filter((e) => !drop.has(e.kind));
      redoStack = redoStack.filter((e) => !drop.has(e.kind));
      if (undoStack.length + redoStack.length !== before) emit();
    }

    function clear() {
      if (!undoStack.length && !redoStack.length) return;
      undoStack = [];
      redoStack = [];
      emit();
    }

    async function applyDirection(direction) {
      const from = direction === "undo" ? undoStack : redoStack;
      const to = direction === "undo" ? redoStack : undoStack;
      if (busy) return { ok: false, reason: "busy", label: null, kind: null };
      const entry = from[from.length - 1];
      if (!entry) return { ok: false, reason: "empty", label: null, kind: null };
      busy = true;
      try {
        let result;
        if (entry.type === "snapshot") {
          // Capture the state we are leaving BEFORE restoring, so redo
          // (or a second undo) can return to exactly this point.
          const leaving = cloneState(entry.capture());
          const restored = direction === "undo" ? entry.before : entry.after;
          if (restored === null || restored === undefined) {
            return { ok: false, reason: "no-snapshot", label: entry.label, kind: entry.kind };
          }
          const r = entry.restore(cloneState(restored));
          if (r && typeof r.then === "function") await r;
          if (direction === "undo") entry.after = leaving;
          else entry.before = leaving;
          result = { ok: true };
        } else {
          const fn = direction === "undo" ? entry.undo : entry.redo;
          let r = fn(entry);
          if (r && typeof r.then === "function") r = await r;
          result = r === false ? { ok: false } : r && typeof r === "object" ? r : { ok: true };
        }
        if (!result.ok) {
          return {
            ok: false,
            reason: result.reason || "rejected",
            label: entry.label,
            kind: entry.kind,
            message: result.message || null,
          };
        }
        from.pop();
        to.push(entry);
        trim();
        return {
          ok: true,
          label: entry.label,
          kind: entry.kind,
          partial: Boolean(result.partial),
          message: result.message || null,
          undoCount: undoStack.length,
          redoCount: redoStack.length,
        };
      } catch (err) {
        return {
          ok: false,
          reason: "error",
          label: entry.label,
          kind: entry.kind,
          message: String((err && err.message) || err),
        };
      } finally {
        busy = false;
        emit();
      }
    }

    /**
     * Paket AF: jump several steps at once (history panel click).
     * Steps are applied strictly one after another through the same
     * applyDirection path as Ctrl+Z/Y, so ordering, busy-guard and
     * per-entry rejection behave identically. The first failure stops
     * the jump: entries after it are NOT skipped, and the result says
     * honestly how many of the requested steps were applied.
     */
    async function jump(direction, steps) {
      if (direction !== "undo" && direction !== "redo") {
        return { ok: false, reason: "bad-direction", applied: 0, requested: 0, label: null };
      }
      if (!Number.isInteger(steps) || steps < 1) {
        return { ok: false, reason: "bad-steps", applied: 0, requested: 0, label: null };
      }
      let applied = 0;
      let last = null;
      for (let i = 0; i < steps; i += 1) {
        last = await applyDirection(direction);
        if (!last.ok) break;
        applied += 1;
      }
      return {
        ok: applied === steps,
        partial: applied > 0 && applied < steps,
        applied,
        requested: steps,
        reason: applied === steps ? null : (last && last.reason) || "rejected",
        label: last ? last.label : null,
        kind: last ? last.kind : null,
        message: last ? last.message || null : null,
        undoCount: undoStack.length,
        redoCount: redoStack.length,
      };
    }

    return {
      recordSnapshot,
      recordCommand,
      seed,
      clearKinds,
      clear,
      undo: () => applyDirection("undo"),
      redo: () => applyDirection("redo"),
      jump,
      state,
      canUndo: () => undoStack.length > 0,
      canRedo: () => redoStack.length > 0,
    };
  }

  const api = { createStudioHistory };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }

  if (global && global.document) {
    // Singleton used by every editor module + button sync for all three
    // button pairs (map inspector, quest graph, top bar). All of them now
    // show the same unified counts/labels.
    const syncButtons = (s) => {
      const set = (id, text, label, verb) => {
        const el = global.document.getElementById(id);
        if (!el) return;
        el.textContent = text;
        el.title = label ? `${verb}: ${label} (Ctrl+${verb === "Undo" ? "Z" : "Y"})` : `${verb} (Ctrl+${verb === "Undo" ? "Z" : "Y"})`;
        el.disabled = verb === "Undo" ? s.undoCount === 0 : s.redoCount === 0;
      };
      set("btnUndo", `Undo (${s.undoCount})`, s.undoLabel, "Undo");
      set("btnRedo", `Redo (${s.redoCount})`, s.redoLabel, "Redo");
      set("btnGraphUndo", `Undo (${s.undoCount})`, s.undoLabel, "Undo");
      set("btnGraphRedo", `Redo (${s.redoCount})`, s.redoLabel, "Redo");
      set("btnV010Undo", s.undoCount ? `Undo (${s.undoCount})` : "Undo (Ctrl+Z)", s.undoLabel, "Undo");
      set("btnV010Redo", s.redoCount ? `Redo (${s.redoCount})` : "Redo (Ctrl+Y)", s.redoLabel, "Redo");
      renderHistoryPanel(s);
    };

    // Paket AF: history panel (map inspector). Lists the unified
    // history with kind + label; clicking an entry jumps straight
    // there (undo/redo of every step up to and including it) via
    // window.jumpStudioHistory, which reports partial jumps honestly.
    // Labels can contain user object names, so rows are built with
    // textContent only -- never innerHTML. At most 30 rows per
    // direction are rendered, with an honest footnote (Ctrl+Z/Y
    // still reaches every entry).
    const HISTORY_PANEL_CAP = 30;
    const renderHistoryPanel = (s) => {
      const list = global.document.getElementById("historyList");
      const summary = global.document.getElementById("historySummary");
      if (!list) return;
      if (summary) {
        summary.textContent =
          `History — ${s.undoCount} undo / ${s.redoCount} redo` +
          (s.undoLabel ? ` · next undo: ${s.undoLabel}` : "");
      }
      list.textContent = "";
      const doc = global.document;
      const addSection = (title, entries, direction) => {
        if (!entries.length) return;
        const head = doc.createElement("div");
        head.textContent = title;
        head.style.cssText = "font-size:10px;color:#a3a49b;text-transform:uppercase;margin:6px 0 2px;";
        list.appendChild(head);
        entries.slice(0, HISTORY_PANEL_CAP).forEach((entry, i) => {
          const steps = i + 1;
          const row = doc.createElement("button");
          row.type = "button";
          row.className = "btn";
          row.style.cssText =
            "display:flex;gap:6px;width:100%;text-align:left;padding:3px 6px;" +
            "font-size:11px;margin:1px 0;white-space:nowrap;overflow:hidden;";
          row.title =
            `${direction === "undo" ? "Undo" : "Redo"} ${steps} step${steps === 1 ? "" : "s"} ` +
            `to ${direction === "undo" ? "before" : "after"}: ${entry.label}`;
          const badge = doc.createElement("span");
          badge.textContent = entry.kind;
          badge.style.cssText = "color:#8ab8b8;flex:0 0 auto;";
          const text = doc.createElement("span");
          text.textContent = entry.label;
          text.style.cssText = "overflow:hidden;text-overflow:ellipsis;";
          row.appendChild(badge);
          row.appendChild(text);
          row.disabled = Boolean(s.busy);
          row.addEventListener("click", () => {
            if (typeof global.jumpStudioHistory === "function") {
              global.jumpStudioHistory(direction, steps);
            }
          });
          list.appendChild(row);
        });
        if (entries.length > HISTORY_PANEL_CAP) {
          const note = doc.createElement("div");
          note.textContent =
            `Showing ${direction === "undo" ? "newest" : "next"} ${HISTORY_PANEL_CAP} of ` +
            `${entries.length} ${direction} entries — Ctrl+${direction === "undo" ? "Z" : "Y"} reaches all of them.`;
          note.style.cssText = "font-size:10px;color:#a3a49b;margin:2px 0;";
          list.appendChild(note);
        }
      };
      // Undo: newest first (click = undo up to that entry).
      // Redo stack top is the next redo, so reverse for next-first.
      addSection("Undo (newest first, click to jump)", [...s.undoEntries].reverse(), "undo");
      addSection("Redo (next first, click to jump)", [...s.redoEntries].reverse(), "redo");
      if (!s.undoCount && !s.redoCount) {
        const empty = doc.createElement("div");
        empty.textContent = "No edits yet — placed objects, spawns, graph and visual edits will appear here.";
        empty.style.cssText = "font-size:11px;color:#a3a49b;margin:4px 0;";
        list.appendChild(empty);
      }
    };
    global.StudioHistory = api;
    global.studioHistory = createStudioHistory({ limit: 200, onChange: syncButtons });
    global.syncStudioHistoryButtons = () => syncButtons(global.studioHistory.state());
    if (global.document.readyState === "loading") {
      global.document.addEventListener("DOMContentLoaded", global.syncStudioHistoryButtons);
    }
  }
})(typeof window !== "undefined" ? window : null);

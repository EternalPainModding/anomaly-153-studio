/**
 * frontend/modules/console_panel.js  (M2.3 slice: console/log panel)
 *
 * Persistent collapsible / resizable bottom console & log panel, extracted
 * from frontend/studio_v010_alpha.js (section 4). Plain ES module: no DOM
 * at module load time, no framework -- all browser access goes through the
 * captured `win`, so it loads headless under Node and every behaviour is
 * testable with a fake window (tests/m23_console_panel_node_test.js).
 *
 * In the browser it is exposed as `window.createStudioConsolePanel`
 * (factory) and `window.studioConsolePanel` (singleton), and re-exposes the
 * legacy `window.*` names (`setStudioConsoleCollapsed`, `appendStudioLog`,
 * `pollConsoleLogs`, `syncConsoleExecUi`, `refreshConsoleExecAvailability`,
 * `renderConsoleLogs`, `injectConsolePanel`) that
 * studio_v010_alpha.js, studio_pro_tabs.js and studio_redesign.js still
 * call -- zero dead inline copies, single source of truth for the panel.
 *
 *   const panel = createStudioConsolePanel({ window });
 *   panel.inject();                     // build the DOM panel once
 *   panel.setCollapsed(false);
 *   panel.appendLog("INFO", "Spawn placed.", "Объект размещён", "ui");
 *   panel.poll();                       // GET /api/console_logs?since_id=...
 */

"use strict";

const DEFAULT_POLL_INTERVAL_MS = 2500;
const MAX_CONSOLE_CACHE = 500;

/*
 * Create a console panel. `win` is the browser window (or a test fake) and
 * supplies document, studioFetchJson, showStudioToast, studioCopyText,
 * escapeHtml, currentLang, dispatchEvent and validateCurrentStudioGraph.
 * Everything is pure given `win`, so the module loads under Node without
 * a real window.
 */
export function createStudioConsolePanel(opts = {}) {
  const win = opts.window;
  const doc = win && win.document;
  const fetchJson = opts.fetchJson || (win && win.studioFetchJson);
  const showToast = opts.showToast || (win && win.showStudioToast);
  const copyText = opts.copyText || (win && win.studioCopyText);
  const escapeHtml = opts.escapeHtml || (win && win.escapeHtml);
  const getLang = opts.getLang || (win && (() => String(win.currentLang || "en")));
  const dispatchEvent = opts.dispatchEvent
    || (win && typeof win.dispatchEvent === "function" && ((ev) => win.dispatchEvent(ev)));

  // ---------------- state ----------------
  const consoleLogsCache = [];
  let consoleFilter = "ALL";
  let lastLogId = 0;
  let _pollInFlight = null;
  let _pollQueued = false;
  let _logGeneration = 0;
  let consoleCollapsed = false;
  let studioConsoleExecEnabled = false;
  let _consolePollOutage = false; // toast once per outage

  // ---------------- rendering ----------------
  function renderConsoleLogs() {
    const body = doc && doc.getElementById("studioConsoleBody");
    const badge = doc && doc.getElementById("studioConsoleCountBadge");
    if (!body) return;
    const isRu = getLang() === "ru";
    const filtered = consoleLogsCache.filter((l) => {
      if (consoleFilter === "ALL") return true;
      if (consoleFilter === "SPAWN_CHECK") return l.category === "spawn_check";
      return l.level === consoleFilter;
    });
    if (badge) badge.textContent = String(filtered.length);
    body.innerHTML = filtered
      .map((l) => {
        let color = "#a3a49b";
        if (l.level === "ERROR") color = "#d29a86";
        else if (l.level === "WARN") color = "#d6a055";
        else if (l.category === "spawn_check") color = "#a9b287";
        else if (l.level === "INFO") color = "#8ab8b8";
        const msg = isRu ? (l.msg_ru || l.msg_en) : l.msg_en;
        return `<div style="padding:2px 0;border-bottom:1px solid rgba(30,41,59,0.45);">
          <span style="color:#777873;">[${escapeHtml(l.ts)}]</span>
          <span style="color:${color};font-weight:700;">[${escapeHtml(l.level)}]</span>
          <span style="color:#e9e7de;">${escapeHtml(msg)}</span>
        </div>`;
      })
      .join("");
    body.scrollTop = body.scrollHeight;
  }

  // ---------------- collapse / expand ----------------
  function setCollapsed(collapsed) {
    consoleCollapsed = Boolean(collapsed);
    const panel = doc && doc.getElementById("studioConsolePanel");
    if (!panel) return;
    const expandedH = parseInt(panel.dataset.rdExpandedH || "132", 10) || 132;
    const h = consoleCollapsed ? 34 : expandedH;
    panel.style.height = h + "px";
    if (doc) {
      doc.body.classList.toggle("rd-console-collapsed", consoleCollapsed);
      doc.body.style.paddingBottom = h + "px";
    }
    const btn = doc && doc.getElementById("btnConsoleCollapse");
    if (btn) btn.textContent = consoleCollapsed ? "▲" : "▼";
    const rdBtn = doc && doc.querySelector(".rd-console-toggle");
    if (rdBtn) rdBtn.textContent = consoleCollapsed ? "▸" : "▾";
    if (dispatchEvent && win && win.Event) {
      try { dispatchEvent(new win.Event("resize")); } catch (e) { /* best effort */ }
    }
  }

  function isCollapsed() {
    return consoleCollapsed;
  }

  // ---------------- command bar UI ----------------
  function syncConsoleExecUi() {
    const enabled = Boolean(studioConsoleExecEnabled);
    const inp = doc && doc.getElementById("v010ConsoleCmdInput");
    const execBtn = doc && doc.getElementById("btnConsoleCmdExec");
    const hotBtn = doc && doc.getElementById("btnConsoleHotReload");
    const status = doc && doc.getElementById("studioConsoleExecStatus");
    const roMsg =
      "Interactive console commands are disabled in this session. "
      + "Set ANOMALY_STUDIO_QA=1 on the Studio server to enable exec. "
      + "Log read, filter, copy, and clear stay available.";
    if (inp) {
      inp.disabled = !enabled;
      inp.readOnly = !enabled;
      inp.placeholder = enabled
        ? "quest.complete <id> | quest.reset <id> | quest.abandon <id> | quest.validate | vfs.reload | help"
        : roMsg;
      inp.title = enabled ? "Debug console command" : roMsg;
    }
    if (execBtn) {
      execBtn.disabled = !enabled;
      execBtn.title = enabled ? "Execute debug command" : roMsg;
    }
    if (hotBtn) hotBtn.disabled = false;
    if (status) {
      status.textContent = enabled
        ? "Command execution: enabled (QA mode)."
        : "Command execution: read-only (server QA disabled).";
    }
  }

  async function refreshConsoleExecAvailability() {
    try {
      if (!fetchJson) throw new Error("studioFetchJson unavailable");
      const data = await fetchJson("/api/sdk/manifest");
      studioConsoleExecEnabled = Boolean(
        data && data.capabilities && data.capabilities.console_exec);
    } catch (e) {
      studioConsoleExecEnabled = false;
    }
    syncConsoleExecUi();
  }

  // ---------------- log fetching / streaming ----------------
  async function poll() {
    if (_pollInFlight) {
      _pollQueued = true;
      return _pollInFlight;
    }
    _pollInFlight = (async () => {
      try {
        do {
          _pollQueued = false;
          const generation = _logGeneration;
          if (!fetchJson) throw new Error("studioFetchJson unavailable");
          const data = await fetchJson(`/api/console_logs?since_id=${lastLogId}`);
          if (_consolePollOutage) {
            _consolePollOutage = false;
            showToast && showToast("Console log connection restored.", false);
          }
          if (generation !== _logGeneration) continue;
          if (data && data.boot_id) {
            if (!win._studioBootId) win._studioBootId = data.boot_id;
            else if (win._studioBootId !== data.boot_id) {
              win._studioBootId = data.boot_id;
              if (win.location && typeof win.location.reload === "function") win.location.reload();
              return;
            }
          }
          const fresh = (data && data.logs || []).filter((l) => l.id > lastLogId);
          if (fresh.length) {
            consoleLogsCache.push(...fresh);
            if (consoleLogsCache.length > MAX_CONSOLE_CACHE) {
              consoleLogsCache.splice(0, consoleLogsCache.length - MAX_CONSOLE_CACHE);
            }
            renderConsoleLogs();
          }
          if (data && data.latest_id && data.latest_id > lastLogId) {
            lastLogId = data.latest_id;
          }
        } while (_pollQueued);
      } catch (e) {
        if (!_consolePollOutage) {
          _consolePollOutage = true;
          showToast && showToast(
            `Console logs unavailable (${(e && e.message) || e}) -- `
            + "shown logs may be stale; polling continues.", true);
        }
      } finally {
        _pollInFlight = null;
      }
    })();
    return _pollInFlight;
  }

  // ---------------- append (server -> console) ----------------
  async function appendLog(level, msg_en, msg_ru, category = "ui") {
    try {
      if (!fetchJson) throw new Error("studioFetchJson unavailable");
      await fetchJson("/api/console_logs/append", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ level, msg_en, msg_ru: msg_ru || msg_en, category }),
      });
      await poll();
      return true;
    } catch (e) {
      showToast && showToast(
        `Console log entry was NOT recorded (${(e && e.message) || e}).`, true);
      return false;
    }
  }

  // ---------------- DOM panel ----------------
  function inject() {
    if (doc && doc.getElementById("studioConsolePanel")) return;
    if (!doc) return;
    const panel = doc.createElement("div");
    panel.id = "studioConsolePanel";
    panel.style.cssText =
      "position:fixed;left:0;right:0;bottom:0;height:132px;background:#202326;border-top:2px solid #303438;z-index:9500;display:flex;flex-direction:column;font-family:monospace;box-shadow:0 -6px 20px rgba(0,0,0,0.65);";
    panel.innerHTML = `
      <div id="studioConsoleDragBar" style="height:28px;background:#202326;border-bottom:1px solid #303438;display:flex;align-items:center;justify-content:space-between;padding:0 12px;cursor:ns-resize;user-select:none;">
        <div style="display:flex;align-items:center;gap:8px;">
          <span id="studioConsoleTitleText" style="font-size:11.5px;font-weight:700;color:#8ab8b8;">${escapeHtml(getLang() === "ru" ? "Консоль логов" : "Console Log")}</span>
          <span id="studioConsoleCountBadge" style="font-size:10px;background:#303438;color:#a3a49b;padding:1px 6px;border-radius:4px;">0</span>
        </div>
        <div style="display:flex;align-items:center;gap:4px;">
          <button class="btn console-filter-btn active" data-filter="ALL" style="padding:2px 7px;font-size:10.5px;">${escapeHtml(getLang() === "ru" ? "Все" : "All")}</button>
          <button class="btn console-filter-btn" data-filter="INFO" style="padding:2px 7px;font-size:10.5px;">${escapeHtml(getLang() === "ru" ? "Инфо" : "Info")}</button>
          <button class="btn console-filter-btn" data-filter="WARN" style="padding:2px 7px;font-size:10.5px;">${escapeHtml(getLang() === "ru" ? "ПРЕД." : "Warn")}</button>
          <button class="btn console-filter-btn" data-filter="ERROR" style="padding:2px 7px;font-size:10.5px;">${escapeHtml(getLang() === "ru" ? "ОШИБКА" : "Error")}</button>
          <button class="btn console-filter-btn" data-filter="SPAWN_CHECK" style="padding:2px 7px;font-size:10.5px;color:#a9b287;">${escapeHtml(getLang() === "ru" ? "Проверка" : "Spawn Check")}</button>
          <button class="btn" id="btnConsoleClear" style="padding:2px 7px;font-size:10.5px;margin-left:6px;">${escapeHtml(getLang() === "ru" ? "Очистить" : "Clear")}</button>
          <button class="btn" id="btnConsoleCopy" style="padding:2px 7px;font-size:10.5px;">${escapeHtml(getLang() === "ru" ? "Копировать" : "Copy")}</button>
          <button class="btn" id="btnConsoleCollapse" style="padding:2px 7px;font-size:10.5px;">▼</button>
        </div>
      </div>
      <div id="studioConsoleBody" style="flex:1;overflow-y:auto;padding:8px 12px;font-size:11.5px;line-height:1.5;color:#bdbcb2;"></div>
      <div style="display:flex;flex-direction:column;gap:4px;padding:4px 12px;background:#1d2123;border-top:1px solid #303438;">
        <span id="studioConsoleExecStatus" style="font-size:10.5px;color:#a3a49b;line-height:1.35;"></span>
        <div style="display:flex;align-items:center;gap:6px;">
          <span style="font-size:11px;color:#8ab8b8;font-family:monospace;font-weight:700;">SDK&gt;</span>
          <input id="v010ConsoleCmdInput" type="text" placeholder="quest.complete &lt;id&gt; | quest.reset &lt;id&gt; | quest.abandon &lt;id&gt; | quest.validate | vfs.reload | help" style="flex:1;background:#202326;border:1px solid #3b4044;color:#f0eee6;padding:3px 8px;border-radius:4px;font-size:11px;font-family:monospace;" />
          <button class="btn primary" id="btnConsoleCmdExec" style="padding:2px 10px;font-size:10.5px;">Execute</button>
          <button class="btn" id="btnConsoleHotReload" style="padding:2px 8px;font-size:10.5px;" title="Hot-Reload .db0 VFS and project state">Hot-Reload VFS</button>
        </div>
      </div>
    `;
    doc.body.appendChild(panel);
    doc.body.style.paddingBottom = "132px";

    // Filter buttons
    panel.querySelectorAll(".console-filter-btn").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        panel.querySelectorAll(".console-filter-btn").forEach((b) => b.classList.remove("active", "primary"));
        btn.classList.add("active", "primary");
        consoleFilter = btn.dataset.filter || "ALL";
        renderConsoleLogs();
      });
    });

    const execConsoleCmd = async () => {
      if (!studioConsoleExecEnabled) {
        showToast && showToast(
          "Console command execution is disabled. Set ANOMALY_STUDIO_QA=1 on the Studio server to enable it.",
          true);
        return;
      }
      const inp = doc.getElementById("v010ConsoleCmdInput");
      const raw = (inp && inp.value) ? String(inp.value).trim() : "";
      if (!raw) return;
      if (raw.toLowerCase().startsWith("quest.validate") && typeof validateGraph === "function") {
        await validateGraph();
      } else if (fetchJson) {
        try {
          await fetchJson("/api/console_logs/exec", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ command: raw }),
          });
        } catch (err) {
          showToast && showToast(`Console command failed: ${(err && err.message) || err}`, true);
        }
      }
      if (inp) inp.value = "";
      await poll();
    };
    const execBtn = doc.getElementById("btnConsoleCmdExec");
    if (execBtn) execBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      execConsoleCmd();
    });
    const cmdInp = doc.getElementById("v010ConsoleCmdInput");
    if (cmdInp) cmdInp.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        execConsoleCmd();
      }
    });
    const hotBtn = doc.getElementById("btnConsoleHotReload");
    if (hotBtn) hotBtn.addEventListener("click", async (e) => {
      e.stopPropagation();
      try {
        if (fetchJson) {
          await fetchJson("/api/sdk/hot_reload", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
        }
        showToast && showToast(getLang() === "ru" ? "Горячая перезагрузка VFS выполнена" : "Hot-Reload VFS complete", false);
      } catch (err) {
        showToast && showToast(`Hot-Reload failed: ${(err && err.message) || err}`, true);
      }
      await poll();
    });

    const clearBtn = doc.getElementById("btnConsoleClear");
    if (clearBtn) clearBtn.addEventListener("click", async (e) => {
      e.stopPropagation();
      try {
        if (fetchJson) {
          await fetchJson("/api/console_logs/clear", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: "{}",
          });
        }
        consoleLogsCache.length = 0;
        lastLogId = 0;
        _logGeneration += 1; // discard any pre-clear poll still in flight
        renderConsoleLogs();
        await poll();
      } catch (err) {
        showToast && showToast(`Console clear failed: ${(err && err.message) || err}`, true);
      }
    });

    const copyBtn = doc.getElementById("btnConsoleCopy");
    if (copyBtn) copyBtn.addEventListener("click", async (e) => {
      e.stopPropagation();
      const text = consoleLogsCache
        .map((l) => `[${l.ts}] [${l.level}] ${getLang() === "ru" ? (l.msg_ru || l.msg_en) : l.msg_en}`)
        .join("\n");
      const res = await (copyText ? copyText(text) : { ok: false, error: "no copy" });
      showToast && showToast(res.ok
        ? (getLang() === "ru" ? "Журнал скопирован в буфер обмена" : "Console log copied to clipboard")
        : `Copy failed (${res.error}) -- console log not copied.`, !res.ok);
    });

    const collapseBtn = doc.getElementById("btnConsoleCollapse");
    if (collapseBtn) collapseBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      setCollapsed(!consoleCollapsed);
    });

    // Vertical drag resize on header bar
    const dragBar = doc.getElementById("studioConsoleDragBar");
    let dragging = false, startY = 0, startH = 132;
    if (dragBar) dragBar.addEventListener("mousedown", (e) => {
      if (e.target && e.target.tagName === "BUTTON") return;
      dragging = true;
      startY = e.clientY;
      startH = panel.getBoundingClientRect().height;
      const onMove = (me) => {
        if (!dragging) return;
        const newH = Math.min(480, Math.max(85, startH - (me.clientY - startY)));
        panel.dataset.rdExpandedH = String(Math.round(newH));
        setCollapsed(false);
        panel.style.height = newH + "px";
        doc.body.style.paddingBottom = newH + "px";
      };
      const onUp = () => {
        dragging = false;
        doc.removeEventListener("mousemove", onMove);
        doc.removeEventListener("mouseup", onUp);
        if (dispatchEvent && win && win.Event) {
          try { dispatchEvent(new win.Event("resize")); } catch (ee) { /* best effort */ }
        }
      };
      doc.addEventListener("mousemove", onMove);
      doc.addEventListener("mouseup", onUp);
    });

    panel.dataset.rdExpandedH = "132";
    syncConsoleExecUi();
    refreshConsoleExecAvailability();
    poll();
    setCollapsed(doc.body.classList.contains("rd-console-collapsed"));
  }

  return {
    inject,
    setCollapsed,
    isCollapsed,
    syncConsoleExecUi,
    refreshConsoleExecAvailability,
    renderConsoleLogs,
    poll,
    appendLog,
    get studioConsoleExecEnabled() { return studioConsoleExecEnabled; },
    set studioConsoleExecEnabled(v) { studioConsoleExecEnabled = Boolean(v); },
  };
}

// Browser wiring: factory + singleton + legacy window.* names the monoliths
// still call (studio_v010_alpha.js, studio_pro_tabs.js, studio_redesign.js).
if (typeof window !== "undefined" && !window.createStudioConsolePanel) {
  const studioConsolePanel = createStudioConsolePanel({ window });
  window.createStudioConsolePanel = createStudioConsolePanel;
  window.studioConsolePanel = studioConsolePanel;
  window.setStudioConsoleCollapsed = studioConsolePanel.setCollapsed;
  window.appendStudioLog = studioConsolePanel.appendLog;
  window.syncConsoleExecUi = studioConsolePanel.syncConsoleExecUi;
  window.refreshConsoleExecAvailability = studioConsolePanel.refreshConsoleExecAvailability;
  window.renderConsoleLogs = studioConsolePanel.renderConsoleLogs;
  window.pollConsoleLogs = studioConsolePanel.poll;
  window.injectConsolePanel = studioConsolePanel.inject;
  Object.defineProperty(window, "studioConsoleExecEnabled", {
    get: () => studioConsolePanel.studioConsoleExecEnabled,
    set: (v) => { studioConsolePanel.studioConsoleExecEnabled = Boolean(v); },
    configurable: true,
  });
}

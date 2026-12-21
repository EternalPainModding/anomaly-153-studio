/**
 * Anomaly Studio v0.1.1-alpha — Must-Ship Core Extension (Strictly EN + RU, 0% DE)
 * =================================================================================
 * Author / Credits: EternalPain
 *
 * Implements:
 * 1. Tab Order: Tab #1 = Story, Dialog & Quest Builder (`quests`), Tab #2 = 3D World & Eden Placement (`map`)
 * 2. Resizable Quest/Dialog Right Inspector (`280px..780px` drag splitter + resizable textareas)
 * 3. Client-side & Server-side Hierarchical DAG Auto-Layout (`window.applyStudioHierarchicalDagLayout`)
 * 4. Persistent Collapsible/Resizable Bottom Console / Log Panel (`All`, `Info`, `Warn`, `Error`, `Spawn & Load`)
 * 5. Spawn & Load Check (`Query -> Console`) button & live log streaming
 * 6. Anomaly & MO2 Path Settings Modal (`/api/settings`) + `.db0` Export Modal (`/api/export_db0`)
 * 7. Undo / Redo (`Ctrl+Z` / `Ctrl+Y`) + Autosave (`/api/autosave` every 15s + localStorage backup)
 * 8. Basic 3D Placement (`Place`, `Select`, `Move`, `Rotate/Scale`, `Delete`, `Grid/Terrain Snap`) wired to `/api/placement/action`
 * 9. Full EN + RU Localization (removes all remaining German strings from DOM)
 */
(function () {
  "use strict";

  // 44 MiB raw -> ~58.7 MiB base64, safely below the 64 MiB server body cap.
  const MAX_OGF_UPLOAD_BYTES = 44 * 1024 * 1024;

  window.currentLang = window.studioStorageGet("anomaly_studio_lang", "en") || "en"; // Paket AQ
  if (window.currentLang !== "en" && window.currentLang !== "ru") {
    window.currentLang = "en";
  }

  const I18N_V010 = {
    en: {
      tab_quests: "1. Story, Dialog & Quest Builder",
      tab_map: "2. 3D World & Eden Placement",
      tab_ogf: "3. 3D Asset & OGF Viewer",
      tab_pack: "4. .db0 Export & Spawn Check",
      tab_howto: "5. Handbook & Shortcuts (?)",
      btn_project: "Project: default",
      btn_settings: "Paths & Settings",
      btn_undo: "Undo (Ctrl+Z)",
      btn_redo: "Redo (Ctrl+Y)",
      btn_spawn_check: "Spawn & Load Check",
      btn_export_db0: "Export .db0",
      console_title: "Studio Console & Diagnostic Log (Direct .db0 VFS)",
      console_all: "All",
      console_info: "Info",
      console_warn: "Warn",
      console_error: "Error",
      console_spawn: "Spawn & Load",
      console_clear: "Clear",
      console_copy: "Copy",
      autosave_ready: "Meta-Autosave: ON (Level/Campaign)",
      autosave_saved: "Meta saved (Level/Campaign)",
      autosave_error: "Meta-Autosave: ERROR",
      autosave_off: "Meta-Autosave: OFF",
      place_bar_title: "3D Object Placement (CFORM + AI Node):",
      btn_place_obj: "Place on Terrain",
      btn_move_obj: "Move Selected",
      btn_rot_obj: "Rotate / Scale",
      btn_del_obj: "Delete Selected",
      lbl_snap_grid: "Grid Snap (0.5m)",
      lbl_snap_cform: "Terrain CFORM Snap",
    },
    ru: {
      tab_quests: "1. Квесты, Сюжет и Диалоги",
      tab_map: "2. 3D Мир и Размещение (Eden)",
      tab_ogf: "3. 3D Просмотр Ассетов (.ogf)",
      tab_pack: "4. Экспорт .db0 и Проверка Спавна",
      tab_howto: "5. Справочник и Хоткеи (?)",
      btn_project: "Проект: default",
      btn_settings: "Пути и Настройки",
      btn_undo: "Отмена (Ctrl+Z)",
      btn_redo: "Повтор (Ctrl+Y)",
      btn_spawn_check: "Проверка Спавна и Загрузки",
      btn_export_db0: "Экспорт .db0",
      console_title: "Консоль и Журнал Диагностики (Прямая VFS .db0)",
      console_all: "Все",
      console_info: "Инфо",
      console_warn: "Пред.",
      console_error: "Ошибки",
      console_spawn: "Спавн и Загрузка",
      console_clear: "Очистить",
      console_copy: "Копировать",
      autosave_ready: "Мета-автосохр.: ВКЛ (Level/Campaign)",
      autosave_saved: "Мета сохранена (Level/Campaign)",
      autosave_error: "Мета-автосохр.: ОШИБКА",
      autosave_off: "Мета-автосохр.: ВЫКЛ",
      place_bar_title: "3D Размещение Объектов (CFORM + ИИ-Нода):",
      btn_place_obj: "Разместить",
      btn_move_obj: "Переместить",
      btn_rot_obj: "Поворот / Масштаб",
      btn_del_obj: "Удалить",
      lbl_snap_grid: "Сетка (1м)",
      lbl_snap_cform: "Привязка к CFORM",
    },
  };

  function tr(key) {
    const dict = I18N_V010[window.currentLang] || I18N_V010.en;
    return dict[key] || I18N_V010.en[key] || key;
  }

  // German -> English/Russian DOM scrubber so 0% German remains anywhere in the UI
  const DE_TO_EN_RU = [
    ["Quests & Story", "Quests & Story", "Квесты и Сюжет"],
    ["Dialoge", "Dialogs", "Диалоги"],
    ["Lade-Tipps", "Loadscreen Tips", "Советы Загрузки"],
    ["Kampagne / Storyline (Anomaly 1.5.3):", "Campaign / Storyline (Anomaly 1.5.3):", "Кампания / Сюжет (Anomaly 1.5.3):"],
    ["Suche Quest, Titel, ID oder Lade-Tipp...", "Search quest, title, dialog ID, or tip...", "Поиск квеста, заголовка, ID диалога..."],
    ["Neue Quest-Node", "New Quest Node", "Новый Узел Квеста"],
    ["Lokales Mod-Archiv ausgeben (.zip)", "Export Mod Archive (.zip / .db0)", "Экспорт Архива Мода (.zip / .db0)"],
    ["Quest, Logik & Text-Inspektor", "Quest, Logic & String Inspector", "Инспектор Квестов, Логики и Текстов"],
    ["Wähle links eine Storyline/Quest, einen Dialog oder einen Ladebildschirm-Tipp aus, um Knoten, Pfeil-Verbindungen und Texte (ENG / RUS) zu bearbeiten.", "Select a storyline/quest, dialog, or loadscreen tip on the left to inspect and edit nodes, transitions, and strings (EN / RU).", "Выберите сюжет/квест, диалог или совет слева для редактирования узлов, переходов и текстов (EN / RU)."],
    ["Core Modding Studio", "Core Modding Studio", "Основная Студия Моддинга"],
    ["Alle zeigen", "Show All", "Показать Все"],
    ["Auto-Start nach Spielstart (Test-Modus)", "Auto-Start Quest on Game Launch", "Авто-Старт Квеста при Запуске"],
    ["1-Klick Quest-Item Kloner", "1-Click Quest Item Cloner", "Клонирование Квестового Предмета"],
    ["X-Ray Pre-Flight Typecheck (7 Checks)", "X-Ray Pre-Flight Typecheck", "Предварительная Проверка X-Ray"],
    ["Handbuch & Shortcuts (?)", "Handbook & Shortcuts (?)", "Справочник и Хоткеи (?)"],
    ["8. Handbuch & Shortcuts", "4. Handbook & Shortcuts", "4. Справочник и Хоткеи"],
    ["5. Quests & Dialoge", "1. Story, Dialog & Quest Builder", "1. Квесты, Сюжет и Диалоги"],
    ["3D-Objekt gelöscht.", "3D object deleted.", "3D объект удалён."],
    ["Speichern", "Save", "Сохранить"],
    ["Schließen", "Close", "Закрыть"],
    ["Abbrechen", "Cancel", "Отмена"],
    ["Löschen", "Delete", "Удалить"],
  ];

  function scrubGermanStrings() {
    const isRu = window.currentLang === "ru";
    const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, null);
    let node;
    while ((node = walk.nextNode())) {
      let val = node.nodeValue;
      if (!val || !val.trim()) continue;
      for (const [deStr, enStr, ruStr] of DE_TO_EN_RU) {
        if (val.includes(deStr)) {
          val = val.split(deStr).join(isRu ? ruStr : enStr);
        }
      }
      if (val !== node.nodeValue) node.nodeValue = val;
    }
    document.querySelectorAll("input[placeholder], textarea[placeholder]").forEach((el) => {
      let ph = el.getAttribute("placeholder") || "";
      for (const [deStr, enStr, ruStr] of DE_TO_EN_RU) {
        if (ph.includes(deStr)) {
          ph = ph.split(deStr).join(isRu ? ruStr : enStr);
        }
      }
      el.setAttribute("placeholder", ph);
    });
  }

  // -------------------------------------------------------------------------
  // 1. HIERARCHICAL DAG AUTO-LAYOUT (Client-side for Auto-Layout button)
  // -------------------------------------------------------------------------
  window.applyStudioHierarchicalDagLayout = function (nodes, edges) {
    if (!Array.isArray(nodes) || !nodes.length) return nodes;
    if (typeof window.computeHierarchicalGraphLayout === "function") {
      window.computeHierarchicalGraphLayout(nodes, edges, "tree");
      return nodes;
    }
    const adj = {};
    const inDeg = {};
    nodes.forEach((n) => {
      adj[n.id] = [];
      inDeg[n.id] = 0;
    });
    (edges || []).forEach((e) => {
      if (adj[e.from] && e.to in inDeg && e.from !== e.to) {
        adj[e.from].push(e.to);
        inDeg[e.to] = (inDeg[e.to] || 0) + 1;
      }
    });
    let roots = nodes.filter((n) => n.id === "phr_0" || n.id === "0" || inDeg[n.id] === 0).map((n) => n.id);
    if (!roots.length) roots = [nodes[0].id];

    const depth = {};
    const q = [];
    roots.forEach((r) => {
      depth[r] = 0;
      q.push(r);
    });
    let head = 0;
    while (head < q.length) {
      const u = q[head++];
      const d = depth[u];
      (adj[u] || []).forEach((v) => {
        if (!(v in depth)) {
          depth[v] = d + 1;
          q.push(v);
        }
      });
    }
    let maxD = Math.max(0, ...Object.values(depth));
    nodes.forEach((n) => {
      if (!(n.id in depth)) depth[n.id] = ++maxD;
    });

    const cols = {};
    nodes.forEach((n) => {
      const d = depth[n.id];
      if (!cols[d]) cols[d] = [];
      cols[d].push(n);
    });
    const maxRows = Math.max(1, ...Object.values(cols).map((c) => c.length));
    const yStep = 145;
    const xStep = 340;
    const totalH = maxRows * yStep;

    Object.keys(cols)
      .map(Number)
      .sort((a, b) => a - b)
      .forEach((d) => {
        const colNodes = cols[d];
        const colH = colNodes.length * yStep;
        const topOff = Math.max(50, 50 + Math.floor((totalH - colH) / 2));
        colNodes.forEach((n, rIdx) => {
          n.x = 60 + d * xStep;
          n.y = topOff + rIdx * yStep;
        });
      });
    return nodes;
  };

  // -------------------------------------------------------------------------
  // 2. RESIZABLE QUEST/DIALOG RIGHT INSPECTOR (280px..780px drag handle)
  // -------------------------------------------------------------------------
  function setupResizableQuestInspector() {
    const qTab = document.getElementById("tab-quests");
    if (!qTab) return;
    const rightSidebar = qTab.querySelector(".sidebar-right");
    if (!rightSidebar || document.getElementById("qInspectorSplitter")) return;

    const savedW = parseInt(window.studioStorageGet("anomaly_qinspector_width", "420") || "420", 10); // Paket AQ
    rightSidebar.style.width = Math.min(780, Math.max(280, savedW)) + "px";
    rightSidebar.style.minWidth = "280px";
    rightSidebar.style.maxWidth = "780px";
    rightSidebar.style.position = "relative";
    rightSidebar.style.flexShrink = "0";

    const splitter = document.createElement("div");
    splitter.id = "qInspectorSplitter";
    splitter.title = "Drag to resize Quest/Dialog Inspector (280px - 780px)";
    splitter.style.cssText =
      "position:absolute;left:-5px;top:0;bottom:0;width:10px;cursor:col-resize;z-index:50;background:transparent;display:flex;align-items:center;justify-content:center;";
    splitter.innerHTML = `<div style="width:2px;height:48px;background:#8ab8b8;border-radius:2px;opacity:0.65;"></div>`;
    rightSidebar.appendChild(splitter);

    let dragging = false, startX = 0, startW = 0;
    splitter.addEventListener("mousedown", (e) => {
      e.preventDefault();
      dragging = true;
      startX = e.clientX;
      startW = rightSidebar.getBoundingClientRect().width;
      const onMove = (me) => {
        if (!dragging) return;
        const newW = Math.min(780, Math.max(280, startW - (me.clientX - startX)));
        rightSidebar.style.width = newW + "px";
        window.studioStorageSet("anomaly_qinspector_width", String(Math.round(newW))); // Paket AQ
      };
      const onUp = () => {
        dragging = false;
        window.removeEventListener("mousemove", onMove);
        window.removeEventListener("mouseup", onUp);
      };
      window.addEventListener("mousemove", onMove);
      window.addEventListener("mouseup", onUp);
    });
  }

  // -------------------------------------------------------------------------
  // 3. TAB ORDER: MAKE QUEST BUILDER TAB #1 & 3D WORLD TAB #2 + HEADER BAR
  // -------------------------------------------------------------------------
  function setupTopControlsAndTabOrder() {
    // Reorder Core Tabs so Story/Dialog/Quest Builder is #1 and 3D Map is #2
    const tabsBar = document.querySelector(".nav-tabs");
    const btnQuests = document.getElementById("tabBtnQuests") || document.querySelector('.nav-btn[data-tab="quests"]');
    const btnMap = document.querySelector('.nav-btn[onclick*="map"], .nav-btn[data-tab="map"]');
    const btnOgf = document.querySelector('.nav-btn[onclick*="ogf"], .nav-btn[data-tab="ogf"]');
    const btnPack = document.querySelector('.nav-btn[onclick*="pack"], .nav-btn[data-tab="pack"]');
    const btnHowto = document.getElementById("tabBtnHowto") || document.querySelector('.nav-btn[data-tab="howto"]');

    if (tabsBar && btnQuests && btnMap) {
      btnQuests.textContent = tr("tab_quests");
      btnMap.textContent = tr("tab_map");
      if (btnOgf) {
        btnOgf.textContent = tr("tab_ogf");
        btnOgf.dataset.segment = "core";
        btnOgf.style.display = "inline-flex";
      }
      if (btnPack) btnPack.textContent = tr("tab_pack");
      if (btnHowto) btnHowto.textContent = tr("tab_howto");
      tabsBar.insertBefore(btnQuests, btnMap);
      if (btnOgf && btnPack) tabsBar.insertBefore(btnOgf, btnPack);
    }

    // Hide experimental segment switch buttons in v0.1.1-alpha release view to keep focus 100% on Must-Ship
    document.querySelectorAll('.segment-switch-btn[data-segment="lab"], .segment-switch-btn[data-segment="all"]').forEach((b) => {
      b.style.display = "none";
    });
    document.querySelectorAll('.nav-btn[data-segment="lab"]').forEach((b) => {
      if (b.dataset.tab !== "ogf") b.style.display = "none";
    });

    // Inject v0.1.1-alpha action cluster into header-right
    const hdrRight = document.querySelector(".header-right");
    if (hdrRight && !document.getElementById("v010TopBarCluster")) {
      const cluster = document.createElement("div");
      cluster.id = "v010TopBarCluster";
      cluster.style.cssText = "display:flex;align-items:center;gap:6px;flex-wrap:wrap;";
      cluster.innerHTML = `
        <span id="v010TechDemoBadge" title="Early Alpha / Technical Preview (v0.1.1-alpha) — For testing and evaluation. Always back up your gamedata/MO2 profile." style="font-size:10.5px;color:#d6a055;background:#4a3a20;padding:3px 7px;border-radius:4px;border:1px solid #d6a055;font-weight:700;letter-spacing:0.3px;">ALPHA TECH DEMO v0.1.1</span>
        <button type="button" id="v010AutosaveBadge" title="Meta-Autosave: saves only active level + campaign metadata every 15s (not spawns/quests). Click to toggle." style="cursor:pointer;font-size:11px;color:#a9b287;background:#3e4630;padding:4px 8px;border-radius:4px;border:1px solid #51583b;font-weight:600;">${tr("autosave_ready")}</button>
        <button class="btn" id="btnV010Undo" title="Undo (Ctrl+Z)" style="padding:4px 8px;font-size:11px;">${tr("btn_undo")}</button>
        <button class="btn" id="btnV010Redo" title="Redo (Ctrl+Y)" style="padding:4px 8px;font-size:11px;">${tr("btn_redo")}</button>
        <button class="btn primary" id="btnV010SpawnCheck" style="background:#174b50;border-color:#8ab8b8;color:#f0eee6;padding:4px 10px;font-size:11px;font-weight:700;">${tr("btn_spawn_check")}</button>
        <button class="btn" id="btnV010ProjectMgr" title="Godot-Style Project Manager (project.anomaly) & In-Game Lua Spawn Script Generator" style="background:#174b50;border-color:#8ab8b8;color:#a9c8c4;padding:4px 10px;font-size:11px;font-weight:700;">${tr("btn_project")}</button>
        <button class="btn primary" id="btnV010ExportDb0" style="background:#7d8a5f;border-color:#51583b;color:#2e3527;padding:4px 10px;font-size:11px;font-weight:700;">${tr("btn_export_db0")}</button>
        <button class="btn" id="btnV010Settings" style="padding:4px 10px;font-size:11px;border-color:#c58a3a;color:#d6a055;">${tr("btn_settings")}</button>
      `;
      hdrRight.insertBefore(cluster, hdrRight.firstChild);

      document.getElementById("v010AutosaveBadge")?.addEventListener("click", () => window.toggleStudioAutosave());
      window.syncAutosaveBadgeUI?.();
      document.getElementById("btnV010Undo")?.addEventListener("click", () => window.triggerStudioUndo());
      document.getElementById("btnV010Redo")?.addEventListener("click", () => window.triggerStudioRedo());
      document.getElementById("btnV010SpawnCheck")?.addEventListener("click", () => window.runStudioSpawnLoadCheck());
      document.getElementById("btnV010ProjectMgr")?.addEventListener("click", () => window.openProjectManagerModal());
      document.getElementById("btnV010ExportDb0")?.addEventListener("click", () => window.openExportDb0Modal());
      window.refreshActiveProjectBadge?.();
      document.getElementById("btnV010Settings")?.addEventListener("click", () => window.openStudioSettingsModal());
    }

    // Ensure #langSelect has strictly EN and RU
    const langSel = document.getElementById("langSelect");
    if (langSel) {
      langSel.innerHTML = `
        <option value="en" ${window.currentLang === "en" ? "selected" : ""}>EN (English)</option>
        <option value="ru" ${window.currentLang === "ru" ? "selected" : ""}>RU (Exp)</option>
      `;
      langSel.addEventListener("change", (e) => {
        const newLang = e.target.value === "ru" ? "ru" : "en";
        window.currentLang = newLang;
        window.studioStorageSet("anomaly_studio_lang", newLang); // Paket AQ
        // Paket AM: was silent -- the UI switched language but
        // the backend kept the old one, so the next start (or a
        // settings save) silently reverted it.
        window.studioFetchJson("/api/settings", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ language: newLang }),
        }).catch((err) => {
          window.showStudioToast?.(
            `Language switched in this tab, but saving it failed (${err.message || err}) -- it may revert on restart.`,
            true);
        });
        refreshV010Labels();
        scrubGermanStrings();
        renderConsoleLogs();
      });
    }
  }

  function refreshV010Labels() {
    const mapIds = {
      btnV010Undo: "btn_undo",
      btnV010Redo: "btn_redo",
      btnV010SpawnCheck: "btn_spawn_check",
      btnV010ExportDb0: "btn_export_db0",
      btnV010Settings: "btn_settings",
      studioConsoleTitleText: "console_title",
    };
    Object.entries(mapIds).forEach(([id, k]) => {
      const el = document.getElementById(id);
      if (el) el.textContent = tr(k);
    });
    const btnQuests = document.getElementById("tabBtnQuests") || document.querySelector('.nav-btn[data-tab="quests"]');
    const btnMap = document.querySelector('.nav-btn[onclick*="map"], .nav-btn[data-tab="map"]');
    const btnPack = document.querySelector('.nav-btn[onclick*="pack"], .nav-btn[data-tab="pack"]');
    const btnHowto = document.getElementById("tabBtnHowto") || document.querySelector('.nav-btn[data-tab="howto"]');
    if (btnQuests) btnQuests.textContent = tr("tab_quests");
    if (btnMap) btnMap.textContent = tr("tab_map");
    if (btnPack) btnPack.textContent = tr("tab_pack");
    if (btnHowto) btnHowto.textContent = tr("tab_howto");
  }

  // -------------------------------------------------------------------------
  // 4. PERSISTENT COLLAPSIBLE / RESIZABLE BOTTOM CONSOLE & LOG PANEL
  // -------------------------------------------------------------------------
  let consoleLogsCache = [];
  let consoleFilter = "ALL";
  let lastLogId = 0;
  // B-11: poll single-flight state (see pollConsoleLogs).
  let _pollInFlight = null;
  let _pollQueued = false;
  let _logGeneration = 0;
  let consoleCollapsed = false;
  window.studioConsoleExecEnabled = false;

  window.setStudioConsoleCollapsed = function (collapsed) {
    consoleCollapsed = Boolean(collapsed);
    const panel = document.getElementById("studioConsolePanel");
    document.body.classList.toggle("rd-console-collapsed", consoleCollapsed);
    if (!panel) return;
    const expandedH = parseInt(panel.dataset.rdExpandedH || "132", 10) || 132;
    const h = consoleCollapsed ? 34 : expandedH;
    panel.style.height = h + "px";
    document.body.style.paddingBottom = h + "px";
    const btn = document.getElementById("btnConsoleCollapse");
    if (btn) btn.textContent = consoleCollapsed ? "▲" : "▼";
    const rdBtn = document.querySelector(".rd-console-toggle");
    if (rdBtn) rdBtn.textContent = consoleCollapsed ? "▸" : "▾";
    window.dispatchEvent(new Event("resize"));
  };

  function syncConsoleExecUi() {
    const enabled = Boolean(window.studioConsoleExecEnabled);
    const inp = document.getElementById("v010ConsoleCmdInput");
    const execBtn = document.getElementById("btnConsoleCmdExec");
    const hotBtn = document.getElementById("btnConsoleHotReload");
    const status = document.getElementById("studioConsoleExecStatus");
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
      const data = await window.studioFetchJson("/api/sdk/manifest");
      window.studioConsoleExecEnabled = Boolean(
        data.capabilities && data.capabilities.console_exec);
    } catch (e) {
      window.studioConsoleExecEnabled = false;
    }
    syncConsoleExecUi();
  }

  async function postPlacementAction(body) {
    try {
      return await window.studioFetchJson("/api/placement/action", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
    } catch (e) {
      return { ok: false, error: String((e && e.message) || e) };
    }
  }

  window.computePlacementSnapPoint = function (point) {
    const pt = point && point.clone ? point.clone() : {
      x: Number(point.x) || 0,
      y: Number(point.y) || 0,
      z: Number(point.z) || 0,
    };
    const snapChecked = document.getElementById("chkGridSnap3D")?.checked;
    const snapSelectVal = parseFloat(document.getElementById("gridSnapSelect")?.value || "0");
    const snapStep = snapSelectVal > 0 ? snapSelectVal : (snapChecked ? 0.5 : 0);
    let x = snapStep > 0 ? Math.round(pt.x / snapStep) * snapStep : pt.x;
    let z = snapStep > 0 ? Math.round(pt.z / snapStep) * snapStep : pt.z;
    let y = pt.y;
    const cformSnap = document.getElementById("chkCformSnap3D")?.checked !== false;
    if (cformSnap && typeof window.raycastGroundAt === "function") {
      const gHit = window.raycastGroundAt(x, y, z);
      if (gHit && gHit.point) y = gHit.point.y;
    }
    return {
      x: Number(x.toFixed(3)),
      y: Number(y.toFixed(3)),
      z: Number(z.toFixed(3)),
    };
  };

  function injectConsolePanel() {
    if (document.getElementById("studioConsolePanel")) return;
    const panel = document.createElement("div");
    panel.id = "studioConsolePanel";
    panel.style.cssText =
      "position:fixed;left:0;right:0;bottom:0;height:132px;background:#202326;border-top:2px solid #303438;z-index:9500;display:flex;flex-direction:column;font-family:monospace;box-shadow:0 -6px 20px rgba(0,0,0,0.65);";
    panel.innerHTML = `
      <div id="studioConsoleDragBar" style="height:28px;background:#202326;border-bottom:1px solid #303438;display:flex;align-items:center;justify-content:space-between;padding:0 12px;cursor:ns-resize;user-select:none;">
        <div style="display:flex;align-items:center;gap:8px;">
          <span id="studioConsoleTitleText" style="font-size:11.5px;font-weight:700;color:#8ab8b8;">${tr("console_title")}</span>
          <span id="studioConsoleCountBadge" style="font-size:10px;background:#303438;color:#a3a49b;padding:1px 6px;border-radius:4px;">0</span>
        </div>
        <div style="display:flex;align-items:center;gap:4px;">
          <button class="btn console-filter-btn active" data-filter="ALL" style="padding:2px 7px;font-size:10.5px;">${tr("console_all")}</button>
          <button class="btn console-filter-btn" data-filter="INFO" style="padding:2px 7px;font-size:10.5px;">${tr("console_info")}</button>
          <button class="btn console-filter-btn" data-filter="WARN" style="padding:2px 7px;font-size:10.5px;">${tr("console_warn")}</button>
          <button class="btn console-filter-btn" data-filter="ERROR" style="padding:2px 7px;font-size:10.5px;">${tr("console_error")}</button>
          <button class="btn console-filter-btn" data-filter="SPAWN_CHECK" style="padding:2px 7px;font-size:10.5px;color:#a9b287;">${tr("console_spawn")}</button>
          <button class="btn" id="btnConsoleClear" style="padding:2px 7px;font-size:10.5px;margin-left:6px;">${tr("console_clear")}</button>
          <button class="btn" id="btnConsoleCopy" style="padding:2px 7px;font-size:10.5px;">${tr("console_copy")}</button>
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
    document.body.appendChild(panel);
    document.body.style.paddingBottom = "132px";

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
      if (!window.studioConsoleExecEnabled) {
        window.showStudioToast?.(
          "Console command execution is disabled. Set ANOMALY_STUDIO_QA=1 on the Studio server to enable it.",
          true);
        return;
      }
      const inp = document.getElementById("v010ConsoleCmdInput");
      const raw = (inp?.value || "").trim();
      if (!raw) return;
      if (raw.toLowerCase().startsWith("quest.validate") && typeof window.validateCurrentStudioGraph === "function") {
        await window.validateCurrentStudioGraph();
      } else {
        try {
          await window.studioFetchJson("/api/console_logs/exec", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ command: raw }),
          });
        } catch (err) {
          window.showStudioToast?.(`Console command failed: ${err.message || err}`, true);
        }
      }
      if (inp) inp.value = "";
      await pollConsoleLogs();
    };
    document.getElementById("btnConsoleCmdExec")?.addEventListener("click", (e) => {
      e.stopPropagation();
      execConsoleCmd();
    });
    document.getElementById("v010ConsoleCmdInput")?.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        execConsoleCmd();
      }
    });
    document.getElementById("btnConsoleHotReload")?.addEventListener("click", async (e) => {
      e.stopPropagation();
      try {
        await window.studioFetchJson("/api/sdk/hot_reload", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
        window.showStudioToast?.(window.currentLang === "ru" ? "Горячая перезагрузка VFS выполнена" : "Hot-Reload VFS complete", false);
      } catch (err) {
        window.showStudioToast?.(`Hot-Reload failed: ${err.message || err}`, true);
      }
      await pollConsoleLogs();
    });

    document.getElementById("btnConsoleClear")?.addEventListener("click", async (e) => {
      e.stopPropagation();
      try {
        await window.studioFetchJson("/api/console_logs/clear", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: "{}",
        });
        consoleLogsCache = [];
        lastLogId = 0;
        _logGeneration += 1; // discard any pre-clear poll still in flight
        renderConsoleLogs();
        await pollConsoleLogs();
      } catch (err) {
        window.showStudioToast?.(`Console clear failed: ${err.message || err}`, true);
      }
    });

    document.getElementById("btnConsoleCopy")?.addEventListener("click", async (e) => {
      e.stopPropagation();
      const text = consoleLogsCache
        .map((l) => `[${l.ts}] [${l.level}] ${window.currentLang === "ru" ? l.msg_ru : l.msg_en}`)
        .join("\n");
      // Paket AK: only claim success after the write succeeded.
      const res = await window.studioCopyText(text);
      window.showStudioToast?.(res.ok
        ? (window.currentLang === "ru" ? "Журнал скопирован в буфер обмена" : "Console log copied to clipboard")
        : `Copy failed (${res.error}) — console log not copied.`,
        !res.ok);
    });

    document.getElementById("btnConsoleCollapse")?.addEventListener("click", (e) => {
      e.stopPropagation();
      window.setStudioConsoleCollapsed(!consoleCollapsed);
    });

    // Vertical drag resize on header bar
    const dragBar = document.getElementById("studioConsoleDragBar");
    let dragging = false, startY = 0, startH = 132;
    dragBar.addEventListener("mousedown", (e) => {
      if (e.target.tagName === "BUTTON") return;
      dragging = true;
      startY = e.clientY;
      startH = panel.getBoundingClientRect().height;
      const onMove = (me) => {
        if (!dragging) return;
        const newH = Math.min(480, Math.max(85, startH - (me.clientY - startY)));
        panel.dataset.rdExpandedH = String(Math.round(newH));
        window.setStudioConsoleCollapsed(false);
        panel.style.height = newH + "px";
        document.body.style.paddingBottom = newH + "px";
      };
      const onUp = () => {
        dragging = false;
        window.removeEventListener("mousemove", onMove);
        window.removeEventListener("mouseup", onUp);
        window.dispatchEvent(new Event("resize"));
      };
      window.addEventListener("mousemove", onMove);
      window.addEventListener("mouseup", onUp);
    });

    panel.dataset.rdExpandedH = "132";
    syncConsoleExecUi();
    refreshConsoleExecAvailability();
    pollConsoleLogs();
    window.setStudioConsoleCollapsed(
      document.body.classList.contains("rd-console-collapsed"));
  }

  function renderConsoleLogs() {
    const body = document.getElementById("studioConsoleBody");
    const badge = document.getElementById("studioConsoleCountBadge");
    if (!body) return;
    const isRu = window.currentLang === "ru";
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
        const msg = isRu ? l.msg_ru || l.msg_en : l.msg_en;
        return `<div style="padding:2px 0;border-bottom:1px solid rgba(30,41,59,0.45);">
          <span style="color:#777873;">[${escapeHtml(l.ts)}]</span>
          <span style="color:${color};font-weight:700;">[${escapeHtml(l.level)}]</span>
          <span style="color:#e9e7de;">${escapeHtml(msg)}</span>
        </div>`;
      })
      .join("");
    body.scrollTop = body.scrollHeight;
  }

  // B-11 root cause: pollConsoleLogs had no in-flight guard, so the
  // 2.5s interval poll, the undo handler's poll and the autosave poll
  // could all fetch with the same since_id and each append the same
  // entries ("Undo applied" 3x per click; the undo itself ran once).
  // Now: single-flight with one queued follow-up (a caller that needs
  // fresh logs after its own action still gets them), entries are
  // deduped by id, and a clear invalidates in-flight responses.
  let _consolePollOutage = false; // Paket AN: toast once per outage
  function pollConsoleLogs() {
    if (_pollInFlight) {
      _pollQueued = true;
      return _pollInFlight;
    }
    _pollInFlight = (async () => {
      try {
        do {
          _pollQueued = false;
          const generation = _logGeneration;
          const data = await window.studioFetchJson(
            `/api/console_logs?since_id=${lastLogId}`);
          if (_consolePollOutage) {
            _consolePollOutage = false;
            window.showStudioToast?.("Console log connection restored.", false);
          }
          if (generation !== _logGeneration) continue;
          if (data && data.boot_id) {
            if (!window._studioBootId) window._studioBootId = data.boot_id;
            else if (window._studioBootId !== data.boot_id) {
              window._studioBootId = data.boot_id;
              window.location.reload();
              return;
            }
          }
          const fresh = (data.logs || []).filter((l) => l.id > lastLogId);
          if (fresh.length) {
            consoleLogsCache.push(...fresh);
            if (consoleLogsCache.length > 500) consoleLogsCache.splice(0, consoleLogsCache.length - 500);
            renderConsoleLogs();
          }
          if (data.latest_id && data.latest_id > lastLogId) {
            lastLogId = data.latest_id;
          }
        } while (_pollQueued);
      } catch (e) {
        // Paket AN: was silent -- the console kept showing stale
        // logs as if current while the backend was gone.
        if (!_consolePollOutage) {
          _consolePollOutage = true;
          window.showStudioToast?.(
            `Console logs unavailable (${(e && e.message) || e}) -- `
            + "shown logs may be stale; polling continues.", true);
        }
      } finally {
        _pollInFlight = null;
      }
    })();
    return _pollInFlight;
  }

  window.appendStudioLog = async function (level, msg_en, msg_ru, category = "ui") {
    try {
      await window.studioFetchJson("/api/console_logs/append", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ level, msg_en, msg_ru: msg_ru || msg_en, category }),
      });
      await pollConsoleLogs();
      return true;
    } catch (e) {
      // Paket AN: was silent (and never checked ok) -- the log
      // entry vanished while the caller assumed it was recorded.
      window.showStudioToast?.(
        `Console log entry was NOT recorded (${(e && e.message) || e}).`, true);
      return false;
    }
  };

  // -------------------------------------------------------------------------
  // 5. SPAWN & LOAD CHECK (Query -> Console)
  // -------------------------------------------------------------------------
  window.runStudioSpawnLoadCheck = async function () {
    const level = window.currentLevel || "l01_escape";
    const campaign = document.getElementById("qCampaignSelect")?.value || "tm_escape.ltx";
    const dialog = window.currentDialogId || "inf_trader_buy_transitions";
    try {
      const r = await fetch("/api/spawn_load_check", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ level, campaign, dialog }),
      });
      const res = await r.json().catch(() => null);
      // Paket AM: an ok:false body used to toast "complete:
      // undefined PASS, undefined WARN, undefined FAIL" as a
      // success (fail_count undefined is not > 0).
      if (!r.ok || !res || res.ok === false
          || typeof res.pass_count !== "number") {
        throw new Error(window.studioBackendError(res, r.status));
      }
      await pollConsoleLogs();
      const panel = document.getElementById("studioConsolePanel");
      if (panel && consoleCollapsed) {
        window.setStudioConsoleCollapsed(false);
      }
      const msg =
        window.currentLang === "ru"
          ? `Проверка завершена: ${res.pass_count} УСПЕШНО, ${res.warn_count} ПРЕДУПР., ${res.fail_count} ОШИБОК`
          : `Spawn & Load Check complete: ${res.pass_count} PASS, ${res.warn_count} WARN, ${res.fail_count} FAIL`;
      window.showStudioToast?.(msg, res.fail_count > 0);
      // Paket S QA-06: the pack tab's own result log must show the
      // outcome too, not stay on "Ready..." after its button ran.
      const packLog = document.getElementById("packResultLog");
      if (packLog) {
        const lines = (res.checks || []).map(
          (c) => `[${c.status}] (${c.code || ""}) ${c.msg_en || ""}`.trim());
        packLog.textContent = [msg, ...lines].join("\n");
      }
      return res;
    } catch (e) {
      const packLog = document.getElementById("packResultLog");
      if (packLog) {
        packLog.textContent =
          `Spawn & Load Check failed: ${(e && e.message) || e}. No result -- this is not a PASS.`;
      }
      window.showStudioToast?.("Spawn & Load Check error: " + ((e && e.message) || e), true);
    }
  };

  // -------------------------------------------------------------------------
  // 6. ANOMALY & MO2 PATH SETTINGS MODAL + .DB0 EXPORT MODAL
  // -------------------------------------------------------------------------
  window.openCrossPlatformDirPicker = async function (targetInputId, titleText) {
    let picker = document.getElementById("v010CrossDirPickerModal");
    if (!picker) {
      picker = document.createElement("div");
      picker.id = "v010CrossDirPickerModal";
      picker.style.cssText =
        "position:fixed;inset:0;background:rgba(0,0,0,0.82);z-index:10050;display:flex;align-items:center;justify-content:center;padding:16px;";
      document.body.appendChild(picker);
    }
    const inp = document.getElementById(targetInputId);
    let currentDir = inp ? inp.value.trim() : "";

    async function renderDirView(dirPath) {
      let res;
      try {
        res = await window.studioFetchJson("/api/settings/list_dirs", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ path: dirPath || "" }),
        });
      } catch (err) {
        // Paket AM: was an unhandled rejection -- the picker
        // silently never opened (or kept the previous folder
        // looking current).
        picker.style.display = "flex";
        picker.innerHTML = `<div style="width:520px;max-width:95vw;background:#1d2123;border:1px solid #8a4a3a;border-radius:10px;padding:16px;color:#d29a86;font-size:13px;">
          <strong>Folder list could not be loaded:</strong> ${escapeHtml(err.message || String(err))}<br>
          No folder was selected and nothing was changed.
          <div style="margin-top:12px;display:flex;gap:8px;justify-content:flex-end;">
            <button class="btn" id="btnRetryDirPicker">Retry</button>
            <button class="btn" id="btnCloseDirPickerErr">Close</button>
          </div></div>`;
        document.getElementById("btnRetryDirPicker").onclick =
          () => renderDirView(dirPath);
        document.getElementById("btnCloseDirPickerErr").onclick =
          () => (picker.style.display = "none");
        return;
      }
      currentDir = res.current_path || "";
      const roots = res.roots || [];
      const subdirs = res.subdirs || [];

      picker.style.display = "flex";
      picker.innerHTML = `
        <div style="width:680px;max-width:95vw;max-height:85vh;background:#1d2123;border:1px solid #8ab8b8;border-radius:10px;padding:16px;color:#e9e7de;display:flex;flex-direction:column;gap:10px;box-shadow:0 20px 50px rgba(0,0,0,0.9);">
          <div style="display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid #303438;padding-bottom:8px;">
            <strong style="color:#8ab8b8;font-size:14px;">${escapeHtml(titleText || "Select Folder (Native Linux & Windows Navigator)")}</strong>
            <button class="btn" id="btnCloseDirPicker">Cancel</button>
          </div>
          <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
            <span style="font-size:11px;color:#a3a49b;">Drives / Roots:</span>
            ${roots
              .map(
                (rt) =>
                  `<button class="btn btn-dir-root" data-root="${escapeHtml(rt)}" style="padding:2px 8px;font-size:11px;">${escapeHtml(rt)}</button>`
              )
              .join("")}
            <button class="btn" id="btnDirUp" style="padding:2px 8px;font-size:11px;margin-left:auto;">Up One Level (..)</button>
          </div>
          <div style="display:flex;gap:6px;align-items:center;">
            <input id="inpDirPickerCurrent" type="text" class="search-box" style="flex:1;margin:0;font-family:monospace;font-size:12px;" value="${escapeHtml(currentDir)}">
            <button class="btn" id="btnDirGo" style="padding:4px 10px;font-size:11px;">Go</button>
          </div>
          <div style="flex:1;min-height:240px;max-height:360px;overflow-y:auto;background:#202326;border:1px solid #303438;border-radius:6px;padding:6px;display:flex;flex-direction:column;gap:3px;">
            ${
              subdirs.length === 0
                ? `<div style="padding:12px;color:#777873;font-size:12px;">No subdirectories in this folder.</div>`
                : subdirs
                    .map(
                      (sd) => `
                  <div class="dir-row-item" data-path="${escapeHtml(sd.path)}" style="display:flex;justify-content:space-between;align-items:center;padding:5px 8px;border-radius:4px;cursor:pointer;background:#202326;border:1px solid #303438;font-size:12px;">
                    <span style="font-family:monospace;color:#e9e7de;">[DIR] ${escapeHtml(sd.name)}</span>
                    <span style="font-size:10px;color:#a9b287;">
                      ${sd.is_anomaly_candidate ? "[db/*.db0 detected]" : sd.is_mo2_candidate ? "[MO2 detected]" : ""}
                    </span>
                  </div>`
                    )
                    .join("")
            }
            ${res.truncated
              ? `<div style="padding:8px;color:#a3a49b;font-size:11px;">Showing first ${subdirs.length} of ${res.total_subdirs} subdirectories — type the path above or open a parent folder to reach the rest.</div>`
              : ""}
          </div>
          <div style="display:flex;justify-content:flex-end;gap:8px;padding-top:6px;border-top:1px solid #303438;">
            <button class="btn primary" id="btnSelectThisFolder" style="font-weight:700;">Use This Folder</button>
          </div>
        </div>
      `;

      document.getElementById("btnCloseDirPicker").onclick = () => (picker.style.display = "none");
      document.getElementById("btnDirUp").onclick = () => renderDirView(res.parent_path || currentDir);
      document.getElementById("btnDirGo").onclick = () =>
        renderDirView(document.getElementById("inpDirPickerCurrent").value.trim());
      document.getElementById("btnSelectThisFolder").onclick = () => {
        const chosen = document.getElementById("inpDirPickerCurrent").value.trim() || currentDir;
        if (inp && chosen) inp.value = chosen;
        picker.style.display = "none";
      };
      picker.querySelectorAll(".btn-dir-root").forEach((b) => {
        b.onclick = () => renderDirView(b.getAttribute("data-root"));
      });
      picker.querySelectorAll(".dir-row-item").forEach((row) => {
        row.onclick = () => renderDirView(row.getAttribute("data-path"));
      });
    }

    await renderDirView(currentDir);
  };

  window.openStudioSettingsModal = async function (isFirstRunPrompt = false) {
    let modal = document.getElementById("v010SettingsModal");
    if (!modal) {
      modal = document.createElement("div");
      modal.id = "v010SettingsModal";
      modal.style.cssText =
        "position:fixed;inset:0;background:rgba(0,0,0,0.78);z-index:10030;display:flex;align-items:center;justify-content:center;padding:16px;";
      document.body.appendChild(modal);
    }
    modal.style.display = "flex";
    if (!modal.innerHTML) {
      modal.innerHTML = `<div style="background:#202326;border:1px solid #c58a3a;border-radius:10px;padding:18px 24px;color:#f0eee6;font-size:13px;">Loading Paths & Settings...</div>`;
    }
    let settingsLoaded = true;
    let settingsLoadError = "";
    const [r, modsRes] = await Promise.all([
      fetch("/api/settings")
        .then(async (x) => {
          const d = await x.json().catch(() => null);
          if (!x.ok || !d || !d.settings) {
            throw new Error(window.studioBackendError(d, x.status));
          }
          return d;
        })
        .catch((err) => {
          settingsLoaded = false;
          settingsLoadError = String(err.message || err);
          return {};
        }),
      // Paket AM: a failed importable-mods load used to look
      // exactly like "no mods found -- save a path first".
      fetch("/api/settings/importable_mods")
        .then(async (x) => {
          const d = await x.json().catch(() => null);
          if (!x.ok || !d || d.ok === false || !Array.isArray(d.mods)) {
            throw new Error(window.studioBackendError(d, x.status));
          }
          return d;
        })
        .catch((err) => ({ mods: [], mods_error: String(err.message || err) })),
    ]);
    const st = r.settings || {};
    const val = r.validation || {};
    const importableMods = modsRes.mods || [];
    const importableModsError = modsRes.mods_error || "";
    const isRu = window.currentLang === "ru";
    const showFirstRunBanner = isFirstRunPrompt || !st.first_run_completed || !val.anomaly_valid;

    modal.style.display = "flex";
    modal.innerHTML = `
      <div style="width:760px;max-width:96vw;max-height:92vh;overflow-y:auto;background:#202326;border:1px solid #8ab8b8;border-radius:10px;padding:20px;color:#e9e7de;box-shadow:0 16px 40px rgba(0,0,0,0.85);display:flex;flex-direction:column;gap:12px;">
        <div style="display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid #303438;padding-bottom:10px;">
          <div>
            <h3 style="margin:0;color:#8ab8b8;font-size:16px;">
              ${isRu ? "Настройка Путей, Папок Модов и Импорт из MO2 (Linux и Windows)" : "Workspace Paths, Input/Output Folders & MO2 Mod Importer (Linux & Windows)"}
            </h3>
            <p style="font-size:11.5px;color:#a3a49b;margin:4px 0 0;">
              ${isRu ? "Прямое чтение архивов .db0 из папки игры (распаковка unpacked/ не требуется)." : "Direct .db0 VFS archive reader (zero unpacked/ folder required). Works natively on Linux and Windows."}
            </p>
          </div>
          <button class="btn" id="btnAutoDetectPaths" style="font-size:11px;border-color:#8ab8b8;color:#8ab8b8;">
            ${isRu ? "Авто-Поиск Путей" : "Auto-Detect Paths"}
          </button>
        </div>

        ${
          !settingsLoaded
            ? `<div style="background:#5b332a;border:1px solid #8a4a3a;border-radius:8px;padding:10px 12px;font-size:12px;color:#d29a86;">
                <strong>Settings could not be loaded:</strong> ${escapeHtml(settingsLoadError)}<br>
                Saving is blocked so empty fields cannot overwrite your stored paths. Close and reopen to retry.
              </div>`
            : ""
        }
        ${
          showFirstRunBanner
            ? `<div style="background:#202326;border:1px solid #174b50;border-radius:8px;padding:10px 12px;font-size:12px;color:#a9c8c4;">
                <strong>${isRu ? "Первый запуск Anomaly Studio:" : "First-Launch Setup Wizard:"}</strong>
                ${
                  isRu
                    ? "Укажите путь к S.T.A.L.K.E.R. Anomaly 1.5.3, папку Mod Organizer 2 (опционально) и папки ввода/вывода модов."
                    : "Please verify or select your S.T.A.L.K.E.R. Anomaly 1.5.3 installation path, Mod Organizer 2 (MO2) directory, Addons Input folder, and Mods Output folder."
                }
              </div>`
            : ""
        }

        <!-- 1. Anomaly 1.5.3 Path -->
        <div style="background:#1d2123;border:1px solid #303438;border-radius:8px;padding:10px 12px;">
          <label style="font-size:12px;font-weight:700;color:#bdbcb2;display:block;margin-bottom:4px;">
            1. ${isRu ? "Путь к S.T.A.L.K.E.R. Anomaly 1.5.3 (обязательно):" : "S.T.A.L.K.E.R. Anomaly 1.5.3 Installation Path (Required):"}
          </label>
          <div style="display:flex;gap:6px;align-items:center;">
            <input id="inpSettingAnomalyPath" type="text" class="search-box" style="flex:1;margin:0;" placeholder="C:\Games\Anomaly-1.5.3 or /path/to/Anomaly" value="${escapeHtml(st.anomaly_path || "")}">
            <button class="btn btn-os-browse" data-target="inpSettingAnomalyPath" data-title="Select S.T.A.L.K.E.R. Anomaly 1.5.3 Directory" style="font-size:11px;">Browse (OS)</button>
            <button class="btn btn-tree-browse" data-target="inpSettingAnomalyPath" data-title="Select S.T.A.L.K.E.R. Anomaly 1.5.3 Directory" style="font-size:11px;">Navigator</button>
          </div>
          <div style="font-size:11px;margin-top:4px;color:${val.anomaly_valid ? "#a9b287" : "#d29a86"};">
            ${val.anomaly_valid ? `Valid (${val.anomaly_db0_count} packed .db0 archives detected)` : "Please select a valid Anomaly 1.5.3 root folder containing db/*.db0"}
          </div>
        </div>

        <!-- 2. Mod Organizer 2 (MO2) Path -->
        <div style="background:#1d2123;border:1px solid #303438;border-radius:8px;padding:10px 12px;">
          <label style="font-size:12px;font-weight:700;color:#bdbcb2;display:block;margin-bottom:4px;">
            2. ${isRu ? "Путь к Mod Organizer 2 / MO2 (для импорта и деплоя модов):" : "Mod Organizer 2 (MO2) Path (Optional, for MO2 mod import & direct deployment):"}
          </label>
          <div style="display:flex;gap:6px;align-items:center;">
            <input id="inpSettingMo2Path" type="text" class="search-box" style="flex:1;margin:0;" placeholder="C:\Modding\MO2 or /path/to/MO2" value="${escapeHtml(st.mo2_path || "")}">
            <button class="btn btn-os-browse" data-target="inpSettingMo2Path" data-title="Select Mod Organizer 2 (MO2) Directory" style="font-size:11px;">Browse (OS)</button>
            <button class="btn btn-tree-browse" data-target="inpSettingMo2Path" data-title="Select Mod Organizer 2 (MO2) Directory" style="font-size:11px;">Navigator</button>
          </div>
          <div style="font-size:11px;margin-top:4px;color:${val.mo2_valid ? "#a9b287" : "#d6a055"};">
            ${val.mo2_valid ? `Valid MO2 directory (${val.mo2_mods_Count || 0} mods found in ${escapeHtml(val.mo2_mods_dir)})` : "Optional MO2 root or instance folder"}
          </div>
        </div>

        <!-- 3. Addons / Mods Input Folder -->
        <div style="background:#1d2123;border:1px solid #303438;border-radius:8px;padding:10px 12px;">
          <label style="font-size:12px;font-weight:700;color:#bdbcb2;display:block;margin-bottom:4px;">
            3. ${isRu ? "Входная Папка Аддонов / Модов (Addons / Mods Input Folder):" : "Addons / Mods Input Folder (Source folder for external addons & unpacked mods):"}
          </label>
          <div style="display:flex;gap:6px;align-items:center;">
            <input id="inpSettingAddonsInputPath" type="text" class="search-box" style="flex:1;margin:0;" placeholder="Folder containing unpacked addons/mods to edit or merge" value="${escapeHtml(st.addons_input_path || "")}">
            <button class="btn btn-os-browse" data-target="inpSettingAddonsInputPath" data-title="Select Addons / Mods Input Folder" style="font-size:11px;">Browse (OS)</button>
            <button class="btn btn-tree-browse" data-target="inpSettingAddonsInputPath" data-title="Select Addons / Mods Input Folder" style="font-size:11px;">Navigator</button>
          </div>
          <div style="font-size:11px;margin-top:4px;color:${val.addons_input_valid ? "#a9b287" : "#a3a49b"};">
            ${val.addons_input_valid ? `Ready (${val.addons_input_count || 0} addon folders detected)` : "Will be created automatically on save if it does not exist"}
          </div>
        </div>

        <!-- 4. Mods Output Folder -->
        <div style="background:#1d2123;border:1px solid #303438;border-radius:8px;padding:10px 12px;">
          <label style="font-size:12px;font-weight:700;color:#bdbcb2;display:block;margin-bottom:4px;">
            4. ${isRu ? "Выходная Папка Готовых Модов (Mods Output Folder):" : "Mods Output Folder (Target directory for built .db0 archives & mod packages):"}
          </label>
          <div style="display:flex;gap:6px;align-items:center;">
            <input id="inpSettingModsOutputPath" type="text" class="search-box" style="flex:1;margin:0;" placeholder="Folder where exported .db0 / mod packages are written" value="${escapeHtml(st.mods_output_path || "")}">
            <button class="btn btn-os-browse" data-target="inpSettingModsOutputPath" data-title="Select Mods Output Folder" style="font-size:11px;">Browse (OS)</button>
            <button class="btn btn-tree-browse" data-target="inpSettingModsOutputPath" data-title="Select Mods Output Folder" style="font-size:11px;">Navigator</button>
          </div>
          <div style="font-size:11px;margin-top:4px;color:${val.mods_output_valid ? "#a9b287" : "#a3a49b"};">
            ${val.mods_output_valid ? `Ready (${escapeHtml(st.mods_output_path)})` : "Will be created automatically on save if it does not exist"}
          </div>
        </div>

        <!-- 5. Direct Mod Importer from MO2 / Addons Input Folder -->
        <div style="background:#1d2123;border:1px solid #3b4044;border-radius:8px;padding:10px 12px;">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
            <span style="font-size:12px;font-weight:700;color:#8ab8b8;">
              ${isRu ? "Импорт Модов из Mod Organizer 2 (MO2) или Входной Папки Аддонов" : "Import Mod from Mod Organizer 2 (MO2) or Addons Input Folder"}
            </span>
            <span style="font-size:11px;color:#a3a49b;">${importableMods.length} mods available</span>
          </div>
          <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
            <select id="selImportableMod" class="search-box" style="flex:1;min-width:240px;margin:0;">
              ${
                importableModsError
                  ? `<option value="">-- Mod list could not be loaded (${escapeHtml(importableModsError)}) -- close and reopen Settings to retry --</option>`
                  : importableMods.length === 0
                  ? `<option value="">-- Save MO2 Path or Addons Input Path above to list mods --</option>`
                  : importableMods
                      .map(
                        (m) =>
                          `<option value="${escapeHtml(m.path)}" data-name="${escapeHtml(m.name)}">[${escapeHtml(m.source)}] ${escapeHtml(m.name)} (${m.has_gamedata ? "gamedata" : "root"}${m.db0_count ? ", " + m.db0_count + " .db0" : ""})</option>`
                      )
                      .join("")
              }
            </select>
            <label style="font-size:11px;color:#bdbcb2;display:flex;align-items:center;gap:4px;cursor:pointer;">
              <input type="checkbox" id="chkImportAsNewProj" checked>
              ${isRu ? "Создать как новый проект" : "Create as new Studio project"}
            </label>
            <button class="btn primary" id="btnImportModNow" style="font-size:11px;" ${importableMods.length === 0 ? "disabled" : ""}>
              ${isRu ? "Импортировать Мод" : "Import Selected Mod"}
            </button>
          </div>
        </div>

        <div style="background:#1d2123;border:1px solid #303438;border-radius:8px;padding:10px 12px;">
          <label style="font-size:12px;font-weight:700;color:#bdbcb2;display:block;margin-bottom:6px;">Editor UI</label>
          <label style="display:flex;align-items:flex-start;gap:8px;cursor:pointer;font-size:11.5px;color:#bdbcb2;line-height:1.45;">
            <input type="checkbox" id="chkShowExperimentalLabs" ${
              (window.studioStorageGet
                && window.studioStorageGet("anomaly_studio_show_experimental_labs", "0") === "1")
                ? "checked" : ""}>
            <span>Show experimental / unavailable lab controls (503 stubs such as landscape patcher, NavMesh builder, static prop baker, and texture pipeline). Off by default.</span>
          </label>
        </div>

        <div style="display:flex;justify-content:flex-end;gap:8px;padding-top:6px;border-top:1px solid #303438;">
          <button class="btn" id="btnCloseSettingsModal">${isRu ? "Закрыть" : "Close"}</button>
          <button class="btn primary" id="btnSaveSettingsModal" style="font-weight:700;" ${settingsLoaded ? "" : "disabled title=\"Blocked: settings not loaded\""}>${isRu ? "Сохранить Все Пути и Проверить" : "Save & Validate All Paths"}</button>
        </div>
      </div>
    `;

    document.getElementById("chkShowExperimentalLabs")?.addEventListener("change", (ev) => {
      if (typeof window.setShowExperimentalLabs === "function") {
        window.setShowExperimentalLabs(Boolean(ev.target.checked));
      }
    });

    modal.querySelectorAll(".btn-os-browse").forEach((btn) => {
      btn.onclick = async () => {
        const targetId = btn.getAttribute("data-target");
        const title = btn.getAttribute("data-title") || "Select Folder";
        const inp = document.getElementById(targetId);
        let res;
        try {
          res = await fetch("/api/settings/browse_dir", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ title, initial_dir: inp ? inp.value.trim() : "" }),
          }).then(async (x) => {
            const d = await x.json().catch(() => null);
            if (!d) throw new Error(`HTTP ${x.status} (no JSON response)`);
            return d;
          });
        } catch (err) {
          // Paket AM: was an unhandled rejection; the click
          // simply did nothing.  Fall back to the in-app picker
          // and say why.
          window.showStudioToast?.(
            `Native folder dialog failed (${err.message || err}) -- opening the in-app folder picker instead.`,
            true);
          await window.openCrossPlatformDirPicker(targetId, title);
          return;
        }
        if (res.ok && res.path && inp) {
          inp.value = res.path;
        } else if (!res.cancelled) {
          await window.openCrossPlatformDirPicker(targetId, title);
        }
      };
    });

    modal.querySelectorAll(".btn-tree-browse").forEach((btn) => {
      btn.onclick = async () => {
        const targetId = btn.getAttribute("data-target");
        const title = btn.getAttribute("data-title") || "Select Folder";
        await window.openCrossPlatformDirPicker(targetId, title);
      };
    });

    document.getElementById("btnAutoDetectPaths").onclick = async () => {
      try {
        await window.studioFetchJson("/api/settings", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ auto_detect: true }),
        });
        window.showStudioToast?.("Auto-detected paths on this machine!", false);
        window.openStudioSettingsModal(isFirstRunPrompt);
      } catch (err) {
        window.showStudioToast?.(`Auto-detect failed: ${err.message || err}`, true);
      }
    };

    const btnImport = document.getElementById("btnImportModNow");
    if (btnImport) {
      btnImport.onclick = async () => {
        const sel = document.getElementById("selImportableMod");
        const modPath = sel ? sel.value : "";
        if (!modPath) return;
        const createNew = !!document.getElementById("chkImportAsNewProj")?.checked;
        btnImport.disabled = true;
        btnImport.textContent = "Importing...";
        const res = await fetch("/api/settings/import_mod", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ mod_path: modPath, create_new_project: createNew }),
        }).then(async (x) => {
          const d = await x.json().catch(() => ({}));
          if (!x.ok && d.ok === undefined) d.ok = false;
          if (!x.ok && !d.error) d.error = window.studioBackendError(d, x.status);
          return d;
        }).catch((err) => ({ ok: false, error: String(err.message || err) }));
        await pollConsoleLogs();
        await window.refreshActiveProjectBadge();
        if (res.ok) {
          window.showStudioToast?.(
            "Imported " + res.source_mod_name + " into project " + res.project_id + " (" + res.copied_files + " files)!",
            false
          );
          modal.style.display = "none";
        } else {
          window.showStudioToast?.(res.error || "Import failed", true);
          btnImport.disabled = false;
          btnImport.textContent = "Import Selected Mod";
        }
      };
    }

    document.getElementById("btnCloseSettingsModal").onclick = () => (modal.style.display = "none");
    document.getElementById("btnSaveSettingsModal").onclick = async () => {
      if (!settingsLoaded) {
        window.showStudioToast?.("Save blocked: settings were not loaded.", true);
        return;
      }
      const anomaly_path = document.getElementById("inpSettingAnomalyPath").value.trim();
      const mo2_path = document.getElementById("inpSettingMo2Path").value.trim();
      const addons_input_path = document.getElementById("inpSettingAddonsInputPath").value.trim();
      const mods_output_path = document.getElementById("inpSettingModsOutputPath").value.trim();
      let res;
      try {
        res = await window.studioFetchJson("/api/settings", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            anomaly_path,
            mo2_path,
            addons_input_path,
            mods_output_path,
            language: window.currentLang,
          }),
        });
      } catch (err) {
        window.showStudioToast?.(`Settings save failed: ${err.message || err}`, true);
        return;
      }
      await pollConsoleLogs();
      window.showStudioToast?.(
        res.validation?.anomaly_valid
          ? `Workspace paths saved! (${res.validation.anomaly_db0_count} .db0 archives indexed)`
          : "Warning: Anomaly path has no db/*.db0 archives",
        !res.validation?.anomaly_valid
      );
      modal.style.display = "none";
    };
  };

  window.activeStudioProjectId = "default";
  window.activeStudioProjectGeneration = null;

  window.refreshActiveProjectBadge = async function () {
    try {
      const r = await fetch("/api/projects");
      const data = await r.json().catch(() => null);
      if (!r.ok || !data || !data.ok) {
        // Paket AM: was silent -- the badge kept naming the
        // previous project as if it were confirmed current.
        const btn = document.getElementById("btnV010ProjectMgr");
        if (btn) {
          btn.textContent = (window.currentLang === "ru" ? "Проект: ?" : "Project: ?")
            + " (backend error)";
          btn.title = "Active project could not be loaded ("
            + window.studioBackendError(data, r.status)
            + "). The previous project name is not shown because it may be stale.";
        }
        return;
      }
      if (data && data.ok) {
        window.activeStudioProjectId = data.active_project || "default";
        if (Number.isInteger(data.project_generation)) {
          window.activeStudioProjectGeneration = data.project_generation;
        }
        const btn = document.getElementById("btnV010ProjectMgr");
        const count = data.active_summary?.stats?.placed_objects_count ?? 0;
        if (btn) {
          btn.textContent = (window.currentLang === "ru" ? "Проект: " : "Project: ") + window.activeStudioProjectId + ` (${count})`;
          btn.title = "";
        }
      }
    } catch (e) {
      const btn = document.getElementById("btnV010ProjectMgr");
      if (btn) {
        btn.textContent = (window.currentLang === "ru" ? "Проект: ?" : "Project: ?")
          + " (backend error)";
        btn.title = "Active project could not be loaded ("
          + String((e && e.message) || e)
          + "). The previous project name is not shown because it may be stale.";
      }
    }
  };

  window.runLuaPlacerSimulation = async function (projectId) {
    try {
      const res = await fetch("/api/projects/simulate_lua_spawns", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ project_id: projectId || window.activeStudioProjectId || "default" }),
      }).then(async (r) => {
        const d = await r.json().catch(() => null);
        if (!r.ok || !d || d.ok === false) {
          throw new Error(window.studioBackendError(d, r.status));
        }
        return d;
      });
      await pollConsoleLogs();
      const badge = document.getElementById("lblLuaPlacerStatus3D");
      // Paket AM: the badge used to print "PASS: undefined/
      // undefined" for an ok:false body before the ok check.
      if (badge && res) {
        badge.style.display = "block";
        badge.textContent = `[${res.lua_vm || "Lua VM"}] PASS: ${res.spawned_first_update}/${res.expected_count} ALife entities spawned (0 reload duplicates) -> ${res.script_rel}`
          + ((res.warnings || []).length ? ` | WARNING: ${res.warnings.join(" ")}` : "");
      }
      if (res && res.ok) {
        window.showStudioToast?.(
          `Lua Placer [${res.lua_vm}]: ${res.spawned_first_update} ALife entities spawned, 0 duplicates on reload!`
            + ((res.warnings || []).length ? ` WARNING: ${res.warnings.join(" ")}` : ""),
          Boolean((res.warnings || []).length)
        );
      } else {
        window.showStudioToast?.("Lua Placer simulation warning", true);
      }
      return res;
    } catch (e) {
      const badge = document.getElementById("lblLuaPlacerStatus3D");
      if (badge) {
        badge.style.display = "block";
        badge.textContent =
          `Lua Placer simulation failed: ${(e && e.message) || e}. No PASS result.`;
      }
      window.showStudioToast?.("Lua Placer error: " + ((e && e.message) || e), true);
      return { ok: false, error: String((e && e.message) || e) };
    }
  };

  window.openProjectManagerModal = async function () {
    let modal = document.getElementById("v010ProjectModal");
    if (!modal) {
      modal = document.createElement("div");
      modal.id = "v010ProjectModal";
      modal.style.cssText =
        "position:fixed;inset:0;background:rgba(0,0,0,0.78);z-index:10030;display:flex;align-items:center;justify-content:center;padding:16px;";
      document.body.appendChild(modal);
    }
    modal.style.display = "flex";
    if (!modal.innerHTML) {
      modal.innerHTML = `<div style="background:#202326;border:1px solid #c58a3a;border-radius:10px;padding:18px 24px;color:#f0eee6;font-size:13px;">Loading Project Manager...</div>`;
    }
    const isRu = window.currentLang === "ru";
    let projectLoadError = "";
    const data = await fetch("/api/projects")
      .then(async (r) => {
        const d = await r.json().catch(() => null);
        if (!r.ok || !d || d.ok === false) throw new Error(window.studioBackendError(d, r.status));
        return d;
      })
      .catch((err) => { projectLoadError = String(err.message || err); return {}; });
    if (projectLoadError) {
      modal.innerHTML = `<div style="width:560px;max-width:96vw;background:#202326;border:1px solid #8a4a3a;border-radius:10px;padding:18px;color:#d29a86;font-size:13px;">
        <strong>Project Manager could not be loaded:</strong> ${escapeHtml(projectLoadError)}<br><br>
        No project data is shown and nothing can be saved from this state.
        <div style="margin-top:12px;display:flex;gap:8px;justify-content:flex-end;">
          <button class="btn" id="btnRetryProjectModal">Retry</button>
          <button class="btn" id="btnCloseProjectModalErr">Close</button>
        </div></div>`;
      document.getElementById("btnRetryProjectModal").onclick = () => window.openProjectManagerModal();
      document.getElementById("btnCloseProjectModalErr").onclick = () => (modal.style.display = "none");
      return;
    }
    const act = data.active_summary || {};
    const mf = act.manifest || {};
    const luaInfo = data.lua_spawn_script || {};
    const projects = data.projects || [];

    modal.style.display = "flex";
    modal.innerHTML = `
      <div style="width:940px;max-width:96vw;max-height:90vh;overflow:auto;resize:both;background:#202326;border:1px solid #8ab8b8;border-radius:10px;padding:18px;color:#e9e7de;box-shadow:0 20px 50px rgba(0,0,0,0.85);display:flex;flex-direction:column;gap:14px;">
        <div style="display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid #303438;padding-bottom:10px;">
          <div>
            <h3 style="margin:0;color:#8ab8b8;font-size:16px;">${isRu ? "Менеджер Проектов (project.anomaly) и Генератор Lua Спавна" : "Project Workspace Manager (project.anomaly) & In-Game Lua Spawn Generator"}</h3>
            <div style="font-size:11px;color:#a3a49b;margin-top:3px;">
              ${isRu ? "Базовые архивы Anomaly 1.5.3 (.db0) остаются 100% только для чтения. Каждый проект изолирован в projects/<id>/." : "Base Anomaly 1.5.3 .db0 archives stay 100% read-only. Each mod workspace is isolated in projects/<id>/."}
            </div>
          </div>
          <button class="btn" id="btnCloseProjectModal">${isRu ? "Закрыть" : "Close"}</button>
        </div>

        <div style="display:grid;grid-template-columns:1fr 1fr;gap:14px;">
          <!-- Left: Active Project Manifest & Project List -->
          <div style="background:#1d2123;border:1px solid #303438;border-radius:8px;padding:12px;display:flex;flex-direction:column;gap:8px;">
            <div style="font-size:12px;font-weight:700;color:#8ab8b8;">${isRu ? "Активный Проект (project.anomaly)" : "Active Project Manifest (project.anomaly)"}</div>
            <div style="display:grid;grid-template-columns:110px 1fr;gap:6px;align-items:center;font-size:11.5px;">
              <span style="color:#a3a49b;">Project ID:</span>
              <code style="color:#a9b287;font-weight:700;">projects/${escapeHtml(act.project_id || "default")}/project.anomaly</code>
              <span style="color:#a3a49b;">Title:</span>
              <input id="inpProjTitle" class="search-box" style="margin:0;" value="${escapeHtml(mf.title || "")}">
              <span style="color:#a3a49b;">Version:</span>
              <input id="inpProjVersion" class="search-box" style="margin:0;" value="${escapeHtml(mf.version || "0.1.0")}">
              <span style="color:#a3a49b;">Output .db0:</span>
              <input id="inpProjArchive" class="search-box" style="margin:0;" value="${escapeHtml(mf.archive_name || "zzz_default.db0")}">
            </div>
            <label style="font-size:11px;color:#a3a49b;">${isRu ? "Описание мода:" : "Mod Description:"}</label>
            <textarea id="inpProjDesc" class="search-box" style="width:100%;min-height:52px;resize:both;margin:0;font-family:sans-serif;">${escapeHtml(mf.description || "")}</textarea>
            <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:4px;">
              <button class="btn primary" id="btnSaveProjManifest" style="font-size:11px;">${isRu ? "Сохранить project.anomaly + Lua" : "Save project.anomaly + Generate Lua"}</button>
              <button class="btn" id="btnSnapProjManifest" style="font-size:11px;border-color:#8ab8b8;color:#8ab8b8;">${isRu ? "Создать Снапшот" : "Save Snapshot"}</button>
              <button class="btn primary" id="btnExportProjDb0Now" style="background:#7d8a5f;border-color:#51583b;color:#2e3527;font-size:11px;font-weight:700;">${isRu ? "Собрать .db0 Архив" : "Build & Export .db0"}</button>
            </div>

            <div style="border-top:1px solid #303438;margin-top:6px;padding-top:8px;">
              <div style="font-size:12px;font-weight:700;color:#bdbcb2;margin-bottom:6px;">${isRu ? "Все Проекты (" + projects.length + ")" : "Available Projects (" + projects.length + ")"}</div>
              <div style="max-height:135px;overflow-y:auto;display:flex;flex-direction:column;gap:5px;">
                ${projects
                  .map(
                    (p) => `
                  <div style="display:flex;justify-content:space-between;align-items:center;padding:6px 8px;background:${p.is_active ? "#174b50" : "#202326"};border:1px solid ${p.is_active ? "#8ab8b8" : "#303438"};border-radius:6px;font-size:11px;">
                    <div>
                      <strong style="color:${p.is_active ? "#a9b287" : "#f0eee6"};">${escapeHtml(p.manifest?.title || p.project_id)}</strong>
                      <span style="color:#a3a49b;"> (${escapeHtml(p.project_id)} v${escapeHtml(p.manifest?.version || "0.1.0")})</span>
                      <div style="font-size:10px;color:#777873;">3D Objects: ${p.stats?.placed_objects_count || 0} | Quests: ${p.stats?.quest_edits_count || 0} | Snapshots: ${p.stats?.snapshots_count || 0}</div>
                      ${p.stats_warning ? `<div style="font-size:10px;color:#d6a055;">Counts unreliable: ${escapeHtml(p.stats_warning)}</div>` : ""}
                      ${p.manifest_warning ? `<div style="font-size:10px;color:#d6a055;">Manifest unreliable: ${escapeHtml(p.manifest_warning)}</div>` : ""}
                    </div>
                    ${
                      p.is_active
                        ? `<span style="font-size:10px;background:#3e4630;color:#a9b287;padding:2px 6px;border-radius:4px;font-weight:700;">ACTIVE</span>`
                        : `<button class="btn btn-switch-proj" data-pid="${escapeHtml(p.project_id)}" style="padding:3px 8px;font-size:10.5px;">Switch</button>`
                    }
                  </div>`
                  )
                  .join("")}
              </div>
            </div>

            <!-- Create New Project -->
            <div style="border-top:1px solid #303438;margin-top:4px;padding-top:8px;">
              <div style="font-size:11.5px;font-weight:700;color:#d6a055;margin-bottom:4px;">${isRu ? "Создать Новый Изолированный Проект" : "Create New Isolated Mod Project"}</div>
              <div style="display:grid;grid-template-columns:1fr 1fr auto;gap:6px;">
                <input id="inpNewProjId" class="search-box" style="margin:0;font-size:11px;" placeholder="project_id (e.g. cordon_story)">
                <input id="inpNewProjTitle" class="search-box" style="margin:0;font-size:11px;" placeholder="Mod Title">
                <button class="btn primary" id="btnCreateNewProj" style="padding:4px 10px;font-size:11px;">+ Create</button>
              </div>
            </div>
          </div>

          <!-- Right: Live In-Game Lua Spawn Script Generator -->
          <div style="background:#1d2123;border:1px solid #303438;border-radius:8px;padding:12px;display:flex;flex-direction:column;gap:8px;">
            <div style="display:flex;justify-content:space-between;align-items:center;">
              <div>
                <div style="font-size:12px;font-weight:700;color:#a9b287;">${isRu ? "Генератор Lua-Скрипта Спавна в Игре" : "In-Game ALife Lua Spawn Script Generator"}</div>
                <code id="lblLuaScriptRelPath" style="font-size:10.5px;color:#a3a49b;">${escapeHtml(luaInfo.script_rel || "gamedata/scripts/mod_studio_spawns_default.script")} (${luaInfo.entity_count || 0} entities)</code>
              </div>
              <div style="display:flex;gap:6px;">
                <button class="btn" id="btnRegenLuaSpawn" style="padding:3px 8px;font-size:10.5px;">Refresh Lua</button>
                <button class="btn primary" id="btnSimLuaSpawnModal" style="padding:3px 8px;font-size:10.5px;background:#51583b;border-color:#7d8a5f;color:#f0eee6;">Simulate ALife VM</button>
                <button class="btn primary" id="btnCopyLuaSpawn" style="padding:3px 8px;font-size:10.5px;">Copy .script</button>
              </div>
            </div>
            <textarea id="txtLuaSpawnPreview" spellcheck="false" style="flex:1;width:100%;min-height:330px;resize:both;background:#202326;color:#a9b287;border:1px solid #3b4044;border-radius:6px;padding:10px;font-family:monospace;font-size:11px;line-height:1.45;">${escapeHtml(luaInfo.lua_code || "")}</textarea>
            <div style="font-size:10.5px;color:#a3a49b;">
              ${isRu ? "Этот скрипт автоматически упаковывается в .db0 и спавнит все размещённые в 3D-редакторе объекты один раз на сохранение через alife_create(section, pos, lvid, gvid)." : "Automatically packed into your .db0 build. Spawns all placed 3D objects once per savegame via alife_create(section, pos, lvid, gvid) with exact rotation and story_id."}
            </div>
          </div>
        </div>
      </div>
    `;

    document.getElementById("btnCloseProjectModal").onclick = () => (modal.style.display = "none");

    document.getElementById("btnSaveProjManifest").onclick = async () => {
      const payload = {
        project_id: act.project_id || "default",
        title: document.getElementById("inpProjTitle").value.trim(),
        version: document.getElementById("inpProjVersion").value.trim(),
        archive_name: document.getElementById("inpProjArchive").value.trim(),
        description: document.getElementById("inpProjDesc").value.trim(),
        create_snapshot: false,
      };
      let res;
      try {
        res = await window.studioFetchJson("/api/projects/save", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
      } catch (err) {
        window.showStudioToast?.(`Project save failed: ${err.message || err}`, true);
        return;
      }
      await pollConsoleLogs();
      await window.refreshActiveProjectBadge();
      if (res.lua_spawn_script) {
        document.getElementById("txtLuaSpawnPreview").value = res.lua_spawn_script.lua_code || "";
      }
      window.showStudioToast?.("Saved project.anomaly & updated Lua spawn script!", false);
    };

    document.getElementById("btnSnapProjManifest").onclick = async () => {
      let res;
      try {
        res = await window.studioFetchJson("/api/projects/save", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            project_id: act.project_id || "default",
            title: document.getElementById("inpProjTitle").value.trim(),
            version: document.getElementById("inpProjVersion").value.trim(),
            archive_name: document.getElementById("inpProjArchive").value.trim(),
            description: document.getElementById("inpProjDesc").value.trim(),
            create_snapshot: true,
            snapshot_label: "manual",
          }),
        });
      } catch (err) {
        window.showStudioToast?.(`Snapshot failed: ${err.message || err}`, true);
        return;
      }
      await pollConsoleLogs();
      window.showStudioToast?.(`Snapshot saved: ${res.snapshot_created || "ok"}`, false);
      window.openProjectManagerModal();
    };

    document.getElementById("btnExportProjDb0Now").onclick = async () => {
      await window.openExportDb0Modal(
        act.project_id || "default",
        document.getElementById("inpProjArchive").value.trim()
      );
    };

    document.getElementById("btnSimLuaSpawnModal").onclick = async () => {
      const simRes = await window.runLuaPlacerSimulation(act.project_id || "default");
      if (simRes && simRes.lua_code) {
        const ta = document.getElementById("txtLuaSpawnPreview");
        if (ta) ta.value = simRes.lua_code;
      }
    };
    document.getElementById("btnRegenLuaSpawn").onclick = async () => {
      // Paket AM: ok:false was silent and a network failure an
      // unhandled rejection -- the old preview stayed looking
      // freshly generated.
      let res;
      try {
        res = await window.studioFetchJson("/api/projects/generate_lua_spawns", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ project_id: act.project_id || "default" }),
        });
      } catch (err) {
        window.showStudioToast?.(
          `Lua spawn script was NOT regenerated: ${err.message || err} -- the preview still shows the previous script.`,
          true);
        return;
      }
      document.getElementById("txtLuaSpawnPreview").value = res.lua_code || "";
      document.getElementById("lblLuaScriptRelPath").textContent = `${res.script_rel} (${res.entity_count} entities)`;
      window.showStudioToast?.(`Generated ${res.script_rel} (${res.entity_count} entities)`
        + ((res.warnings || []).length ? ` WARNING: ${res.warnings.join(" ")}` : ""),
        Boolean((res.warnings || []).length));
    };

    document.getElementById("btnCopyLuaSpawn").onclick = async () => {
      const code = document.getElementById("txtLuaSpawnPreview")?.value || "";
      const res = await window.studioCopyText(code);
      window.showStudioToast?.(res.ok
        ? "Copied Lua spawn script to clipboard!"
        : `Copy failed (${res.error}) — select the script text and copy it manually.`,
        !res.ok);
    };

    document.getElementById("btnCreateNewProj").onclick = async () => {
      const project_id = document.getElementById("inpNewProjId").value.trim();
      const title = document.getElementById("inpNewProjTitle").value.trim() || project_id;
      if (!project_id) {
        window.showStudioToast?.("Please enter a Project ID", true);
        return;
      }
      try {
        await window.flushQuestGraphPersistence?.();
        await window.studioFetchJson("/api/projects/create", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ project_id, title, switch_to: true }),
        });
      } catch (err) {
        window.showStudioToast?.(`Project create failed: ${err.message || err}`, true);
        return;
      }
      window.resetQuestGraphForProjectSwitch?.();
      await pollConsoleLogs();
      await window.refreshActiveProjectBadge();
      window.refreshPlacedObjectsForLevel?.(window.currentLevel || "l01_escape");
      window.showStudioToast?.(`Created & switched to project '${project_id}'`, false);
      window.openProjectManagerModal();
    };

    modal.querySelectorAll(".btn-switch-proj").forEach((btn) => {
      btn.onclick = async () => {
        const pid = btn.getAttribute("data-pid");
        try {
          await window.flushQuestGraphPersistence?.();
          await window.studioFetchJson("/api/projects/switch", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ project_id: pid }),
          });
        } catch (err) {
          window.showStudioToast?.(`Project switch failed: ${err.message || err}`, true);
          return;
        }
        window.resetQuestGraphForProjectSwitch?.();
        await pollConsoleLogs();
        await window.refreshActiveProjectBadge();
        window.refreshPlacedObjectsForLevel?.(window.currentLevel || "l01_escape");
        window.showStudioToast?.(`Switched active project to '${pid}'`, false);
        window.openProjectManagerModal();
      };
    });
  };

  window.openExportDb0Modal = async function (customProjId, customArchiveName) {
    const isRu = window.currentLang === "ru";
    const projId = customProjId || window.activeStudioProjectId || "default";
    const archName = customArchiveName || `zzz_${projId.toLowerCase()}.db0`;
    let res;
    try {
      res = await fetch("/api/export_db0", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          project: projId,
          mod_name: `Anomaly_Studio_${projId}`,
          archive_name: archName,
          deploy_target: "exports",
        }),
      }).then(async (x) => {
        const d = await x.json().catch(() => null);
        if (!d) throw new Error(`HTTP ${x.status} (no JSON response)`);
        return d;
      });
    } catch (err) {
      // Paket AM: was an unhandled rejection -- the export
      // button simply did nothing visible.
      window.showStudioToast?.(
        `.db0 export failed: ${err.message || err}. Nothing was packed.`, true);
      return { ok: false, error: String(err.message || err) };
    }
    await pollConsoleLogs();
    if (res.ok) {
      window.showStudioToast?.(
        isRu
          ? `Успешно упакован ${res.archive_name} (${res.size_bytes} Б, файлов в TOC: ${res.verified_toc_count})`
          : `Exported ${res.archive_name} (${res.size_bytes} B, verified TOC entries: ${res.verified_toc_count})`,
        false
      );
    } else {
      window.showStudioToast?.(res.error || res.message_en || "Export failed", true);
    }
    return res;
  };

  // -------------------------------------------------------------------------
  // 7. ONE UNDO / REDO HISTORY (Ctrl+Z / Ctrl+Y) + AUTOSAVE
  // Spawns, quest/dialog graph, static visuals and placed objects all
  // record into window.studioHistory (studio_history.js) in action order.
  // Placed objects keep their state on the backend stack; the history
  // entry below only pops it when its turn comes, exactly once - no
  // tab-based guessing, no double-undo fallback chain.
  // -------------------------------------------------------------------------
  async function backendHistorySteps(direction, entry) {
    const wanted = Math.max(1, Math.floor(entry.steps || 1));
    let done = 0;
    let last = null;
    for (let i = 0; i < wanted; i += 1) {
      const res = await fetch(direction === "undo" ? "/api/undo" : "/api/redo", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: "{}",
      })
        .then(async (x) => {
          const d = await x.json().catch(() => ({}));
          if (!x.ok && !d.message_en && !d.error) d.message_en = window.studioBackendError(d, x.status);
          return d;
        })
        .catch((err) => ({ ok: false, message_en: String(err.message || err) }));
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
      if (sel) syncInspectorToStudioObject(sel);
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

  // Kein eigener Ctrl+Z/Y-Handler hier: der zentrale Handler in index.html
  // ruft triggerStudioUndo/Redo tab-unabhaengig auf die eine History.

  // Toggleable Autosave (persisted in localStorage, default ON)
  // Paket AP: localStorage can throw (blocked/full); that must
  // neither kill this script nor block the backend autosave.
  try {
    window.studioAutosaveEnabled = localStorage.getItem("anomaly_studio_autosave_enabled") !== "false";
  } catch (e) {
    window.studioAutosaveEnabled = true;
  }

  window.syncAutosaveBadgeUI = function (lastTimeStr, isError) {
    const badge = document.getElementById("v010AutosaveBadge");
    if (!badge) return;
    if (isError && window.studioAutosaveEnabled) {
      badge.style.color = "#d29a86";
      badge.style.background = "#5b332a";
      badge.style.borderColor = "#8a4a3a";
      badge.textContent = tr("autosave_error");
    } else if (window.studioAutosaveEnabled) {
      badge.style.color = "#a9b287";
      badge.style.background = "#3e4630";
      badge.style.borderColor = "#51583b";
      badge.textContent = lastTimeStr ? `${tr("autosave_saved")} (${lastTimeStr})` : tr("autosave_ready");
    } else {
      badge.style.color = "#a3a49b";
      badge.style.background = "#303438";
      badge.style.borderColor = "#555b57";
      badge.textContent = tr("autosave_off");
    }
  };

  window.runStudioAutosaveNow = async function () {
    if (window.__levelLoading) return;
    try {
      // Snapshot binden: Badge nur als gespeichert zeigen, wenn Level und
      // Campaign nach dem Await noch dieselben sind.
      const boundLevel = window.currentLevel || "l01_escape";
      const boundCampaign = document.getElementById("qCampaignSelect")?.value || "tm_escape.ltx";
      const payload = {
        record_undo: false,
        active_level: boundLevel,
        active_campaign: boundCampaign,
      };
      // Paket AP: the browser backup is secondary -- if writing
      // it throws, the backend autosave must still run (before,
      // the throw landed in the catch below, the badge showed
      // "error" and nothing was saved anywhere).
      let backupFailed = false;
      try {
        localStorage.setItem("anomaly_studio_autosave_backup", JSON.stringify(payload));
      } catch (e) {
        backupFailed = true;
      }
      const res = await fetch("/api/autosave", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || data.ok === false) {
        throw new Error(data.error || `HTTP ${res.status}`);
      }
      if ((window.currentLevel || "l01_escape") !== boundLevel) return;
      const nowStr = new Date().toLocaleTimeString();
      window.syncAutosaveBadgeUI(nowStr);
      if (backupFailed && !window._autosaveBackupToastShown) {
        window._autosaveBackupToastShown = true;
        window.showStudioToast?.(
          "Meta-autosave saved to the backend, but the browser "
          + "backup could not be written (storage blocked/full).",
          true);
      }
      return true;
    } catch (e) {
      window.syncAutosaveBadgeUI(null, true);
      return false;
    }
  };

  window.toggleStudioAutosave = function (forceState) {
    window.studioAutosaveEnabled = typeof forceState === "boolean" ? forceState : !window.studioAutosaveEnabled;
    // Paket AP: a throwing setItem used to kill the toggle
    // handler (state flipped, no toast, nothing persisted).
    let persisted = true;
    try {
      localStorage.setItem("anomaly_studio_autosave_enabled", window.studioAutosaveEnabled ? "true" : "false");
    } catch (e) {
      persisted = false;
    }
    window.syncAutosaveBadgeUI();
    window.showStudioToast?.(
      (window.studioAutosaveEnabled
        ? (window.currentLang === "ru" ? "Мета-автосохранение включено (Level/Campaign, каждые 15 сек)" : "Meta-Autosave enabled (level/campaign only, every 15s)")
        : (window.currentLang === "ru" ? "Мета-автосохранение выключено" : "Meta-Autosave disabled"))
        + (persisted ? "" : " (session only -- browser storage unavailable, this choice will not survive a restart)"),
      !persisted
    );
    if (window.studioAutosaveEnabled) {
      window.runStudioAutosaveNow();
    }
  };

  // Periodic Autosave every 15 seconds (only when enabled)
  setInterval(async () => {
    if (!window.studioAutosaveEnabled) return;
    await window.runStudioAutosaveNow();
  }, 15000);

  // -------------------------------------------------------------------------
  // 8. X-RAY SDK 0.7 3D PLACEMENT PIPELINE (Live 3D OGF Ghost, Real OGF Meshes, Gizmo & Terrain Raycast)
  // -------------------------------------------------------------------------
  window.placedStudioObjects = [];
  window.selectedStudioObjectId = null;
  // Paket N: multi-select (primary = selectedStudioObjectId) and
  // persisted editor group state {level: {group: {visible, locked}}}.
  window.selectedStudioObjectIds = [];
  window.placedGroupState = {};
  window.studioPlacementGroup3D = null;
  window.studioGhostGroup3D = null;
  window.studioGhostRotY = 0;
  let studioPlacementGroup3D = null;
  let _currentGhostMeshPath = "";
  let _ghostLoadingPath = "";

  const TOPBAR_KEY_TO_PRESET = {
    "quest_box": "quest_case_01|dynamics\\equipments\\quest\\box_black.ogf|item",
    "pda": "device_pda_1|dynamics\\devices\\dev_pda\\dev_pda.ogf|item",
    "ecolog": "stalker_sim_ecolog|actors\\stalker_ecologist\\stalker_ecolog.ogf|npc",
    "ak74": "wpn_ak74|dynamics\\weapons\\wpn_ak74\\wpn_ak74.ogf|weapon",
    "medusa": "af_medusa|dynamics\\artefacts\\af_medusa.ogf|artefact",
    "stash": "inv_backpack|dynamics\\equipments\\sumka1.ogf|stash",
    // Toolbar-Quick-Presets (placePresetSelect in index.html) 1:1 abbilden,
    // sonst platzierte der Place-Modus das Default-Preset statt der Auswahl.
    "stalker": "sim_default_stalker_0|actors/stalker_neutral/stalker_neutral_1.ogf|npc",
    "bandit": "sim_default_bandit_0|actors/stalker_bandit/stalker_bandit_1.ogf|npc",
    "boar": "boar_normal|monsters/boar/boar.ogf|mutant",
    "medkit": "medkit|dynamics/devices/dev_medkit/dev_medkit.ogf|item",
    "box": "box_wood_01|dynamics/box/box_wood_01.ogf|item",
    "smart_terrain": "smart_terrain||logic",
    "anomaly": "zone_mine_gravitational_weak||logic",
    "clone": "__clone_selected__"
  };

  function getActivePlacementSpec() {
    if (window.quest3DPickState && window.quest3DPickState.active) {
      return {
        section: window.quest3DPickState.itemSection || window.quest3DPickState.targetSection || "quest_target",
        mesh: window.quest3DPickState.itemMesh || "dynamics\\equipments\\quest\\box_black.ogf",
        category: "quest_target"
      };
    }
    const topSel = document.getElementById("placePresetSelect");
    const topKey = topSel?.value;
    if (topKey === "clone") {
      const spec = typeof window.getSelectedSpawnPlacementSpec === "function"
        ? window.getSelectedSpawnPlacementSpec()
        : null;
      return spec || { section: "", mesh: "", category: "clone", cloneUnavailable: true };
    }
    if (topKey && TOPBAR_KEY_TO_PRESET[topKey] && TOPBAR_KEY_TO_PRESET[topKey] !== "__clone_selected__") {
      const [section, mesh, category] = TOPBAR_KEY_TO_PRESET[topKey].split("|");
      return { section, mesh: mesh || "", category: category || "item" };
    }
    const selEl = document.getElementById("selPlacePreset");
    const val = selEl?.value || "quest_case_01|dynamics\\equipments\\quest\\box_black.ogf|item";
    const [section, mesh, category] = val.split("|");
    return { section: section || "quest_case_01", mesh: mesh || "dynamics\\equipments\\quest\\box_black.ogf", category: category || "item" };
  }

  async function ensureGhostMeshLoaded(meshPath) {
    const THREE = window.THREE;
    const scene = window.mapScene;
    if (!THREE || !scene) return;
    if (!window.studioGhostGroup3D) {
      const gg = new THREE.Group();
      gg.name = "StudioSDK3DGhostGroup";
      gg.visible = false;

      // SDK Ground Target Ring + Crosshair + Forward Arrow + Normal Line
      const ringGeom = new THREE.RingGeometry(0.55, 0.82, 32);
      ringGeom.rotateX(-Math.PI / 2);
      const ringMat = new THREE.MeshBasicMaterial({ color: 0x7d8a5f, side: THREE.DoubleSide, depthTest: false, transparent: true, opacity: 0.92 });
      const ringMesh = new THREE.Mesh(ringGeom, ringMat);
      ringMesh.position.y = 0.04;
      ringMesh.renderOrder = 995;
      gg.add(ringMesh);

      const arrowGeom = new THREE.ConeGeometry(0.18, 0.5, 10);
      arrowGeom.rotateX(Math.PI / 2);
      const arrowMat = new THREE.MeshBasicMaterial({ color: 0x8ab8b8, depthTest: false, transparent: true, opacity: 0.9 });
      const arrowMesh = new THREE.Mesh(arrowGeom, arrowMat);
      arrowMesh.position.set(0, 0.12, 0.95);
      arrowMesh.renderOrder = 996;
      gg.add(arrowMesh);

      const normPoints = [new THREE.Vector3(0, 0, 0), new THREE.Vector3(0, 1.6, 0)];
      const normGeom = new THREE.BufferGeometry().setFromPoints(normPoints);
      const normLine = new THREE.Line(normGeom, new THREE.LineBasicMaterial({ color: 0x7d8a5f, depthTest: false, transparent: true, opacity: 0.75 }));
      normLine.renderOrder = 995;
      gg.add(normLine);

      const meshHolder = new THREE.Group();
      meshHolder.name = "GhostOgfHolder";
      gg.add(meshHolder);

      window.studioGhostGroup3D = gg;
      scene.add(gg);
    }

    const normPath = (meshPath || "").replace(/\\/g, "/").trim();
    if (!normPath || normPath === _currentGhostMeshPath || normPath === _ghostLoadingPath) return;
    if (typeof window.fetchOgfCached !== "function" || typeof window.createThreeObjectFromOgfData !== "function") return;

    _ghostLoadingPath = normPath;
    try {
      const data = await window.fetchOgfCached(normPath, window.currentLevel || "l01_escape");
      if (!data || data.error) {
        // Paket AR: the ghost silently stayed a ring/arrow when
        // its mesh could not load -- name it once per mesh.
        const seen = window._ghostModelToastSeen
          || (window._ghostModelToastSeen = new Set());
        if (!seen.has(normPath)) {
          seen.add(normPath);
          window.showStudioToast?.(
            `Placement ghost model could not be loaded (${normPath}) -- ` +
            "showing the ring/arrow placeholder; placement still works.",
            true);
        }
      }
      if (data && !data.error && window.studioGhostGroup3D) {
        const holder = window.studioGhostGroup3D.getObjectByName("GhostOgfHolder");
        if (holder) {
          while (holder.children.length > 0) {
            const oldGhost = holder.children[0];
            holder.remove(oldGhost);
            window.disposeStudioObject3D?.(oldGhost);
          }
          const ogfObj = window.createThreeObjectFromOgfData(data, window.currentLevel || "l01_escape", true, false);
          ogfObj.traverse((m) => {
            if (m.isMesh && m.material) {
              m.material = m.material.clone();
              m.material.transparent = true;
              m.material.opacity = 0.72;
              if (m.material.emissive) m.material.emissive.setHex(0x51583b);
            }
          });
          holder.add(ogfObj);
          _currentGhostMeshPath = normPath;
        }
      }
    } catch (e) {
      // keep ring fallback
    } finally {
      _ghostLoadingPath = "";
    }
  }

  window.hideStudio3DGhostPreview = function () {
    if (window.studioGhostGroup3D) {
      window.studioGhostGroup3D.visible = false;
    }
  };

  window.updateStudio3DGhostPreview = function (e, raycaster, cformMeshes, tip, mapRenderer) {
    const visibleCform = (cformMeshes || []).filter(
      (m, idx) => m && m.visible && idx <= 2);
    if (!visibleCform.length) return false;
    const spec = getActivePlacementSpec();
    ensureGhostMeshLoaded(spec.mesh);

    const hits = raycaster.intersectObjects(visibleCform, false);
    if (!hits.length) {
      if (window.studioGhostGroup3D) window.studioGhostGroup3D.visible = false;
      return false;
    }

    const hit = hits[0];
    const snapped = window.computePlacementSnapPoint(hit.point);
    const sx = snapped.x;
    const sy = snapped.y;
    const sz = snapped.z;

    if (window.studioGhostGroup3D) {
      window.studioGhostGroup3D.position.set(sx, sy, sz);
      window.studioGhostGroup3D.rotation.set(0, ((window.studioGhostRotY || 0) * Math.PI) / 180, 0);
      window.studioGhostGroup3D.visible = true;
    }

    if (mapRenderer?.domElement) {
      mapRenderer.domElement.style.cursor = "crosshair";
    }
    if (tip) {
      tip.style.display = "block";
      tip.style.left = (e.clientX + 16) + "px";
      tip.style.top = (e.clientY + 16) + "px";
      const isQuestPick = Boolean(window.quest3DPickState && window.quest3DPickState.active);
      tip.innerHTML =
        `<div style="border-left:3px solid #7d8a5f;padding-left:6px;">` +
        `<strong style="color:#7d8a5f;">${isQuestPick ? "SDK 3D QUEST TARGET PICK" : "SDK 3D PLACEMENT PREVIEW (LMB TO PLACE)"}</strong><br/>` +
        `Section: <code>${escapeHtml(spec.section)}</code> | Mesh: <code>${escapeHtml(spec.mesh.split(/[\\/]/).pop())}</code><br/>` +
        `World XYZ: <code>${sx.toFixed(2)}, ${sy.toFixed(2)}, ${sz.toFixed(2)}</code> | Yaw: <code>${window.studioGhostRotY || 0} deg</code> <span style="color:#a3a49b;">(Q/E rotate, Shift=Multi, Esc=Exit)</span>` +
        `</div>`;
    }
    return true;
  };

  window.onStudioGizmoModeChanged = function (mode) {
    const btnInteractive = document.getElementById("btnInteractivePlace3D");
    if (btnInteractive) {
      if (mode === "place") {
        btnInteractive.classList.add("primary");
        btnInteractive.textContent = "Click Terrain to Place (Active - Esc to Exit)";
        const spec = getActivePlacementSpec();
        ensureGhostMeshLoaded(spec.mesh);
      } else {
        btnInteractive.classList.remove("primary");
        btnInteractive.textContent = "Click-to-Place on Terrain (R)";
        window.hideStudio3DGhostPreview();
      }
    }
  };

  // Q/E im Place-Modus behandelt der zentrale Shortcut-Handler in
  // index.html (sonst wuerde E gleichzeitig Rotate-Modus + Ghost drehen).
  window.rotateStudioGhost = function (deltaDeg) {
    window.studioGhostRotY = (((window.studioGhostRotY || 0) + deltaDeg) % 360 + 360) % 360;
  };

  function inject3DPlacementBar() {
    const mapTab = document.getElementById("tab-map");
    if (mapTab && !document.getElementById("v010PlacementBar")) {
      const inspBody = mapTab.querySelector(".sidebar-right .inspector-body");
      if (inspBody) {
        const bar = document.createElement("div");
        bar.id = "v010PlacementBar";
        bar.className = "stat-card";
        bar.style.cssText =
          "display:flex;flex-direction:column;gap:6px;padding:10px;background:#202326;border:1px solid #174b50;border-left:3px solid #8ab8b8;font-size:11.5px;";
        bar.innerHTML = `
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <strong style="color:#8ab8b8;">${tr("place_bar_title")}</strong>
            <span style="font-size:10px;color:#7d8a5f;font-family:monospace;">SDK 0.7 OGF + Raycast</span>
          </div>
          <select id="selPlacePreset" class="search-box" style="width:100%;padding:4px 6px;font-size:11px;">
            <option value="quest_case_01|dynamics\equipments\quest\box_black.ogf|item">Quest Box: Supply Case (quest_case_01)</option>
            <option value="device_pda_1|dynamics\devices\dev_pda\dev_pda.ogf|item">Quest PDA: Stalker PDA (device_pda_1)</option>
            <option value="stalker_sim_ecolog|actors\stalker_ecologist\stalker_ecolog.ogf|npc">NPC: Ecolog Stalker (stalker_sim_ecolog)</option>
            <option value="sim_default_duty_2|actors\stalker_dolg\stalker_dolg_2.ogf|npc">NPC: Duty Veteran (sim_default_duty_2)</option>
            <option value="wpn_ak74|dynamics\weapons\wpn_ak74\wpn_ak74.ogf|weapon">Weapon: AK-74 (wpn_ak74)</option>
            <option value="af_medusa|dynamics\artefacts\af_medusa.ogf|artefact">Artefact: Jellyfish (af_medusa)</option>
            <option value="inv_backpack|dynamics\equipments\sumka1.ogf|stash">Stash: Backpack (inv_backpack)</option>
          </select>
          <button class="btn" id="btnInteractivePlace3D" style="padding:5px 8px;font-size:11px;border-color:#7d8a5f;color:#7d8a5f;font-weight:600;">Click-to-Place on Terrain (R)</button>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:5px;">
            <button class="btn primary" id="btnPlace3DObj" style="padding:5px 8px;font-size:11px;" title="Place 3D object right onto terrain at camera crosshair">${tr("btn_place_obj")}</button>
            <button class="btn" id="btnMove3DObj" style="padding:5px 8px;font-size:11px;">${tr("btn_move_obj")}</button>
            <button class="btn" id="btnRot3DObj" style="padding:5px 8px;font-size:11px;" title="Rotate +45 deg and scale x1.15 (single selection). Warning: scale is editor-only -- the engine spawn has no scale, the object spawns at scale 1 in-game.">${tr("btn_rot_obj")}</button>
            <button class="btn" id="btnDel3DObj" style="padding:5px 8px;font-size:11px;border-color:#b96a55;color:#d29a86;">${tr("btn_del_obj")}</button>
          </div>
          <div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center;">
            <label style="display:inline-flex;align-items:center;gap:5px;color:#a3a49b;cursor:pointer;font-size:11px;">
              <input type="checkbox" id="chkGridSnap3D" checked> ${tr("lbl_snap_grid")}
            </label>
            <label style="display:inline-flex;align-items:center;gap:5px;color:#a3a49b;cursor:pointer;font-size:11px;">
              <input type="checkbox" id="chkCformSnap3D" checked> ${tr("lbl_snap_cform")}
            </label>
            <button class="btn" id="btnSnapSelectedGround3D" style="padding:2px 7px;font-size:10.5px;margin-left:auto;border-color:#7d8a5f;color:#a9b287;" title="Snap selected 3D object or spawn onto terrain surface (Shortcut: G)">Snap to Ground (G)</button>
          </div>
          <div style="display:grid;grid-template-columns:1fr auto;gap:5px;">
            <input type="text" id="inpPlacedSearch" class="search-box" placeholder="Search placed objects (name / section / type / group)..." style="padding:4px 6px;font-size:11px;">
            <select id="selPlacedGroupFilter" class="search-box" title="Filter by editor group/layer" style="padding:4px 6px;font-size:11px;max-width:150px;">
              <option value="">All groups</option>
            </select>
          </div>
          <select id="selPlacedEntityList" class="search-box" multiple size="6" style="width:100%;padding:4px 6px;font-size:11px;" title="Placed objects. Ctrl/Cmd+click or Shift+click for multi-select (Set Group, Move, Rotate, Align, Distribute, Duplicate, Array, Copy, Hide, Solo and Delete Selected apply to all selected; scale needs a single selection).">
            <option value="">-- Placed Objects (0) --</option>
          </select>
          <div id="lblPlacedSelection" style="font-size:10.5px;color:#a3a49b;">No placed object selected. Ctrl/Cmd+click in the list for multi-select.</div>
          <div id="lblPlacedScaleWarning" style="display:none;font-size:10.5px;color:#d6a055;border:1px solid #c58a3a;background:#4a3a20;border-radius:4px;padding:4px 6px;"></div>
          <label style="display:inline-flex;align-items:center;gap:5px;color:#a3a49b;cursor:pointer;font-size:11px;" title="Layer filter: non-matching placed objects are hidden in the 3D viewport (not deleted)">
            <input type="checkbox" id="chkPlacedHideFiltered"> Hide non-matching in 3D (layer filter)
          </label>
          <div style="display:grid;grid-template-columns:1fr auto;gap:5px;">
            <input type="text" id="inpPlacedGroup" class="search-box" list="dlPlacedGroups" placeholder="Group / layer for selected (e.g. Promzone Base)..." maxlength="64" style="padding:4px 6px;font-size:11px;">
            <datalist id="dlPlacedGroups"></datalist>
            <button class="btn" id="btnSetPlacedGroup" style="padding:4px 8px;font-size:11px;border-color:#8ab8b8;color:#8ab8b8;" title="Assign all selected placed objects to this group (persisted, atomic; empty = ungrouped). New placements also use it.">Set Group</button>
          </div>
          <div style="display:grid;grid-template-columns:auto 1fr 1fr 1fr auto;gap:5px;align-items:center;" title="Move all selected placed objects by this delta in metres (atomic, one undo step; locked groups refuse). Duplicate uses the same Δ fields as copy offset.">
            <span style="font-size:10.5px;color:#a3a49b;">Move Δ</span>
            <input type="text" inputmode="decimal" id="inpPlacedMoveDx" class="search-box" value="0" step="0.5" title="Delta X (metres)" style="padding:4px 6px;font-size:11px;min-width:0;">
            <input type="text" inputmode="decimal" id="inpPlacedMoveDy" class="search-box" value="0" step="0.5" title="Delta Y / height (metres)" style="padding:4px 6px;font-size:11px;min-width:0;">
            <input type="text" inputmode="decimal" id="inpPlacedMoveDz" class="search-box" value="0" step="0.5" title="Delta Z (metres)" style="padding:4px 6px;font-size:11px;min-width:0;">
            <button class="btn" id="btnMovePlacedGroup" style="padding:4px 8px;font-size:11px;border-color:#a9c8c4;color:#a9c8c4;">Move Selected</button>
          </div>
          <div style="display:grid;grid-template-columns:auto 1fr auto;gap:5px;align-items:center;" title="Rotate all selected placed objects around their selection centre (mean X/Z, height unchanged) by this angle; each object's yaw turns by the same angle. Atomic, one undo step; locked groups refuse.">
            <span style="font-size:10.5px;color:#a3a49b;">Rotate Δ°</span>
            <input type="text" inputmode="decimal" id="inpPlacedRotateDeg" class="search-box" value="45" step="15" title="Rotation angle (degrees, around the selection centre)" style="padding:4px 6px;font-size:11px;min-width:0;">
            <button class="btn" id="btnRotatePlacedGroup" style="padding:4px 8px;font-size:11px;border-color:#d6a055;color:#d6a055;">Rotate Selected</button>
          </div>
          <div style="display:grid;grid-template-columns:auto 1fr 1fr;gap:5px;align-items:center;" title="Align/Distribute act on the object origin along the chosen axis (no mesh-edge alignment). Atomic, one undo step; locked groups refuse.">
            <span style="font-size:10.5px;color:#a3a49b;">Align axis</span>
            <select id="selPlacedAlignAxis" class="search-box" title="Axis for Align/Distribute (object origin)" style="padding:4px 6px;font-size:11px;min-width:0;">
              <option value="x">X</option>
              <option value="y">Y (height)</option>
              <option value="z">Z</option>
            </select>
            <select id="selPlacedAlignMode" class="search-box" title="Align target: selection minimum, mean (centre of origins) or maximum along the axis" style="padding:4px 6px;font-size:11px;min-width:0;">
              <option value="min">to Min</option>
              <option value="mean" selected>to Centre (mean)</option>
              <option value="max">to Max</option>
            </select>
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:5px;">
            <button class="btn" id="btnAlignPlacedGroup" style="padding:4px 8px;font-size:11px;border-color:#8ab8b8;color:#a9c8c4;" title="Align all selected placed objects (at least 2) to the same axis coordinate of their object origin -- min, mean or max of the selection. Atomic, one undo step; locked groups refuse.">Align Selected</button>
            <button class="btn" id="btnDistributePlacedGroup" style="padding:4px 8px;font-size:11px;border-color:#8ab8b8;color:#a9c8c4;" title="Distribute all selected placed objects (at least 3) evenly along the axis between the current extremes; endpoints stay, order is kept. Atomic, one undo step; locked groups refuse.">Distribute Selected</button>
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:5px;">
            <button class="btn" id="btnDuplicatePlacedGroup" style="padding:4px 8px;font-size:11px;border-color:#a9b287;color:#a9b287;" title="Duplicate all selected placed objects, offset by the Move Δ values above (0/0/0 = copies on top, then Move Selected). Copies get fresh ids/names; story_id is cleared on copies so it stays unique. Atomic, one undo step; locked groups refuse. The copies become the selection.">Duplicate Selected</button>
            <button class="btn" id="btnDeletePlacedGroup" style="padding:4px 8px;font-size:11px;border-color:#b96a55;color:#d29a86;" title="Delete all selected placed objects (atomic, one undo step; locked groups refuse the whole delete).">Delete Selected</button>
          </div>
          <div style="display:grid;grid-template-columns:auto 1fr 1fr;gap:5px;align-items:center;" title="Array: create this many additional copies of every selected placed object, each one Move Δ step further along (rows of fence posts, lamps, crates). Copies keep group/rotation/scale, story_id is cleared, AI ids are rebound per copy. Atomic, one undo step; locked groups refuse. The copies become the selection.">
            <span style="font-size:10.5px;color:#a3a49b;">Array copies</span>
            <input type="text" inputmode="numeric" id="inpPlacedArrayCount" class="search-box" value="3" title="Additional copies per selected object (1-100), each one Move Δ step further" style="padding:4px 6px;font-size:11px;min-width:0;">
            <button class="btn" id="btnArrayPlacedGroup" style="padding:4px 8px;font-size:11px;border-color:#a9b287;color:#a9b287;" title="Array all selected placed objects: N additional copies each, stepped by the Move Δ values above (step must not be 0/0/0). Atomic, one undo step; locked groups refuse.">Array Selected</button>
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:5px;">
            <button class="btn" id="btnCopyPlacedGroup" style="padding:4px 8px;font-size:11px;border-color:#8ab8b8;color:#a9c8c4;" title="Copy all selected placed objects to the studio clipboard (Ctrl+C). The clipboard survives a level switch and a browser restart (stored in this browser only), so a built base can be pasted into another level later. story_id and AI ids are not copied.">Copy Selected</button>
            <button class="btn" id="btnPastePlacedGroup" style="padding:4px 8px;font-size:11px;border-color:#8ab8b8;color:#a9c8c4;" title="Paste the clipboard into this level, offset by the Move Δ values above (Ctrl+V). Pasted objects get fresh ids/names, story_id stays cleared, AI ids are rebound at the paste position. Atomic, one undo step; locked target groups refuse. The pasted objects become the selection.">Paste</button>
            <button class="btn" id="btnSelectAllPlaced" style="padding:4px 8px;font-size:11px;" title="Select all placed objects matching the current search/group filter on this level (Ctrl+A). Clear the filter to select everything on the level.">Select All</button>
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:5px;">
            <button class="btn" id="btnHidePlacedGroup" style="padding:4px 8px;font-size:11px;" title="Hide the selected placed objects in the 3D viewport (editor only, persisted, one undo step). They stay in the list -- marked [hidden] -- and in exports. Show them again with Solo/Show All or Undo.">Hide Selected</button>
            <button class="btn" id="btnSoloPlacedGroup" style="padding:4px 8px;font-size:11px;" title="Solo: show only the selected placed objects in 3D, hide every other placed object on this level (editor only, persisted, one undo step). Hidden objects stay in the list and in exports.">Solo Selected</button>
            <button class="btn" id="btnShowAllPlaced" style="padding:4px 8px;font-size:11px;" title="Show all placed objects on this level in 3D again (clears per-object hide; group hide below is separate). Editor only, one undo step.">Show All</button>
          </div>
          <div id="lblPlacedHiddenCount" style="display:none;font-size:10.5px;color:#a3a49b;"></div>
          <div id="placedGroupStateBox" style="border:1px solid #174b50;background:#1d2123;border-radius:6px;padding:7px;display:flex;flex-direction:column;gap:5px;">
            <div style="font-size:11px;font-weight:700;color:#8ab8b8;">Group visibility / lock (editor only)</div>
            <div id="lblPlacedGroupStateTarget" style="font-size:10.5px;color:#a3a49b;">Pick a group in the group filter above to hide or lock it. Hidden/locked objects still export.</div>
            <div style="display:flex;gap:12px;flex-wrap:wrap;">
              <label style="display:inline-flex;align-items:center;gap:5px;color:#bdbcb2;cursor:pointer;font-size:11px;" title="Hide this group in the 3D viewport (persisted per level+group). Objects stay in the list and in exports.">
                <input type="checkbox" id="chkPlacedGroupHidden" disabled> Hide group in 3D
              </label>
              <label style="display:inline-flex;align-items:center;gap:5px;color:#bdbcb2;cursor:pointer;font-size:11px;" title="Lock this group: its objects cannot be moved, renamed, reassigned or deleted until unlocked (persisted per level+group, enforced by the backend). Objects still export.">
                <input type="checkbox" id="chkPlacedGroupLocked" disabled> Lock group
              </label>
            </div>
          </div>
          <div id="placedQuestBindBox" style="border:1px solid #c58a3a;background:#1d2123;border-radius:6px;padding:7px;display:flex;flex-direction:column;gap:5px;">
            <div style="font-size:11px;font-weight:700;color:#d6a055;">Quest Binding (selected object / spawn)</div>
            <div id="placedQuestBindStatus" style="font-size:11px;color:#bdbcb2;">Select a placed object or spawn to see bound quests.</div>
            <div style="display:flex;gap:5px;">
              <select id="selBindQuestNode" class="search-box" style="flex:1;font-size:11px;padding:4px;min-width:0;">
                <option value="">-- Bind quest node to selection --</option>
              </select>
              <button class="btn" id="btnBindQuestToSelected" style="padding:4px 8px;font-size:11px;border-color:#c58a3a;color:#d6a055;white-space:nowrap;">Bind</button>
            </div>
          </div>
          <div style="display:grid;grid-template-columns:1fr auto;gap:5px;margin-top:2px;">
            <button class="btn primary" id="btnLuaPlacerSim3D" style="padding:5px 8px;font-size:11px;background:#3e4630;border-color:#7d8a5f;color:#e9e7de;font-weight:700;" title="Compile placed 3D objects to Lua .script and run ALife VM spawn simulation">Lua Placer: Build &amp; Simulate ALife (.script)</button>
            <button class="btn" id="btnOpenLuaPlacerCode3D" style="padding:5px 8px;font-size:11px;border-color:#8ab8b8;color:#a9c8c4;" title="Open generated Lua spawn script in Project Manager">View Lua</button>
          </div>
          <div id="lblLuaPlacerStatus3D" style="font-size:10.5px;color:#a9b287;font-family:monospace;display:none;padding:4px 6px;background:#2e3527;border:1px solid #51583b;border-radius:4px;"></div>
        `;
        inspBody.insertBefore(bar, inspBody.children[1] || inspBody.firstChild);

        document.getElementById("selPlacePreset")?.addEventListener("change", (ev) => {
          const val = ev.target.value || "";
          const [, mesh] = val.split("|");
          const topSel = document.getElementById("placePresetSelect");
          if (topSel) topSel.value = "";
          if (mesh) ensureGhostMeshLoaded(mesh);
        });

        document.getElementById("placePresetSelect")?.addEventListener("change", (ev) => {
          const key = ev.target.value;
          const mapped = TOPBAR_KEY_TO_PRESET[key];
          const sel = document.getElementById("selPlacePreset");
          if (mapped && mapped !== "__clone_selected__" && sel) {
            for (let i = 0; i < sel.options.length; i++) {
              if (sel.options[i].value === mapped) {
                sel.selectedIndex = i;
                break;
              }
            }
            const [, mesh] = mapped.split("|");
            if (mesh) ensureGhostMeshLoaded(mesh.replace(/\//g, "\\"));
          }
        });

        document.getElementById("btnInteractivePlace3D")?.addEventListener("click", () => {
          const nextMode = window.editorMode === "place" ? "translate" : "place";
          if (typeof window.setGizmoMode === "function") {
            window.setGizmoMode(nextMode);
          }
        });

        document.getElementById("chkGridSnap3D")?.addEventListener("change", (ev) => {
          const gSel = document.getElementById("gridSnapSelect");
          const mode = ev.target.checked ? "0.5" : "off";
          if (gSel) gSel.value = mode;
          if (typeof window.applyGridSnap === "function") window.applyGridSnap(mode);
        });
        document.getElementById("btnSnapSelectedGround3D")?.addEventListener("click", () => {
          if (typeof window.snapSelectedSpawnToGround === "function") window.snapSelectedSpawnToGround();
        });
        document.getElementById("btnPlace3DObj")?.addEventListener("click", () => window.placeStudio3DObject());
        document.getElementById("btnMove3DObj")?.addEventListener("click", () => window.moveSelectedStudio3DObject(2.0, 0.0, 2.0));
        document.getElementById("btnRot3DObj")?.addEventListener("click", () => window.rotateSelectedStudio3DObject(45.0, 1.15));
        document.getElementById("btnDel3DObj")?.addEventListener("click", () => window.deleteSelectedStudio3DObject());
        document.getElementById("btnLuaPlacerSim3D")?.addEventListener("click", () => window.runLuaPlacerSimulation());
        document.getElementById("btnOpenLuaPlacerCode3D")?.addEventListener("click", () => window.openProjectManagerModal());
        document.getElementById("selPlacedEntityList")?.addEventListener("change", (e) => {
          // Paket N multi-select: Ctrl/Cmd/Shift+click in the list.
          // The newly added object becomes the primary selection
          // (inspector); Set Group applies to all selected.
          const ids = [...e.target.selectedOptions]
            .map((o) => o.value).filter(Boolean);
          const prev = window.selectedStudioObjectIds || [];
          const added = ids.filter((id) => !prev.includes(id));
          window.selectedStudioObjectIds = ids;
          const primary = added[added.length - 1] || ids[0] || null;
          if (primary) {
            window.selectStudioPlaced3DObject(primary, ids.length === 1,
              { keepMulti: true });
          } else {
            window.selectedStudioObjectId = null;
            renderPlaced3DObjectsOnMap();
          }
        });
        // Paket I: placed-object search/group/layer + quest binding.
        let _placedSearchTimer = null;
        document.getElementById("inpPlacedSearch")?.addEventListener("input", () => {
          clearTimeout(_placedSearchTimer);
          _placedSearchTimer = setTimeout(() => renderPlaced3DObjectsOnMap(), 150);
        });
        document.getElementById("selPlacedGroupFilter")?.addEventListener("change", () => {
          renderPlaced3DObjectsOnMap();
        });
        document.getElementById("chkPlacedHideFiltered")?.addEventListener("change", () => {
          renderPlaced3DObjectsOnMap();
        });
        document.getElementById("btnSetPlacedGroup")?.addEventListener("click", () => {
          window.setSelectedPlacedGroup?.();
        });
        document.getElementById("btnMovePlacedGroup")?.addEventListener("click", () => {
          window.moveSelectedPlacedGroup?.();
        });
        document.getElementById("btnRotatePlacedGroup")?.addEventListener("click", () => {
          window.rotateSelectedPlacedGroup?.();
        });
        document.getElementById("btnAlignPlacedGroup")?.addEventListener("click", () => {
          window.alignSelectedPlacedGroup?.();
        });
        document.getElementById("btnDistributePlacedGroup")?.addEventListener("click", () => {
          window.distributeSelectedPlacedGroup?.();
        });
        document.getElementById("btnDuplicatePlacedGroup")?.addEventListener("click", () => {
          window.duplicateSelectedPlacedGroup?.();
        });
        document.getElementById("btnDeletePlacedGroup")?.addEventListener("click", () => {
          window.deleteSelectedPlacedGroup?.();
        });
        document.getElementById("btnArrayPlacedGroup")?.addEventListener("click", () => {
          window.arraySelectedPlacedGroup?.();
        });
        document.getElementById("btnCopyPlacedGroup")?.addEventListener("click", () => {
          window.copySelectedPlacedGroup?.();
        });
        document.getElementById("btnPastePlacedGroup")?.addEventListener("click", () => {
          window.pastePlacedClipboard?.();
        });
        document.getElementById("btnSelectAllPlaced")?.addEventListener("click", () => {
          window.selectAllPlacedObjects?.();
        });
        document.getElementById("btnHidePlacedGroup")?.addEventListener("click", () => {
          window.setPlacedObjectVisibility?.("hide");
        });
        document.getElementById("btnSoloPlacedGroup")?.addEventListener("click", () => {
          window.setPlacedObjectVisibility?.("solo");
        });
        document.getElementById("btnShowAllPlaced")?.addEventListener("click", () => {
          window.setPlacedObjectVisibility?.("show_all");
        });
        document.getElementById("inpPlacedGroup")?.addEventListener("keydown", (ev) => {
          if (ev.key === "Enter") window.setSelectedPlacedGroup?.();
        });
        document.getElementById("chkPlacedGroupHidden")?.addEventListener("change", (ev) => {
          window.setPlacedGroupState?.({ visible: !ev.target.checked });
        });
        document.getElementById("chkPlacedGroupLocked")?.addEventListener("change", (ev) => {
          window.setPlacedGroupState?.({ locked: ev.target.checked });
        });
        document.getElementById("btnBindQuestToSelected")?.addEventListener("click", () => {
          window.bindSelectedObjectToQuest?.();
        });
      }
    }

    // Enhance Tab 3 (3D Asset & OGF Viewer) with Custom .ogf Import & Quest Item Preview shortcuts
    const ogfTab = document.getElementById("tab-ogf");
    if (ogfTab && !document.getElementById("v010OgfImportBox")) {
      const ogfSidebar = ogfTab.querySelector(".sidebar");
      const ogfToolbar = ogfTab.querySelector(".viewport-toolbar");
      if (ogfSidebar) {
        const impBox = document.createElement("div");
        impBox.id = "v010OgfImportBox";
        impBox.style.cssText = "padding:8px 10px;background:#202326;border-bottom:1px solid #174b50;display:flex;flex-direction:column;gap:6px;";
        impBox.innerHTML = `
          <div style="font-size:11px;font-weight:700;color:#8ab8b8;">Import Custom .OGF Model & Quest Items</div>
          <div style="display:flex;align-items:center;gap:6px;">
            <label for="inpCustomOgfFile" class="btn" style="padding:3px 8px;font-size:10.5px;cursor:pointer;white-space:nowrap;">Select .OGF File</label>
            <span id="lblCustomOgfFileName" style="font-size:10.5px;color:#a3a49b;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">No file selected</span>
            <input type="file" id="inpCustomOgfFile" accept=".ogf" style="display:none;">
          </div>
          <div style="display:flex;gap:4px;">
            <input type="text" id="inpCustomOgfRelPath" class="search-box" placeholder="dynamics/equipments/quest/my_item.ogf" style="flex:1;font-size:10.5px;padding:4px 6px;font-family:monospace;">
            <button class="btn primary" id="btnUploadCustomOgf" style="padding:4px 8px;font-size:10.5px;white-space:nowrap;">Import & View</button>
          </div>
          <div style="display:flex;gap:4px;flex-wrap:wrap;">
            <button class="btn" data-qogf="dynamics/equipments/quest/box_black.ogf" style="font-size:10px;padding:3px 6px;">Supply Box (x16)</button>
            <button class="btn" data-qogf="dynamics/equipments/quest/notes_document_case_1.ogf" style="font-size:10px;padding:3px 6px;">Field Case</button>
            <button class="btn" data-qogf="dynamics/devices/dev_pda/dev_pda.ogf" style="font-size:10px;padding:3px 6px;">Stalker PDA</button>
            <button class="btn" data-qogf="dynamics/artefacts/af_medusa.ogf" style="font-size:10px;padding:3px 6px;">Artifact</button>
          </div>
        `;
        ogfSidebar.insertBefore(impBox, ogfSidebar.children[1] || ogfSidebar.firstChild);

        impBox.querySelectorAll("[data-qogf]").forEach((b) => {
          b.addEventListener("click", () => {
            if (typeof window.loadOgfModel === "function") window.loadOgfModel(b.dataset.qogf);
          });
        });

        document.getElementById("inpCustomOgfFile")?.addEventListener("change", (ev) => {
          const f = ev.target.files?.[0];
          const lbl = document.getElementById("lblCustomOgfFileName");
          if (lbl) lbl.textContent = f ? f.name : "No file selected";
          if (f) {
            const relInp = document.getElementById("inpCustomOgfRelPath");
            if (relInp && !relInp.value.trim()) {
              relInp.value = `dynamics/equipments/quest/${f.name}`;
            }
          }
        });

        document.getElementById("btnUploadCustomOgf")?.addEventListener("click", async () => {
          const fileEl = document.getElementById("inpCustomOgfFile");
          const f = fileEl?.files?.[0];
          if (!f) {
            window.showStudioToast?.("Please select a local .ogf file first.", true);
            return;
          }
          if (f.size > MAX_OGF_UPLOAD_BYTES) {
            window.showStudioToast?.(
              `OGF file is too large (${f.size} bytes; limit ${MAX_OGF_UPLOAD_BYTES} bytes in browser upload).`,
              true);
            return;
          }
          const relPath = (document.getElementById("inpCustomOgfRelPath")?.value || `dynamics/equipments/quest/${f.name}`).trim();
          const btn = document.getElementById("btnUploadCustomOgf");
          if (btn) btn.disabled = true;
          try {
          const buf = await f.arrayBuffer();
          const bytes = new Uint8Array(buf);
          let binary = "";
          const chunkSize = 0x8000;
          for (let i = 0; i < bytes.byteLength; i += chunkSize) {
            binary += String.fromCharCode.apply(
              null, bytes.subarray(i, i + chunkSize));
          }
          const b64 = btoa(binary);
          const r = await fetch("/api/ogf/import_custom", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ rel_path: relPath, filename: f.name, base64_data: b64 }),
          });
          const d = await r.json().catch(() => null);
          if (r.ok && d && d.ok) {
            window.showStudioToast?.(`Imported custom OGF: ${d.rel_path} (${d.vertex_count} verts, ${d.face_count} tris)`, false);
            if (typeof window.searchOgfList === "function") await window.searchOgfList();
            if (typeof window.loadOgfModel === "function") await window.loadOgfModel(d.rel_path);
          } else {
            window.showStudioToast?.(
              `OGF import failed: ${window.studioBackendError(d, r.status)} -- nothing was imported.`, true);
          }
          } catch (e) {
            // Paket AN: file-read/network/non-JSON failures were
            // unhandled rejections -- the click did nothing visible.
            window.showStudioToast?.(
              `OGF import failed (${(e && e.message) || e}) -- nothing was imported.`, true);
          } finally {
            if (btn) btn.disabled = false;
          }
        });
      }

      if (ogfToolbar && !document.getElementById("btnUseOgfInQuest")) {
        const useBtn = document.createElement("button");
        useBtn.className = "btn primary";
        useBtn.id = "btnUseOgfInQuest";
        useBtn.style.cssText = "padding:4px 9px;font-size:11px;margin-left:auto;";
        useBtn.textContent = "Use Model in Active Quest / 3D Spawn";
        useBtn.addEventListener("click", () => {
          const curOgf = document.getElementById("ogfTitle")?.textContent?.trim() || "dynamics/equipments/quest/box_black.ogf";
          const inpVis = document.getElementById("inspVisual");
          if (inpVis) inpVis.value = curOgf;
          window.showStudioToast?.(`Selected 3D mesh "${curOgf}" for Quest Item / 3D Spawn!`, false);
        });
        ogfToolbar.appendChild(useBtn);
      }
    }
  }

  function raycastCameraCenterTerrain() {
    const THREE = window.THREE;
    const cam = window.mapCamera;
    const cform = (window.cformMeshes || []).filter((m) => m && m.visible);
    if (THREE && cam && cform.length > 0) {
      const rc = new THREE.Raycaster();
      rc.setFromCamera(new THREE.Vector2(0, 0), cam);
      const hits = rc.intersectObjects(cform, false);
      if (hits.length > 0) {
        return hits[0].point;
      }
    }
    return window.mapControls?.target || { x: -145.0, y: -19.8, z: -145.0 };
  }

  function syncInspectorToStudioObject(o) {
    if (!o) return;
    const setVal = (id, v) => {
      const el = document.getElementById(id);
      if (el) el.value = v;
    };
    setVal("inspName", o.name || o.id || "");
    setVal("inspSection", o.section || "");
    setVal("inspVisual", o.mesh || "");
    setVal("inspPosX", Number((o.x || 0).toFixed(3)));
    setVal("inspPosY", Number((o.y || 0).toFixed(3)));
    setVal("inspPosZ", Number((o.z || 0).toFixed(3)));
    setVal("inspRotX", 0);
    setVal("inspRotY", Number((o.rot_y || 0).toFixed(1))); // Grad, wie im Inspektor beschriftet
    setVal("inspRotZ", 0);
    setVal("inspGvid", o.game_vertex_id || o.gvid || 0);
    setVal("inspLvid", o.level_vertex_id || o.lvid || 0);
    setVal("inpPlacedGroup", o.group || "");
    const presetSel = document.getElementById("selPlacePreset");
    if (presetSel && o.section) {
      for (let i = 0; i < presetSel.options.length; i++) {
        if (presetSel.options[i].value.startsWith(o.section + "|")) {
          presetSel.selectedIndex = i;
          break;
        }
      }
    }
    if (typeof window.updateUniversalPickCard === "function") {
      window.updateUniversalPickCard(
        "PLACED 3D OBJECT (SDK 0.7)",
        `${Number(o.x || 0).toFixed(2)}, ${Number(o.y || 0).toFixed(2)}, ${Number(o.z || 0).toFixed(2)}`,
        `${o.name || o.id} [${o.section || "custom"}]`,
        `3D OGF: ${o.mesh || "dynamics/equipments/quest/box_black.ogf"} · Yaw: ${o.rot_y || 0}°`,
        o
      );
    }
  }

  // Paket AC: frame the whole (multi-)selection, not just the
  // primary object -- F used to collapse a multi-selection to
  // [primary] and fly to that one object, losing the selection
  // the user was about to align/move.
  // Tutorial-shot fix: distance now comes from the rendered
  // object bounds (mesh/placeholder children, not ring/cage/label)
  // and the camera FOV, so a single NPC/item frames at ~4 m
  // instead of the old fixed ~20 m.  Viewing direction is kept,
  // lifted to a minimum elevation so close shots are not at
  // floor level; zoom (wheel) then dollies smoothly from there.
  window.framePlacedSelection = function (primaryObj) {
    if (!window.mapControls || !window.mapCamera) return;
    const THREE = window.THREE;
    const ids = new Set(effectiveSelectedPlacedIds());
    const sel = (window.placedStudioObjects || [])
      .filter((o) => ids.has(o.id)
        && [o.x, o.y, o.z].every(Number.isFinite));
    const objs = sel.length ? sel : (primaryObj ? [primaryObj] : []);
    if (!objs.length) return;
    let center = null;
    let radius = 0;
    if (THREE && window.studioPlacementGroup3D) {
      const box = new THREE.Box3();
      const tmp = new THREE.Box3();
      objs.forEach((o) => {
        const g = window.studioPlacementGroup3D.children
          .find((c) => c.userData?.studioObjectId === o.id);
        if (!g) return;
        g.children.forEach((child) => {
          // Direct Mesh children are ring/dir/cage helpers; the
          // real mesh and the placeholder are Groups.  Sprites
          // (role labels) would inflate the bounds.
          if (!child.isGroup) return;
          child.traverse((m) => {
            if (!m.isMesh) return;
            tmp.setFromObject(m);
            if (!tmp.isEmpty()) box.union(tmp);
          });
        });
      });
      if (!box.isEmpty()) {
        center = box.getCenter(new THREE.Vector3());
        radius = box.getSize(new THREE.Vector3()).length() / 2;
      }
    }
    if (!center) {
      const xs = objs.map((o) => o.x), ys = objs.map((o) => o.y),
        zs = objs.map((o) => o.z);
      center = new THREE.Vector3(
        (Math.min(...xs) + Math.max(...xs)) / 2,
        (Math.min(...ys) + Math.max(...ys)) / 2 + 0.8,
        (Math.min(...zs) + Math.max(...zs)) / 2);
      radius = Math.max(0.6, Math.hypot(
        Math.max(...xs) - Math.min(...xs),
        Math.max(...zs) - Math.min(...zs)) / 2 + 0.6);
    }
    const cam = window.mapCamera;
    const vFov = THREE.MathUtils.degToRad(cam.fov || 60);
    const hFov = 2 * Math.atan(Math.tan(vFov / 2) * (cam.aspect || 1.6));
    const fit = radius / Math.sin(Math.min(vFov, hFov) / 2);
    const dist = Math.min(600, Math.max(4.2, fit * 1.35));
    const dir = cam.position.clone()
      .sub(window.mapControls.target);
    if (dir.lengthSq() < 0.01) dir.set(1, 0.7, 1);
    dir.normalize();
    if (dir.y < 0.32) { dir.y = 0.32; dir.normalize(); }
    window.mapControls.target.copy(center);
    cam.position.copy(center).addScaledVector(dir, dist);
    window.mapControls.update();
    return { center: center.toArray(), radius, distance: dist };
  };

  window.selectStudioPlaced3DObject = function (id, flyTo = false, opts) {
    if (window._selectedStaticVisual && window._selectedStaticVisual.proxyGroup && window.mapScene) { window.mapScene.remove(window._selectedStaticVisual.proxyGroup); window._selectedStaticVisual = null; }
    window.selectedStudioObjectId = id;
    if (!opts || !opts.keepMulti) {
      window.selectedStudioObjectIds = id ? [id] : [];
    }
    const obj = (window.placedStudioObjects || []).find((o) => o.id === id);
    if (obj) {
      window.applyInspectorTransformFieldsReadOnly?.(false);
      syncInspectorToStudioObject(obj);
      if (typeof window.updateUniversalPickCard === "function") {
        window.updateUniversalPickCard(
          "PLACED 3D OBJECT (SDK 0.7)",
          `${Number(obj.x || 0).toFixed(2)}, ${Number(obj.y || 0).toFixed(2)}, ${Number(obj.z || 0).toFixed(2)}`,
          `${obj.name || obj.id} [${obj.section}]`,
          `3D OGF: ${obj.mesh || "dynamics/equipments/quest/box_black.ogf"} · Yaw: ${obj.rot_y || 0}°`,
          obj
        );
      }
      if (flyTo && window.mapControls && window.mapCamera) {
        window.framePlacedSelection(obj);
      }
    }
    renderPlaced3DObjectsOnMap();
  };

  window.updateStudioObjectFromInspector = function () {
    if (!guardSingleUnlockedSelection("Inspector edit")) return;
    const id = window.selectedStudioObjectId;
    if (!id) return;
    const obj = (window.placedStudioObjects || []).find((o) => o.id === id);
    if (!obj) return;
    obj.name = document.getElementById("inspName")?.value || obj.name;
    obj.section = document.getElementById("inspSection")?.value || obj.section;
    obj.x = parseFloat(document.getElementById("inspPosX")?.value) || 0;
    obj.y = parseFloat(document.getElementById("inspPosY")?.value) || 0;
    obj.z = parseFloat(document.getElementById("inspPosZ")?.value) || 0;
    const rotYDeg = parseFloat(document.getElementById("inspRotY")?.value) || 0;
    obj.rot_y = Number(rotYDeg.toFixed(1));
    const rotYRad = (rotYDeg * Math.PI) / 180;
    if (window.studioPlacementGroup3D) {
      const g = window.studioPlacementGroup3D.children.find((c) => c.userData?.studioObjectId === id);
      if (g) {
        g.position.set(obj.x, obj.y, obj.z);
        g.rotation.y = rotYRad;
        window.commitStudioObjectGizmoTransform(g, {
          label: `Edit placed object '${obj.name || obj.id}'`,
          coalesceKey: `placed-inspector:${obj.id}`,
        });
      }
    }
  };

  function findPlacedThreeGroup(objectId) {
    if (!objectId || !window.studioPlacementGroup3D) return null;
    return window.studioPlacementGroup3D.children.find(
      (c) => c.userData?.studioObjectId === objectId) || null;
  }

  function applyStudioObjectDataToGroup(obj, threeGroup) {
    if (!obj || !threeGroup) return;
    threeGroup.position.set(obj.x || 0, obj.y || 0, obj.z || 0);
    threeGroup.rotation.y = ((obj.rot_y || 0) * Math.PI) / 180;
    const sc = obj.scale || 1.0;
    threeGroup.scale.set(sc, sc, sc);
  }

  function readStudioObjectTransformFromGroup(threeGroup, obj) {
    if (!threeGroup || !obj) return false;
    obj.x = Number(threeGroup.position.x.toFixed(3));
    obj.y = Number(threeGroup.position.y.toFixed(3));
    obj.z = Number(threeGroup.position.z.toFixed(3));
    obj.rot_y = Number((((threeGroup.rotation.y * 180) / Math.PI) % 360).toFixed(1));
    const sx = threeGroup.scale.x || 1.0;
    const sy = threeGroup.scale.y || 1.0;
    const sz = threeGroup.scale.z || 1.0;
    const uniform = Number((((sx + sy + sz) / 3) || 1.0).toFixed(2));
    obj.scale = uniform;
    if (Math.abs(sx - uniform) > 0.0005 || Math.abs(sy - uniform) > 0.0005
        || Math.abs(sz - uniform) > 0.0005) {
      threeGroup.scale.set(uniform, uniform, uniform);
    }
    return true;
  }
  window.readStudioObjectTransformFromGroup = readStudioObjectTransformFromGroup;

  function refreshPlacedEntityListDropdown() {
    refreshPlacedGroupOptions();
    const filtered = filteredPlacedObjects();
    const sel = document.getElementById("selPlacedEntityList");
    if (!sel) return;
    const total = (window.placedStudioObjects || []).length;
    const byGroup = {};
    filtered.forEach((o) => {
      const g = o.group || "";
      (byGroup[g] = byGroup[g] || []).push(o);
    });
    const selectedIds = new Set(effectiveSelectedPlacedIds());
    const level = window.currentLevel || "l01_escape";
    const opt = (o) =>
      `<option value="${escapeHtml(o.id)}" ${selectedIds.has(o.id) ? "selected" : ""}>${escapeHtml(o.name)} [${escapeHtml(o.section)}${o.category ? " - " + escapeHtml(o.category) : ""}] (${escapeHtml(o.x)}, ${escapeHtml(o.y)}, ${escapeHtml(o.z)})${o.hidden === true ? " [hidden]" : ""}${groupStateSuffix(o.level || level, o.group || "")}</option>`;
    sel.innerHTML =
      `<option value="">-- Placed Objects (${filtered.length}${filtered.length !== total ? " of " + total : ""}) --</option>` +
      Object.keys(byGroup).sort((a, b) =>
        (a === "") - (b === "") || a.localeCompare(b))
        .map((g) => {
          const opts = byGroup[g].map(opt).join("");
          return g
            ? `<optgroup label="${escapeHtml(g)} (${byGroup[g].length})${groupStateSuffix(level, g)}">${opts}</optgroup>`
            : opts;
        }).join("");
    window.refreshPlacedQuestBinding?.();
  }

  function refreshPlacedObjectUiAfterTransform(obj, opts) {
    if (!obj) return;
    syncInspectorToStudioObject(obj);
    refreshPlacedEntityListDropdown();
    const ring = window.selectionRingMesh;
    if (ring) {
      ring.position.set(obj.x, obj.y + 0.12, obj.z);
      ring.visible = true;
    }
    if (opts && opts.reattachGizmo) {
      attachTransformControlToPlacedObject(obj.id);
    }
  }
  window.refreshPlacedObjectUiAfterTransform = refreshPlacedObjectUiAfterTransform;

  function attachTransformControlToPlacedObject(objectId) {
    if (!objectId || !window.transformControl) return;
    if (window.editorMode === "place") return;
    if (!guardSingleUnlockedSelection("Transform")) return;
    const obj = (window.placedStudioObjects || []).find((o) => o.id === objectId);
    if (!obj || isPlacedLockedUI(obj)) return;
    if (effectiveSelectedPlacedIds().length > 1) return;
    const g = findPlacedThreeGroup(objectId);
    if (!g) return;
    const mode = window.editorMode === "rotate" ? "rotate"
      : window.editorMode === "scale" ? "scale" : "translate";
    window.transformControl.attach(g);
    window.transformControl.setMode(mode);
  }
  window.attachTransformControlToPlacedObject = attachTransformControlToPlacedObject;

  window.beginStudioObjectGizmoDrag = function (threeGroup) {
    if (!guardSingleUnlockedSelection("Transform")) {
      renderPlaced3DObjectsOnMap();
      return false;
    }
    const id = threeGroup?.userData?.studioObjectId;
    const obj = (window.placedStudioObjects || []).find((o) => o.id === id);
    if (!obj) return false;
    window._studioGizmoDragPrev = {
      x: obj.x, y: obj.y, z: obj.z, rot_y: obj.rot_y, scale: obj.scale,
    };
    return true;
  };

  window.syncStudioObjectGizmoLive = function (threeGroup, opts) {
    const force = Boolean(opts && opts.force);
    if (!force && !window._transformDragging) return;
    if (!guardSingleUnlockedSelection("Transform")) return;
    const id = threeGroup?.userData?.studioObjectId;
    const obj = (window.placedStudioObjects || []).find((o) => o.id === id);
    if (!obj) return;
    readStudioObjectTransformFromGroup(threeGroup, obj);
    syncInspectorToStudioObject(obj);
    const ring = window.selectionRingMesh;
    if (ring) {
      ring.position.set(obj.x, obj.y + 0.12, obj.z);
      ring.visible = true;
    }
  };

  window.commitStudioObjectGizmoTransform = async function (threeGroup, opts) {
    if (!guardSingleUnlockedSelection("Transform")) {
      renderPlaced3DObjectsOnMap();
      return { ok: false, error: "locked_or_multi" };
    }
    const id = threeGroup?.userData?.studioObjectId;
    const obj = (window.placedStudioObjects || []).find((o) => o.id === id);
    if (!obj) return { ok: false };
    const prevTransform = window._studioGizmoDragPrev || {
      x: obj.x, y: obj.y, z: obj.z, rot_y: obj.rot_y, scale: obj.scale,
    };
    readStudioObjectTransformFromGroup(threeGroup, obj);
    const o = opts || {};
    const res = await postPlacementAction({
      op: "update",
      id: obj.id,
      level: obj.level || window.currentLevel || "l01_escape",
      name: obj.name,
      section: obj.section,
      x: obj.x,
      y: obj.y,
      z: obj.z,
      rot_y: obj.rot_y || 0,
      scale: obj.scale || 1.0,
    });
    if (res && res.ok && res.changed) {
      window.recordPlacedObjectHistory?.(o.label || `Transform placed object '${obj.name || obj.id}'`, {
        coalesceKey: o.coalesceKey || null,
      });
      refreshPlacedObjectUiAfterTransform(obj, { reattachGizmo: true });
    } else if (res && !res.ok) {
      Object.assign(obj, prevTransform);
      applyStudioObjectDataToGroup(obj, threeGroup);
      refreshPlacedObjectUiAfterTransform(obj, { reattachGizmo: true });
      window.showStudioToast?.(
        `Transform failed: ${window.studioBackendError(res)}`
        + " -- object restored to its previous position.", true);
    }
    window._studioGizmoDragPrev = null;
    await pollConsoleLogs();
    return res;
  };

  // B-09/B-10: one synchronous UI sync for placed objects. The list
  // and the inspector must reflect place/move/rotate in the same tick
  // as the click, not only after the backend round-trip (under load /
  // software rendering that looked like "list still 0, inspector
  // stale"). Callers apply the change locally first, then reconcile
  // with the backend response (and roll back on failure).
  function syncPlacedObjectUI(obj) {
    if (obj) {
      window.selectedStudioObjectId = obj.id;
      window.selectedStudioObjectIds = [obj.id];
      syncInspectorToStudioObject(obj);
    }
    renderPlaced3DObjectsOnMap();
  }

  // Backend "objects" is filtered by level; if the acted-on object is
  // missing from it (level mismatch on legacy objects), upsert it
  // instead of silently dropping it from the list/inspector.
  function mergePlacedObjects(objects, object) {
    const list = Array.isArray(objects) ? objects.slice() : [];
    if (object && object.id && !list.some((o) => o.id === object.id)) {
      list.push(object);
    }
    return list;
  }

  window.placeStudio3DObject = async function (customParams) {
    const spec = getActivePlacementSpec();
    if (!customParams?.section && spec.cloneUnavailable) {
      window.showStudioToast?.(
        "Clone Selected: nothing selected to clone — select a spawn/object first, or pick a preset in the toolbar / inspector (right).",
        true
      );
      return { ok: false, error: "clone_unavailable" };
    }
    const section = spec.section;
    const mesh = spec.mesh;
    const category = spec.category;
    const hitPt = customParams?.x !== undefined ? customParams : raycastCameraCenterTerrain();
    const snapped = window.computePlacementSnapPoint(hitPt);
    const x = snapped.x;
    const y = snapped.y;
    const z = snapped.z;
    const rotY = customParams?.rot_y ?? (window.studioGhostRotY || 0);

    // Paket I: new placements join the group from the group field.
    const placeGroup = (customParams?.group ??
      document.getElementById("inpPlacedGroup")?.value ?? "")
      .trim().slice(0, 64);
    if (placedGroupEntryUI(window.currentLevel || "l01_escape",
                           placeGroup).locked) {
      window.showStudioToast?.(
        `Place refused: group '${placeGroup || "(ungrouped)"}' is locked in the editor. Unlock it first or clear the group field.`,
        true);
      return { ok: false, error: "group_locked" };
    }
    // Optimistic entry: list + inspector update immediately (B-09).
    const pendingObj = {
      id: `pending_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
      name: `${customParams?.section || section} (placing…)`,
      section: customParams?.section || section,
      mesh: customParams?.mesh || mesh,
      category: customParams?.category || category,
      group: placeGroup,
      level: window.currentLevel || "l01_escape",
      x, y, z, rot_y: rotY, scale: 1.0,
    };
    window.placedStudioObjects = [...(window.placedStudioObjects || []), pendingObj];
    syncPlacedObjectUI(pendingObj);

    const res = await postPlacementAction({
      op: "place",
      level: window.currentLevel || "l01_escape",
      section: customParams?.section || section,
      mesh: customParams?.mesh || mesh,
      category: customParams?.category || category,
      group: placeGroup,
      x,
      y,
      z,
      rot_y: rotY,
      snap_to_ai_y: customParams?.x === undefined,
    });

    if (res.ok) {
      window.placedStudioObjects = mergePlacedObjects(res.objects, res.object);
      syncPlacedGroupState(res);
      if (!placedGroupEntryUI(window.currentLevel || "l01_escape",
                              placeGroup).visible) {
        window.showStudioToast?.(
          `Placed into group '${placeGroup}', which is hidden in 3D (still in the list and exports).`,
          false);
      }
      window.recordPlacedObjectHistory?.(`Place 3D object '${res.object?.name || section}' (${customParams?.section || section})`);
      syncPlacedObjectUI(res.object || null);
      const stayInPlaceMode = Boolean(customParams?.stayInPlaceMode);
      if (!stayInPlaceMode) {
        if (window.editorMode === "place" && typeof window.setGizmoMode === "function") {
          window.setGizmoMode("translate");
        } else if (res.object?.id) {
          attachTransformControlToPlacedObject(res.object.id);
        }
      }
      window.refreshActiveProjectBadge?.();
      await pollConsoleLogs();
    } else {
      // Roll back the optimistic entry; never leave a phantom object.
      window.placedStudioObjects = (window.placedStudioObjects || []).filter((o) => o.id !== pendingObj.id);
      if (window.selectedStudioObjectId === pendingObj.id) window.selectedStudioObjectId = null;
      renderPlaced3DObjectsOnMap();
      window.showStudioToast?.(`Place failed: ${window.studioBackendError(res)}`, true);
    }
    return res;
  };

  window.moveSelectedStudio3DObject = async function (dx = 2.0, dy = 0.0, dz = 2.0) {
    if (!guardSingleUnlockedSelection("Move")) return { ok: false };
    const id = window.selectedStudioObjectId || window.placedStudioObjects[window.placedStudioObjects.length - 1]?.id;
    const obj = window.placedStudioObjects.find((o) => o.id === id);
    if (!obj) return { ok: false };
    if (String(obj.id).startsWith("pending_")) {
      window.showStudioToast?.("Object is still being placed — try again in a moment.", true);
      return { ok: false, error: "placing" };
    }
    // B-10: apply + sync inspector/list synchronously, then confirm.
    const prev = { x: obj.x, y: obj.y, z: obj.z };
    obj.x = Number((obj.x + dx).toFixed(3));
    obj.y = Number((obj.y + dy).toFixed(3));
    obj.z = Number((obj.z + dz).toFixed(3));
    syncPlacedObjectUI(obj);
    const res = await postPlacementAction({
      op: "move",
      id: obj.id,
      level: obj.level || window.currentLevel || "l01_escape",
      x: obj.x, y: obj.y, z: obj.z,
    });
    if (res.ok) {
      window.placedStudioObjects = mergePlacedObjects(res.objects, res.object);
      syncPlacedGroupState(res);
      if (res.changed) window.recordPlacedObjectHistory?.(`Move placed object '${obj.name || obj.id}'`);
      syncPlacedObjectUI(res.object || obj);
      window.refreshActiveProjectBadge?.();
      await pollConsoleLogs();
    } else {
      Object.assign(obj, prev);
      syncPlacedObjectUI(obj);
      window.showStudioToast?.(`Move failed: ${window.studioBackendError(res)}`, true);
    }
    return res;
  };

  window.rotateSelectedStudio3DObject = async function (dRot = 45.0, scaleMult = 1.1) {
    if (!guardSingleUnlockedSelection("Rotate/scale")) return { ok: false };
    const id = window.selectedStudioObjectId || window.placedStudioObjects[window.placedStudioObjects.length - 1]?.id;
    const obj = window.placedStudioObjects.find((o) => o.id === id);
    if (!obj) return { ok: false };
    if (String(obj.id).startsWith("pending_")) {
      window.showStudioToast?.("Object is still being placed — try again in a moment.", true);
      return { ok: false, error: "placing" };
    }
    // B-10: rotation/scale in the inspector must change with the click.
    const prev = { rot_y: obj.rot_y || 0, scale: obj.scale || 1.0 };
    obj.rot_y = Number((((obj.rot_y || 0) + dRot) % 360).toFixed(2));
    obj.scale = Number(((obj.scale || 1.0) * scaleMult).toFixed(2));
    syncPlacedObjectUI(obj);
    const res = await postPlacementAction({
          op: "rotate_scale",
          id: obj.id,
          level: obj.level || window.currentLevel || "l01_escape",
          rot_y: obj.rot_y,
          scale: obj.scale,
        });
    if (res.ok) {
      window.placedStudioObjects = mergePlacedObjects(res.objects, res.object);
      syncPlacedGroupState(res);
      if (res.changed) window.recordPlacedObjectHistory?.(`Rotate/scale placed object '${obj.name || obj.id}'`);
      syncPlacedObjectUI(res.object || obj);
      window.refreshActiveProjectBadge?.();
      if (Math.abs((obj.scale || 1) - 1) > 0.0005) {
        window.showStudioToast?.(
          `Scale is now ${obj.scale} (editor-only: the engine spawn has no scale, this object spawns at scale 1 in-game).`,
          true);
      }
      await pollConsoleLogs();
    } else {
      Object.assign(obj, prev);
      syncPlacedObjectUI(obj);
      window.showStudioToast?.(`Rotate failed: ${window.studioBackendError(res)}`, true);
    }
    return res;
  };

  window.deleteSelectedStudio3DObject = async function () {
    if (!guardSingleUnlockedSelection("Delete")) return { ok: false };
    const id = window.selectedStudioObjectId || window.placedStudioObjects[window.placedStudioObjects.length - 1]?.id;
    if (!id) return { ok: false };
    const res = await postPlacementAction({
      op: "delete",
      id,
      level: window.currentLevel || "l01_escape",
    });
    if (res.ok) {
      window.placedStudioObjects = res.objects || [];
      syncPlacedGroupState(res);
      window.recordPlacedObjectHistory?.(`Delete placed object '${id}'`);
      window.selectedStudioObjectId = window.placedStudioObjects[0]?.id || null;
      window.selectedStudioObjectIds =
        window.selectedStudioObjectId ? [window.selectedStudioObjectId] : [];
      renderPlaced3DObjectsOnMap();
      window.refreshActiveProjectBadge?.();
      await pollConsoleLogs();
    } else {
      window.showStudioToast?.(
        `Delete failed: ${window.studioBackendError ? window.studioBackendError(res) : "backend error"}`,
        true);
    }
    return res;
  };

  window.refreshPlacedObjectsForLevel = function (levelName) {
    const level = levelName || window.currentLevel || "l01_escape";
    return postPlacementAction({ op: "list", level })
      .then((d) => {
        if (!d || d.ok === false || !Array.isArray(d.objects)) {
          throw new Error(window.studioBackendError(d));
        }
        // Stale guard (N-01): a slow list response for a level the
        // user already left must not overwrite the current list.
        if (window.currentLevel && window.currentLevel !== level) {
          return false;
        }
        if (d.objects) {
          window.placedStudioObjects = d.objects;
          syncPlacedGroupState(d);
          window.selectedStudioObjectIds =
            (window.selectedStudioObjectIds || []).filter((id) =>
              d.objects.some((o) => o.id === id));
          if (window.selectedStudioObjectId &&
              !d.objects.some((o) => o.id === window.selectedStudioObjectId)) {
            window.selectedStudioObjectId = null;
          }
          renderPlaced3DObjectsOnMap();
        }
        return true;
      })
      .catch((e) => {
        // Paket AO: was .catch(() => {}) and ok:false bodies were
        // ignored -- the previous level's placed objects stayed on
        // screen as if they belonged to this level.
        if (window.currentLevel && window.currentLevel !== level) {
          return false;
        }
        window.showStudioToast?.(
          `Placed objects for ${level} could not be loaded `
          + `(${(e && e.message) || e}) -- shown objects may be `
          + "stale; reload the level to retry.", true);
        return false;
      });
  };

  let _placedShared = null;
  function placedSharedAssets(THREE) {
    if (_placedShared) return _placedShared;
    const ringGeom = new THREE.RingGeometry(0.45, 0.68, 28);
    ringGeom.rotateX(-Math.PI / 2);
    const dirGeom = new THREE.ConeGeometry(0.14, 0.38, 8);
    dirGeom.rotateX(Math.PI / 2);
    const mk = (params) => {
      const { line, ...rest } = params;
      const m = line ? new THREE.LineBasicMaterial(rest) : new THREE.MeshBasicMaterial(rest);
      m.userData.shared = true;
      return m;
    };
    [ringGeom, dirGeom].forEach((g) => { g.userData.shared = true; });
    const cageGeom = new THREE.EdgesGeometry(new THREE.BoxGeometry(0.75, 1.2, 0.75));
    cageGeom.userData.shared = true;
    _placedShared = {
      ringGeom,
      dirGeom,
      cageGeom,
      ringMat: mk({ color: 0x8ab8b8, side: THREE.DoubleSide, depthTest: false, transparent: true, opacity: 0.7 }),
      ringMatSel: mk({ color: 0xc58a3a, side: THREE.DoubleSide, depthTest: false, transparent: true, opacity: 0.95 }),
      dirMat: mk({ color: 0x8ab8b8, depthTest: false }),
      dirMatSel: mk({ color: 0x7d8a5f, depthTest: false }),
      cageMat: mk({ line: true, color: 0x8ab8b8, transparent: true, opacity: 0.25 }),
      cageMatSel: mk({ line: true, color: 0xc58a3a, transparent: true, opacity: 0.95, depthTest: false }),
      cageMatHidden: mk({ line: true, color: 0x8ab8b8, transparent: true, opacity: 0.0 }),
      cageMatSelLoaded: mk({ line: true, color: 0xc58a3a, transparent: true, opacity: 0.95, depthTest: false }),
      // Paket AC: non-primary multi-selected objects get their
      // own colour (violet) instead of looking unselected --
      // only the primary (green) carries the gizmo/inspector.
      ringMatMulti: mk({ color: 0xa9b287, side: THREE.DoubleSide, depthTest: false, transparent: true, opacity: 0.95 }),
      dirMatMulti: mk({ color: 0xa9b287, depthTest: false }),
      cageMatMulti: mk({ line: true, color: 0xa9b287, transparent: true, opacity: 0.5 }),
      cageMatMultiLoaded: mk({ line: true, color: 0xa9b287, transparent: true, opacity: 0.6 }),
      ringMatLocked: mk({ color: 0x777873, side: THREE.DoubleSide, depthTest: false, transparent: true, opacity: 0.8 }),
      dirMatLocked: mk({ color: 0x777873, depthTest: false }),
      cageMatLocked: mk({ line: true, color: 0x777873, transparent: true, opacity: 0.35 }),
    };
    return _placedShared;
  }

  // Paket I: placed-object search (name/section/type/group),
  // group/layer filter, persisted group assignment, and quest
  // binding from the 3D inspector. Filter logic is the pure
  // StudioQuestWire module (Node-tested); group names persist on
  // the object via /api/placement/action (backend `group` field).
  // Paket N: multi-select assignment + persisted per-level+group
  // visibility/lock (editor-only; backend enforces the lock).
  function effectiveSelectedPlacedIds() {
    const existing = new Set(
      (window.placedStudioObjects || []).map((o) => o.id));
    const ids = (window.selectedStudioObjectIds || [])
      .filter((id) => existing.has(id));
    if (window.selectedStudioObjectId
        && existing.has(window.selectedStudioObjectId)
        && !ids.includes(window.selectedStudioObjectId)) {
      ids.push(window.selectedStudioObjectId);
    }
    return ids;
  }
  window.effectiveSelectedPlacedIds = effectiveSelectedPlacedIds;

  function syncPlacedGroupState(res) {
    if (res && res.group_state
        && typeof res.group_state === "object") {
      window.placedGroupState = res.group_state;
    }
  }

  function placedGroupEntryUI(level, group) {
    const wire = window.StudioQuestWire;
    return wire
      ? wire.placedGroupEntry(window.placedGroupState || {},
                              level || "", group || "")
      : { visible: true, locked: false };
  }

  function isPlacedLockedUI(obj) {
    const wire = window.StudioQuestWire;
    return Boolean(obj && wire
      && wire.isPlacedObjectLocked(obj, window.placedGroupState || {}));
  }
  window.isPlacedObjectLockedUI = isPlacedLockedUI;

  // Move/rotate/delete/inspector edits act on the primary object
  // only; with a multi-selection or a locked primary they refuse
  // honestly instead of silently touching one of many / a locked
  // object (the backend would refuse the lock case anyway).
  window.guardSingleUnlockedSelection = function guardSingleUnlockedSelection(action) {
    const ids = effectiveSelectedPlacedIds();
    if (ids.length > 1) {
      window.showStudioToast?.(
        `${action}: ${ids.length} objects are selected — ` +
        "multi-select applies to Set Group and Move/Rotate/Align/Distribute/Duplicate/Array/Copy/Hide/Solo/Delete Selected. " +
        "Select a single " +
        "object first (click without Ctrl/Shift).", true);
      return false;
    }
    const obj = (window.placedStudioObjects || [])
      .find((o) => o.id === window.selectedStudioObjectId);
    if (obj && isPlacedLockedUI(obj)) {
      window.showStudioToast?.(
        `${action}: group '${obj.group || "(ungrouped)"}' is ` +
        "locked in the editor. Unlock it first (group filter -> " +
        "Lock group). Locked objects still export.", true);
      return false;
    }
    return true;
  };
  function placedFilterState() {
    return {
      query: document.getElementById("inpPlacedSearch")?.value || "",
      group: document.getElementById("selPlacedGroupFilter")?.value || "",
      hideNonMatching: Boolean(
        document.getElementById("chkPlacedHideFiltered")?.checked),
    };
  }
  function filteredPlacedObjects() {
    const { query, group } = placedFilterState();
    const wire = window.StudioQuestWire;
    return wire
      ? wire.filterPlacedObjects(window.placedStudioObjects || [], query, group)
      : (window.placedStudioObjects || []);
  }
  window.filteredPlacedObjects = filteredPlacedObjects;

  function groupStateSuffix(level, group) {
    const entry = placedGroupEntryUI(level, group);
    return `${entry.visible ? "" : " [hidden]"}${entry.locked ? " [locked]" : ""}`;
  }

  function refreshPlacedGroupOptions() {
    const wire = window.StudioQuestWire;
    const groups = wire ? wire.placedGroups(window.placedStudioObjects || []) : [];
    const level = window.currentLevel || "l01_escape";
    const sel = document.getElementById("selPlacedGroupFilter");
    if (sel) {
      const cur = sel.value;
      sel.innerHTML = `<option value="">All groups (${(window.placedStudioObjects || []).length})</option>` +
        groups.map((g) => g.name
          ? `<option value="${escapeHtml(g.name)}">${escapeHtml(g.name)} (${g.count})${groupStateSuffix(level, g.name)}</option>`
          : `<option value="__ungrouped__">Ungrouped (${g.count})${groupStateSuffix(level, "")}</option>`
        ).join("");
      // Keep the active filter if it still exists.
      sel.value = [...sel.options].some((o) => o.value === cur) ? cur : "";
    }
    const dl = document.getElementById("dlPlacedGroups");
    if (dl) {
      dl.innerHTML = groups.filter((g) => g.name)
        .map((g) => `<option value="${escapeHtml(g.name)}">`).join("");
    }
    refreshPlacedGroupStateControls();
    const ids = effectiveSelectedPlacedIds();
    const lbl = document.getElementById("lblPlacedSelection");
    if (lbl) {
      lbl.textContent = ids.length === 0
        ? "No placed object selected. Ctrl/Cmd+click in the list for multi-select."
        : ids.length === 1
          ? "1 placed object selected."
          : `${ids.length} placed objects selected — Set Group, Move, Rotate, Align, Distribute, Duplicate, Array, Copy, Hide, Solo and Delete Selected apply to all; scale needs a single selection and is editor-only (spawns at scale 1 in-game).`;
    }
    // Paket AA: scale != 1 never reaches the engine spawn
    // (alife_create has position/angle only).  Say so where the
    // objects are, with the exact count, instead of letting the
    // viewport promise a size the game will not have.
    const scaleWarn = document.getElementById("lblPlacedScaleWarning");
    if (scaleWarn) {
      const scaled = (window.placedStudioObjects || []).filter((o) => {
        const sc = Number(o.scale);
        return !Number.isFinite(sc) || Math.abs(sc - 1) > 0.0005;
      });
      scaleWarn.style.display = scaled.length ? "block" : "none";
      scaleWarn.textContent = scaled.length
        ? `Warning: ${scaled.length} placed object(s) here have editor scale != 1. Scale is editor-only -- the engine spawn has no scale, so they spawn at scale 1 in-game (export warns too).`
        : "";
    }
    const btn = document.getElementById("btnSetPlacedGroup");
    if (btn) {
      btn.textContent = ids.length > 1
        ? `Set Group (${ids.length})` : "Set Group";
    }
    const moveBtn = document.getElementById("btnMovePlacedGroup");
    if (moveBtn) {
      moveBtn.textContent = ids.length > 1
        ? `Move Selected (${ids.length})` : "Move Selected";
    }
    const rotBtn = document.getElementById("btnRotatePlacedGroup");
    if (rotBtn) {
      rotBtn.textContent = ids.length > 1
        ? `Rotate Selected (${ids.length})` : "Rotate Selected";
    }
    const alignBtn = document.getElementById("btnAlignPlacedGroup");
    if (alignBtn) {
      alignBtn.textContent = ids.length > 1
        ? `Align Selected (${ids.length})` : "Align Selected";
    }
    const distBtn = document.getElementById("btnDistributePlacedGroup");
    if (distBtn) {
      distBtn.textContent = ids.length > 1
        ? `Distribute Selected (${ids.length})`
        : "Distribute Selected";
    }
    const dupBtn = document.getElementById("btnDuplicatePlacedGroup");
    if (dupBtn) {
      dupBtn.textContent = ids.length > 1
        ? `Duplicate Selected (${ids.length})` : "Duplicate Selected";
    }
    const delBtn = document.getElementById("btnDeletePlacedGroup");
    if (delBtn) {
      delBtn.textContent = ids.length > 1
        ? `Delete Selected (${ids.length})` : "Delete Selected";
    }
    const arrayBtn = document.getElementById("btnArrayPlacedGroup");
    if (arrayBtn) {
      arrayBtn.textContent = ids.length > 1
        ? `Array Selected (${ids.length})` : "Array Selected";
    }
    const copyBtn = document.getElementById("btnCopyPlacedGroup");
    if (copyBtn) {
      copyBtn.textContent = ids.length > 1
        ? `Copy Selected (${ids.length})` : "Copy Selected";
    }
    const pasteBtn = document.getElementById("btnPastePlacedGroup");
    if (pasteBtn) {
      const clip = window.studioPlacedClipboard;
      pasteBtn.textContent = clip && clip.objects.length
        ? `Paste (${clip.objects.length})` : "Paste";
    }
    // Paket AH: hide/solo counts + honest hidden total, so a
    // hidden object is never just "gone" without a trace.
    const hideBtn = document.getElementById("btnHidePlacedGroup");
    if (hideBtn) {
      hideBtn.textContent = ids.length > 1
        ? `Hide Selected (${ids.length})` : "Hide Selected";
    }
    const soloBtn = document.getElementById("btnSoloPlacedGroup");
    if (soloBtn) {
      soloBtn.textContent = ids.length > 1
        ? `Solo Selected (${ids.length})` : "Solo Selected";
    }
    const hiddenLbl = document.getElementById("lblPlacedHiddenCount");
    if (hiddenLbl) {
      const hiddenCount = (window.placedStudioObjects || [])
        .filter((o) => o.hidden === true).length;
      hiddenLbl.style.display = hiddenCount ? "block" : "none";
      hiddenLbl.textContent = hiddenCount
        ? `${hiddenCount} placed object(s) hidden in 3D on this level (marked [hidden] in the list, still exported). Show All brings them back.`
        : "";
    }
  }

  // Hide/lock checkboxes act on the group chosen in the filter
  // ("" = All groups has no single target, so they stay disabled
  // with the reason shown; "__ungrouped__" targets ungrouped).
  function placedGroupStateTarget() {
    const value = document.getElementById("selPlacedGroupFilter")?.value;
    if (!value) return null;
    return value === "__ungrouped__" ? "" : value;
  }

  function refreshPlacedGroupStateControls() {
    const target = placedGroupStateTarget();
    const level = window.currentLevel || "l01_escape";
    const lbl = document.getElementById("lblPlacedGroupStateTarget");
    const chkHidden = document.getElementById("chkPlacedGroupHidden");
    const chkLocked = document.getElementById("chkPlacedGroupLocked");
    if (!lbl || !chkHidden || !chkLocked) return;
    if (target === null) {
      lbl.textContent = "Pick a group in the group filter above to hide or lock it. Hidden/locked objects still export.";
      chkHidden.disabled = true;
      chkLocked.disabled = true;
      chkHidden.checked = false;
      chkLocked.checked = false;
      return;
    }
    const entry = placedGroupEntryUI(level, target);
    const count = (window.placedStudioObjects || [])
      .filter((o) => (o.group || "") === target).length;
    lbl.textContent = `Group '${target || "(ungrouped)"}' on ${level} (${count} object(s)): `
      + `${entry.visible ? "visible" : "hidden"} in 3D, `
      + `${entry.locked ? "locked" : "unlocked"}. Editor only — still exported.`;
    chkHidden.disabled = false;
    chkLocked.disabled = false;
    chkHidden.checked = !entry.visible;
    chkLocked.checked = entry.locked;
  }

  window.setPlacedGroupState = async function (patch) {
    const target = placedGroupStateTarget();
    if (target === null) {
      window.showStudioToast?.(
        "Group visibility/lock: pick a group in the group filter first.", true);
      refreshPlacedGroupStateControls();
      return { ok: false };
    }
    const level = window.currentLevel || "l01_escape";
    const res = await postPlacementAction({
      op: "group_state", level, group: target, ...patch,
    });
    if (res && res.ok) {
      syncPlacedGroupState(res);
      if (res.changed) {
        window.recordPlacedObjectHistory?.(
          `Group '${target || "(ungrouped)"}' on ${level}: `
          + `${res.entry.visible ? "visible" : "hidden"}, `
          + `${res.entry.locked ? "locked" : "unlocked"}`);
      }
      renderPlaced3DObjectsOnMap();
      window.showStudioToast?.(
        `Group '${target || "(ungrouped)"}' (${res.member_count} object(s)): `
        + `${res.entry.visible ? "visible" : "hidden"} in 3D, `
        + `${res.entry.locked ? "locked" : "unlocked"} — editor only, still exported.`,
        false);
    } else {
      renderPlaced3DObjectsOnMap();
      window.showStudioToast?.(
        `Group state failed: ${window.studioBackendError ? window.studioBackendError(res) : "backend error"}`,
        true);
    }
    return res;
  };

  // Paket AH: per-object hide/solo/show-all.  The backend op is
  // atomic and editor-only (hidden objects still export); the
  // viewport only changes after the backend confirms, so a
  // refusal never leaves the 3D view lying about the state.
  window.setPlacedObjectVisibility = async function (mode) {
    const ids = effectiveSelectedPlacedIds();
    if (mode !== "show_all" && !ids.length) {
      window.showStudioToast?.(
        `${mode === "solo" ? "Solo" : "Hide"} Selected: select placed object(s) first (Ctrl/Cmd+click for multi-select).`, true);
      return { ok: false };
    }
    const level = window.currentLevel || "l01_escape";
    const res = await postPlacementAction({
          op: "object_visibility", mode, level,
          ...(mode === "show_all" ? {} : { ids }),
        });
    if (res && res.ok) {
      if (Array.isArray(res.objects)) {
        window.placedStudioObjects = res.objects;
      }
      syncPlacedGroupState(res);
      if (res.changed) {
        window.recordPlacedObjectHistory?.(
          `Object visibility (${mode}) on ${level}: `
          + `${res.changed_count} changed, `
          + `${res.hidden_count} hidden in 3D`);
      }
      renderPlaced3DObjectsOnMap();
      window.showStudioToast?.(
        res.changed
          ? `Visibility (${mode}): ${res.changed_count} object(s) changed, ${res.hidden_count} hidden in 3D on ${level} — editor only, still exported.`
          : `Visibility (${mode}): nothing changed (${res.hidden_count} hidden in 3D on ${level}).`,
        false);
    } else {
      renderPlaced3DObjectsOnMap();
      window.showStudioToast?.(
        `Visibility failed: ${window.studioBackendError ? window.studioBackendError(res) : "backend error"}`,
        true);
    }
    return res;
  };

  window.setSelectedPlacedGroup = async function () {
    // Paket N: applies to the whole multi-selection, atomically
    // (backend group_assign validates every id first; one locked
    // or missing object refuses the whole assignment).
    const ids = effectiveSelectedPlacedIds();
    const group = (document.getElementById("inpPlacedGroup")?.value || "")
      .trim().slice(0, 64);
    if (!ids.length) {
      window.showStudioToast?.(
        "Set Group: select placed object(s) first (Ctrl/Cmd+click for multi-select; new placements use the group field too).", true);
      return { ok: false };
    }
    const level = window.currentLevel || "l01_escape";
    const prevById = {};
    (window.placedStudioObjects || []).forEach((o) => {
      if (ids.includes(o.id)) {
        prevById[o.id] = o.group || "";
        o.group = group;
      }
    });
    renderPlaced3DObjectsOnMap();
    const res = await postPlacementAction({ op: "group_assign", ids, level, group });
    if (res && res.ok) {
      window.placedStudioObjects = res.objects
        || window.placedStudioObjects;
      syncPlacedGroupState(res);
      if (res.changed) {
        window.recordPlacedObjectHistory?.(
          `Assign ${res.changed_count} placed object(s) to group '${group || "(ungrouped)"}'`);
      }
      renderPlaced3DObjectsOnMap();
      const destHidden = !placedGroupEntryUI(level, group).visible;
      window.showStudioToast?.(
        (group
          ? `${res.changed_count} object(s) assigned to group '${group}'`
          : `${res.changed_count} object(s) ungrouped`)
        + (destHidden
          ? " — note: that group is hidden in 3D (still in the list and exports)."
          : ""),
        false);
    } else {
      (window.placedStudioObjects || []).forEach((o) => {
        if (o.id in prevById) o.group = prevById[o.id];
      });
      renderPlaced3DObjectsOnMap();
      window.showStudioToast?.(
        `Set group failed: ${window.studioBackendError ? window.studioBackendError(res) : "backend error"}`,
        true);
    }
    return res;
  };

  // Strict Δ parsing: an empty field is a missing number, not a
  // silent 0 (Number("") === 0 would move/duplicate by a delta
  // the user never typed).
  function placedDeltaValues() {
    const num = (id) => {
      const raw = (document.getElementById(id)?.value || "").trim();
      if (!raw) return NaN;
      const v = Number(raw);
      return Number.isFinite(v) ? v : NaN;
    };
    return [num("inpPlacedMoveDx"), num("inpPlacedMoveDy"),
            num("inpPlacedMoveDz")];
  }

  window.moveSelectedPlacedGroup = async function () {
    // Paket X: atomic multi-move by delta.  The backend validates
    // every id (exists, same level, not locked) before mutating;
    // the whole move is one undo step.  No optimistic local move:
    // on refusal the viewport must show the unmoved truth.
    const ids = effectiveSelectedPlacedIds();
    if (!ids.length) {
      window.showStudioToast?.(
        "Move Selected: select placed object(s) first (Ctrl/Cmd+click for multi-select).", true);
      return { ok: false };
    }
    const [dx, dy, dz] = placedDeltaValues();
    if (![dx, dy, dz].every(Number.isFinite)) {
      window.showStudioToast?.(
        "Move Selected: ΔX/ΔY/ΔZ must be numbers (metres, empty is not 0).", true);
      return { ok: false };
    }
    if (!dx && !dy && !dz) {
      window.showStudioToast?.(
        "Move Selected: delta is 0/0/0 — nothing to move.", true);
      return { ok: false };
    }
    const level = window.currentLevel || "l01_escape";
    const res = await postPlacementAction({ op: "group_move", ids, level, dx, dy, dz });
    if (res && res.ok) {
      window.placedStudioObjects = res.objects
        || window.placedStudioObjects;
      syncPlacedGroupState(res);
      if (res.changed) {
        window.recordPlacedObjectHistory?.(
          `Move ${res.changed_count} placed object(s) by (${dx}, ${dy}, ${dz})`);
      }
      renderPlaced3DObjectsOnMap();
      window.showStudioToast?.(
        `Moved ${res.changed_count} object(s) by (${dx}, ${dy}, ${dz})`
        + (res.ai_rebound !== undefined
          ? ` — AI ids rebound for ${res.ai_rebound}.` : "."),
        false);
    } else {
      renderPlaced3DObjectsOnMap();
      window.showStudioToast?.(
        `Move selected failed: ${window.studioBackendError ? window.studioBackendError(res) : "backend error"}`,
        true);
    }
    return res;
  };


  async function placedGroupOp(op, extra) {
    const level = window.currentLevel || "l01_escape";
    return postPlacementAction({ op, level, ...extra });
  }

  window.rotateSelectedPlacedGroup = async function () {
    // Paket Z: atomic pivot rotation around the selection centre
    // (backend group_rotate; height unchanged, each yaw turns by
    // the same angle, one undo step, locked groups refuse).  No
    // optimistic local rotation: on refusal the viewport shows
    // the unrotated truth.
    const ids = effectiveSelectedPlacedIds();
    if (!ids.length) {
      window.showStudioToast?.(
        "Rotate Selected: select placed object(s) first (Ctrl/Cmd+click for multi-select).", true);
      return { ok: false };
    }
    const raw = (document.getElementById("inpPlacedRotateDeg")?.value || "").trim();
    const angle = raw ? Number(raw) : NaN;
    if (!Number.isFinite(angle)) {
      window.showStudioToast?.(
        "Rotate Selected: angle must be a number (degrees, empty is not 0).", true);
      return { ok: false };
    }
    if (((angle % 360) + 360) % 360 === 0) {
      window.showStudioToast?.(
        "Rotate Selected: angle is a full turn — nothing to rotate.", true);
      return { ok: false };
    }
    const res = await placedGroupOp("group_rotate",
      { ids, angle_deg: angle });
    if (res && res.ok) {
      window.placedStudioObjects = res.objects
        || window.placedStudioObjects;
      syncPlacedGroupState(res);
      if (res.changed) {
        window.recordPlacedObjectHistory?.(
          `Rotate ${res.changed_count} placed object(s) by ${res.angle_deg} degrees around selection centre (${res.pivot?.x}, ${res.pivot?.z})`);
      }
      renderPlaced3DObjectsOnMap();
      window.showStudioToast?.(
        res.changed
          ? `Rotated ${res.changed_count} object(s) by ${res.angle_deg}° around selection centre (${res.pivot?.x}, ${res.pivot?.z})`
            + (res.ai_rebound !== undefined
              ? ` — AI ids rebound for ${res.ai_rebound}.` : ".")
          : "Rotate Selected: nothing changed (angle too small to move any object).",
        false);
    } else {
      renderPlaced3DObjectsOnMap();
      window.showStudioToast?.(
        `Rotate selected failed: ${window.studioBackendError ? window.studioBackendError(res) : "backend error"}`,
        true);
    }
    return res;
  };

  // Paket AC: align/distribute along one axis (backend
  // group_align/group_distribute; object origin, atomic, one
  // undo step, locked groups refuse).  No optimistic local
  // move: on refusal the viewport shows the unmoved truth.
  async function alignDistributePlacedGroup(op) {
    const ids = effectiveSelectedPlacedIds();
    const isAlign = op === "group_align";
    const label = isAlign ? "Align Selected" : "Distribute Selected";
    const need = isAlign ? 2 : 3;
    if (ids.length < need) {
      window.showStudioToast?.(
        `${label}: select at least ${need} placed objects first (Ctrl/Cmd+click for multi-select).`, true);
      return { ok: false };
    }
    const axis = document.getElementById("selPlacedAlignAxis")?.value || "x";
    const mode = document.getElementById("selPlacedAlignMode")?.value || "mean";
    const res = await placedGroupOp(op,
      isAlign ? { ids, axis, mode } : { ids, axis });
    if (res && res.ok) {
      window.placedStudioObjects = res.objects
        || window.placedStudioObjects;
      syncPlacedGroupState(res);
      if (res.changed) {
        window.recordPlacedObjectHistory?.(
          isAlign
            ? `Align ${res.selected_count} placed object(s) to ${axis.toUpperCase()}=${res.target} (${mode})`
            : `Distribute ${res.selected_count} placed object(s) evenly along ${axis.toUpperCase()}`);
      }
      renderPlaced3DObjectsOnMap();
      window.showStudioToast?.(
        res.changed
          ? (isAlign
            ? `Aligned ${res.changed_count} of ${res.selected_count} object(s) to ${axis.toUpperCase()}=${res.target} (${mode}, object origin)`
            : `Distributed ${res.changed_count} of ${res.selected_count} object(s) evenly along ${axis.toUpperCase()} (step ${res.step}m, endpoints stayed)`)
            + (res.ai_rebound !== undefined
              ? ` — AI ids rebound for ${res.ai_rebound}.` : ".")
          : `${label}: nothing changed (already ${isAlign ? "aligned" : "evenly distributed"} along ${axis.toUpperCase()}).`,
        false);
    } else {
      renderPlaced3DObjectsOnMap();
      window.showStudioToast?.(
        `${label} failed: ${window.studioBackendError ? window.studioBackendError(res) : "backend error"}`,
        true);
    }
    return res;
  }

  window.alignSelectedPlacedGroup = function () {
    return alignDistributePlacedGroup("group_align");
  };

  window.distributeSelectedPlacedGroup = function () {
    return alignDistributePlacedGroup("group_distribute");
  };

  window.duplicateSelectedPlacedGroup = async function () {
    // Paket Y: atomic multi-duplicate; the Move Δ fields are the
    // copy offset (0/0/0 copies in place, copies become the
    // selection so Move Selected can shift them).  No optimistic
    // local copies: on refusal nothing appears.
    const ids = effectiveSelectedPlacedIds();
    if (!ids.length) {
      window.showStudioToast?.(
        "Duplicate Selected: select placed object(s) first (Ctrl/Cmd+click for multi-select).", true);
      return { ok: false };
    }
    const [dx, dy, dz] = placedDeltaValues();
    if (![dx, dy, dz].every(Number.isFinite)) {
      window.showStudioToast?.(
        "Duplicate Selected: ΔX/ΔY/ΔZ (copy offset) must be numbers (metres, empty is not 0).", true);
      return { ok: false };
    }
    const res = await placedGroupOp("group_duplicate",
      { ids, dx, dy, dz });
    if (res && res.ok) {
      window.placedStudioObjects = res.objects
        || window.placedStudioObjects;
      syncPlacedGroupState(res);
      window.selectedStudioObjectIds = res.duplicated_ids || [];
      window.selectedStudioObjectId =
        window.selectedStudioObjectIds[0] || null;
      window.recordPlacedObjectHistory?.(
        `Duplicate ${res.changed_count} placed object(s) by (${dx}, ${dy}, ${dz})`);
      renderPlaced3DObjectsOnMap();
      window.showStudioToast?.(
        `Duplicated ${res.changed_count} object(s) by (${dx}, ${dy}, ${dz}) — copies are now selected`
        + (res.ai_rebound !== undefined
          ? `; AI ids rebound for ${res.ai_rebound} copy/copies` : "")
        + (res.story_ids_cleared
          ? `; story_id cleared on ${res.story_ids_cleared} copy/copies (must stay unique).`
          : "."),
        false);
    } else {
      renderPlaced3DObjectsOnMap();
      window.showStudioToast?.(
        `Duplicate selected failed: ${window.studioBackendError ? window.studioBackendError(res) : "backend error"}`,
        true);
    }
    return res;
  };


  window.arraySelectedPlacedGroup = async function () {
    // Paket AD: atomic array -- N additional copies of every
    // selected object, each one Move Δ step further along
    // (backend group_array; one undo step, locked groups
    // refuse, story_id cleared, AI ids rebound per copy).
    // No optimistic local copies: on refusal nothing appears.
    const ids = effectiveSelectedPlacedIds();
    if (!ids.length) {
      window.showStudioToast?.(
        "Array Selected: select placed object(s) first (Ctrl/Cmd+click for multi-select).", true);
      return { ok: false };
    }
    const rawCount = (document.getElementById("inpPlacedArrayCount")?.value || "").trim();
    const count = /^\d+$/.test(rawCount) ? Number(rawCount) : NaN;
    if (!Number.isInteger(count) || count < 1 || count > 100) {
      window.showStudioToast?.(
        "Array Selected: copies must be a whole number between 1 and 100 (additional copies per selected object).", true);
      return { ok: false };
    }
    const [dx, dy, dz] = placedDeltaValues();
    if (![dx, dy, dz].every(Number.isFinite)) {
      window.showStudioToast?.(
        "Array Selected: ΔX/ΔY/ΔZ (array step) must be numbers (metres, empty is not 0).", true);
      return { ok: false };
    }
    if (!dx && !dy && !dz) {
      window.showStudioToast?.(
        "Array Selected: step is 0/0/0 — copies would stack on the originals. Set a Move Δ step first.", true);
      return { ok: false };
    }
    const res = await placedGroupOp("group_array",
      { ids, count, dx, dy, dz });
    if (res && res.ok) {
      window.placedStudioObjects = res.objects
        || window.placedStudioObjects;
      syncPlacedGroupState(res);
      window.selectedStudioObjectIds = res.array_ids
        || res.duplicated_ids || [];
      window.selectedStudioObjectId =
        window.selectedStudioObjectIds[0] || null;
      window.recordPlacedObjectHistory?.(
        `Array ${ids.length} placed object(s) x${count} step (${dx}, ${dy}, ${dz})`);
      renderPlaced3DObjectsOnMap();
      window.showStudioToast?.(
        `Arrayed ${ids.length} object(s): ${res.changed_count} copies (${count} step(s) of ${dx}, ${dy}, ${dz}) — copies are now selected`
        + (res.ai_rebound !== undefined
          ? `; AI ids rebound for ${res.ai_rebound} copy/copies` : "")
        + (res.story_ids_cleared
          ? `; story_id cleared on ${res.story_ids_cleared} copy/copies (must stay unique).`
          : "."),
        false);
    } else {
      renderPlaced3DObjectsOnMap();
      window.showStudioToast?.(
        `Array selected failed: ${window.studioBackendError ? window.studioBackendError(res) : "backend error"}`,
        true);
    }
    return res;
  };

  // Paket AE: copy/paste placed objects.  The clipboard is a
  // snapshot (window.studioPlacedClipboard) that survives a
  // level switch, so a built base can be pasted into another
  // level; the backend group_paste op validates every entry,
  // clears story_id, never reads clipboard AI ids and rebinds
  // LVID/GVID at the paste position (ai_ids_missing is reported
  // honestly when no level.ai is mounted).
  // Paket AG: the clipboard also survives a browser restart via
  // localStorage (this browser only, nothing leaves the machine).
  // story_id is never persisted.  A stored value is restored
  // only if it passes the same shape/caps the backend enforces
  // (<=1000 objects, string caps, finite numbers, scale bounds);
  // anything else is ignored, never half-restored.  If storage
  // is blocked/full, copy still works for the session and the
  // toast says it was not persisted.
  const PLACED_CLIPBOARD_STORAGE_KEY =
    "anomaly_studio_placed_clipboard_v1";
  function validatedStoredClipboard(raw) {
    let data;
    try { data = JSON.parse(raw || "null"); } catch (e) { return null; }
    if (!data || typeof data !== "object" || Array.isArray(data)) return null;
    if (typeof data.source_level !== "string"
        || data.source_level.length > 128) return null;
    if (!Array.isArray(data.objects) || !data.objects.length
        || data.objects.length > 1000) return null;
    const caps = { name: 256, section: 128, mesh: 512,
                   category: 64, group: 64 };
    const objects = [];
    for (const o of data.objects) {
      if (!o || typeof o !== "object" || Array.isArray(o)) return null;
      const entry = { story_id: "" };
      for (const [key, cap] of Object.entries(caps)) {
        const val = o[key] ?? (key === "category" ? "npc" : "");
        if (typeof val !== "string" || val.length > cap) return null;
        entry[key] = val;
      }
      if (!entry.section.trim()) return null;
      for (const key of ["x", "y", "z", "rot_y", "scale"]) {
        const val = o[key] ?? (key === "scale" ? 1 : 0);
        if (typeof val !== "number" || !Number.isFinite(val)) return null;
        entry[key] = val;
      }
      if (entry.scale < 0.05 || entry.scale > 20) return null;
      objects.push(entry);
    }
    return { source_level: data.source_level, objects };
  }
  window.studioPlacedClipboard = null;
  try {
    window.studioPlacedClipboard = validatedStoredClipboard(
      localStorage.getItem(PLACED_CLIPBOARD_STORAGE_KEY));
  } catch (e) { window.studioPlacedClipboard = null; }
  window.studioPlacedClipboardRestored =
    Boolean(window.studioPlacedClipboard);

  window.copySelectedPlacedGroup = function () {
    const ids = effectiveSelectedPlacedIds();
    if (!ids.length) {
      window.showStudioToast?.(
        "Copy Selected: select placed object(s) first (Ctrl/Cmd+click for multi-select).", true);
      return { ok: false };
    }
    const byId = new Map((window.placedStudioObjects || [])
      .map((o) => [o.id, o]));
    const objects = ids.map((id) => byId.get(id)).filter(Boolean)
      .map((o) => ({
        name: o.name || "", section: o.section || "",
        mesh: o.mesh || "", category: o.category || "npc",
        group: o.group || "",
        x: o.x, y: o.y, z: o.z,
        rot_y: o.rot_y || 0, scale: o.scale ?? 1,
        story_id: o.story_id || "",
      }));
    window.studioPlacedClipboard = {
      source_level: window.currentLevel || "l01_escape",
      objects,
    };
    let persisted = false;
    try {
      localStorage.setItem(PLACED_CLIPBOARD_STORAGE_KEY, JSON.stringify({
        source_level: window.studioPlacedClipboard.source_level,
        objects: objects.map((o) => ({ ...o, story_id: "" })),
      }));
      persisted = true;
    } catch (e) { persisted = false; }
    refreshPlacedGroupOptions();
    window.showStudioToast?.(
      `Copied ${objects.length} placed object(s) from ${window.studioPlacedClipboard.source_level} — Paste (Ctrl+V) inserts them here or on another level, offset by Move Δ. story_id/AI ids are not copied.`
      + (persisted
        ? " Clipboard is stored in this browser and survives a restart."
        : " Note: browser storage is blocked/full, so this clipboard only lives for this session."),
      !persisted);
    return { ok: true, count: objects.length };
  };

  window.pastePlacedClipboard = async function () {
    const clip = window.studioPlacedClipboard;
    if (!clip || !clip.objects.length) {
      window.showStudioToast?.(
        "Paste: clipboard is empty — Copy Selected (Ctrl+C) first.", true);
      return { ok: false };
    }
    const [dx, dy, dz] = placedDeltaValues();
    if (![dx, dy, dz].every(Number.isFinite)) {
      window.showStudioToast?.(
        "Paste: ΔX/ΔY/ΔZ (paste offset) must be numbers (metres, empty is not 0).", true);
      return { ok: false };
    }
    const res = await placedGroupOp("group_paste", {
      objects: clip.objects, source_level: clip.source_level,
      dx, dy, dz,
    });
    if (res && res.ok) {
      window.placedStudioObjects = res.objects
        || window.placedStudioObjects;
      syncPlacedGroupState(res);
      window.selectedStudioObjectIds = res.pasted_ids || [];
      window.selectedStudioObjectId =
        window.selectedStudioObjectIds[0] || null;
      window.recordPlacedObjectHistory?.(
        `Paste ${res.changed_count} placed object(s) on ${res.level}`
        + (res.cross_level ? ` (from ${res.source_level})` : ""));
      renderPlaced3DObjectsOnMap();
      window.showStudioToast?.(
        `Pasted ${res.changed_count} object(s) on ${res.level}`
        + (res.cross_level ? ` (copied from ${res.source_level})` : "")
        + ` offset by (${dx}, ${dy}, ${dz}) — pasted objects are now selected`
        + `; AI ids rebound for ${res.ai_rebound}`
        + (res.ai_ids_missing
          ? `, ${res.ai_ids_missing} without fresh AI ids (no level.ai mounted — move/snap them after mounting so the export ids match)`
          : "")
        + (res.story_ids_cleared
          ? `; story_id cleared on ${res.story_ids_cleared} (must stay unique).`
          : "."),
        Boolean(res.ai_ids_missing));
    } else {
      renderPlaced3DObjectsOnMap();
      window.showStudioToast?.(
        `Paste failed: ${window.studioBackendError ? window.studioBackendError(res) : "backend error"}`,
        true);
    }
    return res;
  };

  window.selectAllPlacedObjects = function () {
    // Selects what the search/group filter shows on this level;
    // the toast says filtered-vs-total so a filtered Select All
    // never silently pretends to be the whole level.
    const shown = filteredPlacedObjects();
    const total = (window.placedStudioObjects || []).length;
    if (!shown.length) {
      window.showStudioToast?.(
        total
          ? "Select All: no placed objects match the current search/group filter."
          : "Select All: no placed objects on this level.",
        true);
      return { ok: false };
    }
    window.selectedStudioObjectIds = shown.map((o) => o.id);
    window.selectedStudioObjectId = shown[0].id;
    renderPlaced3DObjectsOnMap();
    window.showStudioToast?.(
      shown.length === total
        ? `Selected all ${total} placed object(s) on this level.`
        : `Selected ${shown.length} of ${total} placed object(s) (search/group filter active — clear it to select the whole level).`,
      false);
    return { ok: true, count: shown.length, total };
  };

  window.deleteSelectedPlacedGroup = async function () {
    // Paket Y: atomic multi-delete, one undo step.  Confirm first
    // (names capped); backend refuses the whole delete if any
    // object sits in a locked group.
    const ids = effectiveSelectedPlacedIds();
    if (!ids.length) {
      window.showStudioToast?.(
        "Delete Selected: select placed object(s) first (Ctrl/Cmd+click for multi-select).", true);
      return { ok: false };
    }
    const names = (window.placedStudioObjects || [])
      .filter((o) => ids.includes(o.id))
      .map((o) => o.name || o.id);
    const shown = names.slice(0, 10).join(", ")
      + (names.length > 10 ? `, … (+${names.length - 10} more)` : "");
    const confirmed = await window.studioConfirm({
      title: `Delete ${ids.length} placed object(s)?`,
      message: `${shown}\nOne undo step (Ctrl+Z) restores them.`,
      confirmLabel: "Delete",
    });
    if (!confirmed) {
      return { ok: false, cancelled: true };
    }
    const res = await placedGroupOp("group_delete", { ids });
    if (res && res.ok) {
      window.placedStudioObjects = res.objects
        || window.placedStudioObjects;
      syncPlacedGroupState(res);
      window.selectedStudioObjectIds = [];
      window.selectedStudioObjectId = null;
      window.recordPlacedObjectHistory?.(
        `Delete ${res.changed_count} placed object(s)`);
      renderPlaced3DObjectsOnMap();
      window.showStudioToast?.(
        `Deleted ${res.changed_count} object(s) — Ctrl+Z undoes.`,
        false);
    } else {
      renderPlaced3DObjectsOnMap();
      window.showStudioToast?.(
        `Delete selected failed: ${window.studioBackendError ? window.studioBackendError(res) : "backend error"}`,
        true);
    }
    return res;
  };

  // Selected placed object wins; otherwise the selected level spawn.
  function currentBindingTarget() {
    const obj = (window.placedStudioObjects || [])
      .find((o) => o.id === window.selectedStudioObjectId);
    if (obj) {
      return { kind: "placed", refId: obj.id, obj,
               label: `${obj.name || obj.id} [${obj.section || ""}]`,
               refIds: [obj.id, obj.name, obj.story_id] };
    }
    const spawns = (typeof currentSpawns !== "undefined" &&
                    Array.isArray(currentSpawns)) ? currentSpawns : [];
    const idx = (typeof selectedSpawnIndex !== "undefined")
      ? selectedSpawnIndex : -1;
    const sp = idx >= 0 ? spawns[idx] : null;
    if (sp) {
      const nm = sp.entity_name || sp.name || "";
      if (nm) {
        return { kind: "spawn", refId: nm, obj: sp,
                 label: `${nm} [${sp.section_name || sp.section || ""}]`,
                 refIds: [nm, sp.story_id] };
      }
    }
    return null;
  }

  window.refreshPlacedQuestBinding = function () {
    const status = document.getElementById("placedQuestBindStatus");
    const sel = document.getElementById("selBindQuestNode");
    if (!status || !sel) return;
    const target = currentBindingTarget();
    const nodes = window.questNodesForBinding
      ? window.questNodesForBinding() : [];
    const curSel = sel.value;
    sel.innerHTML = `<option value="">-- Bind quest node to selection --</option>` +
      nodes.map((n) =>
        `<option value="${escapeHtml(n.id)}">${escapeHtml(n.id)} — ${escapeHtml(n.title)}${n.bound_object_id ? ` (bound: ${escapeHtml(n.bound_object_id)})` : ""}</option>`
      ).join("");
    if ([...sel.options].some((o) => o.value === curSel)) sel.value = curSel;
    if (!target) {
      status.textContent = nodes.length
        ? "Select a placed object or spawn to see bound quests."
        : "No quest graph loaded yet — open the Quests tab first, then bind from here.";
      return;
    }
    const bound = window.questNodesBoundTo
      ? window.questNodesBoundTo(target.refIds) : [];
    status.innerHTML = bound.length
      ? `<b>${escapeHtml(target.label)}</b> bound to: ` +
        bound.map((n) =>
          `<a href="#" class="placed-bound-quest" data-nid="${escapeHtml(n.id)}" style="color:#d6a055;" title="Open in Quests tab">${escapeHtml(n.id)}</a>`
        ).join(", ")
      : `<b>${escapeHtml(target.label)}</b> — no quest bound yet.`;
    status.querySelectorAll(".placed-bound-quest").forEach((a) => {
      a.addEventListener("click", (ev) => {
        ev.preventDefault();
        window.openQuestNodeInQuestTab?.(a.dataset.nid);
      });
    });
  };

  window.bindSelectedObjectToQuest = function () {
    const target = currentBindingTarget();
    const nodeId = document.getElementById("selBindQuestNode")?.value || "";
    if (!target) {
      window.showStudioToast?.("Bind: select a placed object or spawn first.", true);
      return { ok: false };
    }
    if (!nodeId) {
      window.showStudioToast?.("Bind: choose a quest node first (load a graph in the Quests tab if the list is empty).", true);
      return { ok: false };
    }
    const res = window.bindQuestNodeToObject
      ? window.bindQuestNodeToObject(nodeId, target.kind, target.refId, target.obj)
      : { ok: false };
    if (res && res.ok) {
      window.showStudioToast?.(
        `Bound quest "${nodeId}" to ${target.label} (${res.guidedField} filled; open the quest inspector to regenerate target/condlist, then Save).`, false);
      window.refreshPlacedQuestBinding();
    } else {
      window.showStudioToast?.(`Bind failed: quest node "${nodeId}" not found in the loaded graph.`, true);
    }
    return res;
  };

  // NPC/item placeholder silhouettes: placed objects must never be
  // invisible just because a base-game mesh is not mounted.  The
  // placeholder shows immediately, carries the role as a label, and
  // is removed as soon as the real OGF model loads.
  function placedRoleLabel(o) {
    const s = `${o.role || ""} ${o.category || ""} ${o.section || ""} ${o.name || ""}`.toLowerCase();
    if (s.includes("trader")) return "NPC · Trader";
    if (s.includes("mechanic")) return "NPC · Mechanic";
    if (s.includes("guard")) return "NPC · Guard";
    if (s.includes("patrol")) return "NPC · Patrol";
    if (s.includes("campfire")) return "Campfire";
    if (s.includes("personal_box") || s.includes("inventory_box") || s.includes("stash")) return "Personal stash";
    if (s.includes("sleep")) return "Sleeping place";
    if (s.includes("workbench") || s.includes("toolkit")) return "Workbench";
    if ((o.category || "") === "npc" || s.includes("stalker")) return "NPC · Stalker";
    return (o.category || "Item").replace(/^./, (c) => c.toUpperCase());
  }
  function placedLabelSprite(THREE, text) {
    const canvas = document.createElement("canvas");
    canvas.width = 512; canvas.height = 96;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "rgba(41,45,48,0.88)";
    ctx.fillRect(0, 0, 512, 96);
    ctx.strokeStyle = "#c58a3a"; ctx.lineWidth = 6;
    ctx.strokeRect(3, 3, 506, 90);
    ctx.fillStyle = "#f2ede3";
    ctx.font = "bold 40px sans-serif";
    ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.fillText(text, 256, 50, 480);
    const tex = new THREE.CanvasTexture(canvas);
    const spr = new THREE.Sprite(new THREE.SpriteMaterial(
      { map: tex, depthTest: false, transparent: true }));
    spr.scale.set(1.7, 0.32, 1);
    spr.renderOrder = 995;
    return spr;
  }
  function buildPlacedPlaceholder(THREE, o) {
    const label = placedRoleLabel(o);
    const g = new THREE.Group();
    g.name = "PlacedPlaceholder";
    const mat = (c) => new THREE.MeshBasicMaterial({ color: c });
    const olive = mat(0x51583b), petrol = mat(0x174b50),
      amber = mat(0xc58a3a), concrete = mat(0x777873),
      graphite = mat(0x292d30);
    const add = (geom, material, x, y, z, rx, ry, rz) => {
      const m = new THREE.Mesh(geom, material);
      m.position.set(x, y, z);
      if (rx) m.rotation.x = rx;
      if (ry) m.rotation.y = ry;
      if (rz) m.rotation.z = rz;
      m.userData = { studioObjectId: o.id, placedObject: o };
      g.add(m); return m;
    };
    if (label.startsWith("NPC")) {
      // Humanoid silhouette ~1.8 m: legs, torso, arms, head, backpack.
      add(new THREE.BoxGeometry(0.18, 0.8, 0.22), graphite, -0.13, 0.4, 0);
      add(new THREE.BoxGeometry(0.18, 0.8, 0.22), graphite, 0.13, 0.4, 0);
      add(new THREE.BoxGeometry(0.52, 0.68, 0.3), olive, 0, 1.14, 0);
      add(new THREE.BoxGeometry(0.14, 0.62, 0.18), olive, -0.36, 1.12, 0, 0, 0, 0.12);
      add(new THREE.BoxGeometry(0.14, 0.62, 0.18), olive, 0.36, 1.12, 0, 0, 0, -0.12);
      add(new THREE.SphereGeometry(0.17, 12, 10), concrete, 0, 1.66, 0);
      add(new THREE.ConeGeometry(0.21, 0.3, 12), petrol, 0, 1.82, 0);
      add(new THREE.BoxGeometry(0.42, 0.55, 0.2), petrol, 0, 1.18, -0.26);
      add(new THREE.BoxGeometry(0.56, 0.1, 0.34), amber, 0, 1.46, 0);
    } else if (label === "Campfire") {
      for (let i = 0; i < 5; i++) {
        const a = (i / 5) * Math.PI * 2;
        add(new THREE.CylinderGeometry(0.05, 0.05, 0.9, 6), graphite,
          Math.cos(a) * 0.22, 0.1, Math.sin(a) * 0.22,
          Math.PI / 2.4, 0, a);
      }
      add(new THREE.ConeGeometry(0.34, 0.95, 10),
        new THREE.MeshBasicMaterial({ color: 0xc58a3a, transparent: true, opacity: 0.9 }),
        0, 0.62, 0);
      add(new THREE.ConeGeometry(0.18, 0.6, 10),
        new THREE.MeshBasicMaterial({ color: 0xf2c14e, transparent: true, opacity: 0.95 }),
        0, 0.55, 0);
    } else if (label === "Sleeping place") {
      add(new THREE.BoxGeometry(0.75, 0.18, 2.0), petrol, 0, 0.1, 0);
      add(new THREE.BoxGeometry(0.6, 0.14, 0.45), concrete, 0, 0.16, -0.72);
      add(new THREE.BoxGeometry(0.78, 0.06, 0.5), amber, 0, 0.2, 0.55);
    } else if (label === "Workbench") {
      add(new THREE.BoxGeometry(1.5, 0.12, 0.8), concrete, 0, 0.82, 0);
      [[-0.65, -0.3], [0.65, -0.3], [-0.65, 0.3], [0.65, 0.3]].forEach(([x, z]) =>
        add(new THREE.BoxGeometry(0.1, 0.82, 0.1), graphite, x, 0.41, z));
      add(new THREE.BoxGeometry(0.55, 0.28, 0.4), amber, 0.25, 1.02, 0);
    } else {
      // Stash / generic item: solid crate with amber lid stripe.
      add(new THREE.BoxGeometry(0.85, 0.6, 0.65), olive, 0, 0.3, 0);
      add(new THREE.BoxGeometry(0.9, 0.12, 0.7), petrol, 0, 0.66, 0);
      add(new THREE.BoxGeometry(0.92, 0.08, 0.18), amber, 0, 0.45, 0);
    }
    const spr = placedLabelSprite(THREE, label);
    spr.position.y = label.startsWith("NPC") ? 2.2 : 1.15;
    spr.userData = { studioObjectId: o.id, placedObject: o };
    g.add(spr);
    g.traverse((c) => { c.userData = { studioObjectId: o.id, placedObject: o }; });
    return g;
  }
  window.buildPlacedPlaceholder = buildPlacedPlaceholder;
  window.placedRoleLabel = placedRoleLabel;

  window.renderPlaced3DObjectsOnMap = renderPlaced3DObjectsOnMap;
  function renderPlaced3DObjectsOnMap() {
    refreshPlacedEntityListDropdown();
    const scene = window.mapScene;
    const THREE = window.THREE;
    if (!scene || !THREE) return;
    if (window.transformControl && window.transformControl.object?.userData?.studioObjectId) {
      window.transformControl.detach();
    }
    if (studioPlacementGroup3D) {
      scene.remove(studioPlacementGroup3D);
      window.disposeStudioObject3D?.(studioPlacementGroup3D);
    }
    studioPlacementGroup3D = new THREE.Group();
    studioPlacementGroup3D.name = "StudioPlacedObjects3D";
    window.studioPlacementGroup3D = studioPlacementGroup3D;

    // Paket N: hidden groups leave the 3D viewport (they stay in
    // the list above and in exports), on top of the layer filter.
    const filtered = filteredPlacedObjects();
    const wire3d = window.StudioQuestWire;
    const shownIn3D = wire3d
      ? wire3d.placedObjectsShownIn3D(
          placedFilterState().hideNonMatching
            ? filtered : (window.placedStudioObjects || []),
          window.placedGroupState || {})
      : (placedFilterState().hideNonMatching
          ? filtered : (window.placedStudioObjects || []));
    const selectedIdSet = new Set(effectiveSelectedPlacedIds());
    const multiSelected = selectedIdSet.size > 1;
    shownIn3D.forEach((o) => {
      const isSel = o.id === window.selectedStudioObjectId;
      const isMulti = !isSel && selectedIdSet.has(o.id);
      const g = new THREE.Group();
      g.position.set(o.x || 0, o.y || 0, o.z || 0);
      g.rotation.y = ((o.rot_y || 0) * Math.PI) / 180;
      const sc = o.scale || 1.0;
      g.scale.set(sc, sc, sc);
      g.userData = { studioObjectId: o.id, placedObject: o };

      // 1. SDK Ground Ring + Facing Direction Cone (shared geom/materials)
      const shared = placedSharedAssets(THREE);
      const isLocked = isPlacedLockedUI(o);
      const ringMesh = new THREE.Mesh(
        shared.ringGeom,
        isSel ? shared.ringMatSel
          : isMulti ? shared.ringMatMulti
          : isLocked ? shared.ringMatLocked : shared.ringMat);
      ringMesh.position.y = 0.03;
      ringMesh.renderOrder = 990;
      ringMesh.userData = { studioObjectId: o.id, placedObject: o };
      g.add(ringMesh);

      const dirMesh = new THREE.Mesh(
        shared.dirGeom,
        isSel ? shared.dirMatSel
          : isMulti ? shared.dirMatMulti
          : isLocked ? shared.dirMatLocked : shared.dirMat);
      dirMesh.position.set(0, 0.08, 0.78);
      dirMesh.renderOrder = 991;
      dirMesh.userData = { studioObjectId: o.id, placedObject: o };
      g.add(dirMesh);

      // 2. Fallback wireframe cage (shown immediately and kept as subtle selection bounds)
      const fallbackCage = new THREE.LineSegments(
        shared.cageGeom,
        isSel ? shared.cageMatSel
          : isMulti ? shared.cageMatMulti
          : isLocked ? shared.cageMatLocked : shared.cageMat);
      fallbackCage.position.y = 0.6;
      fallbackCage.userData = { studioObjectId: o.id, placedObject: o };
      g.add(fallbackCage);

      // 2b. Visible role placeholder until the real mesh loads;
      // kept (with label) when the mesh is missing from mounted data.
      const placeholder = buildPlacedPlaceholder(THREE, o);
      g.add(placeholder);

      // 3. Load and attach the REAL 3D .OGF Model + DDS Texture from VFS!
      const meshPath = (o.mesh || "").replace(/\\/g, "/");
      if (meshPath && typeof window.fetchOgfCached === "function" && typeof window.createThreeObjectFromOgfData === "function") {
        const placedLevel = o.level || window.currentLevel || "l01_escape";
        const placedModelFailed = () => {
          // Paket AR: placed objects silently stayed wireframe
          // cages when their model failed (spawn models already
          // toast since Paket AO).  Once per level, not per object.
          if (window._placedModelToastLevel !== placedLevel) {
            window._placedModelToastLevel = placedLevel;
            window.showStudioToast?.(
              "Some placed-object models failed to load -- affected " +
              "objects show a wireframe cage placeholder. See console.",
              true);
          }
        };
        window.fetchOgfCached(meshPath, placedLevel).then((data) => {
          if (!data || data.error) { placedModelFailed(); return; }
          const ogfObj = window.createThreeObjectFromOgfData(data, o.level || window.currentLevel || "l01_escape", true, false);
          ogfObj.userData = { ...ogfObj.userData, studioObjectId: o.id, placedObject: o };
          ogfObj.traverse((child) => {
            // traverse includes ogfObj itself: merge, never replace,
            // or invisibleVisual is lost before the check below.
            child.userData = { ...child.userData, studioObjectId: o.id, placedObject: o };
          });
          if (ogfObj.userData.invisibleVisual) {
            // Engine-invisible visual (glow texture): keep the
            // role placeholder so the placed object stays visible
            // and selectable in the editor.
            window.disposeStudioObject3D?.(ogfObj);
          } else {
            g.add(ogfObj);
            g.remove(placeholder);
            window.disposeStudioObject3D?.(placeholder);
          }
          window.toggleMapLayers?.(); // wireframe/plain also for late OGFs
          // Adjust selection box to fit real OGF bounding box
          const box = new THREE.Box3().setFromObject(ogfObj);
          if (!box.isEmpty()) {
            const sz = new THREE.Vector3();
            const center = new THREE.Vector3();
            box.getSize(sz);
            box.getCenter(center);
            g.worldToLocal(center);
            fallbackCage.scale.set(
              Math.max(sz.x, 0.35) / 0.75,
              Math.max(sz.y, 0.35) / 1.2,
              Math.max(sz.z, 0.35) / 0.75
            );
            fallbackCage.position.copy(center);
            fallbackCage.material = isSel ? shared.cageMatSelLoaded
              : isMulti ? shared.cageMatMultiLoaded : shared.cageMatHidden;
          }
        }).catch((err) => {
          console.warn("Placed-object model failed:", meshPath, err);
          placedModelFailed();
        });
      }

      studioPlacementGroup3D.add(g);

      // No gizmo for a locked primary or a multi-selection:
      // dragging would move one object the user did not single out
      // (or one the backend refuses to move).
      if (isSel && !multiSelected && !isPlacedLockedUI(o)
          && window.transformControl && window.editorMode !== "place") {
        window.transformControl.attach(g);
      }
    });
    scene.add(studioPlacementGroup3D);
  }
  window.renderPlaced3DObjectsOnMap = renderPlaced3DObjectsOnMap;

  // -------------------------------------------------------------------------
  
  window.runFullMultiTabBrowserQA = async function runFullMultiTabBrowserQA() {
    const params = new URLSearchParams(window.location.search);
    if (params.get("qa_auto") !== "v010") return;
    const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
    await sleep(250);
    const rep = { ok: true, tabs: {} };
    try {
      window.switchTab("quests");
      await sleep(500);
      const qNodes = document.querySelectorAll("#bpNodesContainer .bp-node").length;
      const inspEl = document.getElementById("qInspector");
      const splitterEl = document.getElementById("questInspResizer");
      const tab1Text = document.getElementById("tab-quests")?.innerText || "";
      rep.tabs.tab1_quests = {
        node_count: qNodes,
        has_resizable_splitter: Boolean(splitterEl),
        inspector_width: inspEl ? Math.round(inspEl.getBoundingClientRect().width) : 0,
        has_german_remnants: /Phrasen|Suche Quest|Klicke/i.test(tab1Text),
      };

      window.switchTab("map");
      await sleep(500);
      if (typeof window.setGizmoMode === "function") window.setGizmoMode("place");
      const placeModeActive = window.editorMode === "place";
      if (typeof window.setGizmoMode === "function") window.setGizmoMode("translate");
      const pRes = await window.placeStudio3DObject({
        x: -146.5,
        y: -19.8,
        z: -145.2,
        section: "quest_case_01",
        mesh: "dynamics\\equipments\\quest\\box_black.ogf",
        category: "item"
      });
      await sleep(450);
      const placed3DCount = window.studioPlacementGroup3D ? window.studioPlacementGroup3D.children.length : 0;
      const gizmoAttached = Boolean(window.transformControl && window.transformControl.object);
      if (pRes && pRes.ok) {
        await window.deleteSelectedStudio3DObject();
      }
      const mapCanvasEl = document.querySelector("#mapCanvas canvas");
      const mapRect = mapCanvasEl ? mapCanvasEl.getBoundingClientRect() : { width: 0, height: 0 };
      const mapParentRect = document.getElementById("mapCanvas")?.getBoundingClientRect() || { width: 0, height: 0 };
      const tab2Text = document.getElementById("tab-map")?.innerText || "";
      rep.tabs.tab2_map = {
        canvas_w: Math.round(mapRect.width),
        canvas_h: Math.round(mapRect.height),
        parent_w: Math.round(mapParentRect.width),
        parent_h: Math.round(mapParentRect.height),
        fills_viewport:
          mapRect.width >= mapParentRect.width - 4 &&
          mapRect.height >= mapParentRect.height - 4 &&
          mapRect.width > 700,
        sdk_place_mode_ok: placeModeActive,
        sdk_placed_3d_ogf_ok: placed3DCount >= 1 && gizmoAttached,
        has_german_remnants: /Spawns im Level|Pfeiltasten|Klick-Auswahl|Achsen:/i.test(tab2Text),
      };

      window.switchTab("ogf");
      if (typeof window.loadOgfModel === "function") {
        await window.loadOgfModel("dynamics/weapons/wpn_ak74/wpn_ak74.ogf");
      }
      await sleep(500);
      const ogfCanvasEl = document.querySelector("#ogfCanvas canvas");
      const ogfRect = ogfCanvasEl ? ogfCanvasEl.getBoundingClientRect() : { width: 0, height: 0 };
      const ogfParentRect = document.getElementById("ogfCanvas")?.getBoundingClientRect() || { width: 0, height: 0 };
      const ogfVerts = document.querySelector("#ogfInspector .val")?.textContent || "0";
      const ogfListCount = document.querySelectorAll("#ogfList .list-item").length;
      const tab3Text = document.getElementById("tab-ogf")?.innerText || "";
      rep.tabs.tab3_ogf = {
        canvas_w: Math.round(ogfRect.width),
        canvas_h: Math.round(ogfRect.height),
        parent_w: Math.round(ogfParentRect.width),
        parent_h: Math.round(ogfParentRect.height),
        fills_viewport:
          ogfRect.width >= ogfParentRect.width - 4 &&
          ogfRect.height >= ogfParentRect.height - 4 &&
          ogfRect.width > 700,
        ogf_verts: ogfVerts,
        ogf_list_items: ogfListCount,
        has_custom_file_btn: Boolean(document.getElementById("lblCustomOgfFileName")),
        has_german_remnants: /Modelle|Echte|suchen|Durchsuchen/i.test(tab3Text),
      };

      window.switchTab("pack");
      await sleep(250);
      const tab4Text = document.getElementById("tab-pack")?.innerText || "";
      rep.tabs.tab4_pack = {
        has_direct_db0_builder: tab4Text.includes("Direct .db0 Mod Archive Builder"),
        has_german_remnants: /Quell-Ordner|Modulare|Jetzt/i.test(tab4Text),
      };

      window.switchTab("howto");
      await sleep(250);
      const tab5Text = document.getElementById("tab-howto")?.innerText || "";
      rep.tabs.tab5_howto = {
        has_shortcuts: tab5Text.includes("Keyboard & Mouse Shortcuts"),
        has_german_remnants: /Komplettes|Klicke|Danksagungen/i.test(tab5Text),
      };

      const finalTab = params.get("tab") || "quests";
      window.switchTab(finalTab);
      await sleep(300);
    } catch (err) {
      rep.ok = false;
      rep.error = String(err);
    }
    await fetch("/api/qa_browser_report", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(rep),
    });
  }

  // INITIALIZE ON DOM READY
  // -------------------------------------------------------------------------
  function initV010Alpha() {
    setupTopControlsAndTabOrder();
    setupResizableQuestInspector();
    injectConsolePanel();
    inject3DPlacementBar();
    scrubGermanStrings();

    // Open Tab #1 (Story, Dialog & Quest Builder) by default on startup
    setTimeout(() => {
      setupTopControlsAndTabOrder();
      setupResizableQuestInspector();
      inject3DPlacementBar();
      scrubGermanStrings();
      if (typeof window.switchTab === "function") {
        const reqTab = new URLSearchParams(window.location.search).get("tab") || "quests";
        window.switchTab(reqTab);
      }
      pollConsoleLogs();
      window.seedPlacedObjectHistory?.();
      window.syncStudioHistoryButtons?.();
      // First-Launch Path Setup Wizard check (skipped during automated headless QA runs)
      if (!new URLSearchParams(window.location.search).get("qa_auto")) {
        fetch("/api/settings")
          .then(async (r) => {
            const d = await r.json().catch(() => null);
            if (!r.ok || !d || !d.settings) {
              throw new Error(window.studioBackendError(d, r.status));
            }
            return d;
          })
          .then((d) => {
            if (!d.settings.first_run_completed || !d.validation?.anomaly_valid) {
              window.openStudioSettingsModal(true);
            }
          })
          .catch((e) => {
            // Paket AN: an ok:false body used to open the first-run
            // wizard as if nothing was configured, and a network
            // failure was silent.
            window.showStudioToast?.(
              `Settings could not be loaded (${(e && e.message) || e}) -- `
              + "setup state unknown, wizard not opened.", true);
          });
      }
      // N-01: same refresh path as level loads (with stale guard);
      // the level load itself refreshes again for the real level.
      window.refreshPlacedObjectsForLevel?.(window.currentLevel || "l01_escape");
    }, 350);

    setInterval(pollConsoleLogs, 2500);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initV010Alpha);
  } else {
    initV010Alpha();
  }
})();

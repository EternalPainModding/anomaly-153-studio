"use strict";

/**
 * frontend/modules/pie_ui.js (M2.3: Play-in-Editor UI injection)
 *
 * Injects the PIE CSS, toolbar buttons, S.T.A.L.K.E.R. HUD overlay and
 * Engine Launch Modal, plus refreshes translations. Extracted verbatim
 * from frontend/studio_play_mode.js.
 *
 * Plain ES module: all DOM access happens inside functions (called after
 * page load). Imports `t` from pie_i18n. Runs headless under Node.
 */

import { t } from "./pie_i18n.js";

// Inject CSS, Toolbar Buttons, Topbar Buttons, S.T.A.L.K.E.R. HUD, and Engine Launch Modal
export function injectPlayModeUI() {
  if (document.getElementById("studioPlayModeStyles")) return;

  const style = document.createElement("style");
  style.id = "studioPlayModeStyles";
  style.textContent = `
  .btn-pie-play {
  background: linear-gradient(180deg, #7d8a5f 0%, #51583b 100%) !important;
  color: #f0eee6 !important;
  border: 1px solid #7d8a5f !important;
  font-weight: 700 !important;
  padding: 5px 12px !important;
  border-radius: 5px !important;
  cursor: pointer !important;
  box-shadow: 0 0 10px rgba(66, 200, 122, 0.35);
  transition: all 0.15s ease;
  }
  .btn-pie-play:hover {
  filter: brightness(1.12);
  box-shadow: 0 0 14px rgba(66, 200, 122, 0.6);
  }
  .btn-pie-play.active-play {
  background: linear-gradient(180deg, #c47a68 0%, #b96a55 100%) !important;
  border-color: #d29a86 !important;
  box-shadow: 0 0 12px rgba(229, 83, 75, 0.65);
  }
  .btn-pie-engine {
  background: linear-gradient(180deg, #174b50 0%, #174b50 100%) !important;
  color: #a9c8c4 !important;
  border: 1px solid #a9c8c4 !important;
  font-weight: 700 !important;
  padding: 5px 11px !important;
  border-radius: 5px !important;
  cursor: pointer !important;
  transition: all 0.15s ease;
  }
  .btn-pie-engine:hover {
  background: #a9c8c4 !important;
  color: #202326 !important;
  }
  #stalkerPlayHud {
  position: absolute;
  inset: 0;
  pointer-events: none;
  z-index: 45;
  display: none;
  font-family: 'JetBrains Mono', 'Consolas', monospace;
  user-select: none;
  }
  #stalkerPlayHud.visible {
  display: block;
  }
  .stalker-crosshair {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  width: 34px;
  height: 34px;
  }
  .stalker-crosshair .ch-dot {
  position: absolute;
  top: 15px;
  left: 15px;
  width: 4px;
  height: 4px;
  border-radius: 50%;
  background: #a9b287;
  box-shadow: 0 0 6px #a9b287;
  }
  .stalker-crosshair .ch-line {
  position: absolute;
  background: rgba(229, 154, 46, 0.88);
  box-shadow: 0 0 4px rgba(0, 0, 0, 0.9);
  }
  .stalker-crosshair .ch-top { top: 2px; left: 16px; width: 2px; height: 8px; }
  .stalker-crosshair .ch-bottom { bottom: 2px; left: 16px; width: 2px; height: 8px; }
  .stalker-crosshair .ch-left { left: 2px; top: 16px; width: 8px; height: 2px; }
  .stalker-crosshair .ch-right { right: 2px; top: 16px; width: 8px; height: 2px; }
  .stalker-range {
  position: absolute;
  top: calc(50% + 22px);
  left: 50%;
  transform: translateX(-50%);
  font-size: 11px;
  color: #c58a3a;
  text-shadow: 0 1px 3px #171a1c;
  }
  .stalker-interact-prompt {
  position: absolute;
  top: calc(50% + 44px);
  left: 50%;
  transform: translateX(-50%);
  background: rgba(12, 16, 20, 0.92);
  border: 1px solid #c58a3a;
  color: #e9e7de;
  padding: 6px 14px;
  border-radius: 4px;
  font-size: 12px;
  font-weight: 700;
  box-shadow: 0 4px 16px rgba(0,0,0,0.75);
  display: none;
  white-space: nowrap;
  }
  .stalker-top-compass {
  position: absolute;
  top: 56px;
  left: 50%;
  transform: translateX(-50%);
  background: rgba(13, 18, 24, 0.88);
  border: 1px solid #3d4748;
  border-top: 2px solid #c58a3a;
  padding: 6px 16px;
  border-radius: 5px;
  display: flex;
  align-items: center;
  gap: 16px;
  font-size: 12px;
  color: #e9e7de;
  box-shadow: 0 4px 14px rgba(0,0,0,0.6);
  }
  .stalker-hud-left {
  position: absolute;
  bottom: 48px;
  left: 14px;
  background: rgba(12, 16, 21, 0.90);
  border: 1px solid #174b50;
  border-left: 3px solid #a9b287;
  padding: 10px 14px;
  border-radius: 5px;
  min-width: 295px;
  color: #e9e7de;
  font-size: 11px;
  line-height: 1.55;
  box-shadow: 0 6px 18px rgba(0,0,0,0.65);
  }
  .stalker-hud-right {
  position: absolute;
  bottom: 48px;
  right: 14px;
  background: rgba(12, 16, 21, 0.90);
  border: 1px solid #174b50;
  border-right: 3px solid #c58a3a;
  padding: 10px 14px;
  border-radius: 5px;
  min-width: 300px;
  color: #e9e7de;
  font-size: 11px;
  line-height: 1.55;
  box-shadow: 0 6px 18px rgba(0,0,0,0.65);
  }
  .stalker-hud-right.anomaly-danger {
  border-color: #c47a68;
  background: rgba(36, 12, 14, 0.92);
  box-shadow: 0 0 18px rgba(229, 83, 75, 0.55);
  }
  .stalker-bar-track {
  width: 100%;
  height: 6px;
  background: #202326;
  border-radius: 3px;
  overflow: hidden;
  margin-top: 3px;
  }
  .stalker-bar-fill {
  height: 100%;
  transition: width 0.1s linear;
  }
  #pieEngineModal {
  position: fixed;
  inset: 0;
  background: rgba(5, 8, 12, 0.78);
  backdrop-filter: blur(4px);
  z-index: 2000;
  display: none;
  align-items: center;
  justify-content: center;
  }
  #pieEngineModal.open {
  display: flex;
  }
  .pie-modal-card {
  background: #202326;
  border: 1px solid #3d4748;
  border-top: 3px solid #c58a3a;
  border-radius: 7px;
  width: 680px;
  max-width: 94vw;
  padding: 18px 20px;
  color: #e9e7de;
  box-shadow: 0 14px 40px rgba(0,0,0,0.8);
  }
  .pie-code-box {
  background: #202326;
  border: 1px solid #174b50;
  border-radius: 4px;
  padding: 9px 11px;
  font-family: 'JetBrains Mono', monospace;
  font-size: 11.5px;
  color: #a9c8c4;
  overflow-x: auto;
  white-space: pre-wrap;
  word-break: break-all;
  margin-top: 5px;
  }
  `;
  document.head.appendChild(style);

  // Topbar duplicate buttons removed — kept cleanly in #tab-map .viewport-toolbar (#btnPlayHere & #btnPlayInEngine)

  // 2. Add buttons to 3D Viewport Toolbar (#tab-map .viewport-toolbar)
  const mapToolbar = document.querySelector("#tab-map .viewport-toolbar");
  if (mapToolbar && !document.getElementById("btnPlayHere")) {
    const sep = document.createElement("span");
    sep.style.color = "var(--border)";
    sep.textContent = "|";

    const btnPlay = document.createElement("button");
    btnPlay.id = "btnPlayHere";
    btnPlay.className = "btn btn-pie-play";
    btnPlay.textContent = t("btn_play_here");
    btnPlay.title = "Shortcut: F5 — First-Person S.T.A.L.K.E.R. Play Mode with CFORM gravity & collision";
    btnPlay.onclick = () => togglePlayHereMode();

    const btnEngine = document.createElement("button");
    btnEngine.id = "btnPlayInEngine";
    btnEngine.className = "btn btn-pie-engine";
    btnEngine.textContent = t("btn_play_engine");
    btnEngine.title = "POST /api/play_in_engine — Generate teleport script & launch native engine here";
    btnEngine.onclick = () => triggerPlayInEngine(false);

    mapToolbar.appendChild(sep);
    mapToolbar.appendChild(btnPlay);
    mapToolbar.appendChild(btnEngine);
  }

  // 3. Inject S.T.A.L.K.E.R. In-Game HUD Overlay inside #tab-map .viewport-container
  const viewportContainer = document.querySelector("#tab-map .viewport-container");
  if (viewportContainer && !document.getElementById("stalkerPlayHud")) {
    const hud = document.createElement("div");
    hud.id = "stalkerPlayHud";
    hud.innerHTML = `
  <div class="stalker-top-compass">
  <strong style="color:#a9b287;" id="pieHudTitle">${t("hud_title")}</strong>
  <span id="pieCompassReadout" style="color:#c58a3a;font-weight:700;">N 000°</span>
  <span id="pieLevelReadout" style="color:#a3a49b;">l01_escape</span>
  <span id="pieStopHint" style="background:#5b332a;color:#d29a86;border:1px solid #c47a68;padding:2px 8px;border-radius:4px;font-weight:700;">${t("hud_stop_hint")}</span>
  </div>

  <div class="stalker-crosshair">
  <div class="ch-line ch-top"></div>
  <div class="ch-line ch-bottom"></div>
  <div class="ch-line ch-left"></div>
  <div class="ch-line ch-right"></div>
  <div class="ch-dot" id="pieCrosshairDot"></div>
  </div>
  <div class="stalker-range" id="pieRangeReadout">— m</div>
  <div class="stalker-interact-prompt" id="pieInteractPrompt"></div>

  <div class="stalker-hud-left">
  <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;">
  <strong style="color:#a9b287;" id="pieStanceReadout">STANDING (1.70m)</strong>
  <span id="pieFlashlightReadout" style="color:#a3a49b;font-weight:700;"> [F]: OFF</span>
  </div>
  <div id="pieCoordsReadout" style="color:#e9e7de;">POS: X 0.00 | Y 0.00 | Z 0.00</div>
  <div id="pieAiNodeReadout" style="color:#a9c8c4;">AI-Node (LVID): #—</div>
  <div style="margin-top:6px;">
  <div style="display:flex;justify-content:space-between;font-size:10px;color:#a3a49b;">
  <span>HP 100%</span><span id="pieSpeedReadout">0.0 m/s</span>
  </div>
  <div class="stalker-bar-track">
  <div class="stalker-bar-fill" id="pieStaminaBar" style="width:100%;background:#a9b287;"></div>
  </div>
  </div>
  <div id="pieControlsHint" style="margin-top:6px;font-size:10px;color:#a3a49b;">${t("hud_controls_hint")}</div>
  </div>

  <div class="stalker-hud-right" id="pieAnomalyPanel">
  <div style="font-weight:700;color:#c58a3a;" id="pieGeigerHeader">${t("hud_geiger_safe")}</div>
  <div id="pieAnomalyNearest" style="color:#a3a49b;margin-top:2px;">Nearest Zone: —</div>
  <div class="stalker-bar-track" style="margin-top:5px;">
  <div class="stalker-bar-fill" id="pieAnomalyBar" style="width:4%;background:#c58a3a;"></div>
  </div>
  <div id="pieInspectedToast" style="margin-top:6px;color:#a9b287;font-weight:700;display:none;"></div>
  </div>
  `;
    viewportContainer.appendChild(hud);
  }

  // 4. Inject Engine Launch Modal (Supports Mod Organizer 2 USVFS & Direct Vanilla Binary)
  if (!document.getElementById("pieEngineModal")) {
    const modal = document.createElement("div");
    modal.id = "pieEngineModal";
    const savedMode = window.studioStorageGet("studio_pie_launch_mode", "mo2") || "mo2"; // Paket AQ
    const savedProf = window.studioStorageGet("studio_pie_mo2_profile", "Default") || "Default";
    const savedPath = window.studioStorageGet("studio_pie_mo2_path", "") || "";
    modal.innerHTML = `
  <div class="pie-modal-card" style="width:740px;">
  <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
  <h3 style="color:#c58a3a;font-size:15px;" id="pieModalTitle">${t("modal_title")}</h3>
  <button class="btn" id="pieModalCloseTop" style="padding:3px 9px;"></button>
  </div>
  <p style="font-size:12px;color:#a3a49b;margin-bottom:10px;" id="pieModalSub">${t("modal_sub")}</p>
  <div id="pieModalMeta" style="font-size:12px;margin-bottom:10px;color:#a9b287;font-weight:600;"></div>

  <div style="display:grid;grid-template-columns:1.25fr 0.75fr;gap:10px;background:#202326;border:1px solid #174b50;border-radius:6px;padding:10px 12px;margin-bottom:10px;">
  <div>
  <label style="display:block;font-size:11px;color:#a3a49b;font-weight:700;margin-bottom:4px;">Launch Mode:</label>
  <select id="pieLaunchModeSelect" style="width:100%;background:#202326;border:1px solid #3d4748;color:#e9e7de;border-radius:4px;padding:5px 8px;font-size:12px;">
  <option value="mo2" ${savedMode === "mo2" ? "selected" : ""}>Launch via Mod Organizer 2 (MO2)</option>
  <option value="direct" ${savedMode === "direct" ? "selected" : ""}>Direct Launch (Anomaly DX11 Binary)</option>
  </select>
  </div>
  <div>
  <label style="display:block;font-size:11px;color:#a3a49b;font-weight:700;margin-bottom:4px;">MO2 Profile (<span id="pieMo2StatusBadge" style="color:#a9b287;">Detected</span>):</label>
  <select id="pieMo2ProfileSelect" style="width:100%;background:#202326;border:1px solid #3d4748;color:#e9e7de;border-radius:4px;padding:5px 8px;font-size:12px;">
  <option value="${escapeHtml(savedProf)}">${escapeHtml(savedProf)}</option>
  </select>
  </div>
  <div style="grid-column:1 / -1;">
  <label style="display:block;font-size:11px;color:#a3a49b;font-weight:700;margin-bottom:4px;">Mod Organizer 2 Directory (Live Teleport Mod: <code>+ZZZ_Anomaly_Studio_Live_PIE</code>):</label>
  <input id="pieMo2PathInput" type="text" value="${escapeHtml(savedPath)}" style="width:100%;box-sizing:border-box;background:#202326;border:1px solid #3d4748;color:#a9c8c4;border-radius:4px;padding:5px 8px;font-size:11.5px;font-family:'JetBrains Mono',monospace;" />
  </div>
  </div>

  <div style="margin-bottom:10px;">
  <div style="font-size:11px;color:#a3a49b;font-weight:600;" id="pieModalCmdLbl">${t("modal_cmd_lbl")}</div>
  <div class="pie-code-box" id="pieModalCmdBox"></div>
  </div>
  <div style="margin-bottom:14px;">
  <div style="font-size:11px;color:#a3a49b;font-weight:600;" id="pieModalLtxLbl">${t("modal_ltx_lbl")}</div>
  <div class="pie-code-box" id="pieModalLtxBox" style="max-height:140px;overflow-y:auto;color:#e9e7de;"></div>
  </div>
  <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
  <div style="display:flex;gap:8px;flex-wrap:wrap;">
  <button class="btn btn-pie-play" id="pieModalLaunchBtn">${t("modal_launch_now")}</button>
  <button class="btn btn-pie-engine" id="pieModalLaunchMo2Btn" title="Launches ModOrganizer.exe with USVFS and active +ZZZ_Anomaly_Studio_Live_PIE teleport hook">Launch via MO2</button>
  <button class="btn" id="pieModalLaunchDirectBtn" title="Launch Vanilla AnomalyDX11AVX.exe directly without MO2">Direct Launch (Vanilla)</button>
  <button class="btn" id="pieModalCopyBtn">${t("modal_copy_btn")}</button>
  </div>
  <button class="btn" id="pieModalCloseBtn">${t("modal_close")}</button>
  </div>
  </div>
  `;
    document.body.appendChild(modal);

    const closeModal = () => modal.classList.remove("open");
    document.getElementById("pieModalCloseTop").onclick = closeModal;
    document.getElementById("pieModalCloseBtn").onclick = closeModal;
    modal.addEventListener("click", (e) => {
      if (e.target === modal) closeModal();
    });

    const refreshPreviewFromSelectors = () => {
      const modeEl = document.getElementById("pieLaunchModeSelect");
      const profEl = document.getElementById("pieMo2ProfileSelect");
      const pathEl = document.getElementById("pieMo2PathInput");
      if (modeEl) window.studioStorageSet("studio_pie_launch_mode", modeEl.value); // Paket AQ
      if (profEl) window.studioStorageSet("studio_pie_mo2_profile", profEl.value);
      if (pathEl) window.studioStorageSet("studio_pie_mo2_path", pathEl.value);
      triggerPlayInEngine(false, modeEl ? modeEl.value : "mo2");
    };
    document.getElementById("pieLaunchModeSelect").onchange = refreshPreviewFromSelectors;
    document.getElementById("pieMo2ProfileSelect").onchange = refreshPreviewFromSelectors;
    document.getElementById("pieMo2PathInput").onchange = refreshPreviewFromSelectors;

    document.getElementById("pieModalCopyBtn").onclick = async () => {
      const cmdText = document.getElementById("pieModalCmdBox").textContent || "";
      const btn = document.getElementById("pieModalCopyBtn");
      // Paket AK: only claim "copied" after the write succeeded.
      const res = await window.studioCopyText(cmdText);
      if (!res.ok) {
        (window.showStudioToast || console.error)(
          `Copy failed (${res.error}) — select the command text and copy it manually.`, true);
        return;
      }
      btn.textContent = t("modal_copied");
      setTimeout(() => { btn.textContent = t("modal_copy_btn"); }, 2000);
    };
    document.getElementById("pieModalLaunchBtn").onclick = () => {
      const modeEl = document.getElementById("pieLaunchModeSelect");
      triggerPlayInEngine(true, modeEl ? modeEl.value : "mo2");
    };
    document.getElementById("pieModalLaunchMo2Btn").onclick = () => {
      const modeEl = document.getElementById("pieLaunchModeSelect");
      if (modeEl) modeEl.value = "mo2";
      window.studioStorageSet("studio_pie_launch_mode", "mo2"); // Paket AQ
      triggerPlayInEngine(true, "mo2");
    };
    document.getElementById("pieModalLaunchDirectBtn").onclick = () => {
      const modeEl = document.getElementById("pieLaunchModeSelect");
      if (modeEl) modeEl.value = "direct";
      window.studioStorageSet("studio_pie_launch_mode", "direct"); // Paket AQ
      triggerPlayInEngine(true, "direct");
    };
  }
}

export function refreshPieTranslations() {
  const playLabel = window.studioPlayMode.active ? t("btn_stop_play") : t("btn_play_here");
  const b1 = document.getElementById("btnPlayHere");
  const b2 = document.getElementById("btnPlayHereTop");
  if (b1) b1.textContent = playLabel;
  if (b2) b2.textContent = playLabel;

  const e1 = document.getElementById("btnPlayInEngine");
  const e2 = document.getElementById("btnPlayInEngineTop");
  if (e1) e1.textContent = t("btn_play_engine");
  if (e2) e2.textContent = t("btn_play_engine");

  const titleEl = document.getElementById("pieHudTitle");
  if (titleEl) titleEl.textContent = t("hud_title");
  const stopEl = document.getElementById("pieStopHint");
  if (stopEl) stopEl.textContent = t("hud_stop_hint");
  const ctrlEl = document.getElementById("pieControlsHint");
  if (ctrlEl) ctrlEl.textContent = t("hud_controls_hint");

  const mt = document.getElementById("pieModalTitle");
  if (mt) mt.textContent = t("modal_title");
  const ms = document.getElementById("pieModalSub");
  if (ms) ms.textContent = t("modal_sub");
  const mc = document.getElementById("pieModalCmdLbl");
  if (mc) mc.textContent = t("modal_cmd_lbl");
  const ml = document.getElementById("pieModalLtxLbl");
  if (ml) ml.textContent = t("modal_ltx_lbl");
  const mlaunch = document.getElementById("pieModalLaunchBtn");
  if (mlaunch) mlaunch.textContent = t("modal_launch_now");
  const mcopy = document.getElementById("pieModalCopyBtn");
  if (mcopy) mcopy.textContent = t("modal_copy_btn");
  const mclose = document.getElementById("pieModalCloseBtn");
  if (mclose) mclose.textContent = t("modal_close");

  if (window.studioPlayMode.active) updateHudDom();
}

/** frontend/modules/quest_graph_inspector_tips.js (M3b)
 * Loadscreen-tip list/inspection and the per-sub-tab inspector reset.
 * DOM only at call time; loads headless under Node. Imports shared
 * state from quest_graph_state.js and delegates to sibling modules via
 * live bindings.
 */
"use strict";

import { state } from "./quest_graph_state.js";
import { renderQuestSidebarList } from "./quest_graph_sidebar.js";
import { escapeHtml } from "./quest_graph_inspector_helpers.js";

export function renderLoadscreenTipsList() {
  const grid = document.getElementById("loadscreenTipsGrid");
  if (!grid) return;
  const q = (document.getElementById("qSearchInput")?.value || "").toLowerCase();
  const filtered = state.loadscreenTips.filter(
    (t) =>
      !q ||
      t.id.toLowerCase().includes(q) ||
      (t.eng || "").toLowerCase().includes(q) ||
      (t.rus || "").toLowerCase().includes(q)
  );
  grid.innerHTML = filtered
    .map(
      (t) => `
    <div class="tip-card" data-tid="${escapeHtml(t.id)}" style="background:#202326;border:1px solid #292d30;border-radius:2px;padding:10px 14px;cursor:pointer;display:flex;justify-content:space-between;align-items:center;gap:12px;">
      <div style="flex:1;">
        <div style="font-weight:700;font-size:12px;color:#a9b287;margin-bottom:3px;">${escapeHtml(t.id)}</div>
        <div style="font-size:13px;color:#e9e7de;">${escapeHtml(t.eng)}</div>
        <div style="font-size:11px;color:#a3a49b;margin-top:2px;">RU: ${escapeHtml(t.rus)}</div>
      </div>
      <button class="btn" style="font-size:11px;padding:5px 10px;">Edit</button>
    </div>`
    )
    .join("");

  grid.querySelectorAll(".tip-card").forEach((el) => {
    el.addEventListener("click", () => {
      const tip = state.loadscreenTips.find((x) => x.id === el.dataset.tid);
      if (tip) inspectLoadscreenTip(tip);
    });
  });
}

const Q_INSPECTOR_DEFAULT_TITLE = "Quest, Logic & String Inspector";

export function resetQuestInspectorForSubTab(mode) {
  const title = document.getElementById("qInspectorTitle");
  const body = document.getElementById("qInspectorBody");
  if (!body) return;
  state.selectedQuestNode = null;
  state.selectedTip = null;
  document.querySelectorAll("#bpNodesContainer .bp-node").forEach((el) => {
    el.classList.remove("selected");
    el.style.zIndex = "10";
    el.style.borderColor = "#303438";
    el.style.boxShadow = "0 4px 12px rgba(0,0,0,0.45)";
  });
  if (mode === "dialogs") {
    if (title) title.textContent = "Dialog Phrase Inspector";
    body.innerHTML = `<div style="color:var(--muted);font-size:12px;line-height:1.55;">
      Select a dialog on the left to edit phrases on the canvas, or pick a phrase node to inspect transitions and localized text.
    </div>`;
    return;
  }
  if (mode === "tips") {
    if (title) title.textContent = "Loadscreen Tip Inspector";
    body.innerHTML = `<div style="color:var(--muted);font-size:12px;line-height:1.55;">
      Select a loadscreen tip in the table or list to edit <code>ui_st_loadscreen.xml</code> strings.
    </div>`;
    return;
  }
  if (title) title.textContent = Q_INSPECTOR_DEFAULT_TITLE;
  body.innerHTML = `<div style="color:var(--muted);font-size:12px;line-height:1.55;">
    Select a storyline/quest on the left to edit nodes, transitions, and localized strings.
  </div>`;
}

if (typeof window !== "undefined") {
  window.resetQuestInspectorForSubTab = resetQuestInspectorForSubTab;
}

export function inspectLoadscreenTip(tip) {
  state.selectedTip = tip;
  const body = document.getElementById("qInspectorBody");
  if (!body) return;
  body.innerHTML = `
    <div style="font-size:11px;color:#a9b287;font-weight:700;">EDIT LOADSCREEN TIP (ui_st_loadscreen.xml)</div>
    <label style="font-size:12px;">String-ID (in <code>ui_st_loadscreen.xml</code>):
      <input type="text" id="lsTipId" class="search-box" value="${escapeHtml(tip.id)}" style="margin-top:4px;font-family:monospace;">
    </label>
    <label style="font-size:12px;">Loadscreen Text (ENG):
      <textarea id="lsTipEng" class="search-box" rows="5" style="margin-top:4px;font-family:inherit;">${escapeHtml(tip.eng)}</textarea>
    </label>
    <label style="font-size:12px;">Loadscreen Text (RUS):
      <textarea id="lsTipRus" class="search-box" rows="5" style="margin-top:4px;font-family:inherit;">${escapeHtml(tip.rus)}</textarea>
    </label>
    <button class="btn primary" id="btnSaveLsTip" style="padding:8px;font-weight:700;">Save Loadscreen Tip</button>
    <div id="lsSaveStatus" style="font-size:12px;color:#a9b287;"></div>
  `;

  document.getElementById("btnSaveLsTip")?.addEventListener("click", async () => {
    const idVal = document.getElementById("lsTipId").value.trim();
    const engVal = document.getElementById("lsTipEng").value.trim();
    const rusVal = document.getElementById("lsTipRus").value.trim();
    try {
      await window.studioFetchJson("/api/save_loadscreen_tip", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: idVal, eng: engVal, rus: rusVal }),
      });
    } catch (e) {
      // Paket AL: silent on ok:false, unhandled on network.
      const st = document.getElementById("lsSaveStatus");
      if (st) {
        st.style.color = "#d29a86";
        st.textContent =
          `Tip NOT saved: ${(e && e.message) || e}`;
      }
      return;
    }
    {
      tip.id = idVal;
      tip.eng = engVal;
      tip.rus = rusVal;
      if (!state.loadscreenTips.find((x) => x.id === idVal)) state.loadscreenTips.push(tip);
      renderLoadscreenTipsList();
      renderQuestSidebarList();
      const st = document.getElementById("lsSaveStatus");
      if (st) st.textContent = `Saved directly to ui_st_loadscreen.xml (${idVal})!`;
    }
  });
}

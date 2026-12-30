/** frontend/modules/quest_graph_inspector_dialog.js (M3b)
 * Dialog-phrase inspector for the blueprint graph: renders the phrase
 * editor (text, next-phrase links, precondition/action fields) and binds
 * its link/save controls. DOM/fetch only at call time; loads headless
 * under Node. Shared state comes from quest_graph_state.js and the wire
 * / persistence actions are imported directly.
 */
"use strict";

import { state } from "./quest_graph_state.js";
import { renderBlueprintGraph } from "./quest_graph_render.js";
import { pushGraphUndoState } from "./quest_graph_persistence.js";
import { connectBlueprintNodes, disconnectBlueprintEdge } from "./quest_graph_wire.js";
import { escapeHtml } from "./quest_graph_inspector_helpers.js";

export function renderDialogPhraseInspector(n) {
  const phrNum = String(n.id).replace(/^phr_/, "");
  const outgoing = (state.currentGraph.edges || []).filter((e) => e.from === n.id).map((e) => e.to);
  return `
      <div style="font-size:11px;font-weight:700;color:#8ab8b8;text-transform:uppercase;letter-spacing:0.05em;">
        Dialog Phrase Inspector (${escapeHtml(n.file || "dialogs.xml")})
      </div>
      <div style="background:#202326;border:1px solid #8ab8b8;border-radius:2px;padding:9px;display:flex;flex-direction:column;gap:7px;">
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <span style="font-size:11.5px;font-weight:700;color:#e9e7de;">Phrase ID: <code>${escapeHtml(n.id)}</code> (#${escapeHtml(phrNum)})</span>
          <span style="font-size:10.5px;padding:2px 7px;border-radius:2px;background:#174b50;color:#a9b287;border:1px solid #8ab8b8;">${phrNum === "0" ? "Entry Phrase" : "Dialog Line"}</span>
        </div>
        <div style="font-size:11px;color:#a3a49b;">String Table ID: <code>${escapeHtml(n.title_id || "(inline)")}</code></div>
      </div>

      <label style="font-size:12px;">Dialog Text (EN):
        <textarea id="qiDescrEn" class="search-box" rows="4" placeholder="Enter English dialogue line..." style="margin-top:4px;font-family:inherit;">${escapeHtml(n.descr_text || n.descr_en || n.title_text || "")}</textarea>
      </label>

      <div style="background:#1d2123;border:1px solid #174b50;border-radius:2px;padding:9px;display:flex;flex-direction:column;gap:6px;">
        <div style="font-size:11px;font-weight:700;color:#8ab8b8;">Next Phrase Links (OUT -> IN)</div>
        <div style="font-size:11px;color:#bdbcb2;">
          Connected Next Phrases: ${outgoing.length ? outgoing.map((t) => `<span class="bp-unlink-pill" data-target="${escapeHtml(t)}" title="Click to disconnect ${escapeHtml(n.id)} -> ${escapeHtml(t)}" style="display:inline-flex;align-items:center;gap:4px;background:#303438;border:1px solid #3b4044;padding:2px 6px;border-radius:2px;margin-right:4px;cursor:pointer;color:#e9e7de;font-family:monospace;font-size:11px;">${escapeHtml(t)} <b style="color:#d29a86;">x</b></span>`).join("") : "<span style='color:#777873;'>None (End of branch)</span>"}
        </div>
        <div style="display:flex;gap:5px;">
          <select id="qiNextQuestSelect" class="search-box" style="flex:1;font-size:11px;padding:4px;">
            <option value="">-- Connect OUT to Phrase (IN) --</option>
            ${(state.currentGraph.nodes || []).filter((x) => x.id !== n.id).map((x) => `<option value="${escapeHtml(x.id)}">${escapeHtml(x.id)} — ${escapeHtml((x.descr_text || x.title || "").slice(0, 40))}</option>`).join("")}
          </select>
          <button class="btn" id="btnLinkNextQuest" style="padding:4px 9px;font-size:11px;border-color:#8ab8b8;color:#8ab8b8;white-space:nowrap;">Link</button>
        </div>
      </div>

      <label style="font-size:11.5px;color:#bdbcb2;">Precondition / Info Check (<code>&lt;has_info&gt;</code> / <code>&lt;precondition&gt;</code>):
        <input type="text" id="qiCond0" class="search-box" value="${escapeHtml(n.cond || n.cond_0 || "")}" placeholder="e.g. dialogs.actor_have_medkit" style="margin-top:3px;font-family:monospace;font-size:11px;">
      </label>
      <label style="font-size:11.5px;color:#bdbcb2;">Script Action / Give Info (<code>&lt;action&gt;</code> / <code>&lt;give_info&gt;</code>):
        <textarea id="qiOnComplete" class="search-box" rows="2" placeholder="e.g. dialogs.relocate_item_section_to_actor" style="margin-top:3px;font-family:monospace;font-size:11px;">${escapeHtml(n.on_complete || n.target || "")}</textarea>
      </label>

      <button class="btn primary" id="btnSaveQuestNode" style="padding:8px;font-weight:700;">Save Dialog Phrase & Strings (XML)</button>
      <div id="qiSaveMsg" style="font-size:12px;color:#a9b287;"></div>
    `;
}

export function bindDialogPhraseInspectorEvents(n) {
  const body = document.getElementById("qInspectorBody");
  if (!body) return;
    body.querySelectorAll(".bp-unlink-pill").forEach((pill) => pill.addEventListener("click", () => disconnectBlueprintEdge(n.id, pill.dataset.target)));
    document.getElementById("btnLinkNextQuest")?.addEventListener("click", () => {
      const targetId = document.getElementById("qiNextQuestSelect")?.value;
      if (!targetId) return;
      connectBlueprintNodes(n.id, targetId);
    });

    document.getElementById("btnSaveQuestNode")?.addEventListener("click", async () => {
      pushGraphUndoState(`Edit ${n.id}`);
      n.descr_text = document.getElementById("qiDescrEn")?.value || "";
      n.descr_en = n.descr_text;
      n.title_text = n.descr_text;
      n.cond = document.getElementById("qiCond0")?.value || "";
      n.on_complete = document.getElementById("qiOnComplete")?.value || "";
      renderBlueprintGraph();
      const msgEl = document.getElementById("qiSaveMsg");
      try {
        const dialogId = state.currentGraph?.dialog_id || state.currentGraph?.campaign || "dlg_custom";
        const res = await fetch("/api/quests/dialog/save", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            dialog_id: dialogId,
            nodes: state.currentGraph?.nodes || [],
            edges: state.currentGraph?.edges || [],
          }),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok || data.ok === false) {
          throw new Error(data.error || `HTTP ${res.status}`);
        }
        if (msgEl) {
          msgEl.style.color = "#a9b287";
          msgEl.textContent = "Saved dialog phrase & string table.";
        }
      } catch (err) {
        const message = `Save failed: ${err.message || err}`;
        if (msgEl) {
          msgEl.style.color = "#d29a86";
          msgEl.textContent = message;
        }
        (window.showStudioToast || console.error)(message, true);
      }
    });
}

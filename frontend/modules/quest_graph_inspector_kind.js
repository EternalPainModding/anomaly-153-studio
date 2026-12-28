/** frontend/modules/quest_graph_inspector_kind.js (M3b)
 * Paket K: Condition/Action node inspector for the blueprint graph.
 * Kind nodes compile into neighbouring quest fields (syncKindCompiles
 * provenance shown below); saving persists node_kind + expression only,
 * never a task section. DOM/fetch only at call time; loads headless
 * under Node. Imports shared state from quest_graph_state.js and
 * delegates to sibling modules via live bindings.
 */
"use strict";

import { state } from "./quest_graph_state.js";
import { renderBlueprintGraph } from "./quest_graph_render.js";
import { scheduleGraphPersistence, renameGraphNode } from "./quest_graph_persistence.js";
import { scheduleLiveGraphValidation } from "./quest_graph_validation.js";
import { connectBlueprintNodes, disconnectBlueprintEdge, edgePinType } from "./quest_graph_wire.js";
import { renderQuestSidebarList } from "./quest_graph_sidebar.js";
import { escapeHtml } from "./quest_graph_inspector_helpers.js";

export function renderKindNodeInspector(n, body) {
  const wire = window.StudioQuestWire;
  const kind = wire ? wire.nodeKind(n) : n.node_kind;
  const isCondition = kind === "condition";
  const exprField = isCondition ? "condition_expr" : "action_expr";
  const color = isCondition ? "#a9b287" : "#a9b287";
  const label = isCondition ? "Condition" : "Action";
  const outgoing = (state.currentGraph.edges || []).filter((e) => e.from === n.id);
  const incoming = (state.currentGraph.edges || []).filter((e) => e.to === n.id);
  const compiledInto = Array.isArray(n.compiled_into) ? n.compiled_into : [];
  const outPinTypes = ["event", "condition", "action"].filter(
    (t) => !wire || wire.kindAllowsPin(n, t, "out"));
  body.innerHTML = `
    <div style="font-size:11px;font-weight:700;color:${color};text-transform:uppercase;letter-spacing:0.05em;">
      ${label} Node Inspector (compiles into quest fields, not a task)
    </div>
    <label style="font-size:12px;">Node ID:
      <input type="text" id="qiNodeId" class="search-box" value="${escapeHtml(n.id || "")}" style="margin-top:3px;font-family:monospace;">
    </label>
    <label style="font-size:12px;">Title (EN):
      <input type="text" id="qiTitleEn" class="search-box" value="${escapeHtml(n.title_en || n.title || "")}" style="margin-top:3px;">
    </label>
    <label style="font-size:12px;">${isCondition
      ? "Condition expression (<code>condition_expr</code> — condlist gate, e.g. <code>{=actor_has_item(medkit)}</code>, <code>{+info}</code>, <code>{-info}</code>)"
      : "Action expression (<code>action_expr</code> — effects, e.g. <code>%=give_task(custom_quest_2)%</code>, <code>+info</code>, <code>%=reward_random_money(1000:2000)%</code>)"}:
      <textarea id="qiKindExpr" class="search-box" rows="2" style="margin-top:3px;font-family:monospace;font-size:11px;">${escapeHtml(n[exprField] || "")}</textarea>
    </label>
    <div id="qiKindExprStatus" style="font-size:11px;color:#a3a49b;"></div>
    <div style="background:#1d2123;border:1px solid #174b50;border-radius:2px;padding:8px;display:flex;flex-direction:column;gap:5px;">
      <div style="font-size:11px;font-weight:700;color:${color};">Compiled into quest fields</div>
      <div id="qiKindCompiled" style="font-size:11px;color:#bdbcb2;font-family:monospace;">${
        compiledInto.length
          ? compiledInto.map((r) => `${escapeHtml(r.token)} → ${escapeHtml(r.node_id)}.${escapeHtml(r.field)}`).join("<br>")
          : (isCondition
              ? "Nothing yet — wire Condition OUT (or Event OUT) into a quest node."
              : "Nothing yet — wire Action OUT into a quest, quest Action OUT into this node, or Event flow through it.")}
      </div>
      <div style="font-size:10.5px;color:#a3a49b;">${isCondition
        ? "Event flow quest → Condition → quest compiles {+quest_done} + this gate into the target cond_0. Disconnecting retracts exactly these tokens."
        : "Event flow quest → Action → quest compiles these effects into the first quest on_complete and {+quest_done} into the target cond_0. Without a predecessor quest, effects go to the target on_init."}</div>
    </div>
    <div style="background:#1d2123;border:1px solid #174b50;border-radius:2px;padding:8px;display:flex;flex-direction:column;gap:5px;">
      <div style="font-size:11px;font-weight:700;color:#8ab8b8;">Wires</div>
      <div style="font-size:11px;color:#bdbcb2;">In: ${incoming.length ? incoming.map((e) => escapeHtml(e.from)).join(", ") : "None"} · Out: ${
        outgoing.length ? outgoing.map((e) => { const pt = edgePinType(e); return `<span class="bp-unlink-pill" data-target="${escapeHtml(e.to)}" data-pin-type="${pt}" title="Click to disconnect ${pt} wire ${escapeHtml(n.id)} -> ${escapeHtml(e.to)}" style="display:inline-flex;align-items:center;gap:4px;background:#303438;border:1px solid #3b4044;padding:2px 6px;border-radius:2px;margin-right:4px;cursor:pointer;color:#e9e7de;font-family:monospace;font-size:11px;"><span style="display:inline-block;width:7px;height:7px;border-radius:2px;background:${QUEST_PIN_TYPES[pt].color};"></span>${escapeHtml(e.to)} <b style="color:#d29a86;">x</b></span>`; }).join("") : "None"}</div>
      <div style="display:flex;gap:5px;">
        <select id="qiNextQuestSelect" class="search-box" style="flex:1;font-size:11px;padding:4px;">
          <option value="">-- Connect OUT to node (IN) --</option>
          ${(state.currentGraph.nodes || []).filter((x) => x.id !== n.id).map((x) => `<option value="${escapeHtml(x.id)}">${escapeHtml(x.id)} — ${escapeHtml(x.title_en || x.title || "")}</option>`).join("")}
        </select>
        <select id="qiLinkPinType" class="search-box" title="Pin type for the new wire" style="width:104px;font-size:11px;padding:4px;">
          ${outPinTypes.map((t) => `<option value="${t}">${QUEST_PIN_TYPES[t].short} ${QUEST_PIN_TYPES[t].label}</option>`).join("")}
        </select>
        <button class="btn" id="btnLinkNextQuest" style="padding:4px 9px;font-size:11px;border-color:#8ab8b8;color:#8ab8b8;white-space:nowrap;">Link</button>
      </div>
    </div>
    <button class="btn primary" id="btnSaveKindNode" style="padding:8px;font-weight:700;">Save ${label} Node (kind + expression)</button>
    <div id="qiSaveMsg" style="font-size:12px;color:#a9b287;"></div>
  `;
  const exprEl = document.getElementById("qiKindExpr");
  const statusEl = document.getElementById("qiKindExprStatus");
  const showExprStatus = () => {
    if (!wire || !statusEl) return;
    const check = isCondition
      ? wire.normalizeConditionExpr(n[exprField])
      : wire.normalizeActionExpr(n[exprField]);
    statusEl.style.color = check.ok ? "#a9b287" : "#d29a86";
    statusEl.textContent = check.ok
      ? `Valid — canonical: ${check.canonical}`
      : `Invalid: ${check.error} (compiled tokens retracted until fixed)`;
  };
  showExprStatus();
  exprEl?.addEventListener("focus", () => {
    pushGraphUndoState(`Edit ${n.id} ${exprField}`);
  });
  exprEl?.addEventListener("input", () => {
    n[exprField] = exprEl.value;
    if (wire) wire.syncKindCompiles(state.currentGraph.nodes || [],
                                     state.currentGraph.edges || []);
    showExprStatus();
    renderBlueprintGraph();
    scheduleLiveGraphValidation();
  });
  body.querySelectorAll(".bp-unlink-pill").forEach((pill) =>
    pill.addEventListener("click", () =>
      disconnectBlueprintEdge(n.id, pill.dataset.target,
                              pill.dataset.pinType)));
  document.getElementById("btnLinkNextQuest")?.addEventListener("click", () => {
    const targetId = document.getElementById("qiNextQuestSelect")?.value;
    const pinType = document.getElementById("qiLinkPinType")?.value || "event";
    if (targetId) connectBlueprintNodes(n.id, targetId, pinType);
  });
  document.getElementById("btnSaveKindNode")?.addEventListener("click", async () => {
    const msgEl = document.getElementById("qiSaveMsg");
    const check = wire ? (isCondition
      ? wire.normalizeConditionExpr(exprEl?.value)
      : wire.normalizeActionExpr(exprEl?.value)) : { ok: true };
    if (!check.ok) {
      if (msgEl) {
        msgEl.style.color = "#d29a86";
        msgEl.textContent = `Not saved: ${check.error}`;
      }
      return;
    }
    pushGraphUndoState(`Save ${n.id}`);
    if (!renameGraphNode(
        n, document.getElementById("qiNodeId").value.trim() || n.id)) {
      return;
    }
    n.title_en = document.getElementById("qiTitleEn").value;
    n.title = n.title_en;
    n[exprField] = check.canonical || exprEl.value;
    if (exprEl) exprEl.value = n[exprField];
    if (wire) wire.syncKindCompiles(state.currentGraph.nodes || [],
                                     state.currentGraph.edges || []);
    renderBlueprintGraph();
    renderQuestSidebarList();
    scheduleLiveGraphValidation();
    try {
      const res = await fetch("/api/quests/save_node", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          quest_id: n.id,
          node_kind: kind,
          [exprField]: n[exprField],
          title_en: n.title_en,
          custom: true,
        }),
      });
      const out = await res.json().catch(() => ({}));
      if (!res.ok || out.ok === false) {
        throw new Error(out.error || `HTTP ${res.status}`);
      }
      if (msgEl) {
        msgEl.style.color = "#a9b287";
        msgEl.textContent =
          `Saved ${label} node (kind + expression; no task section). ` +
          `Compiled tokens live in the wired quest fields — save those quests too.`;
      }
    } catch (err) {
      if (msgEl) {
        msgEl.style.color = "#d29a86";
        msgEl.textContent = `Save failed: ${err.message || err}`;
      }
    }
  });
}


/** frontend/modules/quest_graph_inspector.js (M2.3)
 * Blueprint node inspection: selectBlueprintNode (dialog / kind /
 * quest inspector rendering), renderKindNodeInspector (Paket K
 * condition/action nodes), and loadscreen-tip inspection. DOM /
 * fetch only at call time; loads headless under Node. Imports shared
 * state from quest_graph_state.js and delegates to sibling modules
 * via live bindings.
 */
"use strict";

import { state } from "./quest_graph_state.js";
import { renderBlueprintGraph } from "./quest_graph_render.js";
import { scheduleGraphPersistence, renameGraphNode } from "./quest_graph_persistence.js";
import { scheduleLiveGraphValidation } from "./quest_graph_validation.js";
import { connectBlueprintNodes, disconnectBlueprintEdge, edgePinType } from "./quest_graph_wire.js";
import { ensureQuestPresetsLoaded, EMPTY_QUEST_PRESETS, invalidateQuestPresets } from "./quest_graph_overview.js";
import { parseRewardGoodwill } from "./quest_reward_input.js";
import { applyQuestBinding } from "./quest_graph_bind.js";
import { renderQuestSidebarList } from "./quest_graph_sidebar.js";

// Read the guided Goodwill field without silently substituting the default.
// Returns the parsed integer, or null when the field is invalid (an error is
// shown in the inspector message area).  0 is a valid value and must not be
// coerced to 50.
function readRewardGoodwillField() {
  const input = document.getElementById("qiRewardGoodwill");
  const parsed = parseRewardGoodwill(input ? input.value : "");
  const msg = document.getElementById("qiSaveMsg");
  if (!parsed.ok) {
    if (msg) {
      msg.textContent = `Reward goodwill: ${parsed.error}`;
      msg.style.color = "#d29a86";
    }
    return null;
  }
  if (msg) msg.style.color = "#a9b287";
  return parsed.value;
}

function escapeHtml(value) {
  if (typeof window !== "undefined" && typeof window.escapeHtml === "function") {
    return window.escapeHtml(value);
  }
  if (value === null || value === undefined) return "";
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

// Paket K: Condition/Action inspector. Kind nodes compile into
// neighbouring quest fields (syncKindCompiles provenance shown
// below); saving persists node_kind + expression only, never a
// task section.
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
    <div style="background:#1d2123;border:1px solid #174b50;border-radius:6px;padding:8px;display:flex;flex-direction:column;gap:5px;">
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
    <div style="background:#1d2123;border:1px solid #174b50;border-radius:6px;padding:8px;display:flex;flex-direction:column;gap:5px;">
      <div style="font-size:11px;font-weight:700;color:#8ab8b8;">Wires</div>
      <div style="font-size:11px;color:#bdbcb2;">In: ${incoming.length ? incoming.map((e) => escapeHtml(e.from)).join(", ") : "None"} · Out: ${
        outgoing.length ? outgoing.map((e) => { const pt = edgePinType(e); return `<span class="bp-unlink-pill" data-target="${escapeHtml(e.to)}" data-pin-type="${pt}" title="Click to disconnect ${pt} wire ${escapeHtml(n.id)} -> ${escapeHtml(e.to)}" style="display:inline-flex;align-items:center;gap:4px;background:#303438;border:1px solid #3b4044;padding:2px 6px;border-radius:4px;margin-right:4px;cursor:pointer;color:#e9e7de;font-family:monospace;font-size:11px;"><span style="display:inline-block;width:7px;height:7px;border-radius:50%;background:${QUEST_PIN_TYPES[pt].color};"></span>${escapeHtml(e.to)} <b style="color:#d29a86;">x</b></span>`; }).join("") : "None"}</div>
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

export async function selectBlueprintNode(n) {
  state.selectedQuestNode = n;
  if (typeof window.studioStore?.select === 'function') {
    window.studioStore.select([n.id], { active: n.id, mode: "translate", kind: 'quest' });
  }
  scheduleGraphPersistence(); // Paket L: selection survives reload
  document.querySelectorAll("#bpNodesContainer .bp-node").forEach((el) => {
    const isSel = el.dataset.nid === n.id;
    el.classList.toggle("selected", isSel);
    el.style.zIndex = isSel ? "35" : "10";
    el.style.borderColor = isSel ? "#8ab8b8" : "#303438";
    el.style.boxShadow = isSel
      ? "0 0 0 2px rgba(138,184,184,0.28), 0 8px 20px rgba(0,0,0,0.6)"
      : "0 4px 12px rgba(0,0,0,0.45)";
  });
  const body = document.getElementById("qInspectorBody");
  if (!body) return;

  const isDialogNode = state.activeSubTab === "dialogs" || String(n.id).startsWith("phr_");

  if (isDialogNode) {
    const phrNum = String(n.id).replace(/^phr_/, "");
    const outgoing = (state.currentGraph.edges || []).filter((e) => e.from === n.id).map((e) => e.to);
    body.innerHTML = `
      <div style="font-size:11px;font-weight:700;color:#8ab8b8;text-transform:uppercase;letter-spacing:0.05em;">
        Dialog Phrase Inspector (${escapeHtml(n.file || "dialogs.xml")})
      </div>
      <div style="background:#202326;border:1px solid #8ab8b8;border-radius:6px;padding:9px;display:flex;flex-direction:column;gap:7px;">
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <span style="font-size:11.5px;font-weight:700;color:#e9e7de;">Phrase ID: <code>${escapeHtml(n.id)}</code> (#${escapeHtml(phrNum)})</span>
          <span style="font-size:10.5px;padding:2px 7px;border-radius:4px;background:#174b50;color:#a9b287;border:1px solid #8ab8b8;">${phrNum === "0" ? "Entry Phrase" : "Dialog Line"}</span>
        </div>
        <div style="font-size:11px;color:#a3a49b;">String Table ID: <code>${escapeHtml(n.title_id || "(inline)")}</code></div>
      </div>

      <label style="font-size:12px;">Dialog Text (EN):
        <textarea id="qiDescrEn" class="search-box" rows="4" placeholder="Enter English dialogue line..." style="margin-top:4px;font-family:inherit;">${escapeHtml(n.descr_text || n.descr_en || n.title_text || "")}</textarea>
      </label>

      <div style="background:#1d2123;border:1px solid #174b50;border-radius:6px;padding:9px;display:flex;flex-direction:column;gap:6px;">
        <div style="font-size:11px;font-weight:700;color:#8ab8b8;">Next Phrase Links (OUT -> IN)</div>
        <div style="font-size:11px;color:#bdbcb2;">
          Connected Next Phrases: ${outgoing.length ? outgoing.map((t) => `<span class="bp-unlink-pill" data-target="${escapeHtml(t)}" title="Click to disconnect ${escapeHtml(n.id)} -> ${escapeHtml(t)}" style="display:inline-flex;align-items:center;gap:4px;background:#303438;border:1px solid #3b4044;padding:2px 6px;border-radius:4px;margin-right:4px;cursor:pointer;color:#e9e7de;font-family:monospace;font-size:11px;">${escapeHtml(t)} <b style="color:#d29a86;">x</b></span>`).join("") : "<span style='color:#777873;'>None (End of branch)</span>"}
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
    return;
  }

  // Paket K: Condition/Action nodes get their own inspector
  // (expression + compiled targets), never the quest builder --
  // the guided builder would invent target/condlist task fields.
  if (window.StudioQuestWire &&
      window.StudioQuestWire.isKindNode(n)) {
    renderKindNodeInspector(n, body);
    return;
  }

  const presets = await ensureQuestPresetsLoaded();
  const templates = presets.templates || [];
  const npcs = presets.npcs || [];
  const locs = presets.locations || [];
  const items = presets.items || [];

  const curGiver = n.giver_id || n.giver || "esc_2_12_stalker_wolf";
  const curTargetSmart = n.target_smart || "esc_smart_terrain_7_11";
  const curItem = n.item_section || "quest_case_01";
  const curArchetype = n.archetype || (String(n.target_functor || "").includes("actor_has_item") ? "fetch_return" : "fetch_return");
  const curMoney = n.reward_money || "4500:6000";
  const curFaction = n.reward_faction || "stalker";
  const curGoodwill = n.reward_goodwill ?? 50;
  const curStash = n.reward_stash !== false;
  // Paket G: bind this quest node to a placed object / level spawn.
  const boundPlaced = window.placedStudioObjects || [];
  const allBoundSpawns = Array.isArray(window.currentSpawns)
    ? window.currentSpawns : [];
  const boundSpawns = allBoundSpawns.slice(0, 400);
  // Paket AP: the 400 cap was silent -- a bound spawn past it
  // vanished from the dropdown (select showed "not bound").
  // Keep the bound spawn as an extra option and say the cap.
  const boundSpawnExtra = n.bound_object_id
    && !boundSpawns.some((sp) => (sp.entity_name || sp.name) === n.bound_object_id)
    ? allBoundSpawns.find((sp) => (sp.entity_name || sp.name) === n.bound_object_id)
    : null;
  if (boundSpawnExtra) boundSpawns.push(boundSpawnExtra);
  const boundSpawnNote = allBoundSpawns.length > 400
    ? ` Showing first 400 of ${allBoundSpawns.length} level spawns in the dropdown`
      + (boundSpawnExtra ? " (plus the currently bound spawn)." : ".")
    : "";
  const boundOptions =
    boundPlaced.map((o) =>
      `<option value="placed:${escapeHtml(o.id)}" ${n.bound_object_id === o.id ? "selected" : ""}>${escapeHtml(o.name || o.id)} [${escapeHtml(o.section || "")}${o.level ? " @ " + escapeHtml(o.level) : ""}]</option>`).join("") +
    boundSpawns.map((sp) => {
      const nm = sp.entity_name || sp.name || "";
      return nm ? `<option value="spawn:${escapeHtml(nm)}" ${n.bound_object_id === nm ? "selected" : ""}>${escapeHtml(nm)} [${escapeHtml(sp.section_name || sp.section || "")}]</option>` : "";
    }).join("");

  body.innerHTML = `
    <div style="font-size:11px;font-weight:700;color:#8ab8b8;text-transform:uppercase;letter-spacing:0.05em;">
      Quest / Campaign Node Inspector
    </div>

    <div style="background:#202326;border:1px solid #174b50;border-radius:6px;padding:8px;display:flex;flex-direction:column;gap:6px;">
      <div style="font-size:11px;font-weight:700;color:#8ab8b8;">1. Quest Template (Select or Save Own)</div>
      <div style="display:flex;gap:5px;">
        <select id="qiTemplateSelect" class="search-box" style="flex:1;font-size:11px;padding:4px 6px;">
          <option value="">-- Choose a Quest Template --</option>
          ${templates.map((t) => `<option value="${escapeHtml(t.id)}" ${n._appliedTplId === t.id ? "selected" : ""}>${escapeHtml(t.name_en || t.label_en || t.title_en || t.id)}</option>`).join("")}
        </select>
        <button class="btn primary" id="btnApplyQuestTpl" style="padding:4px 9px;font-size:11px;white-space:nowrap;">Apply</button>
      </div>
      <div style="display:flex;gap:5px;">
        <input type="text" id="qiCustomTplName" class="search-box" placeholder="New Template Name (e.g. Wolf Carpark Box)..." style="flex:1;font-size:11px;padding:4px 6px;">
        <button class="btn" id="btnSaveCustomTpl" style="padding:4px 8px;font-size:11px;border-color:#8ab8b8;color:#8ab8b8;white-space:nowrap;">Save as Template</button>
      </div>
    </div>

    <div style="background:#202326;border:1px solid #3b4044;border-radius:6px;padding:8px;display:flex;flex-direction:column;gap:6px;">
      <div style="font-size:11px;font-weight:700;color:#51583b;">2. Visual Quest Builder (Pick from List OR Type Custom ID)</div>

      <label style="font-size:11px;color:#bdbcb2;">Quest Pattern / Type:
        <select id="qiArchetype" class="search-box" style="margin-top:2px;font-size:11px;padding:4px;">
          <option value="fetch_return" ${curArchetype === "fetch_return" ? "selected" : ""}>Fetch Item at Location & Return to NPC</option>
          <option value="clear_smart" ${curArchetype === "clear_smart" ? "selected" : ""}>Eliminate Squad / Clear Smart Terrain</option>
          <option value="recon_smart" ${curArchetype === "recon_smart" ? "selected" : ""}>Recon / Reach Smart Terrain</option>
          <option value="manual" ${curArchetype === "manual" ? "selected" : ""}>Manual X-Ray Condlist Only</option>
        </select>
      </label>

      <label style="font-size:11px;color:#bdbcb2;">Quest Giver / Return NPC (Select from list or type ID):
        <input type="text" id="qiGiverId" list="dlQuestGivers" class="search-box" value="${escapeHtml(curGiver)}" placeholder="e.g. esc_2_12_stalker_wolf" style="margin-top:2px;font-size:11px;font-family:monospace;">
        <datalist id="dlQuestGivers">
          ${npcs.map((x) => `<option value="${escapeHtml(x.id)}">${escapeHtml(x.label_en)}</option>`).join("")}
        </datalist>
      </label>

      <label style="font-size:11px;color:#bdbcb2;">Target Location / Smart Terrain (Select from list or type ID):
        <input type="text" id="qiTargetSmart" list="dlSmartTerrains" class="search-box" value="${escapeHtml(curTargetSmart)}" placeholder="e.g. esc_smart_terrain_7_11 (Carpark)" style="margin-top:2px;font-size:11px;font-family:monospace;">
        <datalist id="dlSmartTerrains">
          ${locs.map((x) => `<option value="${escapeHtml(x.id)}">${escapeHtml(x.label_en)} [${(x.coords || []).join(", ")}]</option>`).join("")}
        </datalist>
      </label>

      <div id="qiItemRow" style="display:${curArchetype === "fetch_return" ? "block" : "none"};">
        <label style="font-size:11px;color:#bdbcb2;">Quest Item / Box to Recover (Select from list or type ID):
          <div style="display:flex;gap:5px;margin-top:2px;">
            <input type="text" id="qiItemSec" list="dlQuestItems" class="search-box" value="${escapeHtml(curItem)}" placeholder="e.g. quest_case_01 or esc_wolf_carpark_box" style="flex:1;font-size:11px;font-family:monospace;">
            <button class="btn" id="btnPreviewQuestItemOgf" title="Inspect this Quest Item's 3D .ogf mesh in the 3D Asset & OGF Viewer" style="padding:4px 8px;font-size:11px;white-space:nowrap;border-color:#8ab8b8;color:#8ab8b8;">3D View</button>
          </div>
          <datalist id="dlQuestItems">
            ${items.map((x) => `<option value="${escapeHtml(x.id)}">${escapeHtml(x.label_en)}</option>`).join("")}
          </datalist>
        </label>
      </div>

      <div style="background:#202326;border:1px solid #174b50;border-radius:6px;padding:7px;display:flex;flex-direction:column;gap:5px;">
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <span style="font-size:10.5px;font-weight:700;color:#d6a055;">3D World Coordinates (X, Y, Z) & Spawn Placement</span>
          <span id="qiSpawnLvGvBadge" style="font-size:10px;font-family:monospace;color:#8ab8b8;">${n.spawn_lvid !== undefined ? `LVID ${n.spawn_lvid} | GVID ${n.spawn_gvid}` : "Auto C-Ray / AI Grid"}</span>
        </div>
        <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:4px;">
          <label style="font-size:10px;color:#a3a49b;">X
            <input type="number" step="0.1" id="qiSpawnX" class="search-box" value="${escapeHtml(String(n.spawn_x ?? ((locs.find((l) => l.id === curTargetSmart)?.coords || [112.5, -7.2, -16.0])[0])))}" style="margin-top:1px;font-size:11px;padding:3px 5px;font-family:monospace;">
          </label>
          <label style="font-size:10px;color:#a3a49b;">Y (Height)
            <input type="number" step="0.1" id="qiSpawnY" class="search-box" value="${escapeHtml(String(n.spawn_y ?? ((locs.find((l) => l.id === curTargetSmart)?.coords || [112.5, -7.2, -16.0])[1])))}" style="margin-top:1px;font-size:11px;padding:3px 5px;font-family:monospace;">
          </label>
          <label style="font-size:10px;color:#a3a49b;">Z
            <input type="number" step="0.1" id="qiSpawnZ" class="search-box" value="${escapeHtml(String(n.spawn_z ?? ((locs.find((l) => l.id === curTargetSmart)?.coords || [112.5, -7.2, -16.0])[2])))}" style="margin-top:1px;font-size:11px;padding:3px 5px;font-family:monospace;">
          </label>
        </div>
        <div style="display:flex;gap:5px;margin-top:2px;">
          <button class="btn" id="btnSpawnQuestItem3D" title="Spawn this Quest Item at the exact X, Y, Z coordinates above (automatically snaps to CFORM ground & computes LVID/GVID)" style="flex:1;padding:5px 8px;font-size:11px;border-color:#c58a3a;color:#d6a055;font-weight:700;">Spawn at X,Y,Z in 3D</button>
          <button class="btn" id="btnPickQuestPos3D" title="Switch to the 3D World Editor and click anywhere on the terrain to pick X, Y, Z coordinates and spawn the object right there" style="flex:1;padding:5px 8px;font-size:11px;border-color:#8ab8b8;color:#8ab8b8;font-weight:700;">Pick Pos in 3D Editor</button>
        </div>
      </div>

      <div style="display:grid;grid-template-columns:1fr 1fr 70px;gap:5px;">
        <label style="font-size:11px;color:#bdbcb2;">Reward money (min:max)
          <input type="text" id="qiRewardMoney" class="search-box" value="${escapeHtml(curMoney)}" placeholder="4500:6000" style="margin-top:2px;font-size:11px;font-family:monospace;">
        </label>
        <label style="font-size:11px;color:#bdbcb2;">Faction
          <input type="text" id="qiRewardFaction" list="dlFactions" class="search-box" value="${escapeHtml(curFaction)}" style="margin-top:2px;font-size:11px;font-family:monospace;">
          <datalist id="dlFactions">
            <option value="stalker">Free Stalkers (Loner)</option>
            <option value="dolg">Duty (Dolg)</option>
            <option value="freedom">Freedom</option>
            <option value="ecolog">Ecologists</option>
            <option value="csky">Clear Sky</option>
            <option value="killer">Mercenaries</option>
            <option value="bandit">Bandits</option>
            <option value="army">Military</option>
          </datalist>
        </label>
        <label style="font-size:11px;color:#bdbcb2;">Goodwill
          <input type="number" id="qiRewardGoodwill" class="search-box" value="${escapeHtml(String(curGoodwill))}" style="margin-top:2px;font-size:11px;">
        </label>
      </div>
      <label style="font-size:11px;color:#bdbcb2;display:flex;align-items:center;gap:6px;cursor:pointer;">
        <input type="checkbox" id="qiRewardStash" ${curStash ? "checked" : ""}> Grant random Stash Coordinates on completion (<code>reward_stash</code>)
      </label>
      </div>

      <label style="font-size:12px;">Section / Quest ID:
        <input type="text" id="qiNodeId" class="search-box" value="${escapeHtml(n.id || "")}" style="margin-top:3px;font-family:monospace;">
      </label>
      <label style="font-size:12px;">Title (EN <code>${escapeHtml(n.title_id || "")}</code>):
        <input type="text" id="qiTitleEn" class="search-box" value="${escapeHtml(n.title_text || n.title_en || n.text_en || n.title || "")}" style="margin-top:3px;">
      </label>
      <label style="font-size:12px;">Description / Briefing (EN):
        <textarea id="qiDescrEn" class="search-box" rows="3" style="margin-top:3px;font-family:inherit;">${escapeHtml(n.descr_text || n.descr_en || n.text_en || "")}</textarea>
      </label>
      <label style="font-size:12px;">Target Functor / Condlist (Auto-generated or Manual):
        <input type="text" id="qiTarget" class="search-box" value="${escapeHtml(n.target_functor || "")}" style="margin-top:3px;font-family:monospace;font-size:11px;">
      </label>
      <label style="font-size:12px;">Task Stage / Completion Condlist (<code>cond_0</code>):
        <input type="text" id="qiCond0" class="search-box" value="${escapeHtml(n.cond_0 || "")}" style="margin-top:3px;font-family:monospace;font-size:11px;">
      </label>
      <label style="font-size:12px;">On Complete (Reward / Info Portion — Auto-generated or Manual):
        <textarea id="qiOnComplete" class="search-box" rows="2" style="margin-top:3px;font-family:monospace;font-size:11px;">${escapeHtml(n.on_complete || "")}</textarea>
      </label>
      <div style="background:#1d2123;border:1px solid #174b50;border-radius:6px;padding:8px;display:flex;flex-direction:column;gap:5px;">
        <div style="font-size:11px;font-weight:700;color:#8ab8b8;">Connect Quest Chain (typed pins)</div>
        <div style="font-size:10.5px;color:#a3a49b;">Drag pin to pin (or click, then click): <b style="color:#c58a3a;">Ev</b> Event = info-portion chain, <b style="color:#a9b287;">Co</b> Condition = condlist gate, <b style="color:#a9b287;">Ac</b> Action = give_task effect. Only same-type pins connect.</div>
        <div style="font-size:11px;color:#bdbcb2;">
          Connected: ${(state.currentGraph.edges || []).filter((e) => e.from === n.id).map((e) => { const pt = e.pin_type || (e.label === "give_task" ? "action" : "event"); return `<span class="bp-unlink-pill" data-target="${escapeHtml(e.to)}" data-pin-type="${pt}" title="Click to disconnect ${pt} wire ${escapeHtml(n.id)} -> ${escapeHtml(e.to)}" style="display:inline-flex;align-items:center;gap:4px;background:#303438;border:1px solid #3b4044;padding:2px 6px;border-radius:4px;margin-right:4px;cursor:pointer;color:#e9e7de;font-family:monospace;font-size:11px;"><span style="display:inline-block;width:7px;height:7px;border-radius:50%;background:${QUEST_PIN_TYPES[pt].color};"></span>${escapeHtml(e.to)} <b style="color:#d29a86;">x</b></span>`; }).join("") || "<span style='color:#777873;'>None</span>"}
        </div>
        <div style="display:flex;gap:5px;">
          <select id="qiNextQuestSelect" class="search-box" style="flex:1;font-size:11px;padding:4px;">
            <option value="">-- Connect OUT to Quest (IN) --</option>
            ${(state.currentGraph.nodes || []).filter((x) => x.id !== n.id).map((x) => `<option value="${escapeHtml(x.id)}" ${n.next_quest_id === x.id ? "selected" : ""}>${escapeHtml(x.id)} — ${escapeHtml(x.title_en || x.title || "")}</option>`).join("")}
          </select>
          <select id="qiLinkPinType" class="search-box" title="Pin type for the new wire" style="width:104px;font-size:11px;padding:4px;">
            <option value="event">Ev Event</option>
            <option value="condition">Co Condition</option>
            <option value="action">Ac Action</option>
          </select>
          <button class="btn" id="btnLinkNextQuest" style="padding:4px 9px;font-size:11px;border-color:#8ab8b8;color:#8ab8b8;white-space:nowrap;">Link</button>
        </div>
      </div>
      <div style="background:#1d2123;border:1px solid #c58a3a;border-radius:6px;padding:8px;display:flex;flex-direction:column;gap:5px;">
        <div style="font-size:11px;font-weight:700;color:#d6a055;">Bind to Placed Object / NPC / Place (3D Editor)</div>
        <div style="font-size:10.5px;color:#a3a49b;">Binding fills giver / smart terrain / item from the object and is live-validated: deleting the object flags this node immediately.${boundPlaced.length || boundSpawns.length ? "" : " No placed objects or level spawns loaded yet — place something in the 3D tab first."}${boundSpawnNote}</div>
        <select id="qiBoundObject" class="search-box" style="font-size:11px;padding:4px;">
          <option value="">-- Not bound --</option>
          ${boundOptions}
        </select>
        <div id="qiBoundStatus" style="font-size:11px;color:#d6a055;">${n.bound_object_id ? `Bound: ${escapeHtml((n.bound_ref && (n.bound_ref.name || n.bound_ref.id)) || n.bound_object_id)}` : ""}</div>
      </div>
      <div style="display:flex;flex-direction:column;gap:6px;">
        <button class="btn primary" id="btnSaveQuestNode" style="padding:8px;font-weight:700;">Save Quest & Strings (LTX + XML)</button>
        <div style="display:flex;gap:5px;">
          <button class="btn" id="btnExportThisQuestZip" title="Export ONLY this quest (+ strings + 3D spawns + MO2 meta.ini) as a ready-to-share Mod Organizer 2 / ModDB .zip file" style="flex:1;padding:6px 8px;font-size:11px;background:#a9c8c4;border-color:#174b50;color:#174b50;font-weight:700;">Export Quest as MO2 .zip</button>
          <button class="btn" id="btnOpenInspectorQuestGuide" title="Open X-Ray & Anomaly 1.5.3 Quest Logic, Section Fields & Condlist Command Guide" style="padding:6px 9px;font-size:11px;border-color:#51583b;color:#a9b287;font-weight:700;">? Logic Guide</button>
        </div>
      </div>
      <div id="qiSaveMsg" style="font-size:12px;color:#a9b287;"></div>
  `;

  function rebuildXrayExpressionsFromGuided() {
    const arch = document.getElementById("qiArchetype")?.value || "fetch_return";
    const itemRow = document.getElementById("qiItemRow");
    if (itemRow) itemRow.style.display = arch === "fetch_return" ? "block" : "none";
    if (arch === "manual") return;

    const giver = (document.getElementById("qiGiverId")?.value || "esc_2_12_stalker_wolf").trim();
    const smart = (document.getElementById("qiTargetSmart")?.value || "esc_smart_terrain_7_11").trim();
    const item = (document.getElementById("qiItemSec")?.value || "quest_case_01").trim();
    const money = (document.getElementById("qiRewardMoney")?.value || "4500:6000").trim();
    const fac = (document.getElementById("qiRewardFaction")?.value || "stalker").trim();
    const gw = readRewardGoodwillField();
    if (gw === null) return;
    const stash = Boolean(document.getElementById("qiRewardStash")?.checked);
    const qid = (document.getElementById("qiNodeId")?.value || n.id || "custom_quest").trim();

    n.archetype = arch;
    n.giver_id = giver;
    n.target_smart = smart;
    n.item_section = item;
    n.reward_money = money;
    n.reward_faction = fac;
    n.reward_goodwill = gw;
    n.reward_stash = stash;

    let targetExpr = smart;
    let condExpr = `{=squad_exist(${smart})} nil, complete`;
    const effects = [];
    if (money) effects.push(`reward_random_money(${money})`);
    if (stash) effects.push(`reward_stash(true)`);
    if (fac) effects.push(`inc_faction_goodwill_to_actor(${fac}:${gw})`);

    if (arch === "fetch_return") {
      targetExpr = `{=actor_has_item(${item})} ${giver}, ${smart}`;
      condExpr = `{=actor_has_item(${item}) =talking_to_actor(${giver})} complete`;
      if (item) effects.push(`remove_item(${item})`);
    } else if (arch === "clear_smart") {
      targetExpr = `{!squad_exist(${smart})} ${giver}, ${smart}`;
      condExpr = `{!squad_exist(${smart})} complete`;
    } else if (arch === "recon_smart") {
      targetExpr = `{=actor_on_level(l01_escape)} ${smart}, ${giver}`;
      condExpr = `{=dist_to_smart_terrain_le(${smart}:25)} complete`;
    }

    const onCompExpr = `%=${effects.join(" =")}% +${qid}_done`;
    const tEl = document.getElementById("qiTarget");
    const cEl = document.getElementById("qiCond0");
    const oEl = document.getElementById("qiOnComplete");
    if (tEl) tEl.value = targetExpr;
    if (cEl) cEl.value = condExpr;
    if (oEl) oEl.value = onCompExpr;
    n.target_functor = targetExpr;
    n.cond_0 = condExpr;
    n.on_complete = onCompExpr;
    // Paket K: the guided rebuild overwrites cond_0/on_complete;
    // re-sync so Condition/Action tokens compiled into this quest
    // survive instead of silently vanishing (stale compile).
    if (window.StudioQuestWire) {
      window.StudioQuestWire.syncKindCompiles(
        state.currentGraph.nodes || [], state.currentGraph.edges || []);
      if (cEl) cEl.value = n.cond_0;
      if (oEl) oEl.value = n.on_complete;
    }
    scheduleLiveGraphValidation();
    scheduleGraphPersistence();
  }

  if (!n.cond_0) rebuildXrayExpressionsFromGuided();

  document.getElementById("qiTargetSmart")?.addEventListener("change", (ev) => {
    const smartId = (ev.target?.value || "").trim();
    const locInfo = locs.find((l) => l.id === smartId);
    if (locInfo && Array.isArray(locInfo.coords) && locInfo.coords.length === 3) {
      const xEl = document.getElementById("qiSpawnX");
      const yEl = document.getElementById("qiSpawnY");
      const zEl = document.getElementById("qiSpawnZ");
      if (xEl) xEl.value = String(locInfo.coords[0]);
      if (yEl) yEl.value = String(locInfo.coords[1]);
      if (zEl) zEl.value = String(locInfo.coords[2]);
      n.spawn_x = locInfo.coords[0];
      n.spawn_y = locInfo.coords[1];
      n.spawn_z = locInfo.coords[2];
      n.spawn_level = locInfo.level || "l01_escape";
    }
  });
  ["qiArchetype", "qiGiverId", "qiTargetSmart", "qiItemSec", "qiRewardMoney", "qiRewardFaction", "qiRewardGoodwill", "qiRewardStash"].forEach((id) => {
    document.getElementById(id)?.addEventListener("input", rebuildXrayExpressionsFromGuided);
    document.getElementById(id)?.addEventListener("change", rebuildXrayExpressionsFromGuided);
  });

  function applyQuestTemplateById(selId) {
    if (!selId) return;
    const tpl = templates.find((t) => t.id === selId);
    if (!tpl) return;
    n._appliedTplId = tpl.id;
    n.archetype = tpl.archetype || "fetch_return";
    n.giver_id = tpl.giver_id || "esc_2_12_stalker_wolf";
    n.target_smart = tpl.target_smart || "esc_smart_terrain_7_11";
    n.item_section = tpl.item_section || "quest_case_01";
    n.item_mesh = tpl.item_mesh || n.item_mesh || "";
    n.reward_money = tpl.reward_money || "4500:6000";
    n.reward_faction = tpl.reward_faction || "stalker";
    n.reward_goodwill = tpl.reward_goodwill ?? 50;
    n.reward_stash = tpl.reward_stash !== undefined ? tpl.reward_stash : true;
    n.title_en = tpl.title_en || tpl.name_en || n.title_en;
    n.title_text = n.title_en;
    n.title = n.title_en;
    n.descr_en = tpl.descr_en || n.descr_en;
    n.descr_text = n.descr_en;
    n.cond_0 = "";
    renderBlueprintGraph();
    selectBlueprintNode(n);
    const msgEl = document.getElementById("qiSaveMsg");
    if (msgEl) msgEl.textContent = `Applied template: ${tpl.name_en || tpl.label_en || tpl.id}`;
  }

  document.getElementById("btnApplyQuestTpl")?.addEventListener("click", () => {
    const selId = document.getElementById("qiTemplateSelect")?.value;
    if (!selId) {
      const msgEl = document.getElementById("qiSaveMsg");
      if (msgEl) msgEl.textContent = "Please select a template from the dropdown first, then click Apply.";
      return;
    }
    pushGraphUndoState(`Apply Template ${selId}`);
    applyQuestTemplateById(selId);
  });

  document.getElementById("btnSaveCustomTpl")?.addEventListener("click", async () => {
    const goodwill = readRewardGoodwillField();
    if (goodwill === null) return;
    const customName = (document.getElementById("qiCustomTplName")?.value || document.getElementById("qiTitleEn")?.value || "Custom Template").trim();
    const payload = {
      name_en: customName,
      archetype: document.getElementById("qiArchetype")?.value || "fetch_return",
      giver_id: document.getElementById("qiGiverId")?.value || "",
      target_smart: document.getElementById("qiTargetSmart")?.value || "",
      item_section: document.getElementById("qiItemSec")?.value || "",
      reward_money: document.getElementById("qiRewardMoney")?.value || "4500:6000",
      reward_faction: document.getElementById("qiRewardFaction")?.value || "stalker",
      reward_goodwill: goodwill,
      reward_stash: Boolean(document.getElementById("qiRewardStash")?.checked),
      title_en: document.getElementById("qiTitleEn")?.value || "",
      descr_en: document.getElementById("qiDescrEn")?.value || "",
      target_functor: document.getElementById("qiTarget")?.value || "",
      cond: document.getElementById("qiCond0")?.value || "",
      on_complete: document.getElementById("qiOnComplete")?.value || "",
    };
    const msgEl = document.getElementById("qiSaveMsg");
    try {
      await window.studioFetchJson("/api/quests/save_template", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    } catch (e) {
      // Paket AL: was silent on ok:false and an unhandled
      // rejection on network failure.
      if (msgEl) msgEl.textContent =
        `Template NOT saved: ${(e && e.message) || e}`;
      return;
    }
    // Invalidate preset cache so the new template shows up.
    invalidateQuestPresets();
    await selectBlueprintNode(n);
    const msgEl2 = document.getElementById("qiSaveMsg");
    if (msgEl2) msgEl2.textContent = `Saved reusable template: "${customName}"!`;
  });

  document.getElementById("btnPreviewQuestItemOgf")?.addEventListener("click", async () => {
    const itemSec = (document.getElementById("qiItemSec")?.value || "quest_case_01").trim();
    const itemInfo = items.find((i) => i.id === itemSec);
    const ogfPath = (itemInfo?.mesh || n.item_mesh || "dynamics/equipments/quest/box_black.ogf").replace(/\\/g, "/");
    if (typeof window.switchTab === "function") window.switchTab("ogf");
    setTimeout(() => {
      if (typeof window.loadOgfModel === "function") window.loadOgfModel(ogfPath);
    }, 120);
  });

  document.getElementById("btnSpawnQuestItem3D")?.addEventListener("click", async () => {
    const smartId = (document.getElementById("qiTargetSmart")?.value || "esc_smart_terrain_7_11").trim();
    const itemSec = (document.getElementById("qiItemSec")?.value || "quest_case_01").trim();
    const locInfo = locs.find((l) => l.id === smartId) || { level: window.currentLevel || "l01_escape", coords: [112.5, -7.2, -16.0] };
    const itemInfo = items.find((i) => i.id === itemSec) || { mesh: n.item_mesh || "dynamics\\equipments\\quest\\box_black.ogf" };
    const sx = parseFloat(document.getElementById("qiSpawnX")?.value ?? String(locInfo.coords[0]));
    const sy = parseFloat(document.getElementById("qiSpawnY")?.value ?? String(locInfo.coords[1]));
    const sz = parseFloat(document.getElementById("qiSpawnZ")?.value ?? String(locInfo.coords[2]));
    const targetLevel = n.spawn_level || locInfo.level || window.currentLevel || "l01_escape";

    let d;
    try {
      d = await window.studioFetchJson("/api/placement/action", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          op: "place",
          level: targetLevel,
          section: itemSec,
          name: `${n.id || "quest"}_${itemSec}`,
          category: "item",
          x: Number.isFinite(sx) ? sx : 112.5,
          y: Number.isFinite(sy) ? sy : -7.2,
          z: Number.isFinite(sz) ? sz : -16.0,
          snap_to_ai_y: true,
          mesh: itemInfo.mesh,
        }),
      });
    } catch (e) {
      const msgEl = document.getElementById("qiSaveMsg");
      if (msgEl) msgEl.textContent =
        `Quest item NOT spawned: ${(e && e.message) || e}`;
      (window.showStudioToast || console.error)(
        `Quest item '${itemSec}' was not spawned: ` +
        `${(e && e.message) || e}`, true);
      return;
    }
    const msgEl = document.getElementById("qiSaveMsg");
    if (d && d.object) {
      n.spawn_x = d.object.x;
      n.spawn_y = d.object.y;
      n.spawn_z = d.object.z;
      n.spawn_lvid = d.object.lvid;
      n.spawn_gvid = d.object.gvid;
      n.spawn_level = d.object.level;
      const xEl = document.getElementById("qiSpawnX");
      const yEl = document.getElementById("qiSpawnY");
      const zEl = document.getElementById("qiSpawnZ");
      const bEl = document.getElementById("qiSpawnLvGvBadge");
      if (xEl) xEl.value = String(d.object.x);
      if (yEl) yEl.value = String(d.object.y);
      if (zEl) zEl.value = String(d.object.z);
      if (bEl) bEl.textContent = `LVID ${d.object.lvid} | GVID ${d.object.gvid}`;
      window.placedStudioObjects = d.objects || [];
      window.selectedStudioObjectId = d.object.id;
      window.recordPlacedObjectHistory?.(`Place quest item '${itemSec}'`);
      if (typeof window.renderPlaced3DObjectsOnMap === "function") window.renderPlaced3DObjectsOnMap();
      const notice = `Spawned "${itemSec}" on ${d.object.level} at (${d.object.x}, ${d.object.y}, ${d.object.z}) [LVID ${d.object.lvid}, GVID ${d.object.gvid}]!`;
      if (msgEl) msgEl.textContent = notice;
      (window.showStudioToast || console.log)(notice, false);
    } else if (msgEl) {
      msgEl.textContent =
        "Quest item NOT spawned: backend returned no object.";
    }
  });

  document.getElementById("btnPickQuestPos3D")?.addEventListener("click", () => {
    const itemSec = (document.getElementById("qiItemSec")?.value || "quest_case_01").trim();
    const itemInfo = items.find((i) => i.id === itemSec) || { mesh: n.item_mesh || "dynamics\\equipments\\quest\\box_black.ogf" };
    window.startQuest3DPickMode?.(n, itemSec, itemInfo.mesh);
  });

  document.getElementById("btnExportThisQuestZip")?.addEventListener("click", () => {
    window.exportSingleQuestMo2Zip?.(n);
  });

  document.getElementById("btnOpenInspectorQuestGuide")?.addEventListener("click", () => {
    window.toggleQuestLogicGuideModal?.();
  });

  body.querySelectorAll(".bp-unlink-pill").forEach((pill) => pill.addEventListener("click", () => disconnectBlueprintEdge(n.id, pill.dataset.target, pill.dataset.pinType || null)));
  document.getElementById("btnLinkNextQuest")?.addEventListener("click", () => {
    const targetId = document.getElementById("qiNextQuestSelect")?.value;
    const pinType = document.getElementById("qiLinkPinType")?.value || "event";
    if (targetId) connectBlueprintNodes(n.id, targetId, pinType);
  });

  document.getElementById("qiBoundObject")?.addEventListener("change", (ev) => {
    const val = ev.target.value || "";
    pushGraphUndoState(val ? `Bind ${n.id} to ${val}` : `Unbind ${n.id}`);
    if (!val) {
      applyQuestBinding(n, null, null, null);
    } else {
      const [kind, ...rest] = val.split(":");
      const refId = rest.join(":");
      const obj = kind === "placed"
        ? (window.placedStudioObjects || []).find((o) => o.id === refId) || null
        : (Array.isArray(window.currentSpawns) ? window.currentSpawns : [])
            .find((sp) => (sp.entity_name || sp.name) === refId) || null;
      // Fill the guided field that matches the object type, then
      // regenerate target/condlist from it (single source of truth).
      const res = applyQuestBinding(n, kind, refId, obj);
      const elId = { target_smart: "qiTargetSmart",
                     item_section: "qiItemSec",
                     giver_id: "qiGiverId" }[res.guidedField];
      const el = elId && document.getElementById(elId);
      if (el) el.value = n[res.guidedField];
      rebuildXrayExpressionsFromGuided();
    }
    const st = document.getElementById("qiBoundStatus");
    if (st) st.textContent = n.bound_object_id
      ? `Bound: ${(n.bound_ref && (n.bound_ref.name || n.bound_ref.id)) || n.bound_object_id}`
      : "";
    renderBlueprintGraph();
    scheduleLiveGraphValidation();
  });

  ["qiTarget", "qiCond0", "qiOnComplete"].forEach((id) => {
    document.getElementById(id)?.addEventListener("input", () => {
      n.target_functor = document.getElementById("qiTarget")?.value || "";
      n.cond_0 = document.getElementById("qiCond0")?.value || "";
      n.on_complete = document.getElementById("qiOnComplete")?.value || "";
      scheduleLiveGraphValidation();
      scheduleGraphPersistence();
    });
  });

  document.getElementById("btnSaveQuestNode")?.addEventListener("click", async () => {
    if (readRewardGoodwillField() === null) return;
    if (!renameGraphNode(
        n, document.getElementById("qiNodeId").value.trim())) {
      return;
    }
    n.title_en = document.getElementById("qiTitleEn").value;
    n.descr_en = document.getElementById("qiDescrEn").value;
    n.target_functor = document.getElementById("qiTarget").value;
    n.cond_0 = document.getElementById("qiCond0")?.value || "";
    n.on_complete = document.getElementById("qiOnComplete").value;

    const ltxBlock = `[${n.id}]\nicon = ${n.icon || "ui_inGame2_Put_v_pripyat"}\nstoryline = ${n.storyline ? "true" : "false"}\nprior = ${n.prior || 20}\ntitle = ${n.title_id || "st_" + n.id + "_title"}\ndescr = ${n.descr_id || "st_" + n.id + "_descr"}\ntarget = ${n.target_functor || "esc_smart_terrain_7_11"}\ncondlist_0 = ${n.cond_0 || "complete"}\non_complete = ${n.on_complete || "%=reward_random_money(4500:6000)%"}\n`;

    let out;
    try {
      out = await window.studioFetchJson("/api/quests/save_node", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          quest_id: n.id,
          bound_object_id: n.bound_object_id || "",
          bound_ref: n.bound_ref || null,
          archetype: n.archetype || "",
          giver_id: n.giver_id || "",
          target_smart: n.target_smart || "",
          item_section: n.item_section || "",
          compiled_ltx: ltxBlock,
          strings_en: {
            [n.title_id || "st_" + n.id + "_title"]: n.title_en,
            [n.descr_id || "st_" + n.id + "_descr"]: n.descr_en,
          },
        }),
      });
    } catch (e) {
      // Paket AL: was a bare "Error" (no reason) on ok:false
      // and an unhandled rejection on network failure.
      const msgEl = document.getElementById("qiSaveMsg");
      if (msgEl) msgEl.textContent =
        `Quest node NOT saved to LTX/XML: ${(e && e.message) || e} ` +
        "(canvas edits stay; graph autosave is separate)";
      return;
    }
    const msgEl = document.getElementById("qiSaveMsg");
    if (msgEl) msgEl.textContent = "Saved to LTX & String-Table XML!";
    renderBlueprintGraph();
    renderQuestSidebarList();
  });
}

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
    <div class="tip-card" data-tid="${escapeHtml(t.id)}" style="background:#202326;border:1px solid #292d30;border-radius:6px;padding:10px 14px;cursor:pointer;display:flex;justify-content:space-between;align-items:center;gap:12px;">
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

/** frontend/modules/quest_graph_inspector_builder_form.js (M3b)
 * Guided quest-builder inspector for the blueprint graph: renders the
 * template/quest form (including bound placed objects/spawns), rebuilds
 * the X-Ray target/condlist/on-complete expressions, and applies saved
 * templates. DOM/fetch only at call time; loads headless under Node.
 * Shared state and validation/persistence actions are imported directly.
 */
"use strict";

import { state } from "./quest_graph_state.js";
import { QUEST_PIN_TYPES } from "./quest_graph_wire.js";
import { readRewardGoodwillField, escapeHtml } from "./quest_graph_inspector_helpers.js";
import { scheduleLiveGraphValidation } from "./quest_graph_validation.js";
import { scheduleGraphPersistence } from "./quest_graph_persistence.js";

export function buildQuestBuilderInspector(n, presets) {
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

  return `
    <div style="font-size:11px;font-weight:700;color:#8ab8b8;text-transform:uppercase;letter-spacing:0.05em;">
      Quest / Campaign Node Inspector
    </div>

    <div style="background:#202326;border:1px solid #174b50;border-radius:2px;padding:8px;display:flex;flex-direction:column;gap:6px;">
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

    <div style="background:#202326;border:1px solid #3b4044;border-radius:2px;padding:8px;display:flex;flex-direction:column;gap:6px;">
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

      <div style="background:#202326;border:1px solid #174b50;border-radius:2px;padding:7px;display:flex;flex-direction:column;gap:5px;">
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
      <div style="background:#1d2123;border:1px solid #174b50;border-radius:2px;padding:8px;display:flex;flex-direction:column;gap:5px;">
        <div style="font-size:11px;font-weight:700;color:#8ab8b8;">Connect Quest Chain (typed pins)</div>
        <div style="font-size:10.5px;color:#a3a49b;">Drag pin to pin (or click, then click): <b style="color:#c58a3a;">Ev</b> Event = info-portion chain, <b style="color:#a9b287;">Co</b> Condition = condlist gate, <b style="color:#a9b287;">Ac</b> Action = give_task effect. Only same-type pins connect.</div>
        <div style="font-size:11px;color:#bdbcb2;">
          Connected: ${(state.currentGraph.edges || []).filter((e) => e.from === n.id).map((e) => { const pt = e.pin_type || (e.label === "give_task" ? "action" : "event"); return `<span class="bp-unlink-pill" data-target="${escapeHtml(e.to)}" data-pin-type="${pt}" title="Click to disconnect ${pt} wire ${escapeHtml(n.id)} -> ${escapeHtml(e.to)}" style="display:inline-flex;align-items:center;gap:4px;background:#303438;border:1px solid #3b4044;padding:2px 6px;border-radius:2px;margin-right:4px;cursor:pointer;color:#e9e7de;font-family:monospace;font-size:11px;"><span style="display:inline-block;width:7px;height:7px;border-radius:2px;background:${QUEST_PIN_TYPES[pt].color};"></span>${escapeHtml(e.to)} <b style="color:#d29a86;">x</b></span>`; }).join("") || "<span style='color:#777873;'>None</span>"}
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
      <div style="background:#1d2123;border:1px solid #c58a3a;border-radius:2px;padding:8px;display:flex;flex-direction:column;gap:5px;">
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
}

export function rebuildXrayExpressionsFromGuided(n) {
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

export function applyQuestTemplateById(n, templates, reselect, selId) {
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
    reselect(n);
    const msgEl = document.getElementById("qiSaveMsg");
    if (msgEl) msgEl.textContent = `Applied template: ${tpl.name_en || tpl.label_en || tpl.id}`;
}

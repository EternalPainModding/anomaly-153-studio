/** frontend/modules/quest_graph_validation.js (M2.3)
 * Live graph validation (Paket G): debounced, signature-guarded
 * re-validation on every graph change, simulation playthrough panel,
 * node-card error/warning marking. DOM/fetch only at call time;
 * loads headless under Node. Imports shared state from
 * quest_graph_state.js.
 */
"use strict";

import { state } from "./quest_graph_state.js";

export let lastGraphValidation = null;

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

export function graphValidationSignature() {
  const nodes = (state.currentGraph && state.currentGraph.nodes) || [];
  const edges = (state.currentGraph && state.currentGraph.edges) || [];
  return JSON.stringify([
    nodes.map((n) => [n.id, n.node_kind || "", n.condition_expr || "",
      n.action_expr || "", n.target_functor || n.target || "",
      n.cond_0 || n.cond || "", n.on_init || "", n.on_complete || "",
      n.bound_object_id || "", n.target_smart || "", n.giver_id || "",
      n.item_section || ""]),
    edges.map((e) => [e.from, e.to, e.pin_type || "", e.from_pin || "", e.to_pin || ""]),
    (window.placedStudioObjects || []).map((o) => o.id),
    state._simAssumeExternal,
  ]);
}

export function scheduleLiveGraphValidation() {
  if (!document.getElementById("qValidationBadge")) return;
  if (graphValidationSignature() === state._validationSignature) return;
  clearTimeout(state._validationTimer);
  state._validationTimer = setTimeout(() => {
    window.validateCurrentStudioGraph().catch(() => {});
  }, 500);
}

export function renderGraphValidation(result) {
  lastGraphValidation = result;
  const badge = document.getElementById("qValidationBadge");
  const panel = document.getElementById("qValidationPanel");
  if (!badge || !panel || !result) return;
  const errs = result.error_count || 0;
  const warns = result.warn_count || 0;
  const infos = result.info_count || 0;
  const simBlocked = ((result.simulation || {}).blocked || []).length;
  const nodeCount = ((state.currentGraph && state.currentGraph.nodes) || []).length;
  if (!errs && !warns && nodeCount === 0) {
    badge.textContent = "No nodes";
    badge.style.color = "#a3a49b";
    badge.style.borderColor = "#3b4044";
  } else {
    badge.textContent = (errs
      ? `Validation: ${errs} error(s), ${warns} warning(s)`
      : warns
        ? `Validation: OK, ${warns} warning(s)`
        : "Validation: OK") +
      (simBlocked ? ` · Sim: ${simBlocked} blocked` : "");
    badge.style.color = errs ? "#d29a86" : warns ? "#d6a055" : "#a9b287";
    badge.style.borderColor = errs ? "#5b332a" : warns ? "#c58a3a" : "#51583b";
  }
  const issues = (result.issues || []).filter((i) => i.severity !== "INFO");
  const sim = result.simulation || {};
  // Paket I: step-by-step info-portion playthrough (backend
  // fixpoint). Fired nodes show what they grant; blocked nodes show
  // exactly which info-portions they wait for and who should grant
  // them; external infos (no producer in graph) are labelled as
  // such instead of silently assumed.
  const play = sim.playthrough || [];
  const simLine = play.length
    ? `<div style="margin-top:6px;border-top:1px solid #303438;padding-top:5px;">` +
      `<div style="color:#bdbcb2;font-weight:700;">Simulation playthrough (info-portions): ` +
      `${(sim.fired || []).length} fire, ${(sim.blocked || []).length} blocked` +
      `${sim.complete ? (sim.proven_complete ? " — complete (proven)" : " — complete on info-portions only") : ""}` +
      ((sim.functor_gates && Object.keys(sim.functor_gates).length)
        ? ` <span style="color:#d6a055;">functor gates not evaluated (${Object.values(sim.functor_gates).flat().length})</span>` : "") +
      ((sim.external_task_starts || []).length
        ? ` <span style="color:#a3a49b;">give_task → ${sim.external_task_starts.map((t) => escapeHtml(t.task) + (t.resolved ? "" : " (unresolved)")).join(", ")}</span>` : "") +
      `${(sim.cycle_nodes || []).length ? ` <span style="color:#d29a86;">(wire cycle: ${sim.cycle_nodes.map(escapeHtml).join(", ")})</span>` : ""}</div>` +
      `<label style="display:flex;gap:5px;align-items:center;color:#a3a49b;cursor:pointer;margin:3px 0;">` +
      `<input type="checkbox" id="qSimAssumeExternal" ${state._simAssumeExternal ? "checked" : ""}> ` +
      `Assume external info-portions granted (${(sim.external_infos || []).length} without producer in graph${state._simAssumeExternal ? " — assumed, not proven" : ""})</label>` +
      `<div style="max-height:180px;overflow:auto;">` +
      play.slice(0, 80).map((s) => {
        if (s.status === "fires") {
          return `<div style="padding:1px 0;color:#bdbcb2;"><span style="color:#a9b287;">▶ ${s.step}.</span> ` +
            `<span class="q-sim-node" data-nid="${escapeHtml(s.node_id)}" style="font-family:monospace;cursor:pointer;text-decoration:underline dotted;">${escapeHtml(s.node_id)}</span>` +
            `${(s.waits_for || []).length ? ` <span style="color:#a3a49b;">waits {+${s.waits_for.map(escapeHtml).join(", +")}}</span>` : ""}` +
            `${(s.produces || []).length ? ` <span style="color:#d6a055;">grants +${s.produces.map(escapeHtml).join(", +")}</span>` : ""}</div>`;
        }
        const ext = s.status === "blocked_external";
        const waitTxt = (s.waiting_for || []).map((info) => {
          const prod = (s.waiting_producers || {})[info];
          const extProd = (sim.external_infos_with_producer || []).includes(info);
          return `+${escapeHtml(info)}${prod && prod.length ? ` (from ${prod.map(escapeHtml).join("/")}, blocked)` : extProd ? " (external, granted by mounted config/dialog)" : " (external, no producer found)"}`;
        }).join(", ");
        const taskTxt = (s.waiting_task_givers || []).length
          ? ` waiting for give_task from ${s.waiting_task_givers.map(escapeHtml).join("/")}` : "";
        const nodeTxt = (s.waiting_for_nodes || []).length
          ? ` waiting for node ${s.waiting_for_nodes.map(escapeHtml).join("/")}` : "";
        const negTxt = (s.blocked_by_negative || []).length
          ? ` {-${s.blocked_by_negative.map(escapeHtml).join(", -")}} already granted` : "";
        return `<div style="padding:1px 0;color:${ext ? "#d6a055" : "#d29a86"};">${ext ? "[external]" : "[blocked]"} ` +
          `<span class="q-sim-node" data-nid="${escapeHtml(s.node_id)}" style="font-family:monospace;cursor:pointer;text-decoration:underline dotted;">${escapeHtml(s.node_id)}</span>` +
          ` blocked${waitTxt ? ` waiting for ${waitTxt}` : ""}${taskTxt}${nodeTxt}${negTxt}</div>`;
      }).join("") +
      (play.length > 80 ? `<div style="color:#a3a49b;">… +${play.length - 80} more nodes</div>` : "") +
      `</div></div>`
    : "";
  const reg = result.reference_registry;
  const cfg = reg && reg.config_index;
  const cfgLine = cfg
    ? (cfg.available
        ? ` Config index: ${cfg.files_read} files, ` +
          `${(cfg.counts || {}).npc || 0} NPC / ${(cfg.counts || {}).item || 0} item / ` +
          `${(cfg.counts || {}).squad || 0} squad / ${(cfg.counts || {}).task || 0} task / ` +
          `${(cfg.counts || {}).dialog || 0} dialog / ${(cfg.counts || {}).string || 0} string ids` +
          ((cfg.refs_complete_kinds || []).length
            ? ` (complete for ${cfg.refs_complete_kinds.join(" + ")})`
            : ((cfg.core_anchors_missing || []).length
              ? ` (addon/partial mount — resolves what it contains, proves nothing complete; missing vanilla refs are not errors)`
              : ` (index incomplete or capped — missing vanilla refs are not automatic errors)`)) + `.`
        : ` Config index unavailable.`)
    : "";
  const regLine = reg
    ? (reg.available
        ? `<div style="margin-top:5px;color:#a3a49b;">Reference registry: all.spawn ` +
          `${reg.entity_count} entities, ${reg.level_count} levels (all levels) — ` +
          (reg.complete
            ? `complete for ${(result.refs_complete_kinds || reg.refs_complete_kinds || []).join(" + ") || "nothing"}.`
            : `incomplete: ${(reg.incomplete_reasons || []).join("; ")}`) +
          cfgLine + `</div>`
        : `<div style="margin-top:5px;color:#d6a055;">Reference registry unavailable (${escapeHtml(reg.code || "no all.spawn")}): only placed objects + current level spawns are checked.${cfgLine}</div>`)
    : "";
  const mig = result.pin_migration;
  const pinLine = mig && mig.legacy_edges_migrated
    ? `<div style="margin-top:3px;color:#a3a49b;">Typed pins schema v2: ${mig.legacy_edges_migrated} legacy wire(s) migrated (Event/Action), no data lost.</div>`
    : "";
  const nk = result.node_kinds || {};
  const kindLine = (nk.condition || nk.action)
    ? `<div style="margin-top:3px;color:#a3a49b;">Node kinds: ${nk.quest || 0} quest, <span style="color:#a9b287;">${nk.condition || 0} condition</span>, <span style="color:#a9b287;">${nk.action || 0} action</span> — kind nodes compile into quest cond_0/on_complete/on_init (${(result.kind_compiles || []).length} compiled token(s)), never into task sections.</div>`
    : "";
  panel.innerHTML =
    (issues.length
      ? issues.map((i) =>
          `<div class="q-validation-issue" data-nid="${escapeHtml(i.node_id || "")}" title="Click to select node" style="cursor:${i.node_id ? "pointer" : "default"};padding:2px 0;color:${i.severity === "ERROR" ? "#d29a86" : "#d6a055"};">` +
          `${i.severity === "ERROR" ? "[ERROR]" : "[WARN]"} [${escapeHtml(i.code)}] ${escapeHtml(i.message_en || "")}</div>`).join("")
      : `<div style="color:#a9b287;">No errors or warnings${infos ? ` (${infos} standalone/info)` : ""}. References: ${result.reference_count || 0} (${result.unresolved_reference_count || 0} not in registry — config-defined NPC/item/squad refs are fine).</div>`) +
    regLine + pinLine + kindLine + simLine;
  panel.style.display = state._validationPanelOpen || errs || warns ? "block" : "none";
  panel.querySelectorAll(".q-validation-issue").forEach((el) => {
    el.addEventListener("click", () => {
      const node = (state.currentGraph.nodes || []).find((x) => x.id === el.dataset.nid);
      if (node) {
        selectBlueprintNode(node);
        document.querySelector(`#bpNodesContainer .bp-node[data-nid="${CSS.escape(node.id)}"]`)
          ?.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "nearest" });
      }
    });
  });
  panel.querySelectorAll(".q-sim-node").forEach((el) => {
    el.addEventListener("click", () => {
      const node = (state.currentGraph.nodes || []).find((x) => x.id === el.dataset.nid);
      if (node) selectBlueprintNode(node);
    });
  });
  panel.querySelector("#qSimAssumeExternal")?.addEventListener("change", (ev) => {
    state._simAssumeExternal = Boolean(ev.target.checked);
    state._validationPanelOpen = true;
    window.validateCurrentStudioGraph().catch(() => {});
  });
  // Mark node cards in place (no full re-render -> no validation loop).
  const worst = {};
  (result.issues || []).forEach((i) => {
    if (!i.node_id || i.severity === "INFO") return;
    if (i.severity === "ERROR" || worst[i.node_id] !== "ERROR") {
      worst[i.node_id] = i.severity;
    }
  });
  document.querySelectorAll("#bpNodesContainer .bp-node").forEach((el) => {
    const sev = worst[el.dataset.nid];
    el.dataset.validation = sev || "";
    if (sev === "ERROR") {
      el.style.borderColor = "#b96a55";
      el.style.boxShadow = "0 0 0 2px rgba(239,68,68,0.45), 0 8px 20px rgba(0,0,0,0.6)";
    } else if (sev === "WARN" && !(state.selectedQuestNode && state.selectedQuestNode.id === el.dataset.nid)) {
      el.style.borderColor = "#c58a3a";
    }
    let mark = el.querySelector(".bp-validation-mark");
    if (sev && !mark) {
      mark = document.createElement("span");
      mark.className = "bp-validation-mark";
      mark.style.cssText = "font-size:10px;font-weight:800;padding:1px 6px;border-radius:4px;white-space:nowrap;";
      el.querySelector(".bp-node-header")?.appendChild(mark);
    }
    if (mark) {
      mark.textContent = sev === "ERROR" ? "ERROR" : sev === "WARN" ? "WARN" : "";
      mark.style.display = sev ? "" : "none";
      mark.style.background = sev === "ERROR" ? "#5b332a" : "#c58a3a";
      mark.style.color = sev === "ERROR" ? "#d29a86" : "#d6a055";
    }
  });
}

export async function validateCurrentStudioGraph() {
  const signature = graphValidationSignature();
  state._validationSignature = signature;
  const placed = (window.placedStudioObjects || []).map((o) => ({
    id: o.id, name: o.name, section: o.section,
    story_id: o.story_id, level: o.level,
  }));
  // Paket AE: no silent slice -- validation used to see only
  // the first 2000 spawns, so a reference to spawn 2001+
  // looked unresolved.  All spawns of the level are sent
  // (name/section/story_id only, a few thousand at most).
  const spawns = (Array.isArray(window.currentSpawns)
    ? window.currentSpawns : []).map((sp) => ({
      name: sp.entity_name || sp.name, section: sp.section_name || sp.section,
      story_id: sp.story_id,
    }));
  // Paket AK: a network/JSON failure used to throw into
  // callers that swallow it, leaving the previous "Validation:
  // OK" badge standing for a graph that was never checked --
  // and the pre-set signature blocked any retry of the same
  // graph.  Now the badge/panel say unavailable, the signature
  // is cleared so the next schedule retries, and callers get
  // an honest {ok:false} instead of a stale result.
  let result;
  try {
    const res = await fetch("/api/quests/validate_graph", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        id: (state.currentGraph && (state.currentGraph.id || state.currentGraph.campaign)) || "active_graph",
        nodes: (state.currentGraph && state.currentGraph.nodes) || [],
        edges: (state.currentGraph && state.currentGraph.edges) || [],
        placed_objects: placed,
        spawn_refs: spawns,
        simulation_assume_external: state._simAssumeExternal,
      }),
    });
    result = await res.json().catch(() => null);
    if (!res.ok || !result || typeof result.error_count !== "number") {
      throw new Error((result && result.error) || `HTTP ${res.status}`);
    }
  } catch (e) {
    if (state._validationSignature === signature) state._validationSignature = "";
    const msg = String((e && e.message) || e);
    const badge = document.getElementById("qValidationBadge");
    const panel = document.getElementById("qValidationPanel");
    if (badge) {
      badge.textContent = "Validation: unavailable";
      badge.style.color = "#d29a86";
      badge.style.borderColor = "#5b332a";
    }
    if (panel) {
      panel.textContent = `Validation could not run (${msg}). `
        + "The graph was not checked — this is not an OK result. "
        + "It retries on the next edit.";
      panel.style.display = "block";
    }
    console.error("Graph validation failed:", e);
    return { ok: false, error: msg };
  }
  renderGraphValidation(result);
  return result;
}

// selectBlueprintNode is imported live from quest_graph_bind.js so the
// validation panel can click-to-select nodes.
export { selectBlueprintNode } from "./quest_graph_bind.js";

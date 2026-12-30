/** frontend/modules/quest_graph_inspector_quest.js (M3b thin shell)
 * Blueprint node inspector facade. The dialog phrase form, the guided
 * quest builder (form/expression rebuild/template apply) and all event
 * wiring live in the focused M3b modules; this shell owns the shared
 * node-selection/persistence step and dispatches to them. DOM/fetch only
 * at call time; loads headless under Node. Imports shared state and the
 * focused modules via live bindings.
 */
"use strict";

import { state } from "./quest_graph_state.js";
import { scheduleGraphPersistence } from "./quest_graph_persistence.js";
import { renderKindNodeInspector } from "./quest_graph_inspector_kind.js";
import { ensureQuestPresetsLoaded } from "./quest_graph_overview.js";
import { renderDialogPhraseInspector, bindDialogPhraseInspectorEvents } from "./quest_graph_inspector_dialog.js";
import { buildQuestBuilderInspector, rebuildXrayExpressionsFromGuided } from "./quest_graph_inspector_builder_form.js";
import { bindQuestBuilderInspectorEvents } from "./quest_graph_inspector_builder_events.js";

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
    body.innerHTML = renderDialogPhraseInspector(n);
    bindDialogPhraseInspectorEvents(n);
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
  body.innerHTML = buildQuestBuilderInspector(n, presets);
  if (!n.cond_0) rebuildXrayExpressionsFromGuided(n);
  bindQuestBuilderInspectorEvents(n, presets, (node) => selectBlueprintNode(node));
}

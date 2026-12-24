/** frontend/modules/quest_graph_wire.js (M2.3)
 * Typed quest pins (Paket H/I/K): wire drag gestures, connect /
 * disconnect edges, and token compile/retract via StudioQuestWire.
 * DOM only at call time; loads headless under Node. Imports shared
 * state from quest_graph_state.js and delegates undo/persistence,
 * validation and render to sibling modules via live bindings.
 */
"use strict";

import { state } from "./quest_graph_state.js";
import { pushGraphUndoState, syncGraphUndoButtons } from "./quest_graph_persistence.js";
import { scheduleLiveGraphValidation } from "./quest_graph_validation.js";
import { renderBlueprintGraph, drawSvgEdges } from "./quest_graph_render.js";

// Paket H: typed quest pins (mirror of backend/quest_pin_schema.py).
// Event = info-portion signal (+id_done / {+id_done}, the legacy
// IN/OUT wiring), Condition = condlist gate, Action = effect
// (give_task). Only same-type pins connect; incompatible wires are
// prevented here and rejected by the backend validator.
export const QUEST_PIN_TYPES = {
  event: { label: "Event", short: "Ev", color: "#c58a3a",
           inLabel: "Wait info", outLabel: "Done +info" },
  condition: { label: "Condition", short: "Co", color: "#a9b287",
               inLabel: "Gate", outLabel: "Check" },
  action: { label: "Action", short: "Ac", color: "#a9b287",
            inLabel: "Started by", outLabel: "Effects" },
};

export function pinsCompatible(fromPinType, toPinType) {
  return Boolean(QUEST_PIN_TYPES[fromPinType]) &&
    fromPinType === toPinType;
}

export function edgePinType(e) {
  if (e && QUEST_PIN_TYPES[e.pin_type]) return e.pin_type;
  if (e && e.label === "give_task") return "action";
  return "event";
}

export function toastIncompatiblePins(fromType, toType) {
  const msg = `Incompatible pins: ${QUEST_PIN_TYPES[fromType]?.label || fromType} ` +
    `output cannot connect to ${QUEST_PIN_TYPES[toType]?.label || toType} input ` +
    `(only same-type pins connect: Event->Event, Condition->Condition, Action->Action)`;
  (window.showStudioToast || console.log)(msg, true);
}

export function getCanvasCoordsFromClient(clientX, clientY) {
  const svg = document.getElementById("bpSvgEdges");
  const vp = document.getElementById("bpViewport");
  if (svg) {
    const r = svg.getBoundingClientRect();
    return {
      x: Math.max(0, Math.round(clientX - r.left)),
      y: Math.max(0, Math.round(clientY - r.top)),
    };
  }
  if (vp) {
    const r = vp.getBoundingClientRect();
    return {
      x: Math.max(0, Math.round(clientX - r.left + vp.scrollLeft)),
      y: Math.max(0, Math.round(clientY - r.top + vp.scrollTop)),
    };
  }
  return { x: clientX, y: clientY };
}

export function findTargetNodeForWire(clientX, clientY, canvasX, canvasY, sourceNodeId, sourceDir) {
  // 1. Check DOM element directly under cursor first
  const elUnder = document.elementFromPoint(clientX, clientY);
  if (state.wireDragState) state.wireDragState.hoveredPin = null;
  if (elUnder) {
    const chip = elUnder.closest(".bp-pin-chip");
    if (chip && state.wireDragState) {
      state.wireDragState.hoveredPin = {
        nid: chip.dataset.nid, pinType: chip.dataset.pinType,
        dir: chip.dataset.pinDir,
      };
    }
    const pinIn = elUnder.closest(".bp-pin-hit-in");
    const pinOut = elUnder.closest(".bp-pin-hit-out");
    const nodeCard = elUnder.closest(".bp-node");
    if (pinIn && pinIn.dataset.nid && pinIn.dataset.nid !== sourceNodeId) {
      return pinIn.dataset.nid;
    }
    if (pinOut && pinOut.dataset.nid && pinOut.dataset.nid !== sourceNodeId) {
      return pinOut.dataset.nid;
    }
    if (nodeCard && nodeCard.dataset.nid && nodeCard.dataset.nid !== sourceNodeId) {
      return nodeCard.dataset.nid;
    }
  }
  // 2. Magnetic proximity check (within 32px of target pin or inside target node bounding box)
  const nodes = state.currentGraph.nodes || [];
  let bestId = null;
  let bestDist = 36;
  for (const n of nodes) {
    if (!n || n.id === sourceNodeId) continue;
    const nx = typeof n.x === "number" ? n.x : 48;
    const ny = typeof n.y === "number" ? n.y : 48;
    // Target pin coordinates: IN pin is at (nx + 18, ny + 84), OUT pin is at (nx + 246, ny + 84)
    const targetPinX = sourceDir === "out" ? nx + 18 : nx + 246;
    const targetPinY = ny + 84;
    const dPin = Math.hypot(canvasX - targetPinX, canvasY - targetPinY);
    if (dPin < bestDist) {
      bestDist = dPin;
      bestId = n.id;
    } else if (canvasX >= nx - 8 && canvasX <= nx + 272 && canvasY >= ny - 8 && canvasY <= ny + 114) {
      if (!bestId) bestId = n.id;
    }
  }
  return bestId;
}

export function updateWireVisualHighlights() {
  const activeSrcId = state.wireDragState ? state.wireDragState.nodeId : null;
  const activeDir = state.wireDragState ? state.wireDragState.dir : "out";
  const hoveredId = state.wireDragState ? state.wireDragState.hoveredTargetId : null;

  document.querySelectorAll("#bpNodesContainer .bp-node").forEach((nodeEl) => {
    const nid = nodeEl.dataset.nid;
    const isSelected = state.selectedQuestNode && state.selectedQuestNode.id === nid;
    const isHoveredTarget = Boolean(activeSrcId && hoveredId === nid && nid !== activeSrcId);
    const isSource = activeSrcId === nid;

    if (isHoveredTarget) {
      nodeEl.style.borderColor = "#7d8a5f";
      nodeEl.style.boxShadow = "0 0 0 3px rgba(16,185,129,0.42), 0 8px 20px rgba(0,0,0,0.65)";
    } else if (isSource) {
      nodeEl.style.borderColor = "#8ab8b8";
      nodeEl.style.boxShadow = "0 0 0 2px rgba(138,184,184,0.45), 0 8px 20px rgba(0,0,0,0.6)";
    } else {
      nodeEl.style.borderColor = isSelected ? "#8ab8b8" : "#303438";
      nodeEl.style.boxShadow = isSelected
        ? "0 0 0 2px rgba(138,184,184,0.28), 0 8px 20px rgba(0,0,0,0.6)"
        : "0 4px 12px rgba(0,0,0,0.45)";
    }

    // Paket H: while wiring, only same-type opposite-direction
    // chips are valid targets (type color); incompatible chips dim.
    const activePinType = state.wireDragState ? (state.wireDragState.pinType || "event") : null;
    nodeEl.querySelectorAll(".bp-pin-chip").forEach((chip) => {
      const type = chip.dataset.pinType;
      const dir = chip.dataset.pinDir;
      const color = QUEST_PIN_TYPES[type]?.color || "#a3a49b";
      const isActiveChip = isSource && dir === activeDir && type === activePinType;
      const isValidTarget = Boolean(activeSrcId && nid !== activeSrcId &&
        dir !== activeDir && pinsCompatible(activePinType, type));
      const isSnap = isHoveredTarget && isValidTarget;
      chip.style.borderColor = isSnap ? "#7d8a5f" : (isActiveChip || isValidTarget) ? color : "#3b4044";
      chip.style.background = isSnap ? "rgba(16,185,129,0.35)"
        : (isActiveChip || isValidTarget) ? "rgba(255,255,255,0.10)" : "rgba(255,255,255,0.03)";
      chip.style.color = (isActiveChip || isValidTarget) ? color : "#a3a49b";
      chip.style.opacity = activeSrcId && nid !== activeSrcId && !isValidTarget ? "0.45" : "1";
    });
  });
}

export function clearActiveWireDrag() {
  if (!state.wireDragState && !state.pendingWireFromId) return;
  if (state.wireDragState && state.wireDragState._onMove) {
    window.removeEventListener("mousemove", state.wireDragState._onMove);
  }
  if (state.wireDragState && state.wireDragState._onUp) {
    window.removeEventListener("mouseup", state.wireDragState._onUp);
  }
  state.wireDragState = null;
  state.pendingWireFromId = null;
  updateWireVisualHighlights();
  drawSvgEdges(state.activeNodeMap);
}

export function startWireConnectionGesture(nodeId, dir, ev, pinType = "event") {
  ev.stopPropagation();
  ev.preventDefault();

  // If already in 2-click mode and user clicks a second node/pin:
  if (state.wireDragState && state.wireDragState.nodeId) {
    if (state.wireDragState.nodeId === nodeId) {
      clearActiveWireDrag();
      return;
    }
    const firstType = state.wireDragState.pinType || "event";
    // Second click on a pin of the wrong direction/type: prevent.
    if (dir === state.wireDragState.dir || !pinsCompatible(firstType, pinType)) {
      toastIncompatiblePins(
        state.wireDragState.dir === "out" ? firstType : pinType,
        state.wireDragState.dir === "out" ? pinType : firstType);
      clearActiveWireDrag();
      return;
    }
    const fromId = state.wireDragState.dir === "out" ? state.wireDragState.nodeId : nodeId;
    const toId = state.wireDragState.dir === "out" ? nodeId : state.wireDragState.nodeId;
    clearActiveWireDrag();
    connectBlueprintNodes(fromId, toId, firstType);
    return;
  }

  const pt = getCanvasCoordsFromClient(ev.clientX, ev.clientY);
  state.pendingWireFromId = dir === "out" ? nodeId : null;
  state.wireDragState = {
    nodeId,
    dir,
    pinType,
    startClientX: ev.clientX,
    startClientY: ev.clientY,
    curX: pt.x,
    curY: pt.y,
    moved: false,
    hoveredTargetId: null,
    twoClick: false,
    _onMove: null,
    _onUp: null,
  };

  const onMove = (me) => {
    if (!state.wireDragState) return;
    const dist = Math.hypot(me.clientX - state.wireDragState.startClientX, me.clientY - state.wireDragState.startClientY);
    if (dist > 4) state.wireDragState.moved = true;
    const cur = getCanvasCoordsFromClient(me.clientX, me.clientY);
    state.wireDragState.curX = cur.x;
    state.wireDragState.curY = cur.y;
    state.wireDragState.hoveredTargetId = findTargetNodeForWire(
      me.clientX,
      me.clientY,
      cur.x,
      cur.y,
      state.wireDragState.nodeId,
      state.wireDragState.dir
    );
    updateWireVisualHighlights();
    drawSvgEdges(state.activeNodeMap);
  };

  const onUp = (ue) => {
    if (!state.wireDragState) return;
    const cur = getCanvasCoordsFromClient(ue.clientX, ue.clientY);
    const targetId =
      findTargetNodeForWire(ue.clientX, ue.clientY, cur.x, cur.y, state.wireDragState.nodeId, state.wireDragState.dir) ||
      state.wireDragState.hoveredTargetId;

    if (targetId && targetId !== state.wireDragState.nodeId) {
      const fromId = state.wireDragState.dir === "out" ? state.wireDragState.nodeId : targetId;
      const toId = state.wireDragState.dir === "out" ? targetId : state.wireDragState.nodeId;
      const firstType = state.wireDragState.pinType || "event";
      const hovered = state.wireDragState.hoveredPin;
      // Dropped exactly on a pin chip: it must be the opposite
      // direction and the same type, otherwise prevent the wire.
      if (hovered && hovered.nid === targetId &&
          (hovered.dir === state.wireDragState.dir ||
           !pinsCompatible(firstType, hovered.pinType))) {
        toastIncompatiblePins(
          state.wireDragState.dir === "out" ? firstType : hovered.pinType,
          state.wireDragState.dir === "out" ? hovered.pinType : firstType);
        clearActiveWireDrag();
        return;
      }
      clearActiveWireDrag();
      connectBlueprintNodes(fromId, toId, firstType);
      return;
    }

    // If user clicked and released on the starting pin without dragging (>5px), enter 2-Click Mode!
    if (!state.wireDragState.moved && !state.wireDragState.twoClick) {
      state.wireDragState.twoClick = true;
      window.removeEventListener("mouseup", onUp);
      state.wireDragState._onUp = null;
      updateWireVisualHighlights();
      drawSvgEdges(state.activeNodeMap);
      return;
    }

    // Otherwise user dragged and dropped onto empty space -> cancel wire cleanly
    clearActiveWireDrag();
  };

  state.wireDragState._onMove = onMove;
  state.wireDragState._onUp = onUp;
  window.addEventListener("mousemove", onMove);
  window.addEventListener("mouseup", onUp);
  updateWireVisualHighlights();
  drawSvgEdges(state.activeNodeMap);
}

export function connectBlueprintNodes(fromId, toId, pinType = "event") {
  if (!fromId || !toId || fromId === toId) return false;
  if (!QUEST_PIN_TYPES[pinType]) {
    toastIncompatiblePins(pinType, pinType);
    return false;
  }
  const nodes = state.currentGraph.nodes || [];
  const srcNode = nodes.find((x) => x.id === fromId);
  const dstNode = nodes.find((x) => x.id === toId);
  const isDialog = state.activeSubTab === "dialogs" || String(fromId).startsWith("phr_");
  // Dialog XML has no condlist/on_complete to compile Condition or
  // Action wires into; only Event (next phrase) is honest there.
  if (isDialog && pinType !== "event") {
    (window.showStudioToast || console.log)(
      `Incompatible pins: dialog phrases only carry Event pins (next phrase), not ${QUEST_PIN_TYPES[pinType].label}`, true);
    return false;
  }
    // Condition wires copy the source {...} gate into the target
    // condlist; without a source condition there is nothing honest
    // to compile, so refuse instead of drawing a fake wire. The
    // compile itself (Paket I) lives in studio_quest_wire.js and
    // records token provenance on the edge so disconnect can retract
    // exactly what this wire added -- and nothing the author typed.
  const wire = window.StudioQuestWire;
  // Paket K: pins must exist on the endpoint node kinds (a
  // Condition node has no Action pins, an Action node no
  // Condition pins, dialog phrases Event only), and a kind node
  // with an invalid expression compiles nothing -- refuse the
  // wire instead of drawing a fake one.
  const kindInvolved = Boolean(wire && ((srcNode && wire.isKindNode(srcNode)) ||
                                       (dstNode && wire.isKindNode(dstNode))));
  if (wire && srcNode && !wire.kindAllowsPin(srcNode, pinType, "out")) {
    (window.showStudioToast || console.log)(
      `Incompatible pins: ${wire.nodeKind(srcNode)} node "${fromId}" has no ${QUEST_PIN_TYPES[pinType].label} OUT pin`, true);
    return false;
  }
  if (wire && dstNode && !wire.kindAllowsPin(dstNode, pinType, "in")) {
    (window.showStudioToast || console.log)(
      `Incompatible pins: ${wire.nodeKind(dstNode)} node "${toId}" has no ${QUEST_PIN_TYPES[pinType].label} IN pin`, true);
    return false;
  }
  for (const kn of [srcNode, dstNode]) {
    if (!wire || !kn || !wire.isKindNode(kn)) continue;
    const kind = wire.nodeKind(kn);
    const check = kind === "condition"
      ? wire.normalizeConditionExpr(kn.condition_expr)
      : wire.normalizeActionExpr(kn.action_expr);
    if (!check.ok) {
      (window.showStudioToast || console.log)(
        `${kind} node "${kn.id}": ${check.error} — fix the expression in its inspector first`, true);
      return false;
    }
  }
  if (!isDialog && pinType === "condition" &&
      !(srcNode && wire && wire.nodeKind(srcNode) === "condition")) {
    const srcCond = String((srcNode && (srcNode.cond_0 || srcNode.cond)) || "");
    if (!(srcCond.match(/\{[^}]*\}/g) || []).length) {
      (window.showStudioToast || console.log)(
        `Condition pin: "${fromId}" has no {...} condition in cond_0 to gate "${toId}" with — add one first`, true);
      return false;
    }
  }
  pushGraphUndoState(`Connect ${fromId} -> ${toId} (${pinType})`);
  state.currentGraph.edges = state.currentGraph.edges || [];
  const exists = state.currentGraph.edges.some(
    (e) => e.from === fromId && e.to === toId && edgePinType(e) === pinType);
  let compiled = null;
  let kindSync = null;
  if (!exists) {
    state.currentGraph.edges.push({
      from: fromId, to: toId, pin_type: pinType,
      from_pin: `${pinType}_out`, to_pin: `${pinType}_in`,
    });
  }
  if (kindInvolved && wire) {
    // Kind wiring compiles through syncKindCompiles (provenance
    // on the kind nodes), never via +<kind>_done tokens.
    kindSync = wire.syncKindCompiles(state.currentGraph.nodes || [], state.currentGraph.edges);
  } else if (!isDialog && wire) {
    const res = wire.compileWire(state.currentGraph.nodes || [], fromId, toId, pinType);
    if (res.ok) compiled = res.compiled;
  }
  if (!exists && compiled) {
    const edge = state.currentGraph.edges[state.currentGraph.edges.length - 1];
    if (edge) edge.compiled = compiled;
  } else if (exists && compiled) {
    // Reconnecting an existing wire re-adds tokens the author may
    // have deleted by hand; merge that provenance into the edge so
    // a later disconnect still retracts exactly what wiring added.
    const edge = state.currentGraph.edges.find(
      (e) => e.from === fromId && e.to === toId &&
             edgePinType(e) === pinType);
    if (edge) {
      const prev = edge.compiled || {};
      edge.compiled = {
        ...prev, ...compiled,
        done_token_added: Boolean(prev.done_token_added ||
                                  compiled.done_token_added),
        req_token_added: Boolean(prev.req_token_added ||
                                 compiled.req_token_added),
        give_token_added: Boolean(prev.give_token_added ||
                                  compiled.give_token_added),
        condition_groups_added: Array.from(new Set([
          ...(prev.condition_groups_added || []),
          ...(compiled.condition_groups_added || []),
        ])),
        condition_groups: Array.from(new Set([
          ...(prev.condition_groups || []),
          ...(compiled.condition_groups || []),
        ])),
      };
    }
  }
  state.lastConnectedEdge = { from: fromId, to: toId, pin_type: pinType };
  clearActiveWireDrag();
  renderBlueprintGraph();
  if (state.selectedQuestNode) selectBlueprintNode(state.selectedQuestNode);
  const typeLabel = QUEST_PIN_TYPES[pinType].label;
  const msg = (exists
    ? `Link "${fromId}" (${typeLabel} OUT) -> "${toId}" (${typeLabel} IN) active`
    : `Connected "${fromId}" (${typeLabel} OUT) -> "${toId}" (${typeLabel} IN)`) +
    (kindSync
      ? (kindSync.added.length
          ? ` (compiled into quest fields: ${kindSync.added.join(", ")})`
          : " (no token compiled yet — the chain must reach a quest node)")
      : "");
  (window.showStudioToast || console.log)(msg, false);
  // Paket AO: route through appendStudioLog (Paket AN honesty)
  // instead of a silent raw fetch -- an unrecorded wire entry
  // must be named, not vanish.
  if (window.appendStudioLog) {
    window.appendStudioLog("INFO", msg,
      `Graph link: "${fromId}" (${typeLabel} OUT) -> "${toId}" (${typeLabel} IN)`,
      "graph");
  }
  return true;
}

// Paket I: remove edges AND retract the tokens those wires had
// compiled (provenance on edge.compiled; legacy/hand-typed tokens
// stay). Caller pushes the undo snapshot first, so edge + tokens
// undo as one step. Returns retracted token strings.
export function removeBlueprintEdges(removed) {
  const removedSet = new Set(removed);
  state.currentGraph.edges = (state.currentGraph.edges || [])
    .filter((e) => !removedSet.has(e));
  let retracted = [];
  if (window.StudioQuestWire) {
    retracted = window.StudioQuestWire.retractWires(
      state.currentGraph.nodes || [], state.currentGraph.edges, removed);
    // Paket K: kind-node tokens retract through the compile sync
    // (desired set recomputed without the removed wires).
    const sync = window.StudioQuestWire.syncKindCompiles(
      state.currentGraph.nodes || [], state.currentGraph.edges);
    retracted = Array.from(new Set([...retracted, ...sync.removed]));
  }
  if (state.lastConnectedEdge &&
      removed.some((e) => e.from === state.lastConnectedEdge.from &&
                          e.to === state.lastConnectedEdge.to)) {
    state.lastConnectedEdge = null;
  }
  return retracted;
}

export function disconnectBlueprintEdge(fromId, toId, pinType = null) {
  if (!fromId || !toId) return false;
  const matches = (e) => e.from === fromId && e.to === toId &&
    (!pinType || edgePinType(e) === pinType);
  const removed = (state.currentGraph.edges || []).filter(matches);
  if (!removed.length) return false;
  pushGraphUndoState(`Disconnect ${fromId} -> ${toId}${pinType ? ` (${pinType})` : ""}`);
  const retracted = removeBlueprintEdges(removed);
  renderBlueprintGraph();
  if (state.selectedQuestNode) selectBlueprintNode(state.selectedQuestNode);
  const legacy = removed.some((e) => !e.compiled &&
    !(window.StudioQuestWire &&
      [e.from, e.to].some((id) => {
        const n = (state.currentGraph.nodes || []).find((x) => x.id === id);
        return n && window.StudioQuestWire.isKindNode(n);
      })));
  const msg = `Disconnected "${fromId}" -> "${toId}"` +
    (retracted.length
      ? ` (retracted compiled token(s): ${retracted.join(", ")})`
      : legacy
        ? " (legacy wire: compiled tokens left untouched — no provenance recorded)"
        : "");
  (window.showStudioToast || console.log)(msg, false);
  if (window.appendStudioLog) {
    window.appendStudioLog("INFO", msg,
      `Deleted link "${fromId}" -> "${toId}"`, "graph");
  }
  scheduleLiveGraphValidation();
  return true;
}

export { selectBlueprintNode } from "./quest_graph_bind.js";

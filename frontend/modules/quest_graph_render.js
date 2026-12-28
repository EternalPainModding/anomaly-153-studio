/** frontend/modules/quest_graph_render.js (M2.3)
 * Blueprint graph canvas rendering: node bubbles, typed pin chips,
 * SVG edges, drag-move, and live rubber-band wire. DOM only at call
 * time; loads headless under Node. Imports shared state from
 * quest_graph_state.js and delegates undo/persistence, validation,
 * wire highlights and selection to sibling modules via live bindings.
 */
"use strict";

import { state } from "./quest_graph_state.js";
import {
  scheduleGraphPersistence,
  syncGraphUndoButtons,
  pushGraphUndoState,
} from "./quest_graph_persistence.js";
import { scheduleLiveGraphValidation, renderGraphValidation } from "./quest_graph_validation.js";
import {
  updateWireVisualHighlights,
  clearActiveWireDrag,
  connectBlueprintNodes,
  startWireConnectionGesture,
  removeBlueprintEdges,
  QUEST_PIN_TYPES,
  edgePinType,
  pinsCompatible,
} from "./quest_graph_wire.js";
import { selectBlueprintNode } from "./quest_graph_inspector_quest.js";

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

export function renderBlueprintGraph() {
  const container = document.getElementById("bpNodesContainer");
  const svg = document.getElementById("bpSvgEdges");
  const vp = document.getElementById("bpViewport");
  if (!container || !svg) return;

  container.style.pointerEvents = "none";
  if (vp && !vp._wireBgBound) {
    vp._wireBgBound = true;
    vp.addEventListener("mousedown", (ev) => {
      if (ev.target === vp || ev.target === svg || ev.target === container) {
        if (state.wireDragState || state.pendingWireFromId) {
          clearActiveWireDrag();
        }
      }
    });
  }

  container.innerHTML = "";
  const nodes = state.currentGraph.nodes || [];
  const nodeMap = {};
  state.activeNodeMap = nodeMap;

  nodes.forEach((n, idx) => {
    if (typeof n.x !== "number") n.x = 48 + (idx % 3) * 312;
    if (typeof n.y !== "number") n.y = 48 + Math.floor(idx / 3) * 144;
    nodeMap[n.id] = n;

    const isSelected = state.selectedQuestNode && state.selectedQuestNode.id === n.id;
    const div = document.createElement("div");
    div.className = "bp-node" + (isSelected ? " selected" : "");
    div.style.cssText = `left:${n.x}px;top:${n.y}px;width:264px;border-radius:2px;background:#202326;border:1.5px solid ${isSelected ? "#8ab8b8" : "#303438"};box-shadow:${isSelected ? "0 0 0 2px rgba(138,184,184,0.28), 0 8px 20px rgba(0,0,0,0.6)" : "0 4px 12px rgba(0,0,0,0.45)"};overflow:hidden;position:absolute;z-index:${isSelected ? 35 : 10};user-select:none;pointer-events:auto;transition:box-shadow 0.12s, border-color 0.12s;`;
    div.dataset.nid = n.id;
    const nodeKind = window.StudioQuestWire
      ? window.StudioQuestWire.nodeKind(n) : "quest";
    div.dataset.nodeKind = nodeKind;
    div.classList.add(`bp-node-kind-${nodeKind}`);

    const isDialogNode = state.activeSubTab === "dialogs" || String(n.id).startsWith("phr_");
    const depthCol = typeof n.depth_col === "number" ? n.depth_col : idx;
    const rawTextEn = (n.descr_text || n.descr_en || n.text_en || n.title_text || "").trim();
    const displayBody = rawTextEn;

    let hdrBg = "linear-gradient(90deg,#174b50,#202326)";
    let hdrBorder = "#174b50";
    let badgeLabel = `Task #${idx + 1}`;
    let headerTitle = (n.title_en || n.title_text || n.title) || n.id;

    if (isDialogNode) {
      const phrNum = String(n.id).replace(/^phr_/, "");
      const isEntry = phrNum === "0";
      const isActor = isEntry || depthCol % 2 === 1;
      if (isEntry) {
        hdrBg = "linear-gradient(90deg,#174b50,#202326)";
        hdrBorder = "#8ab8b8";
        badgeLabel = "Entry";
        headerTitle = `Phrase #0 (Start)`;
      } else if (isActor) {
        hdrBg = "linear-gradient(90deg,#3e4630,#202326)";
        hdrBorder = "#7d8a5f";
        badgeLabel = "Actor";
        headerTitle = `Phrase #${phrNum}`;
      } else {
        hdrBg = "linear-gradient(90deg,#8ab8b8,#202326)";
        hdrBorder = "#a9c8c4";
        badgeLabel = "NPC";
        headerTitle = `Phrase #${phrNum}`;
      }
    } else if (nodeKind === "condition") {
      hdrBg = "linear-gradient(90deg,#2e3527,#202326)";
      hdrBorder = "#a9b287";
      badgeLabel = "CONDITION";
    } else if (nodeKind === "action") {
      hdrBg = "linear-gradient(90deg,#51583b,#202326)";
      hdrBorder = "#a9b287";
      badgeLabel = "ACTION";
    } else if (n.storyline || (n.id && n.id.includes("lttz"))) {
      hdrBg = "linear-gradient(90deg,#51583b,#202326)";
      hdrBorder = "#51583b";
      badgeLabel = `Story #${idx + 1}`;
    }

    const kindExpr = nodeKind === "condition" ? (n.condition_expr || "")
      : nodeKind === "action" ? (n.action_expr || "") : "";
    const bodyTextFormatted = kindExpr
      ? `<code style="font-family:monospace;font-size:11px;color:${nodeKind === "condition" ? "#a9b287" : "#a9b287"};">${escapeHtml(kindExpr.slice(0, 135))}${kindExpr.length > 135 ? "…" : ""}</code>` +
        (displayBody ? `<div style="color:#a3a49b;font-size:10.5px;">${escapeHtml(displayBody.slice(0, 80))}</div>` : "")
      : displayBody && displayBody !== n.title_id
        ? escapeHtml(displayBody.slice(0, 135)) + (displayBody.length > 135 ? "…" : "")
        : `<span style="color:#777873;font-style:italic;">[Dialog Entry / Condition Gate]</span>`;

    // Paket H typed pin chips: Event/Condition/Action on both
    // sides (dialog phrases only Event -- dialog XML cannot carry
    // condlist/effect wires). Event chips keep the legacy
    // bp-pin-hit-in/out classes for QA/selftest compatibility.
    const pinChip = (type, dir) => {
      const spec = QUEST_PIN_TYPES[type];
      const legacyCls = type === "event" ? (dir === "in" ? " bp-pin-hit-in" : " bp-pin-hit-out") : "";
      const dot = `<span style="display:inline-block;width:8px;height:8px;border-radius:2px;background:${spec.color};flex:none;"></span>`;
      const label = dir === "in" ? `${dot}${spec.short}` : `${spec.short}${dot}`;
      return `<span class="bp-pin-chip${legacyCls}" data-nid="${escapeHtml(n.id)}" data-pin-type="${type}" data-pin-dir="${dir}" title="${spec.label} ${dir === "in" ? "IN" : "OUT"} (${dir === "in" ? spec.inLabel : spec.outLabel}) — drag or click to connect ${spec.label}->${spec.label} only (right-click disconnects ${spec.label} ${dir === "in" ? "incoming" : "outgoing"})" style="cursor:crosshair;font-size:9.5px;font-weight:700;color:#a3a49b;padding:3px 4px;border-radius:2px;background:rgba(255,255,255,0.03);border:1px solid #3b4044;display:inline-flex;align-items:center;gap:3px;">${label}</span>`;
    };
    // Paket K: chips follow the node kind's pins (condition:
    // Ev in/out + Co out; action: Ev + Ac in/out; dialog Ev).
    const kindPins = (window.StudioQuestWire &&
      window.StudioQuestWire.KIND_PINS[nodeKind]) ||
      ["event_in", "condition_in", "action_in",
       "event_out", "condition_out", "action_out"];
    const inChips = ["event", "condition", "action"]
      .filter((t) => kindPins.includes(`${t}_in`))
      .map((t) => pinChip(t, "in")).join("");
    const outChips = ["event", "condition", "action"]
      .filter((t) => kindPins.includes(`${t}_out`))
      .map((t) => pinChip(t, "out")).join("");

    div.innerHTML = `
      <div class="bp-node-header" style="background:${hdrBg};border-left:3px solid ${hdrBorder};padding:6px 10px;display:flex;align-items:center;justify-content:space-between;gap:6px;border-bottom:1px solid rgba(255,255,255,0.08);cursor:grab;">
        <span style="font-size:11.5px;font-weight:700;color:#f0eee6;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(headerTitle)}</span>
        <span style="font-size:10px;font-weight:600;padding:1px 6px;border-radius:2px;background:rgba(0,0,0,0.4);color:#bdbcb2;white-space:nowrap;">${badgeLabel}</span>
      </div>
      <div class="bp-node-body" style="padding:8px 10px;display:flex;flex-direction:column;gap:6px;">
        <div style="font-size:11.5px;line-height:1.38;color:#e9e7de;min-height:32px;max-height:50px;overflow:hidden;">${bodyTextFormatted}</div>
        ${n.bound_object_id ? `<div class="bp-bound-chip" title="Bound to placed object ${escapeHtml(n.bound_object_id)}" style="font-size:10.5px;font-weight:700;color:#d6a055;background:rgba(197,138,58,0.14);border:1px solid #c58a3a;padding:2px 7px;border-radius:2px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">Bound: ${escapeHtml((n.bound_ref && (n.bound_ref.name || n.bound_ref.id)) || n.bound_object_id)}</div>` : ""}
        <div class="bp-pin-row" style="display:flex;align-items:center;justify-content:space-between;gap:4px;padding-top:4px;border-top:1px solid #303438;user-select:none;">
          <span style="display:inline-flex;gap:3px;">${inChips}</span>
          <span class="bp-node-id" style="font-size:8.5px;color:#777873;font-family:monospace;max-width:76px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="${escapeHtml(n.id)} (${n.x},${n.y})">${escapeHtml(n.id)}</span>
          <span style="display:inline-flex;gap:3px;">${outChips}</span>
        </div>
      </div>
    `;

    div.querySelectorAll(".bp-pin-chip").forEach((chip) => {
      const pinType = chip.dataset.pinType;
      const dir = chip.dataset.pinDir;
      chip.addEventListener("mousedown", (ev) => {
        if (ev.button !== 0) return;
        startWireConnectionGesture(n.id, dir, ev, pinType);
      });
      // Right-click disconnects wires of this pin type/direction.
      chip.addEventListener("contextmenu", (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        const mine = (state.currentGraph.edges || []).filter(
          (e) => (dir === "out" ? e.from === n.id : e.to === n.id) &&
            edgePinType(e) === pinType);
        if (mine.length) {
          pushGraphUndoState(`Disconnect ${pinType} ${dir} ${n.id}`);
          const retracted = removeBlueprintEdges(mine);
          renderBlueprintGraph();
          if (state.selectedQuestNode) selectBlueprintNode(state.selectedQuestNode);
          (window.showStudioToast || console.log)(
            `Removed ${mine.length} ${QUEST_PIN_TYPES[pinType].label} ${dir === "out" ? "outgoing" : "incoming"} link(s) ${dir === "out" ? "from" : "to"} "${n.id}"` +
            (retracted.length ? ` (retracted: ${retracted.join(", ")})` : ""), false);
          scheduleLiveGraphValidation();
        }
      });
    });

    // Dropping an active wire anywhere on the node card completes
    // it with the wire's pin type (dropping on a specific chip is
    // compatibility-checked in the wire gesture itself).
    div.addEventListener("mouseup", (ev) => {
      if (state.wireDragState && state.wireDragState.nodeId && state.wireDragState.nodeId !== n.id &&
          !ev.target.closest(".bp-pin-chip")) {
        ev.stopPropagation();
        const fromId = state.wireDragState.dir === "out" ? state.wireDragState.nodeId : n.id;
        const toId = state.wireDragState.dir === "out" ? n.id : state.wireDragState.nodeId;
        const pinType = state.wireDragState.pinType || "event";
        clearActiveWireDrag();
        connectBlueprintNodes(fromId, toId, pinType);
      }
    });

    let dragging = false, startX = 0, startY = 0, origX = 0, origY = 0;
    div.addEventListener("click", (ev) => {
      if (ev.target.closest(".bp-pin-chip")) return;
      selectBlueprintNode(n);
    });
    div.addEventListener("mousedown", (ev) => {
      if (ev.button !== 0) return;
      if (ev.target.closest(".bp-pin-chip")) return;
      ev.stopPropagation();
      // If 2-click wire mode is active, clicking anywhere on another node bubble connects it!
      if (state.wireDragState && state.wireDragState.nodeId && state.wireDragState.nodeId !== n.id) {
        const fromId = state.wireDragState.dir === "out" ? state.wireDragState.nodeId : n.id;
        const toId = state.wireDragState.dir === "out" ? n.id : state.wireDragState.nodeId;
        const pinType = state.wireDragState.pinType || "event";
        clearActiveWireDrag();
        connectBlueprintNodes(fromId, toId, pinType);
        return;
      }
      selectBlueprintNode(n);
      dragging = true;
      let _dragUndoPushed = false;
      startX = ev.clientX;
      startY = ev.clientY;
      origX = n.x;
      origY = n.y;
      let _edgeRaf = 0;
      const onMove = (me) => {
        if (!dragging) return;
        if (!_dragUndoPushed && (Math.abs(me.clientX - startX) > 3 || Math.abs(me.clientY - startY) > 3)) {
          const savedX = n.x, savedY = n.y;
          n.x = origX;
          n.y = origY;
          pushGraphUndoState(`Move ${n.id}`);
          n.x = savedX;
          n.y = savedY;
          _dragUndoPushed = true;
        }
        n.x = window.snapCoordToGrid(Math.max(12, origX + (me.clientX - startX)));
        n.y = window.snapCoordToGrid(Math.max(12, origY + (me.clientY - startY)));
        div.style.left = n.x + "px";
        div.style.top = n.y + "px";
        const coordLabel = div.querySelector(".bp-node-id");
        if (coordLabel) coordLabel.textContent = `${n.id}`;
        if (!_edgeRaf) {
          _edgeRaf = requestAnimationFrame(() => {
            _edgeRaf = 0;
            drawSvgEdges(nodeMap);
          });
        }
      };
      const onUp = () => {
        dragging = false;
        window.removeEventListener("mousemove", onMove);
        window.removeEventListener("mouseup", onUp);
        scheduleGraphPersistence(); // Paket L: persist position
      };
      window.addEventListener("mousemove", onMove);
      window.addEventListener("mouseup", onUp);
    });

    container.appendChild(div);
  });

  updateWireVisualHighlights();
  drawSvgEdges(nodeMap);
  syncGraphUndoButtons();
  if (state.lastGraphValidation) renderGraphValidation(state.lastGraphValidation);
  scheduleLiveGraphValidation();
  if (nodes.length && !state.selectedQuestNode) selectBlueprintNode(nodes[0]);
  // Paket L: every graph mutation path renders; the signature
  // guard keeps pure re-renders/selection from re-saving.
  scheduleGraphPersistence();
}

export function computeBezierPathBetweenCoords(x1, y1, x2, y2, srcNode, dstNode) {
  const NODE_W = 264;
  const NODE_H = 104;
  if (srcNode && dstNode) {
    const sameCol = Math.abs(dstNode.x - srcNode.x) < 40;
    const goingRight = dstNode.x >= srcNode.x + 40;
    if (goingRight) {
      const dx = Math.max(45, Math.abs(x2 - x1) * 0.45);
      return `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`;
    } else if (sameCol && dstNode.y > srcNode.y) {
      const sx = srcNode.x + NODE_W * 0.5;
      const sy = srcNode.y + NODE_H;
      const tx = dstNode.x + NODE_W * 0.5;
      const ty = dstNode.y;
      const dy = Math.max(24, (ty - sy) * 0.45);
      return `M ${sx} ${sy} C ${sx} ${sy + dy}, ${tx} ${ty - dy}, ${tx} ${ty}`;
    } else if (!goingRight && Math.abs(dstNode.y - srcNode.y) < 55) {
      const sx = srcNode.x;
      const sy = srcNode.y + 84;
      const tx = dstNode.x + NODE_W;
      const ty = dstNode.y + 84;
      const dx = Math.max(45, Math.abs(sx - tx) * 0.45);
      return `M ${sx} ${sy} C ${sx - dx} ${sy}, ${tx + dx} ${ty}, ${tx} ${ty}`;
    } else {
      const midY = srcNode.y < dstNode.y ? srcNode.y + NODE_H + 28 : srcNode.y - 28;
      return `M ${x1} ${y1} C ${x1 + 36} ${y1}, ${x1 + 36} ${midY}, ${(x1 + x2) * 0.5} ${midY} S ${x2 - 36} ${y2}, ${x2} ${y2}`;
    }
  }
  const dx = Math.max(48, Math.abs(x2 - x1) * 0.45);
  return `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`;
}

export function drawSvgEdges(nodeMap) {
  const svg = document.getElementById("bpSvgEdges");
  if (!svg) return;
  svg.style.pointerEvents = "none";
  const edges = state.currentGraph.edges || [];
  const NODE_W = 264;
  const PIN_Y_OFFSET = 84;

  let html = `<defs>
    <marker id="bpArrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
      <path d="M 0 1.5 L 9 5 L 0 8.5 z" fill="#8ab8b8"/>
    </marker>
    <marker id="bpArrowActive" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
      <path d="M 0 1.5 L 9 5 L 0 8.5 z" fill="#7d8a5f"/>
    </marker>
    <marker id="bpArrowDanger" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
      <path d="M 0 1.5 L 9 5 L 0 8.5 z" fill="#d29a86"/>
    </marker>
    ${Object.entries(QUEST_PIN_TYPES).map(([t, spec]) =>
      `<marker id="bpArrow-${t}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M 0 1.5 L 9 5 L 0 8.5 z" fill="${spec.color}"/></marker>`).join("")}
  </defs>`;

  edges.forEach((e) => {
    const src = nodeMap[e.from];
    const dst = nodeMap[e.to];
    if (!src || !dst) return;

    // Parallel typed wires between the same nodes get a small
    // vertical offset per pin type so Event/Condition/Action
    // lines do not paint over each other.
    const pinTypeForOffset = edgePinType(e);
    const yOff = pinTypeForOffset === "event" ? -7
      : pinTypeForOffset === "action" ? 7 : 0;
    const x1 = src.x + NODE_W;
    const y1 = src.y + PIN_Y_OFFSET + yOff;
    const x2 = dst.x;
    const y2 = dst.y + PIN_Y_OFFSET + yOff;
    const path = computeBezierPathBetweenCoords(x1, y1, x2, y2, src, dst);
    const pinType = edgePinType(e);
    const isRecent = state.lastConnectedEdge && state.lastConnectedEdge.from === e.from && state.lastConnectedEdge.to === e.to &&
      (!state.lastConnectedEdge.pin_type || state.lastConnectedEdge.pin_type === pinType);
    // Recent wire stays in its pin-type color (thicker), so the
    // type is never hidden by the "just connected" highlight.
    const strokeColor = QUEST_PIN_TYPES[pinType].color;
    const markerUrl = `url(#bpArrow-${pinType})`;
    const strokeW = isRecent ? "3.2" : "2.2";

    html += `<g class="bp-edge-group" data-from="${escapeHtml(e.from)}" data-to="${escapeHtml(e.to)}" data-pin-type="${pinType}">
      <path class="bp-edge-hit" data-from="${escapeHtml(e.from)}" data-to="${escapeHtml(e.to)}" data-pin-type="${pinType}" d="${path}" stroke="transparent" stroke-width="14" fill="none" style="pointer-events:stroke;cursor:pointer;"><title>${QUEST_PIN_TYPES[pinType].label} wire — click to disconnect: ${escapeHtml(e.from)} -> ${escapeHtml(e.to)}</title></path>
      <path class="bp-edge-line" data-from="${escapeHtml(e.from)}" data-to="${escapeHtml(e.to)}" data-pin-type="${pinType}" d="${path}" stroke="${strokeColor}" stroke-width="${strokeW}" fill="none" marker-end="${markerUrl}" opacity="0.92" style="pointer-events:none;transition:stroke 0.12s, stroke-width 0.12s;"></path>
    </g>`;
  });

  // Render live rubber-band wire while dragging or in 2-click connection mode
  if (state.wireDragState && state.wireDragState.nodeId && nodeMap[state.wireDragState.nodeId]) {
    const srcNode = nodeMap[state.wireDragState.nodeId];
    const hoveredNode = state.wireDragState.hoveredTargetId ? nodeMap[state.wireDragState.hoveredTargetId] : null;
    let x1, y1, x2, y2;
    if (state.wireDragState.dir === "out") {
      x1 = srcNode.x + NODE_W;
      y1 = srcNode.y + PIN_Y_OFFSET;
      x2 = hoveredNode ? hoveredNode.x : state.wireDragState.curX;
      y2 = hoveredNode ? hoveredNode.y + PIN_Y_OFFSET : state.wireDragState.curY;
    } else {
      x1 = hoveredNode ? hoveredNode.x + NODE_W : state.wireDragState.curX;
      y1 = hoveredNode ? hoveredNode.y + PIN_Y_OFFSET : state.wireDragState.curY;
      x2 = srcNode.x;
      y2 = srcNode.y + PIN_Y_OFFSET;
    }
    const livePath = computeBezierPathBetweenCoords(x1, y1, x2, y2, null, null);
    const liveType = state.wireDragState.pinType || "event";
    const hoveredPin = state.wireDragState.hoveredPin;
    const liveBad = hoveredPin && hoveredPin.nid !== state.wireDragState.nodeId &&
      (hoveredPin.dir === state.wireDragState.dir || !pinsCompatible(liveType, hoveredPin.pinType));
    const liveColor = liveBad ? "#d29a86" : QUEST_PIN_TYPES[liveType].color;
    html += `<path id="bpLiveDragWire" d="${livePath}" stroke="${liveColor}" stroke-width="2.8" stroke-dasharray="6,4" fill="none" marker-end="url(#bpArrowActive)" style="pointer-events:none;opacity:0.98;"/>`;
  }

  svg.innerHTML = html;
  svg.querySelectorAll(".bp-edge-hit").forEach((hitEl) => {
    const grp = hitEl.parentElement;
    const visibleLine = grp?.querySelector(".bp-edge-line");
    hitEl.addEventListener("mouseenter", () => {
      if (visibleLine) {
        visibleLine.setAttribute("stroke", "#d29a86");
        visibleLine.setAttribute("stroke-width", "3.2");
        visibleLine.setAttribute("marker-end", "url(#bpArrowDanger)");
      }
    });
    hitEl.addEventListener("mouseleave", () => {
      if (visibleLine) {
        const isRecent =
          state.lastConnectedEdge &&
          state.lastConnectedEdge.from === hitEl.dataset.from &&
          state.lastConnectedEdge.to === hitEl.dataset.to;
        const pinType = hitEl.dataset.pinType || "event";
        visibleLine.setAttribute("stroke", QUEST_PIN_TYPES[pinType]?.color || "#8ab8b8");
        visibleLine.setAttribute("stroke-width", isRecent ? "3.2" : "2.2");
        visibleLine.setAttribute("marker-end", `url(#bpArrow-${pinType})`);
      }
    });
    hitEl.addEventListener("click", (ev) => {
      ev.stopPropagation();
      disconnectBlueprintEdge(hitEl.dataset.from, hitEl.dataset.to, hitEl.dataset.pinType || null);
    });
  });
}

/* =========================================================================
   ANOMALY STUDIO - QUEST NODE KINDS + SYNC (Paket K)
   -------------------------------------------------------------------------
   Condition/Action node kinds (node_kind + condition_expr/action_expr;
   absent node_kind = legacy quest).  Kind nodes are authoring nodes,
   never LTX tasks: syncKindCompiles recomputes every token their wiring
   must compile into neighbouring quest fields (mirror of backend
   desired_kind_compiles) and diffs it against the provenance recorded
   on the kind nodes (`compiled_into`), so connect/disconnect/expression
   edits are order-independent and retract exactly what wiring added.

   Imports the low-level primitives from quest_wire_compile.js (acyclic:
   kinds -> compile, never the reverse).  The thin shell
   frontend/studio_quest_wire.js re-exports this surface.
   ========================================================================= */

import {
  edgePinType, collapseSpaces, removeToken, nodeKind, isKindNode,
} from "./quest_wire_compile.js";

/* ---- Condition/Action node kinds (Paket K) ---- */

const KIND_PINS = {
  quest: ["event_in", "condition_in", "action_in",
          "event_out", "condition_out", "action_out"],
  condition: ["event_in", "event_out", "condition_out"],
  action: ["event_in", "event_out", "action_in", "action_out"],
  dialog: ["event_in", "event_out"],
};


// Pins a node kind exposes, as "type:dir" pairs for wire checks.
function kindAllowsPin(n, pinType, dir) {
  return (KIND_PINS[nodeKind(n)] || []).includes(`${pinType}_${dir}`);
}

const COND_TOKEN =
  /^(?:[+\-][A-Za-z][A-Za-z0-9_]*|[=!][A-Za-z_][A-Za-z0-9_]*\([^(){}%]*\))$/;
const ACTION_TOKEN =
  /^(?:%=[A-Za-z_][A-Za-z0-9_]*\([^(){}%]*\)%|[+\-][A-Za-z][A-Za-z0-9_]*|[A-Za-z_][A-Za-z0-9_]*\([^(){}%]*\))$/;

// Mirror of backend normalize_condition_expr: {ok, canonical|error}.
function normalizeConditionExpr(expr) {
  const text = collapseSpaces(expr);
  if (!text) return { ok: false, error: "condition_expr is empty" };
  if (text.includes("%")) {
    return { ok: false, error: "condition_expr must not contain " +
      "%=...% effects; effects belong on an Action node" };
  }
  if (text.includes("{") || text.includes("}")) {
    const groups = text.match(/\{[^{}]*\}/g) || [];
    const rest = collapseSpaces(text.replace(/\{[^{}]*\}/g, " "));
    if (rest || !groups.length) {
      return { ok: false, error: "condition_expr groups must be " +
        "complete {...} condlist groups with nothing outside" };
    }
    const canonical = [];
    for (const group of groups) {
      const tokens = group.slice(1, -1).split(/\s+/).filter(Boolean);
      if (!tokens.length ||
          !tokens.every((t) => COND_TOKEN.test(t))) {
        return { ok: false, error: `invalid condition token(s) ` +
          `in ${group}; expected +info, -info, =functor(args) ` +
          `or !functor(args)` };
      }
      canonical.push("{" + tokens.join(" ") + "}");
    }
    return { ok: true, canonical: canonical.join(" ") };
  }
  const tokens = text.split(/\s+/);
  if (!tokens.every((t) => COND_TOKEN.test(t))) {
    return { ok: false, error: "invalid condition token(s); " +
      "expected +info, -info, =functor(args) or !functor(args)" };
  }
  return { ok: true, canonical: "{" + tokens.join(" ") + "}" };
}

// Mirror of backend normalize_action_expr.
function normalizeActionExpr(expr) {
  const text = collapseSpaces(expr);
  if (!text) return { ok: false, error: "action_expr is empty" };
  if (text.includes("{") || text.includes("}")) {
    return { ok: false, error: "action_expr must not contain " +
      "{...} condlist groups; gates belong on a Condition node" };
  }
  const canonical = [];
  for (const tok of text.split(/\s+/)) {
    if (!ACTION_TOKEN.test(tok)) {
      return { ok: false, error: `invalid action token ${tok}; ` +
        `expected %=functor(args)%, +info, -info or a bare ` +
        `functor(args) call` };
    }
    canonical.push(/^[A-Za-z_]/.test(tok) ? `%=${tok}%` : tok);
  }
  return { ok: true, canonical: canonical.join(" ") };
}

function conditionGroups(n) {
  const res = normalizeConditionExpr(n && n.condition_expr);
  return res.ok ? (res.canonical.match(/\{[^{}]*\}/g) || []) : [];
}

function actionTokens(n) {
  const res = normalizeActionExpr(n && n.action_expr);
  return res.ok ? res.canonical.split(/\s+/) : [];
}

/* Tokens kind wiring must compile into quest fields; mirror of
 * backend desired_kind_compiles (same rules, same entries:
 * {node_id, field, token, source_ids}). */
function desiredKindCompiles(nodes, edges) {
  const byId = {};
  (nodes || []).forEach((n) => { if (n && n.id) byId[n.id] = n; });
  const kinds = {};
  Object.keys(byId).forEach((id) => { kinds[id] = nodeKind(byId[id]); });
  const eventIn = {}, eventOut = {};
  for (const e of edges || []) {
    if (!e || !byId[e.from] || !byId[e.to] || e.from === e.to) continue;
    if (edgePinType(e) === "event") {
      (eventIn[e.to] = eventIn[e.to] || []).push(e.from);
      (eventOut[e.from] = eventOut[e.from] || []).push(e.to);
    }
  }
  const desired = new Map();
  const want = (nodeId, field, token, sourceId) => {
    if (!token || kinds[nodeId] !== "quest") return;
    const key = `${nodeId}\n${field}\n${token}`;
    if (!desired.has(key)) {
      desired.set(key, { node_id: nodeId, field, token,
                         source_ids: [] });
    }
    const entry = desired.get(key);
    if (!entry.source_ids.includes(sourceId)) {
      entry.source_ids.push(sourceId);
    }
  };
  const kindAncestors = (startIds) => {
    const questPreds = [], chain = [], seen = new Set();
    const stack = [...startIds];
    while (stack.length) {
      const cur = stack.pop();
      if (seen.has(cur) || !byId[cur]) continue;
      seen.add(cur);
      if (kinds[cur] === "quest") {
        if (!questPreds.includes(cur)) questPreds.push(cur);
        continue;
      }
      if (!isKindNode(byId[cur])) continue;
      chain.push(byId[cur]);
      stack.push(...(eventIn[cur] || []));
    }
    return { questPreds, chain };
  };
  for (const nid of Object.keys(byId)) {
    if (kinds[nid] !== "quest") continue;
    const kindPreds = (eventIn[nid] || [])
      .filter((p) => isKindNode(byId[p]));
    if (!kindPreds.length) continue;
    const { questPreds, chain } = kindAncestors(kindPreds);
    for (const pred of [...questPreds].sort()) {
      want(nid, "cond_0", `{+${pred}_done}`, pred);
    }
    for (const knode of chain) {
      if (kinds[knode.id] === "condition") {
        conditionGroups(knode)
          .forEach((g) => want(nid, "cond_0", g, knode.id));
      } else {
        for (const tok of actionTokens(knode)) {
          if (questPreds.length) {
            [...questPreds].sort().forEach(
              (pred) => want(pred, "on_complete", tok, knode.id));
          } else {
            want(nid, "on_init", tok, knode.id);
          }
        }
      }
    }
  }
  for (const nid of Object.keys(byId)) {
    if (!isKindNode(byId[nid])) continue;
    for (const pred of eventIn[nid] || []) {
      if (kinds[pred] === "quest") {
        want(pred, "on_complete", `+${pred}_done`, nid);
      }
    }
    if (kinds[nid] === "action" && !(eventOut[nid] || []).length) {
      const { questPreds } = kindAncestors([nid]);
      for (const pred of [...questPreds].sort()) {
        actionTokens(byId[nid])
          .forEach((tok) => want(pred, "on_complete", tok, nid));
      }
    }
  }
  for (const e of edges || []) {
    if (!e || !byId[e.from] || !byId[e.to]) continue;
    const pinType = edgePinType(e);
    if (pinType === "condition" && kinds[e.from] === "condition" &&
        kinds[e.to] === "quest") {
      conditionGroups(byId[e.from])
        .forEach((g) => want(e.to, "cond_0", g, e.from));
    } else if (pinType === "action" && kinds[e.from] === "quest" &&
               kinds[e.to] === "action") {
      actionTokens(byId[e.to])
        .forEach((tok) => want(e.from, "on_complete", tok, e.to));
    } else if (pinType === "action" && kinds[e.from] === "action" &&
               kinds[e.to] === "quest") {
      actionTokens(byId[e.from])
        .forEach((tok) => want(e.to, "on_init", tok, e.from));
    }
  }
  return [...desired.values()].sort((a, b) =>
    `${a.node_id}\n${a.field}\n${a.token}`
      .localeCompare(`${b.node_id}\n${b.field}\n${b.token}`));
}

function kindTokenPresent(value, token) {
  const text = String(value || "");
  if (token.startsWith("{")) return text.includes(token);
  return text.split(/\s+/).includes(token);
}

/* Reconcile quest fields with desiredKindCompiles. Provenance
 * lives on each kind node (`compiled_into`: [{node_id, field,
 * token, added}]); only tokens sync itself added are ever
 * removed, hand-typed identical tokens survive. Returns
 * {added, removed, desired} token strings for toast/log. */
function syncKindCompiles(nodes, edges) {
  const byId = {};
  (nodes || []).forEach((n) => { if (n && n.id) byId[n.id] = n; });
  const desired = desiredKindCompiles(nodes, edges);
  const keyOf = (r) => `${r.node_id}\n${r.field}\n${r.token}`;
  const desiredKeys = new Set(desired.map(keyOf));
  const prevAdded = new Map();
  for (const n of nodes || []) {
    if (!n || !Array.isArray(n.compiled_into)) continue;
    for (const rec of n.compiled_into) {
      if (rec && rec.added) prevAdded.set(keyOf(rec), rec);
    }
  }
  const removed = [];
  for (const [key, rec] of prevAdded) {
    if (desiredKeys.has(key)) continue;
    const target = byId[rec.node_id];
    if (!target) continue;
    const before = String(target[rec.field] || "");
    let after;
    if (rec.token.startsWith("{")) {
      after = collapseSpaces(before.replace(rec.token, ""));
      if (rec.field === "cond_0" && !after) after = "complete";
    } else {
      after = removeToken(before, rec.token);
    }
    if (after !== before) {
      target[rec.field] = after;
      removed.push(rec.token);
    }
  }
  const added = [];
  const recordsBySource = {};
  for (const want of desired) {
    const target = byId[want.node_id];
    if (!target) continue;
    const before = String(target[want.field] || "");
    let wasAdded = prevAdded.has(keyOf(want));
    if (!kindTokenPresent(before, want.token)) {
      target[want.field] = want.field === "cond_0"
        ? `${want.token} ${before || "complete"}`.trim()
        : collapseSpaces(`${before} ${want.token}`);
      wasAdded = true;
      added.push(want.token);
    }
    for (const sourceId of want.source_ids) {
      (recordsBySource[sourceId] =
        recordsBySource[sourceId] || []).push({
          node_id: want.node_id, field: want.field,
          token: want.token, added: wasAdded,
        });
    }
  }
  // Provenance records live on every source node (the {+a_done}
  // wait token's source is quest a itself); stale records are
  // cleared so a later hand-typed identical token is never
  // removed by an old compile.
  for (const n of nodes || []) {
    if (n && (isKindNode(n) || Array.isArray(n.compiled_into) ||
              recordsBySource[n.id])) {
      n.compiled_into = recordsBySource[n.id] || [];
    }
  }
  return { added, removed, desired };
}

export {
  KIND_PINS, nodeKind, isKindNode, kindAllowsPin,
  normalizeConditionExpr, normalizeActionExpr,
  conditionGroups, actionTokens,
  desiredKindCompiles, syncKindCompiles,
};

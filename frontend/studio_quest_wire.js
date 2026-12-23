/* =========================================================================
   ANOMALY STUDIO - QUEST WIRE COMPILE/RETRACT + PLACED-OBJECT SEARCH
   -------------------------------------------------------------------------
   Paket I. Pure, DOM-free logic shared by the quest blueprint
   (studio_pro_tabs.js) and the 3D editor (studio_v010_alpha.js),
   loadable under Node (module.exports) so it is unit-tested for real
   (tests/quest_wire_node_test.js), not string-matched.

   Wire compile/retract: connecting typed pins writes tokens into
   condlist/on_complete fields (event: +<id>_done / {+<id>_done},
   action: %=give_task(<id>)%, condition: copied {...} groups).
   Disconnect used to remove only the edge and leave those tokens
   behind, so a "disconnected" quest still waited for / granted the
   info-portion.  Retraction is provenance-based: compileWire records
   exactly which tokens it *added* on the edge (`compiled`), and
   retractWires removes only those, only while no remaining wire
   still needs them.  Legacy edges without provenance and tokens the
   author typed by hand (or merged into a bigger {...} group) are
   never touched -- guessing would delete real quest logic.

   Paket K: real Condition/Action node kinds (node_kind +
   condition_expr/action_expr; absent node_kind = legacy quest).
   Kind nodes are authoring nodes, never LTX tasks: syncKindCompiles
   recomputes every token their wiring must compile into neighbouring
   quest fields (mirror of backend desired_kind_compiles) and diffs
   it against the provenance recorded on the kind nodes
   (`compiled_into`), so connect/disconnect/expression edits are
   order-independent and retract exactly what wiring added.
   ========================================================================= */
(function (global) {
  "use strict";

  function edgePinType(e) {
    if (e && (e.pin_type === "event" || e.pin_type === "condition" ||
              e.pin_type === "action")) return e.pin_type;
    if (e && e.label === "give_task") return "action";
    return "event";
  }

  function collapseSpaces(s) {
    return String(s || "").replace(/\s+/g, " ").trim();
  }

  // Remove one whitespace-delimited token (exact match, so
  // "+a_done" never eats "+a_done_extra").
  function removeToken(text, token) {
    const parts = String(text || "").split(/\s+/).filter(Boolean);
    const idx = parts.indexOf(token);
    if (idx < 0) return String(text || "");
    parts.splice(idx, 1);
    return parts.join(" ");
  }

  function nodeById(nodes, id) {
    return (nodes || []).find((n) => n && n.id === id) || null;
  }

  /* Compile a typed wire into node fields. Mutates src/dst exactly
   * like the blueprint always did; returns {ok, compiled} where
   * `compiled` is the provenance record to store on the edge, or
   * {ok:false, error} when there is nothing honest to compile
   * (condition wire from a node without a {...} gate). */
  function compileWire(nodes, fromId, toId, pinType) {
    const src = nodeById(nodes, fromId);
    const dst = nodeById(nodes, toId);
    if ((src && isKindNode(src)) || (dst && isKindNode(dst))) {
      return { ok: false, error: "kind_node_use_sync" };
    }
    const compiled = { pin_type: pinType };
    if (pinType === "event") {
      if (src) {
        const doneToken = `+${fromId}_done`;
        compiled.done_token_added =
          !String(src.on_complete || "").includes(doneToken);
        if (compiled.done_token_added) {
          src.on_complete = collapseSpaces(
            `${src.on_complete || ""} ${doneToken}`);
        }
        src.next_quest_id = toId;
      }
      if (dst) {
        const reqToken = `{+${fromId}_done}`;
        compiled.req_token_added =
          !String(dst.cond_0 || "").includes(`+${fromId}_done`);
        if (compiled.req_token_added) {
          dst.cond_0 = `${reqToken} ${dst.cond_0 || "complete"}`.trim();
        }
        dst.prev_quest_id = fromId;
      }
    } else if (pinType === "action") {
      if (src) {
        const taskId = (dst && dst.task_id) || toId;
        compiled.give_task_id = taskId;
        compiled.give_token_added =
          !String(src.on_complete || "").includes(`give_task(${taskId})`);
        if (compiled.give_token_added) {
          src.on_complete = collapseSpaces(
            `${src.on_complete || ""} %=give_task(${taskId})%`);
        }
        src.next_quest_id = toId;
      }
      if (dst) dst.prev_quest_id = fromId;
    } else if (pinType === "condition") {
      const srcCond = String((src && (src.cond_0 || src.cond)) || "");
      const groups = srcCond.match(/\{[^}]*\}/g) || [];
      if (!groups.length) {
        return { ok: false, error: "no_source_condition" };
      }
      compiled.condition_groups_added = [];
      // All groups this wire depends on (added or already present):
      // a second wire carrying the same group must keep it alive
      // when the first wire is disconnected.
      compiled.condition_groups = groups.slice();
      if (dst) {
        let cond = String(dst.cond_0 || "complete");
        for (const group of groups) {
          if (!cond.includes(group)) {
            cond = `${group} ${cond}`.trim();
            compiled.condition_groups_added.push(group);
          }
        }
        dst.cond_0 = cond;
        dst.prev_quest_id = fromId;
      }
      if (src) src.next_quest_id = toId;
    } else {
      return { ok: false, error: "unknown_pin_type" };
    }
    return { ok: true, compiled };
  }

  /* Retract tokens that removed wires had compiled. `remainingEdges`
   * is the edge list AFTER removal. Returns the list of retracted
   * token strings (for toast/log). Shared tokens survive while any
   * remaining wire still needs them: +<src>_done is per-source (all
   * event out-wires), give_task per (src, task), condition groups
   * per target. */
  function retractWires(nodes, remainingEdges, removedEdges) {
    const remaining = remainingEdges || [];
    const retracted = [];
    // Provenance transfer: a shared token (+<src>_done, give_task,
    // condition group) added by a removed wire but still needed by a
    // remaining wire becomes that wire's responsibility -- otherwise
    // disconnecting the last wire could never retract it, because
    // only the first wire recorded "added".
    for (const e of removedEdges || []) {
      if (!e || !e.compiled) continue;
      const c = e.compiled;
      const pinType = edgePinType(e);
      const adopt = (r, patch) => {
        r.compiled = { ...(r.compiled || { pin_type: pinType }), ...patch };
      };
      if (pinType === "event" && c.done_token_added) {
        const heir = remaining.find(
          (r) => r.from === e.from && edgePinType(r) === "event");
        if (heir) adopt(heir, { done_token_added: true });
      }
      if (pinType === "action" && c.give_token_added) {
        const taskId = c.give_task_id || e.to;
        const heir = remaining.find((r) => {
          if (r.from !== e.from || edgePinType(r) !== "action") return false;
          const rDst = nodeById(nodes, r.to);
          return ((rDst && rDst.task_id) || r.to) === taskId;
        });
        if (heir) adopt(heir, { give_token_added: true,
                                give_task_id: taskId });
      }
      if (pinType === "condition" &&
          Array.isArray(c.condition_groups_added)) {
        for (const group of c.condition_groups_added) {
          const heir = remaining.find((r) =>
            r.to === e.to && edgePinType(r) === "condition" &&
            r.compiled &&
            ((r.compiled.condition_groups || []).includes(group) ||
             (r.compiled.condition_groups_added || []).includes(group)));
          if (heir) {
            adopt(heir, {
              condition_groups_added: Array.from(new Set([
                ...(heir.compiled.condition_groups_added || []), group])),
            });
          }
        }
      }
    }
    for (const e of removedEdges || []) {
      if (!e) continue;
      const src = nodeById(nodes, e.from);
      const dst = nodeById(nodes, e.to);
      const pinType = edgePinType(e);
      const c = e.compiled;
      if (c && pinType === "event") {
        if (c.done_token_added && src &&
            !remaining.some((r) => r.from === e.from &&
                                   edgePinType(r) === "event")) {
          const before = src.on_complete || "";
          src.on_complete = removeToken(before, `+${e.from}_done`);
          if (src.on_complete !== before) {
            retracted.push(`+${e.from}_done`);
          }
        }
        if (c.req_token_added && dst &&
            !remaining.some((r) => r.from === e.from && r.to === e.to &&
                                   edgePinType(r) === "event")) {
          const before = dst.cond_0 || "";
          const after = collapseSpaces(
            before.replace(`{+${e.from}_done}`, ""));
          if (after !== before) {
            dst.cond_0 = after || "complete";
            retracted.push(`{+${e.from}_done}`);
          }
        }
      } else if (c && pinType === "action" && c.give_token_added && src) {
        const taskId = c.give_task_id || e.to;
        const stillNeeded = remaining.some((r) => {
          if (r.from !== e.from || edgePinType(r) !== "action") return false;
          const rDst = nodeById(nodes, r.to);
          return ((rDst && rDst.task_id) || r.to) === taskId;
        });
        if (!stillNeeded) {
          const before = src.on_complete || "";
          src.on_complete = removeToken(
            before, `%=give_task(${taskId})%`);
          if (src.on_complete !== before) {
            retracted.push(`give_task(${taskId})`);
          }
        }
      } else if (c && pinType === "condition" && dst &&
                 Array.isArray(c.condition_groups_added)) {
        for (const group of c.condition_groups_added) {
          const stillUsed = remaining.some((r) =>
            r.to === e.to && edgePinType(r) === "condition" &&
            r.compiled &&
            ((r.compiled.condition_groups || []).includes(group) ||
             (r.compiled.condition_groups_added || []).includes(group)));
          if (stillUsed) continue;
          const before = dst.cond_0 || "";
          const after = collapseSpaces(before.replace(group, ""));
          if (after !== before) {
            dst.cond_0 = after || "complete";
            retracted.push(group);
          }
        }
      }
      // next/prev pointers only while no wire between the pair remains.
      const pairRemains = remaining.some(
        (r) => r.from === e.from && r.to === e.to);
      if (!pairRemains) {
        if (src && src.next_quest_id === e.to) delete src.next_quest_id;
        if (dst && dst.prev_quest_id === e.from) delete dst.prev_quest_id;
      }
    }
    return retracted;
  }

  /* ---- Condition/Action node kinds (Paket K) ---- */

  const KIND_PINS = {
    quest: ["event_in", "condition_in", "action_in",
            "event_out", "condition_out", "action_out"],
    condition: ["event_in", "event_out", "condition_out"],
    action: ["event_in", "event_out", "action_in", "action_out"],
    dialog: ["event_in", "event_out"],
  };

  function nodeKind(n) {
    const raw = String((n && n.node_kind) || "").trim();
    if (raw) return raw;
    if (String((n && n.id) || "").startsWith("phr_")) return "dialog";
    return "quest";
  }

  function isKindNode(n) {
    const k = nodeKind(n);
    return k === "condition" || k === "action";
  }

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

  /* ---- Placed-object search / groups (3D editor, Paket I) ---- */

  function placedObjectHaystack(o) {
    return [o && o.name, o && o.id, o && o.section, o && o.category,
            o && o.group, o && o.mesh, o && o.story_id, o && o.level]
      .map((v) => String(v || "").toLowerCase()).join(" ");
  }

  // Multi-token AND search over name/id/section/type(category)/
  // group/mesh/story_id/level; groupFilter "" = all groups,
  // "__ungrouped__" = objects without a group.
  // Paket N / M3.2 outliner: Ctrl/Cmd+click toggles; Shift+click
  // selects a contiguous range in the visible list (anchor = last
  // plain click). Returns { ids, primary, anchor }.
  function placedListSelectionClick(opts) {
    const visibleIds = (opts && opts.visibleIds || [])
      .map((id) => String(id)).filter(Boolean);
    const currentIds = (opts && opts.currentIds || [])
      .map((id) => String(id)).filter(Boolean);
    const clickedId = String((opts && opts.clickedId) || "");
    if (!clickedId) {
      return { ids: [], primary: null, anchor: opts && opts.anchorId || null };
    }
    const shiftKey = Boolean(opts && opts.shiftKey);
    const ctrlOrMeta = Boolean(opts && opts.ctrlOrMeta);
    let anchor = opts && opts.anchorId != null
      ? String(opts.anchorId) : null;
    let ids = currentIds.slice();

    const rangeSelect = () => {
      const a = anchor && visibleIds.includes(anchor) ? anchor : clickedId;
      const i0 = visibleIds.indexOf(a);
      const i1 = visibleIds.indexOf(clickedId);
      if (i0 < 0 || i1 < 0) return [clickedId];
      const lo = Math.min(i0, i1);
      const hi = Math.max(i0, i1);
      return visibleIds.slice(lo, hi + 1);
    };

    if (shiftKey) {
      const range = rangeSelect();
      ids = ctrlOrMeta
        ? [...new Set([...ids, ...range])]
        : range.slice();
    } else if (ctrlOrMeta) {
      if (ids.includes(clickedId)) {
        ids = ids.filter((id) => id !== clickedId);
      } else {
        ids.push(clickedId);
      }
      anchor = clickedId;
    } else {
      ids = [clickedId];
      anchor = clickedId;
    }

    const added = ids.filter((id) => !currentIds.includes(id));
    const primary = added.length
      ? added[added.length - 1]
      : (ids.includes(clickedId) ? clickedId : (ids[0] || null));
    return { ids, primary, anchor };
  }

  function filterPlacedObjects(objects, query, groupFilter) {
    const tokens = String(query || "").toLowerCase()
      .split(/\s+/).filter(Boolean);
    return (objects || []).filter((o) => {
      if (!o) return false;
      if (groupFilter === "__ungrouped__" && o.group) return false;
      if (groupFilter && groupFilter !== "__ungrouped__" &&
          (o.group || "") !== groupFilter) return false;
      if (!tokens.length) return true;
      const hay = placedObjectHaystack(o);
      return tokens.every((t) => hay.includes(t));
    });
  }

  function placedGroups(objects) {
    const counts = {};
    for (const o of objects || []) {
      const g = (o && o.group) || "";
      counts[g] = (counts[g] || 0) + 1;
    }
    return Object.keys(counts).sort()
      .map((name) => ({ name, count: counts[name] }));
  }

  /* Paket N: persisted editor group state
   * {level: {group: {visible, locked}}} (only non-default entries
   * are stored).  Editor-only: hidden/locked objects still export;
   * locked is enforced by the backend placement ops. */
  function placedGroupEntry(groupState, level, group) {
    const groups = groupState && typeof groupState === "object"
      ? groupState[level || ""] : null;
    const entry = groups && typeof groups === "object"
      ? groups[group || ""] : null;
    if (!entry || typeof entry !== "object") {
      return { visible: true, locked: false };
    }
    return {
      visible: entry.visible !== false,
      locked: entry.locked === true,
    };
  }

  function isPlacedObjectHidden(obj, groupState) {
    if (!obj) return false;
    // Paket AH: per-object hide (obj.hidden === true) on top of
    // the group hide.  Both are editor-only; the object stays
    // in the list and in exports.
    if (obj.hidden === true) return true;
    return !placedGroupEntry(
      groupState, obj.level || "", obj.group || "").visible;
  }

  function isPlacedObjectLocked(obj, groupState) {
    if (!obj) return false;
    return placedGroupEntry(
      groupState, obj.level || "", obj.group || "").locked;
  }

  // Objects shown in the 3D viewport: hidden groups and
  // per-object-hidden objects are excluded (they stay in the
  // list and in exports).
  function placedObjectsShownIn3D(objects, groupState) {
    return (objects || []).filter(
      (o) => o && !isPlacedObjectHidden(o, groupState));
  }

  // Quest nodes bound to any of the given reference ids (placed
  // object id, spawn name, story id) -- for the 3D inspector panel.
  function boundQuestNodes(nodes, refIds) {
    const refs = new Set((refIds || []).filter(Boolean).map(String));
    return (nodes || []).filter((n) => n && (
      (n.bound_object_id && refs.has(String(n.bound_object_id))) ||
      (n.bound_ref && n.bound_ref.id &&
       refs.has(String(n.bound_ref.id)))));
  }

  const api = {
    edgePinType, compileWire, retractWires,
    nodeKind, isKindNode, kindAllowsPin, KIND_PINS,
    normalizeConditionExpr, normalizeActionExpr,
    conditionGroups, actionTokens,
    desiredKindCompiles, syncKindCompiles,
    placedListSelectionClick,
    filterPlacedObjects, placedGroups, boundQuestNodes,
    placedGroupEntry, isPlacedObjectHidden, isPlacedObjectLocked,
    placedObjectsShownIn3D,
    removeToken, collapseSpaces,
  };
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  if (global) global.StudioQuestWire = api;
})(typeof window !== "undefined" ? window : null);

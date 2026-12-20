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

  /* ---- Placed-object search / groups (3D editor, Paket I) ---- */

  function placedObjectHaystack(o) {
    return [o && o.name, o && o.id, o && o.section, o && o.category,
            o && o.group, o && o.mesh, o && o.story_id, o && o.level]
      .map((v) => String(v || "").toLowerCase()).join(" ");
  }

  // Multi-token AND search over name/id/section/type(category)/
  // group/mesh/story_id/level; groupFilter "" = all groups,
  // "__ungrouped__" = objects without a group.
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
    filterPlacedObjects, placedGroups, boundQuestNodes,
    removeToken, collapseSpaces,
  };
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  if (global) global.StudioQuestWire = api;
})(typeof window !== "undefined" ? window : null);

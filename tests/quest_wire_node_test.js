/* Node logic tests for frontend/studio_quest_wire.js (Paket I):
 * wire compile provenance + disconnect token retraction, placed
 * object search/groups, bound-quest lookup.
 * Run by tests/test_paket_i_editor_sim.py; also runnable directly:
 *   node tests/quest_wire_node_test.js
 * Exits non-zero on the first failed assertion. */
"use strict";
const assert = require("assert");
const wire = require("../frontend/studio_quest_wire.js");

let passed = 0;
function check(name, fn) {
  fn();
  passed += 1;
  console.log(`ok - ${name}`);
}

function nodes(...defs) {
  return defs.map((d) => ({ cond_0: "complete", on_complete: "", ...d }));
}

check("event wire compiles tokens and records provenance", () => {
  const ns = nodes({ id: "a" }, { id: "b" });
  const res = wire.compileWire(ns, "a", "b", "event");
  assert.strictEqual(res.ok, true);
  assert.strictEqual(ns[0].on_complete, "+a_done");
  assert.strictEqual(ns[1].cond_0, "{+a_done} complete");
  assert.deepStrictEqual(
    [res.compiled.done_token_added, res.compiled.req_token_added],
    [true, true]);
});

check("disconnect retracts event tokens, condlist falls back to complete", () => {
  const ns = nodes({ id: "a", on_complete: "%=reward_random_money(1:2)%" },
                   { id: "b" });
  const { compiled } = wire.compileWire(ns, "a", "b", "event");
  const edge = { from: "a", to: "b", pin_type: "event", compiled };
  const retracted = wire.retractWires(ns, [], [edge]);
  assert.deepStrictEqual(retracted.sort(), ["+a_done", "{+a_done}"]);
  assert.strictEqual(ns[0].on_complete, "%=reward_random_money(1:2)%");
  assert.strictEqual(ns[1].cond_0, "complete");
  assert.strictEqual(ns[0].next_quest_id, undefined);
  assert.strictEqual(ns[1].prev_quest_id, undefined);
});

check("shared +done token survives while another event wire remains", () => {
  const ns = nodes({ id: "a" }, { id: "b" }, { id: "c" });
  const e1 = { from: "a", to: "b", pin_type: "event",
               compiled: wire.compileWire(ns, "a", "b", "event").compiled };
  const e2 = { from: "a", to: "c", pin_type: "event",
               compiled: wire.compileWire(ns, "a", "c", "event").compiled };
  assert.strictEqual(e2.compiled.done_token_added, false);
  wire.retractWires(ns, [e2], [e1]);
  assert.strictEqual(ns[0].on_complete, "+a_done"); // still needed by a->c
  assert.strictEqual(ns[1].cond_0, "complete");     // b's gate retracted
  assert.strictEqual(ns[2].cond_0, "{+a_done} complete");
  wire.retractWires(ns, [], [e2]);
  assert.strictEqual(ns[0].on_complete, "");
});

check("hand-typed tokens are never retracted", () => {
  const ns = nodes({ id: "a", on_complete: "+a_done" },
                   { id: "b", cond_0: "{+a_done} complete" });
  const { compiled } = wire.compileWire(ns, "a", "b", "event");
  assert.deepStrictEqual(
    [compiled.done_token_added, compiled.req_token_added], [false, false]);
  const retracted = wire.retractWires(
    ns, [], [{ from: "a", to: "b", pin_type: "event", compiled }]);
  assert.deepStrictEqual(retracted, []);
  assert.strictEqual(ns[0].on_complete, "+a_done");
  assert.strictEqual(ns[1].cond_0, "{+a_done} complete");
});

check("legacy edge without provenance leaves tokens untouched", () => {
  const ns = nodes({ id: "a", on_complete: "+a_done" },
                   { id: "b", cond_0: "{+a_done} complete" });
  const retracted = wire.retractWires(
    ns, [], [{ from: "a", to: "b", pin_type: "event" }]);
  assert.deepStrictEqual(retracted, []);
  assert.strictEqual(ns[0].on_complete, "+a_done");
  assert.strictEqual(ns[1].cond_0, "{+a_done} complete");
});

check("merged condlist group is not torn apart", () => {
  const ns = nodes({ id: "a" }, { id: "b" });
  const { compiled } = wire.compileWire(ns, "a", "b", "event");
  ns[1].cond_0 = "{+a_done =actor_has_item(case)} complete"; // author merged
  wire.retractWires(ns, [], [{ from: "a", to: "b", pin_type: "event", compiled }]);
  assert.strictEqual(ns[1].cond_0, "{+a_done =actor_has_item(case)} complete");
});

check("action wire give_task compiles and retracts", () => {
  const ns = nodes({ id: "a" }, { id: "b", task_id: "task_b" });
  const { compiled } = wire.compileWire(ns, "a", "b", "action");
  assert.strictEqual(ns[0].on_complete, "%=give_task(task_b)%");
  assert.strictEqual(compiled.give_token_added, true);
  const retracted = wire.retractWires(
    ns, [], [{ from: "a", to: "b", pin_type: "action", compiled }]);
  assert.deepStrictEqual(retracted, ["give_task(task_b)"]);
  assert.strictEqual(ns[0].on_complete, "");
});

check("manual combined give_task block is left alone", () => {
  const ns = nodes({ id: "a", on_complete: "%=give_task(b) =reward_stash(true)%" },
                   { id: "b" });
  const { compiled } = wire.compileWire(ns, "a", "b", "action");
  assert.strictEqual(compiled.give_token_added, false);
  wire.retractWires(ns, [], [{ from: "a", to: "b", pin_type: "action", compiled }]);
  assert.strictEqual(ns[0].on_complete, "%=give_task(b) =reward_stash(true)%");
});

check("condition wire copies gate, shared group survives first disconnect", () => {
  const ns = nodes(
    { id: "a", cond_0: "{=actor_has_item(case)} complete" },
    { id: "b", cond_0: "{=actor_has_item(case)} complete" },
    { id: "c" });
  const e1 = { from: "a", to: "c", pin_type: "condition",
               compiled: wire.compileWire(ns, "a", "c", "condition").compiled };
  const e2 = { from: "b", to: "c", pin_type: "condition",
               compiled: wire.compileWire(ns, "b", "c", "condition").compiled };
  assert.strictEqual(ns[2].cond_0, "{=actor_has_item(case)} complete");
  assert.deepStrictEqual(e2.compiled.condition_groups_added, []);
  wire.retractWires(ns, [e2], [e1]);
  assert.strictEqual(ns[2].cond_0, "{=actor_has_item(case)} complete");
  // Provenance transferred to e2, so disconnecting the last wire
  // retracts the group the wiring originally added.
  const retracted = wire.retractWires(ns, [], [e2]);
  assert.deepStrictEqual(retracted, ["{=actor_has_item(case)}"]);
  assert.strictEqual(ns[2].cond_0, "complete");
});

check("condition wire without source gate refuses to compile", () => {
  const ns = nodes({ id: "a" }, { id: "b" });
  const res = wire.compileWire(ns, "a", "b", "condition");
  assert.strictEqual(res.ok, false);
  assert.strictEqual(ns[1].cond_0, "complete");
});

check("placed search: multi-token over name/section/type/group", () => {
  const objs = [
    { id: "o1", name: "prom_trader", section: "sim_default_stalker_0",
      category: "npc", group: "Promzone Base", level: "promzona" },
    { id: "o2", name: "prom_box", section: "quest_case_01",
      category: "item", group: "Promzone Base", level: "promzona" },
    { id: "o3", name: "esc_wolf", section: "sim_default_stalker_0",
      category: "npc", group: "", level: "l01_escape" },
  ];
  assert.deepStrictEqual(
    wire.filterPlacedObjects(objs, "prom npc", "").map((o) => o.id), ["o1"]);
  assert.deepStrictEqual(
    wire.filterPlacedObjects(objs, "quest_case", "").map((o) => o.id), ["o2"]);
  assert.deepStrictEqual(
    wire.filterPlacedObjects(objs, "", "Promzone Base").map((o) => o.id),
    ["o1", "o2"]);
  assert.deepStrictEqual(
    wire.filterPlacedObjects(objs, "", "__ungrouped__").map((o) => o.id),
    ["o3"]);
  assert.deepStrictEqual(wire.placedGroups(objs),
    [{ name: "", count: 1 }, { name: "Promzone Base", count: 2 }]);
});

check("group state: hidden/locked per level+group, defaults visible", () => {
  const state = {
    promzona: { "Promzone Base": { visible: false, locked: true } },
    l01_escape: { "": { visible: false, locked: false } },
  };
  const base = { id: "o1", level: "promzona", group: "Promzone Base" };
  const sameNameOtherLevel = { id: "o2", level: "l01_escape",
    group: "Promzone Base" };
  const ungrouped = { id: "o3", level: "l01_escape", group: "" };
  assert.deepStrictEqual(
    wire.placedGroupEntry(state, "promzona", "Promzone Base"),
    { visible: false, locked: true });
  assert.deepStrictEqual(
    wire.placedGroupEntry(state, "l01_escape", "Promzone Base"),
    { visible: true, locked: false });
  assert.deepStrictEqual(wire.placedGroupEntry(null, "x", "y"),
    { visible: true, locked: false });
  assert.strictEqual(wire.isPlacedObjectHidden(base, state), true);
  assert.strictEqual(wire.isPlacedObjectLocked(base, state), true);
  assert.strictEqual(
    wire.isPlacedObjectHidden(sameNameOtherLevel, state), false);
  assert.strictEqual(wire.isPlacedObjectHidden(ungrouped, state), true);
  assert.deepStrictEqual(
    wire.placedObjectsShownIn3D(
      [base, sameNameOtherLevel, ungrouped, null], state)
      .map((o) => o.id),
    ["o2"]);
});

check("bound quest lookup by placed id and spawn name", () => {
  const ns = [
    { id: "q1", bound_object_id: "o1" },
    { id: "q2", bound_object_id: "esc_wolf", bound_ref: { id: "esc_wolf" } },
    { id: "q3" },
  ];
  assert.deepStrictEqual(
    wire.boundQuestNodes(ns, ["o1", "prom_trader"]).map((n) => n.id), ["q1"]);
  assert.deepStrictEqual(
    wire.boundQuestNodes(ns, ["esc_wolf"]).map((n) => n.id), ["q2"]);
  assert.deepStrictEqual(wire.boundQuestNodes(ns, ["nope"]), []);
});

/* ---- Paket K: Condition/Action node kinds ---- */

function kindNodes() {
  return [
    { id: "a", cond_0: "complete", on_complete: "", on_init: "" },
    { id: "c", node_kind: "condition",
      condition_expr: "{=actor_has_item(medkit)}", compiled_into: [] },
    { id: "x", node_kind: "action",
      action_expr: "%=give_task(b)% +gate_open", compiled_into: [] },
    { id: "b", cond_0: "complete", on_complete: "", on_init: "" },
  ];
}
const ev = (from, to) => ({ from, to, pin_type: "event",
  from_pin: "event_out", to_pin: "event_in" });

check("kind pins per node kind, legacy quest keeps all six", () => {
  assert.deepStrictEqual(wire.KIND_PINS.condition,
    ["event_in", "event_out", "condition_out"]);
  assert.deepStrictEqual(wire.KIND_PINS.action,
    ["event_in", "event_out", "action_in", "action_out"]);
  assert.strictEqual(wire.KIND_PINS.quest.length, 6);
  assert.strictEqual(wire.nodeKind({ id: "q" }), "quest");
  assert.strictEqual(wire.nodeKind({ id: "phr_1" }), "dialog");
  assert.strictEqual(wire.kindAllowsPin(
    { node_kind: "condition" }, "action", "out"), false);
  assert.strictEqual(wire.kindAllowsPin(
    { node_kind: "action" }, "action", "in"), true);
});

check("expression normalization mirrors backend grammar", () => {
  assert.strictEqual(
    wire.normalizeConditionExpr("=actor_has_item(medkit) +gate").canonical,
    "{=actor_has_item(medkit) +gate}");
  assert.strictEqual(wire.normalizeConditionExpr("medkit").ok, false);
  assert.strictEqual(
    wire.normalizeConditionExpr("%=give_task(b)%").ok, false);
  assert.strictEqual(
    wire.normalizeActionExpr("give_task(b) +gate_open").canonical,
    "%=give_task(b)% +gate_open");
  assert.strictEqual(wire.normalizeActionExpr("{+gate}").ok, false);
  assert.strictEqual(wire.normalizeActionExpr("").ok, false);
});

check("event chain quest->condition->action->quest compiles through", () => {
  const ns = kindNodes();
  const es = [ev("a", "c"), ev("c", "x"), ev("x", "b")];
  const res = wire.syncKindCompiles(ns, es);
  assert.strictEqual(ns[0].on_complete,
    "%=give_task(b)% +a_done +gate_open");
  assert.ok(ns[3].cond_0.includes("{+a_done}"));
  assert.ok(ns[3].cond_0.includes("{=actor_has_item(medkit)}"));
  assert.strictEqual(ns[3].on_init, "");
  // No fake +<kind>_done tokens anywhere.
  assert.ok(!JSON.stringify(ns).includes("c_done"));
  assert.ok(!JSON.stringify(ns).includes("x_done"));
  assert.strictEqual(res.desired.length, 5);
  // Idempotent: second sync adds/removes nothing.
  const again = wire.syncKindCompiles(ns, es);
  assert.deepStrictEqual([again.added, again.removed], [[], []]);
});

check("disconnect retracts kind tokens, terminal action stays on quest", () => {
  const ns = kindNodes();
  const es = [ev("a", "c"), ev("c", "x"), ev("x", "b")];
  wire.syncKindCompiles(ns, es);
  const res = wire.syncKindCompiles(ns, es.slice(0, 2));
  assert.deepStrictEqual(res.removed.sort(),
    ["{+a_done}", "{=actor_has_item(medkit)}"]);
  assert.strictEqual(ns[3].cond_0, "complete");
  // x is now terminal: its effects still compile into a.
  assert.strictEqual(ns[0].on_complete,
    "%=give_task(b)% +a_done +gate_open");
  const res2 = wire.syncKindCompiles(ns, []);
  assert.strictEqual(ns[0].on_complete, "");
  assert.deepStrictEqual(ns[1].compiled_into, []);
  assert.ok(res2.removed.includes("+a_done"));
});

check("provider wires: condition_out, action_in, action_out", () => {
  const ns = kindNodes();
  const es = [
    { from: "c", to: "b", pin_type: "condition",
      from_pin: "condition_out", to_pin: "condition_in" },
    { from: "a", to: "x", pin_type: "action",
      from_pin: "action_out", to_pin: "action_in" },
  ];
  wire.syncKindCompiles(ns, es);
  assert.ok(ns[3].cond_0.includes("{=actor_has_item(medkit)}"));
  assert.strictEqual(ns[0].on_complete, "%=give_task(b)% +gate_open");
  // Action OUT into a quest compiles into on_init instead.
  const ns2 = kindNodes();
  wire.syncKindCompiles(ns2, [
    { from: "x", to: "b", pin_type: "action",
      from_pin: "action_out", to_pin: "action_in" }]);
  assert.strictEqual(ns2[3].on_init, "%=give_task(b)% +gate_open");
  assert.strictEqual(ns2[3].cond_0, "complete");
});

check("hand-typed identical token survives disconnect", () => {
  const ns = kindNodes();
  ns[3].cond_0 = "{=actor_has_item(medkit)} complete";
  const es = [{ from: "c", to: "b", pin_type: "condition",
                from_pin: "condition_out", to_pin: "condition_in" }];
  wire.syncKindCompiles(ns, es);
  const res = wire.syncKindCompiles(ns, []);
  assert.deepStrictEqual(res.removed, []);
  assert.strictEqual(ns[3].cond_0, "{=actor_has_item(medkit)} complete");
});

check("expression edit resyncs compiled tokens", () => {
  const ns = kindNodes();
  const es = [ev("a", "c"), ev("c", "b")];
  wire.syncKindCompiles(ns, es);
  assert.ok(ns[3].cond_0.includes("{=actor_has_item(medkit)}"));
  ns[1].condition_expr = "{+gate_open}";
  const res = wire.syncKindCompiles(ns, es);
  assert.ok(res.removed.includes("{=actor_has_item(medkit)}"));
  assert.ok(ns[3].cond_0.includes("{+gate_open}"));
  assert.ok(!ns[3].cond_0.includes("medkit"));
});

check("placed list: plain click replaces selection", () => {
  const vis = ["a", "b", "c"];
  const r = wire.placedListSelectionClick({
    visibleIds: vis,
    currentIds: ["b", "c"],
    clickedId: "a",
    anchorId: "c",
    shiftKey: false,
    ctrlOrMeta: false,
  });
  assert.deepStrictEqual(r.ids, ["a"]);
  assert.strictEqual(r.primary, "a");
  assert.strictEqual(r.anchor, "a");
});

check("placed list: ctrl+click toggles without clearing others", () => {
  const vis = ["a", "b", "c"];
  let r = wire.placedListSelectionClick({
    visibleIds: vis,
    currentIds: ["a"],
    clickedId: "c",
    anchorId: "a",
    shiftKey: false,
    ctrlOrMeta: true,
  });
  assert.deepStrictEqual(r.ids, ["a", "c"]);
  assert.strictEqual(r.primary, "c");
  r = wire.placedListSelectionClick({
    visibleIds: vis,
    currentIds: ["a", "c"],
    clickedId: "a",
    anchorId: "c",
    shiftKey: false,
    ctrlOrMeta: true,
  });
  assert.deepStrictEqual(r.ids, ["c"]);
  assert.strictEqual(r.primary, "c");
});

check("placed list: shift+click range from anchor", () => {
  const vis = ["a", "b", "c", "d"];
  const r = wire.placedListSelectionClick({
    visibleIds: vis,
    currentIds: ["a"],
    clickedId: "c",
    anchorId: "a",
    shiftKey: true,
    ctrlOrMeta: false,
  });
  assert.deepStrictEqual(r.ids, ["a", "b", "c"]);
  assert.strictEqual(r.primary, "c");
});

check("compileWire refuses kind nodes (sync owns them)", () => {
  const ns = kindNodes();
  assert.strictEqual(wire.compileWire(ns, "a", "c", "event").ok, false);
  assert.strictEqual(wire.compileWire(ns, "c", "b", "event").error,
    "kind_node_use_sync");
});

console.log(`quest_wire_node_test: ${passed} checks passed`);

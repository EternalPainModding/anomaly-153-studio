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

console.log(`quest_wire_node_test: ${passed} checks passed`);

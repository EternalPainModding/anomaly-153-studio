/* Node logic tests for frontend/modules/eden_editor.js (M2.3 slice 27).
 *
 * The Zone 3D Director runs for real under Node with a fake DOM, a THREE
 * stub (queued raycast hits) and an injected fetch: placement/linking,
 * dragging, inspector apply/delete, per-level sync, save and the disabled
 * "no AI node" path.
 *   `node tests/m23_eden_editor_node_test.js`
 * Exits non-zero on any failed assertion.
 */
"use strict";
const assert = require("assert");
const { createStudioEdenEditor } = require("../frontend/modules/eden_editor.js");
const { makeHarness } = require("./m23_dom_fakes.js");

const tests = [];
let passed = 0;
function ok(name, fn) { tests.push([name, fn]); }

const escapeHtml = (v) => String(v == null ? "" : v)
  .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
  .replace(/"/g, "&quot;").replace(/'/g, "&#39;");

const flush = () => new Promise((r) => setTimeout(r, 0));

function setup(opts = {}) {
  const { doc, win } = makeHarness();
  const tabMap = doc.createElement("div");
  tabMap.id = "tab-map";
  doc.body.appendChild(tabMap);
  const toolbar = doc.createElement("div");
  toolbar.className = "viewport-toolbar";
  tabMap.appendChild(toolbar);

  const vp = doc.createElement("div");
  vp.id = "mapCanvas";
  vp._rect = { left: 10, top: 20, width: 800, height: 600 };
  doc.body.appendChild(vp);

  const insp = doc.createElement("div");
  insp.id = "spawnInspector";
  doc.body.appendChild(insp);

  const scene = {
    children: [],
    add(obj) { this.children.push(obj); return this; },
    remove(obj) { this.children = this.children.filter((c) => c !== obj); return this; },
  };
  win.mapScene = scene;
  win.mapCamera = { aspect: 1, updateProjectionMatrix() {}, position: { set() {} } };
  win.mapControls = { enabled: true, update() {} };

  const fetches = [];
  const toasts = [];
  let nearest = { level_vertex_id: 42, game_vertex_id: 77 };
  let edenResponse = { entities: [], links: [] };
  let failNearest = false;
  let failEden = false;

  const fetchJson = async (url, init) => {
    fetches.push({ url, init });
    if (failNearest && url.includes("/api/nearest_ai_node/")) throw new Error("no AI node");
    if (url.includes("/api/eden/") && url.includes("/save")) {
      if (failEden) throw new Error("save failed");
      let count = 0;
      let links = 0;
      try {
        const body = JSON.parse(init.body || "{}");
        count = (body.entities || []).length;
        links = (body.links || []).length;
      } catch (_) { /* keep zeros */ }
      return { entities_count: count, links_count: links };
    }
    if (url.includes("/api/eden/")) {
      if (failEden) throw new Error("load failed");
      return edenResponse;
    }
    if (url.includes("/api/nearest_ai_node/")) return nearest;
    return {};
  };

  const eden = createStudioEdenEditor({
    window: win,
    document: doc,
    getLevel: () => "l01_escape",
    getScene: () => win.mapScene,
    getCamera: () => win.mapCamera,
    getControls: () => win.mapControls,
    fetchJson,
    toast: (msg, isWarn) => toasts.push({ msg, isWarn }),
    escapeHtml,
  });
  eden.inject();

  function click(id) {
    const el = doc.getElementById(id);
    assert.ok(el, "missing element #" + id);
    el.click();
    return el;
  }

  async function clickVp(clientX, clientY) {
    vp.dispatchEvent({
      type: "click", button: 0, clientX, clientY,
    });
    await flush();
  }

  function pointerDown(clientX, clientY) {
    vp.dispatchEvent({ type: "pointerdown", button: 0, clientX, clientY });
  }

  function pointerMove(clientX, clientY) {
    win.dispatchEvent({ type: "pointermove", clientX, clientY });
  }

  function pointerUp() {
    win.dispatchEvent({ type: "pointerup" });
  }

  function hitEden(id) {
    win.THREE.raycastQueue.push([{ object: { userData: { edenId: id } } }]);
  }

  function hitPoint(x, y, z) {
    win.THREE.raycastQueue.push([{ point: { x, y, z } }]);
  }

  return {
    doc, win, vp, toolbar, insp, scene, eden, fetches, toasts,
    setNearest(v) { nearest = v; },
    setEdenResponse(v) { edenResponse = v; },
    setFailNearest(v) { failNearest = v; },
    setFailEden(v) { failEden = v; },
    click, clickVp, pointerDown, pointerMove, pointerUp, hitEden, hitPoint,
    get campaign() { return eden.getCampaign(); },
    get group() { return win.edenGroup3D; },
  };
}

ok("inject adds the toggle + hidden drawer and is idempotent", () => {
  const h = setup();
  assert.ok(h.doc.getElementById("btnToggleDirector"));
  assert.ok(h.doc.getElementById("edenToolbarBar"));
  assert.strictEqual(h.doc.getElementById("edenToolbarBar").style.display, "none");
  assert.strictEqual(h.doc.getElementById("edenCountBadge").textContent, "0");
  const toggle = h.doc.getElementById("btnToggleDirector");
  const bar = h.doc.getElementById("edenToolbarBar");
  toggle.click();
  assert.strictEqual(bar.style.display, "block");
  toggle.click();
  assert.strictEqual(bar.style.display, "none");
  // second inject does not duplicate
  h.eden.inject();
  assert.strictEqual(h.doc.querySelectorAll("#btnToggleDirector").length, 1);
  assert.strictEqual(h.doc.querySelectorAll("#edenToolbarBar").length, 1);
});

ok("mode buttons set/clear the placement mode and link reset", () => {
  const h = setup();
  h.click("btnEdenWaypoint");
  assert.strictEqual(h.eden.getMode(), "waypoint");
  assert.strictEqual(h.doc.getElementById("btnEdenWaypoint").classList.contains("primary"), true);
  h.click("btnEdenLink");
  assert.strictEqual(h.eden.getMode(), "link");
  assert.strictEqual(h.doc.getElementById("btnEdenWaypoint").classList.contains("primary"), false);
  h.click("btnEdenLink"); // same button again clears
  assert.strictEqual(h.eden.getMode(), "");
});

ok("placing a waypoint queries the AI node, builds the beacon and auto-links", async () => {
  const h = setup();
  h.click("btnEdenWaypoint");
  h.hitPoint(10.5, 20.25, 30.75);
  await h.clickVp(100, 100);

  const e = h.campaign.entities[0];
  assert.ok(e, "entity created");
  assert.strictEqual(e.id, "waypoint_1");
  assert.strictEqual(e.type, "waypoint");
  assert.deepStrictEqual(e.pos, [10.5, 20.25, 30.75]);
  assert.strictEqual(e.lvid, 42);
  assert.strictEqual(e.gvid, 77);
  assert.strictEqual(e.radius, 2.5);
  assert.strictEqual(e.move_state, "patrol");
  assert.strictEqual(e.trigger_cond, "on_actor_inside");
  assert.strictEqual(h.campaign.links.length, 0);
  assert.strictEqual(h.doc.getElementById("edenCountBadge").textContent, "1");
  assert.strictEqual(h.group.children.length, 1); // one waypoint group (no links)
  assert.ok(h.insp.innerHTML.includes("WAYPOINT"));
  assert.ok(h.insp.innerHTML.includes("waypoint_1"));

  // second waypoint auto-links to the previous one
  h.hitPoint(11, 21, 31);
  await h.clickVp(120, 110);
  assert.strictEqual(h.campaign.entities.length, 2);
  assert.strictEqual(h.campaign.entities[1].id, "waypoint_2");
  assert.deepStrictEqual(h.campaign.links, [{ from: "waypoint_1", to: "waypoint_2" }]);
  assert.strictEqual(h.group.children.length, 3); // 2 groups + 1 line
  assert.strictEqual(h.doc.getElementById("edenCountBadge").textContent, "2");
});

ok("trigger and task placement use the right defaults and descriptions", async () => {
  const h = setup();
  h.click("btnEdenTrigger");
  h.hitPoint(1, 2, 3);
  await h.clickVp(50, 60);
  const t = h.campaign.entities[0];
  assert.strictEqual(t.id, "trigger_1");
  assert.strictEqual(t.radius, 12);
  assert.strictEqual(t.title_en, "Objective #1 on l01_escape");

  h.click("btnEdenTask");
  h.hitPoint(4, 5, 6);
  await h.clickVp(70, 80);
  const task = h.campaign.entities[1];
  assert.strictEqual(task.id, "task_2");
  assert.strictEqual(task.radius, 2.5);
  assert.ok(task.title_en.includes("Objective #2"));
});

ok("missing AI node places with 0 ids and explains why", async () => {
  const h = setup();
  h.setFailNearest(true);
  h.click("btnEdenTask");
  h.hitPoint(7, 8, 9);
  await h.clickVp(90, 95);
  const e = h.campaign.entities[0];
  assert.strictEqual(e.lvid, 0);
  assert.strictEqual(e.gvid, 0);
  assert.ok(h.toasts.some((t) => /No AI node/.test(t.msg) && t.isWarn));
});

ok("link mode connects two distinct entities and ignores the same one", async () => {
  const h = setup();
  h.click("btnEdenWaypoint");
  h.hitPoint(1, 2, 3);
  await h.clickVp(10, 10);
  h.click("btnEdenTask");
  h.hitPoint(4, 5, 6);
  await h.clickVp(20, 20);
  assert.strictEqual(h.campaign.links.length, 0);

  h.click("btnEdenLink");
  h.hitEden("waypoint_1");
  await h.clickVp(30, 30);
  h.hitEden("task_2");
  await h.clickVp(40, 40);
  assert.deepStrictEqual(h.campaign.links, [{ from: "waypoint_1", to: "task_2" }]);

  // clicking the same entity twice does not add a link
  const before = h.campaign.links.length;
  h.hitEden("waypoint_1");
  await h.clickVp(50, 50);
  h.hitEden("waypoint_1");
  await h.clickVp(60, 60);
  assert.strictEqual(h.campaign.links.length, before);
});

ok("dragging an entity updates its position, rebuilds and restores controls", async () => {
  const h = setup();
  h.click("btnEdenWaypoint");
  h.hitPoint(1, 2, 3);
  await h.clickVp(100, 100);

  h.click("btnEdenWaypoint"); // placement mode stays active after placing; clear it
  h.hitEden("waypoint_1");
  h.pointerDown(100, 100);
  assert.strictEqual(h.win.mapControls.enabled, false);
  assert.ok(h.insp.innerHTML.includes("waypoint_1"));

  h.win.THREE.raycastQueue.push([{ point: { x: 12.34, y: 25.67, z: 33.21 } }]);
  h.pointerMove(140, 130);
  assert.deepStrictEqual(h.campaign.entities[0].pos, [12.34, 25.67, 33.21]);
  assert.strictEqual(h.group.children.length, 1);

  h.pointerUp();
  assert.strictEqual(h.win.mapControls.enabled, true);
});

ok("inspector Apply edits fields and Delete removes entity + links", async () => {
  const h = setup();
  h.click("btnEdenWaypoint");
  h.hitPoint(1, 2, 3);
  await h.clickVp(10, 10);          // waypoint_1
  h.hitPoint(4, 5, 6);
  await h.clickVp(20, 20);          // waypoint_2 + auto-link
  assert.strictEqual(h.campaign.links.length, 1);

  // clear the placement mode, select waypoint_2 and edit name/behavior
  h.click("btnEdenWaypoint");
  h.hitEden("waypoint_2");
  h.pointerDown(30, 30);
  h.doc.getElementById("edName").value = "Patrol Point";
  h.doc.getElementById("edMoveState").value = "guard";
  h.doc.getElementById("btnApplyEdenEnt").click();
  assert.strictEqual(h.campaign.entities[1].name, "Patrol Point");
  assert.strictEqual(h.campaign.entities[1].move_state, "guard");

  // delete waypoint_1: its auto-link must disappear too
  h.hitEden("waypoint_1");
  h.pointerDown(40, 40);
  h.doc.getElementById("btnDeleteEdenEnt").click();
  assert.strictEqual(h.campaign.entities.length, 1);
  assert.strictEqual(h.campaign.links.length, 0);
  assert.ok(h.insp.innerHTML.includes("3D object deleted"));

  // trigger radius/condition fields
  h.click("btnEdenTrigger");
  h.hitPoint(7, 8, 9);
  await h.clickVp(50, 50);          // trigger_3
  h.click("btnEdenTrigger");        // clear placement mode
  h.hitEden("trigger_3");
  h.pointerDown(60, 60);
  const radius = h.doc.getElementById("edRadius");
  const cond = h.doc.getElementById("edTrigCond");
  assert.ok(radius && cond, "trigger fields present");
  radius.value = "37";
  cond.value = "on_npc_in_zone";
  h.doc.getElementById("btnApplyEdenEnt").click();
  const trigger = h.campaign.entities[h.campaign.entities.length - 1];
  assert.ok(trigger.id.startsWith("trigger_"), "trigger exists");
  assert.strictEqual(trigger.radius, 37);
  assert.strictEqual(trigger.trigger_cond, "on_npc_in_zone");
});

ok("compile & save posts the campaign and reports counts", async () => {
  const h = setup();
  h.click("btnEdenWaypoint");
  h.hitPoint(1, 2, 3);
  await h.clickVp(10, 10);
  h.click("btnEdenSaveCompile");
  await flush();

  const save = h.fetches.find((f) => f.url === "/api/eden/save");
  assert.ok(save, "save request");
  assert.strictEqual(save.init.method, "POST");
  const body = JSON.parse(save.init.body);
  assert.strictEqual(body.level, "l01_escape");
  assert.strictEqual(body.entities.length, 1);
  assert.ok(h.toasts.some((t) => /compiled & saved/.test(t.msg) && /3D Objects: 1/.test(t.msg)));
});

ok("save/network failure toasts and never claims success", async () => {
  const h = setup();
  h.setFailEden(true);
  h.click("btnEdenSaveCompile");
  await flush();
  assert.ok(h.toasts.some((t) => /NOT saved/.test(t.msg) && t.isWarn));
  assert.ok(!h.toasts.some((t) => /compiled & saved/.test(t.msg)));
});

ok("syncForLevel loads, rebuilds and ignores malformed payloads with a retry", async () => {
  const h = setup();
  h.setEdenResponse({
    entities: [{ id: "waypoint_9", type: "waypoint", pos: [5, 6, 7], name: "Loaded" }],
    links: [],
  });
  await h.eden.syncForLevel("l02_escape");
  assert.strictEqual(h.campaign.entities.length, 1);
  assert.strictEqual(h.campaign.entities[0].id, "waypoint_9");
  assert.strictEqual(h.group.children.length, 1);
  assert.ok(h.fetches.some((f) => f.url === "/api/eden/l02_escape"));

  // same level: no refetch
  const before = h.fetches.length;
  await h.eden.syncForLevel("l02_escape");
  assert.strictEqual(h.fetches.length, before);

  // malformed response: toast, reset guard, allow retry
  h.setEdenResponse({ entities: "nope", links: [] });
  await h.eden.syncForLevel("l03_escape");
  assert.ok(h.toasts.some((t) => /could not be loaded/.test(t.msg) && t.isWarn));
  h.setEdenResponse({ entities: [], links: [] });
  await h.eden.syncForLevel("l03_escape");
  assert.ok(h.fetches.filter((f) => f.url === "/api/eden/l03_escape").length === 2);
});

ok("syncForLevel uses the current level when none is passed", async () => {
  const h = setup();
  h.setEdenResponse({ entities: [], links: [] });
  await h.eden.syncForLevel();
  assert.ok(h.fetches.some((f) => f.url === "/api/eden/l01_escape"));
});

(async () => {
  for (const [name, fn] of tests) {
    await fn();
    passed += 1;
    console.log("  ok -", name);
  }
  console.log(`EDEN_EDITOR_NODE_TESTS_PASS ${passed}`);
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
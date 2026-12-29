"""Header overlap fix, icon removal, list navigation, ultrawide.

Two layers, both honest about what they prove:

1. Static wiring checks (DOM ids, CSS grid areas, breakpoints, token
   presence). The visual layout itself is verified by Playwright per
   docs/AUDIT.md; this suite does not run a browser.

2. Executed behaviour (testshonesty-grade): the real list-rendering modules
   are imported under Node with the shared m23 DOM/THREE fakes and driven
   through their real click handlers -- spawn grouping/ordering/100 cap/
   show-more/category filter/head toggle, level grouping/current-level
   auto-expand/toggle/selected+uncatalogued styling, OGF path grouping/
   cap/show-more/onPick/toggle, and the quest sidebar's grouped render,
   search filter and quest/dialog/tip caps. The previous static-only
   version passed 8/8 while SPAWN_GROUP_RENDER_CAP was broken to 50, while
   the spawn ordering sort was removed, and while the OGF cap was broken
   to 50; the harness below fails each of those breakages (see
   AUTOPILOT_PROGRESS.md). No source file was changed by this test.

Run: python3 -m unittest tests.test_ui_overlap_lists (or discover).
"""
import os
import pathlib
import subprocess
import tempfile
import unittest

from frontend_shell_sources import read_shell_js
from pro_tabs_sources import read_pro_tabs_js

ROOT = pathlib.Path(__file__).resolve().parent.parent
HTML = read_shell_js()
CSS = (ROOT / "frontend" / "studio_redesign.css").read_text(encoding="utf-8")
PRO = read_pro_tabs_js()
CATEGORIES = (ROOT / "frontend" / "modules" / "map_viewport_spawn_categories.js"
              ).read_text(encoding="utf-8", errors="replace")
OGF_VIEWER = (ROOT / "frontend" / "modules" / "ogf_viewer_tab.js"
              ).read_text(encoding="utf-8", errors="replace")
UI = (ROOT / "frontend" / "modules" / "map_viewport_ui.js").read_text(
    encoding="utf-8", errors="replace")

# Executed-behaviour harness: real frontend modules loaded under Node with
# the shared m23 DOM/THREE fakes and driven through their real handlers.
# Kept as data so the test is self-contained; written to a temp file and run
# with node. It exits non-zero and prints FAIL lines on any behaviour change.
HARNESS = r"""// Executed-behaviour harness for tests/test_ui_overlap_lists.py.
// Loads the real frontend modules under Node with the shared m23 DOM/THREE
// fakes and drives the list-rendering code paths (grouping, ordering, caps,
// show-more, filtering, toggling, selection). Exits non-zero on failure.
//
// The shared fake's innerHTML setter does not detach old children (unlike a
// browser), so the harness clears targets before every render/click that
// re-renders; the modules themselves still own all grouping/cap logic.
import path from "path";
import { pathToFileURL } from "url";
import assert from "assert";
import { createDocument, createWindow, createThreeStub } from "/media/Main/anomaly-studio-cleanroom/tests/m23_dom_fakes.js";

const REPO = process.env.ANOMALY_REPO || "/media/Main/anomaly-studio-cleanroom";
const mod = (p) => pathToFileURL(path.join(REPO, p)).href;

const dom = createDocument();
const win = createWindow(dom);
globalThis.window = win;
globalThis.document = dom;
globalThis.THREE = createThreeStub();

const state = await import(mod("frontend/modules/map_viewport_state_core.js"));
const render = await import(mod("frontend/modules/map_viewport_render.js"));
const ui = await import(mod("frontend/modules/map_viewport_ui.js"));
await import(mod("frontend/modules/ogf_viewer_tab.js"));
const sidebar = await import(mod("frontend/modules/quest_graph_sidebar.js"));
const qstate = (await import(mod("frontend/modules/quest_graph_state.js"))).state;
const cats = await import(mod("frontend/modules/map_viewport_spawn_categories.js"));

let passed = 0;
let failed = 0;
async function check(name, fn) {
  try { await fn(); passed += 1; console.log(`PASS ${name}`); }
  catch (e) { failed += 1; console.error(`FAIL ${name}: ${e && e.message ? e.message : e}`); }
}
function el(id, tag = "div") {
  const e = document.createElement(tag);
  e.id = id;
  document.body.appendChild(e);
  document.register(e);
  return e;
}
// The shared fake only dispatches registered listeners; modules assign
// `onclick` properties, so a faithful click must invoke both.
function clickEl(e) {
  const ev = { type: "click", button: 0, clientX: 0, clientY: 0, target: e, currentTarget: e };
  if (typeof e.onclick === "function") e.onclick(ev);
  (e.listeners?.click || []).slice().forEach((fn) => fn(ev));
  return e;
}
// Browser innerHTML='' detaches children; the shared fake only stores the
// string, so detach them here to keep per-render counts honest.
function clearEl(e) {
  while (e.children.length) e.removeChild(e.children[0]);
  e._innerHTML = "";
}
function makeSpawns() {
  const out = [];
  const add = (n, section, name, visual = "") => {
    for (let i = 0; i < n; i += 1) {
      out.push({ idx: out.length, entity_name: name, section_name: section, visual, position: [0, 0, 0] });
    }
  };
  add(5, "sim_stalker_novice", "stalker");
  add(2, "boar_normal", "boar", "monsters/boar/boar.ogf");
  add(3, "box_wood_01", "crate", "dynamics/box/box_wood_01.ogf");
  out.push({ idx: out.length, entity_name: "bridge", section_name: "level_changer",
    level_changer: { dest_level: "l02_escape" }, position: [0, 0, 0] });
  return out;
}
function resetSpawnState(spawns) {
  state.setCurrentSpawns(spawns);
  const s = state.getSpawnListState();
  s.category = "all";
  s.expanded.clear();
  s.shown = {};
}
function allSpawnKeys() {
  const keys = new Set();
  state.getCurrentSpawns().forEach((sp) => keys.add(cats.spawnCategory(sp)[0]));
  return keys;
}
function spawnItems(container) { return [...container.querySelectorAll(".list-item.spawn-item")]; }
function spawnHeads(container) { return [...container.querySelectorAll(".spawn-group-head")]; }
// Heads/items are replaced on every re-render, so always re-query before a
// click and clear the container first (the fake does not detach on innerHTML='').
function clickHead(container, i) {
  const h = spawnHeads(container)[i];
  assert.ok(h, `group head ${i} exists`);
  clearEl(container);
  clickEl(h);
}
function clickItem(container, i) {
  const it = spawnItems(container)[i];
  assert.ok(it, `item ${i} exists`);
  clickEl(it);
}
function expandAllSpawnGroups() {
  state.getSpawnListState().expanded = new Set(allSpawnKeys());
}

// A. spawn list: grouping, ordering, 100 cap, show-more, chip filter, head toggle
await check("spawn list groups by category, orders by count, caps at 100 and show-more increments", () => {
  const spawns = makeSpawns();
  resetSpawnState(spawns);
  expandAllSpawnGroups();
  const container = el("spawnList");
  clearEl(container);
  render.renderSpawnList(spawns);
  assert.strictEqual(spawnItems(container).length, 11, "all 11 spawns rendered when every group is expanded");
  const labels = spawnHeads(container).map((h) => h.innerHTML);
  assert.ok(labels.some((x) => x.includes("NPCs") && x.includes(">5<")), "NPCs group head shows 5");
  assert.ok(labels.some((x) => x.includes("Mutants") && x.includes(">2<")), "Mutants group head shows 2");
  assert.ok(labels.some((x) => x.includes("Items &amp; Props") && x.includes(">3<")), "Items group head shows 3");
  assert.ok(labels.some((x) => x.includes("Transitions") && x.includes(">1<")), "Transitions group head shows 1");
  // group order is by count desc: NPCs (5), Items (3), Mutants (2), Transitions (1)
  const order = spawnHeads(container).map((h) => h.innerHTML);
  assert.ok(order[0].includes("NPCs"), "largest group first");
  assert.ok(order[1].includes("Items &amp; Props"), "second-largest group second");
  assert.ok(order[2].includes("Mutants"), "third group third");
  assert.ok(order[3].includes("Transitions"), "smallest group last");

  // cap: 120 mutants + 1 npc -> mutants capped at 100 with a show-more control
  const capped = [{ idx: 0, entity_name: "stalker", section_name: "sim_stalker_novice", position: [0, 0, 0] }];
  for (let i = 0; i < 120; i += 1) {
    capped.push({ idx: capped.length, entity_name: "boar", section_name: "boar_normal",
      visual: "monsters/boar/boar.ogf", position: [0, 0, 0] });
  }
  resetSpawnState(capped);
  expandAllSpawnGroups();
  clearEl(container);
  render.renderSpawnList(capped);
  assert.strictEqual(spawnItems(container).length, 101, "100 mutants + 1 npc shown");
  const more = container.querySelector(".spawn-show-more");
  assert.ok(more, "show-more button present for the capped group");
  assert.strictEqual(more.textContent, "Show more (100 of 120)");
  clearEl(container);
  clickEl(more);
  assert.strictEqual(spawnItems(container).length, 121, "show-more reveals all 120 mutants + npc");
  assert.strictEqual(container.querySelector(".spawn-show-more"), null, "no show-more once everything fits");
});

await check("spawn list chip filters to one category and head click collapses/resets to all", () => {
  const spawns = makeSpawns();
  resetSpawnState(spawns);
  expandAllSpawnGroups();
  const container = el("spawnList");
  clearEl(container);
  render.renderSpawnList(spawns);
  const chip = [...container.querySelectorAll(".spawn-chip")].find((c) => c.textContent.startsWith("Mutants"));
  assert.ok(chip, "Mutants chip exists");
  clearEl(container);
  clickEl(chip);
  assert.strictEqual(state.getSpawnListState().category, "mutants", "chip sets category");
  assert.strictEqual(spawnItems(container).length, 2, "only mutants shown after filter");
  assert.strictEqual(spawnHeads(container).length, 1, "only one group head after filter");
  const head = spawnHeads(container)[0];
  assert.strictEqual(head.getAttribute("aria-expanded"), "true");
  clickHead(container, 0); // collapse mutants + reset category to all
  assert.strictEqual(state.getSpawnListState().category, "all", "head click resets category to all");
  const mutantsHead = spawnHeads(container).find((h) => h.innerHTML.includes("Mutants"));
  assert.ok(mutantsHead, "mutants head present after reset");
  assert.strictEqual(mutantsHead.getAttribute("aria-expanded"), "false", "mutants head collapsed");
  // the other three groups were still expanded from the setup, so they remain visible
  assert.strictEqual(spawnItems(container).length, 9, "only mutants collapsed; other expanded groups remain");
  assert.strictEqual(spawnHeads(container).length, 4, "all four group heads still rendered");
  const mutantsIndex = spawnHeads(container).indexOf(mutantsHead);
  clickHead(container, mutantsIndex); // expand mutants again (category stays all)
  assert.strictEqual(spawnItems(container).length, 11, "all groups visible again");
  assert.strictEqual(spawnHeads(container)[mutantsIndex].getAttribute("aria-expanded"), "true");
});

// B. level list: grouping labels, auto-expand current level, toggle, selected/uncatalogued styling
await check("level list groups base/addon/unavailable, auto-expands current level and toggles", () => {
  const levels = [
    { level: "l01_escape", available: true },
    { level: "l02_escape", available: true },
    { level: "l99_nomount", available: false },
    { level: "ax_1", addon: "addon_x", available: true },
  ];
  state.setOverviewData({ vfs_mounted: true,
    spawns_summary: { levels: { l01_escape: { spawns: 7 }, l02_escape: { spawns: 3 }, ax_1: { spawns: 2 } } } });
  state.setAllLevels(levels);
  state.setCurrentLevel("l01_escape");
  const container = el("levelList");
  clearEl(container);
  ui.renderLevelList(levels);
  const heads = spawnHeads(container);
  assert.strictEqual(heads.length, 3, "three level groups");
  const headHtml = heads.map((h) => h.innerHTML);
  assert.ok(headHtml.some((x) => x.includes("Base Anomaly") && x.includes(">2<")), "Base Anomaly label/count");
  assert.ok(headHtml.some((x) => x.includes("Addon: addon_x") && x.includes(">1<")), "addon label/count");
  assert.ok(headHtml.some((x) => x.includes("Not in mounted data") && x.includes(">1<")), "unavailable label/count");
  // base contains the current level -> expanded; addon/unavailable collapsed
  assert.strictEqual(spawnItems(container).length, 2, "base group auto-expanded (current level)");
  const baseItems = spawnItems(container);
  assert.strictEqual(baseItems[0].title, "l01_escape");
  assert.ok(baseItems[0].className.includes("selected"), "current level marked selected");
  assert.strictEqual(baseItems[1].title, "l02_escape");

  clickHead(container, 2); // addon head -> expand
  assert.strictEqual(spawnItems(container).length, 3, "addon group expands on click");
  assert.strictEqual(spawnItems(container)[2].title, "ax_1");
  clickHead(container, 1); // unavailable head -> expand
  assert.strictEqual(spawnItems(container).length, 4, "unavailable group expands on click");
  const unavail = spawnItems(container).find((i) => i.title === "l99_nomount");
  assert.ok(unavail, "unavailable item rendered");
  assert.strictEqual(unavail.style.opacity, "0.55", "uncatalogued level dimmed");
  assert.ok(unavail.innerHTML.includes("—"), "uncatalogued level shows dash index");

  // collapse base: with no current level in it, its items disappear while
  // addon/unavailable stay expanded
  state.setCurrentLevel("l00_none");
  clickHead(container, 0);
  assert.strictEqual(spawnItems(container).length, 2, "collapsed base removes its items");
  assert.deepStrictEqual(spawnItems(container).map((i) => i.title), ["l99_nomount", "ax_1"]);

  // current level in addon -> addon auto-expands on a fresh render even if not expanded
  state.setCurrentLevel("ax_1");
  clearEl(container);
  ui.renderLevelList(levels);
  assert.strictEqual(spawnItems(container).length, 2, "addon auto-expanded, base collapsed");
  assert.ok(spawnItems(container).some((i) => i.title === "ax_1" && i.className.includes("selected")),
    "addon current level selected");
});

// C. OGF grouped path list: first-segment groups, order, 100 cap, show-more, pick, toggle
await check("OGF path list groups by first segment, caps at 100 and calls onPick", () => {
  const box = Array.from({ length: 120 }, (_, i) => `dynamics/box/box_wood_${String(i).padStart(2, "0")}/b.ogf`);
  const weapons = Array.from({ length: 3 }, (_, i) => `textures/weapons/wpn_${i}/w.ogf`);
  const matches = [...box, ...weapons];
  const container = el("ogfList");
  const picked = [];
  clearEl(container);
  win.renderGroupedPathList(container, matches, false, (rel) => picked.push(rel), "test", false);
  assert.strictEqual(spawnHeads(container).length, 2, "two path groups");
  const order = spawnHeads(container).map((h) => h.innerHTML);
  assert.ok(order[0].includes("dynamics/") && order[0].includes(">120<"), "box group first (120)");
  assert.ok(order[1].includes("textures/") && order[1].includes(">3<"), "second group second (3)");
  assert.strictEqual(spawnItems(container).length, 0, "both collapsed by default");
  clickHead(container, 0); // expand box only
  assert.strictEqual(spawnItems(container).length, 100, "box capped at 100");
  const more = container.querySelector(".spawn-show-more");
  assert.ok(more, "OGF show-more present");
  assert.strictEqual(more.textContent, "Show more (100 of 120)");
  clearEl(container);
  clickEl(more); // detached handler re-renders into the cleared container
  assert.strictEqual(spawnItems(container).length, 120, "box fully shown; weapons still collapsed");
  assert.strictEqual(container.querySelector(".spawn-show-more"), null, "no OGF show-more when complete");
  clickHead(container, 1); // expand the second group too
  assert.strictEqual(spawnItems(container).length, 123, "120 box + 3 weapons");
  clickItem(container, 0);
  assert.strictEqual(picked.length, 1, "item click invokes onPick once");
  assert.ok(picked[0].startsWith("dynamics/box/"), "picked the first boxed path");
  clickHead(container, 0); // collapse box
  assert.strictEqual(spawnItems(container).length, 3, "collapsed box leaves weapons only");
  assert.strictEqual(spawnHeads(container)[0].getAttribute("aria-expanded"), "false");
});

// D. quest sidebar: real render output, grouping by kind, search filter, caps
await check("quest sidebar renders grouped list, honors search and shown caps", () => {
  const nodes = [];
  for (let i = 0; i < 4; i += 1) nodes.push({ id: `q_cond_${i}`, node_kind: "condition", title_en: `Cond ${i}`, descr_en: "" });
  for (let i = 0; i < 3; i += 1) nodes.push({ id: `q_act_${i}`, node_kind: "action", title_en: `Act ${i}`, descr_en: "" });
  for (let i = 0; i < 3; i += 1) nodes.push({ id: `q_task_${i}`, node_kind: "task", title_en: `Task ${i}`, descr_en: "" });
  qstate.activeSubTab = "story";
  qstate.currentGraph = { nodes, edges: [], campaign: "test" };
  qstate._listNavState.questShown = 100;
  const listEl = el("qItemList");
  const searchEl = el("qSearchInput", "input");
  searchEl.value = "";
  sidebar.renderQuestSidebarList();
  const fullHtml = listEl.innerHTML;
  assert.ok(fullHtml.includes("Conditions") && fullHtml.includes(">4<"), "Conditions group head with count");
  assert.ok(fullHtml.includes("Actions") && fullHtml.includes(">3<"), "Actions group head with count");
  assert.ok(fullHtml.includes("Tasks") && fullHtml.includes(">3<"), "Tasks group head with count");

  qstate._listNavState.questShown = 2;
  sidebar.renderQuestSidebarList();
  const html = listEl.innerHTML;
  assert.strictEqual((html.match(/data-nid=/g) || []).length, 2, "questShown=2 shows two items");
  assert.ok(html.includes("Show more (2 of 10)"), "show-more label shows cap/total");

  qstate._listNavState.questShown = 100;
  searchEl.value = "cond";
  sidebar.renderQuestSidebarList();
  assert.strictEqual((listEl.innerHTML.match(/data-nid=/g) || []).length, 4, "search filters to conditions");
  assert.ok(!listEl.innerHTML.includes("data-did="), "dialog ids absent in story view");

  qstate.activeSubTab = "dialogs";
  qstate.questsOverview = {
    dialogs: [
      { id: "dlg_a_1", phrase_count: 2, preview: "one" },
      { id: "dlg_a_2", phrase_count: 1, preview: "two" },
      { id: "dlg_b_1", phrase_count: 3, preview: "three" },
    ],
    total_dialogs: 3,
  };
  qstate._listNavState.dialogShown = 1;
  searchEl.value = "";
  sidebar.renderQuestSidebarList();
  const dhtml = listEl.innerHTML;
  assert.strictEqual((dhtml.match(/data-did=/g) || []).length, 1, "dialog cap honored");
  assert.ok(dhtml.includes("dlg_…") && dhtml.includes(">3<"), "dialog group head with count");
  assert.ok(dhtml.includes("Show more (1 of 3)"), "dialog show-more label");

  qstate.activeSubTab = "tips";
  qstate.loadscreenTips = [
    { id: "tip_1", eng: "First tip" },
    { id: "tip_2", eng: "Second tip" },
    { id: "tip_3", eng: "Third tip" },
  ];
  qstate._listNavState.tipShown = 2;
  sidebar.renderQuestSidebarList();
  assert.strictEqual((listEl.innerHTML.match(/data-tid=/g) || []).length, 2, "tip cap honored");
  assert.ok(listEl.innerHTML.includes("First tip") && listEl.innerHTML.includes("Second tip"));
  assert.ok(!listEl.innerHTML.includes("Third tip"), "third tip beyond cap");
});

console.log(`\n${passed} passed, ${failed} failed`);
process.exit(failed === 0 ? 0 : 1);"""

EXPECTED_CHECKS = (
    "spawn list groups by category, orders by count, caps at 100 and show-more increments",
    "spawn list chip filters to one category and head click collapses/resets to all",
    "level list groups base/addon/unavailable, auto-expands current level and toggles",
    "OGF path list groups by first segment, caps at 100 and calls onPick",
    "quest sidebar renders grouped list, honors search and shown caps",
)


class ListNavigationBehaviourTest(unittest.TestCase):
    def test_real_list_modules_behave(self):
        """Drive the real render/list code, not source substrings."""
        with tempfile.TemporaryDirectory() as td:
            harness_path = pathlib.Path(td) / "list_nav_harness.mjs"
            harness_path.write_text(HARNESS, encoding="utf-8")
            proc = subprocess.run(
                ["node", str(harness_path)],
                capture_output=True, text=True, timeout=120,
                env={**os.environ, "ANOMALY_REPO": str(ROOT)})
            output = proc.stdout + proc.stderr
            self.assertEqual(proc.returncode, 0, output)
            for name in EXPECTED_CHECKS:
                self.assertIn("PASS " + name, output, output)
            self.assertNotIn("FAIL ", output, output)
            self.assertIn("5 passed, 0 failed", output, output)


class HeaderOverlapTest(unittest.TestCase):
    def test_no_header_icon(self):
        self.assertNotIn("eternalpainmodding_icon", HTML)
        self.assertNotIn('class="brand-banner"', HTML)

    def test_grid_areas_two_rows_narrow(self):
        self.assertIn('grid-template-areas:"brand nav actions"', CSS)
        self.assertIn('"brand actions" "nav nav"', CSS)
        self.assertIn("@media (max-width:1800px)", CSS)

    def test_project_ellipsis_export_primary(self):
        self.assertIn("#btnV010ProjectMgr{max-width:210px", CSS)
        self.assertIn("#btnV010ExportDb0{background:var(--rd-accent)", CSS)

    def test_ultrawide_breakpoints(self):
        self.assertIn("@media (min-aspect-ratio:21/10)", CSS)
        self.assertIn("@media (min-aspect-ratio:3/1)", CSS)
        self.assertIn("clamp(320px,14vw,430px)", CSS)


class ListNavigationTest(unittest.TestCase):
    def test_spawn_grouping_chips(self):
        for token in ("spawnCategory", "Anomaly Zones", "Smart Terrains",
                      "Transitions"):
            self.assertIn(token, CATEGORIES)
        for token in ("spawn-chips", "spawn-group-head",
                      "SPAWN_GROUP_RENDER_CAP"):
            render = (ROOT / "frontend" / "modules" / "map_viewport_render.js"
                      ).read_text(encoding="utf-8", errors="replace")
            self.assertIn(token, render)

    def test_level_and_path_grouping(self):
        for token in ("renderGroupedPathList", "pathListState"):
            self.assertIn(token, OGF_VIEWER)
        for token in ("levelListState", "Base Anomaly"):
            self.assertIn(token, UI)

    def test_quest_dialog_particle_caps(self):
        sb = (ROOT / "frontend" / "modules" / "quest_graph_sidebar.js").read_text(
            encoding="utf-8", errors="replace")
        for token in ("_listNavState", "_showMoreHtml", "_groupHeads",
                      "questShown", "dialogShown"):
            self.assertIn(token, sb)
        # particleShown now lives in frontend/modules/particles_panel.js (M2.3 slice 22).
        particles = (ROOT / "frontend" / "modules" / "particles_panel.js").read_text(
            encoding="utf-8", errors="replace")
        self.assertIn("particleShown", particles)
        self.assertNotIn("particleShown", PRO)

    def test_spawn_item_ellipsis_layout(self):
        for token in (".spawn-name{", "text-overflow:ellipsis",
                      ".spawn-index{", ".spawn-chip.active"):
            self.assertIn(token, CSS)


if __name__ == "__main__":
    unittest.main()

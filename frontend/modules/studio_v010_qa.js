/**
 * Headless multi-tab QA harness (extracted from
 * frontend/studio_v010_alpha.js in R1 -- endless-v02-014-refactor).
 *
 * Owns runFullMultiTabBrowserQA: the ?qa_auto=v010 tab sweep, DOM
 * measurements and the /api/qa_browser_report POST.  The classic shell keeps
 * only the thin window delegate; this ES module is loaded before the shell.
 */

  // -------------------------------------------------------------------------
  // 8. X-RAY SDK 0.7 3D PLACEMENT PIPELINE (Live 3D OGF Ghost, Real OGF Meshes, Gizmo & Terrain Raycast)
  // -------------------------------------------------------------------------
  // 3D placement: frontend/modules/placement_3d_workspace.js (M2.3 slice 27).
  // window.* hooks are registered by the deferred ES module at load time.

  window.runFullMultiTabBrowserQA = async function runFullMultiTabBrowserQA() {
    const params = new URLSearchParams(window.location.search);
    if (params.get("qa_auto") !== "v010") return;
    const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
    await sleep(250);
    const rep = { ok: true, tabs: {} };
    try {
      window.switchTab("quests");
      await sleep(500);
      const qNodes = document.querySelectorAll("#bpNodesContainer .bp-node").length;
      const inspEl = document.getElementById("qInspector");
      const splitterEl = document.getElementById("questInspResizer");
      const tab1Text = document.getElementById("tab-quests")?.innerText || "";
      rep.tabs.tab1_quests = {
        node_count: qNodes,
        has_resizable_splitter: Boolean(splitterEl),
        inspector_width: inspEl ? Math.round(inspEl.getBoundingClientRect().width) : 0,
        has_german_remnants: /Phrasen|Suche Quest|Klicke/i.test(tab1Text),
      };

      window.switchTab("map");
      await sleep(500);
      if (typeof window.setGizmoMode === "function") window.setGizmoMode("place");
      const placeModeActive = window.editorMode === "place";
      if (typeof window.setGizmoMode === "function") window.setGizmoMode("translate");
      const pRes = await window.placeStudio3DObject({
        x: -146.5,
        y: -19.8,
        z: -145.2,
        section: "quest_case_01",
        mesh: "dynamics\\equipments\\quest\\box_black.ogf",
        category: "item"
      });
      await sleep(450);
      const placed3DCount = window.studioPlacementGroup3D ? window.studioPlacementGroup3D.children.length : 0;
      const gizmoAttached = Boolean(window.transformControl && window.transformControl.object);
      if (pRes && pRes.ok) {
        await window.deleteSelectedStudio3DObject();
      }
      const mapCanvasEl = document.querySelector("#mapCanvas canvas");
      const mapRect = mapCanvasEl ? mapCanvasEl.getBoundingClientRect() : { width: 0, height: 0 };
      const mapParentRect = document.getElementById("mapCanvas")?.getBoundingClientRect() || { width: 0, height: 0 };
      const tab2Text = document.getElementById("tab-map")?.innerText || "";
      // The German literals below are QA detection patterns for legacy
      // German UI text, not user-facing strings.
      rep.tabs.tab2_map = {
        canvas_w: Math.round(mapRect.width),
        canvas_h: Math.round(mapRect.height),
        parent_w: Math.round(mapParentRect.width),
        parent_h: Math.round(mapParentRect.height),
        fills_viewport:
          mapRect.width >= mapParentRect.width - 4 &&
          mapRect.height >= mapParentRect.height - 4 &&
          mapRect.width > 700,
        sdk_place_mode_ok: placeModeActive,
        sdk_placed_3d_ogf_ok: placed3DCount >= 1 && gizmoAttached,
        has_german_remnants: /Spawns im Level|Pfeiltasten|Klick-Auswahl|Achsen:/i.test(tab2Text),
      };

      window.switchTab("ogf");
      if (typeof window.loadOgfModel === "function") {
        await window.loadOgfModel("dynamics/weapons/wpn_ak74/wpn_ak74.ogf");
      }
      await sleep(500);
      const ogfCanvasEl = document.querySelector("#ogfCanvas canvas");
      const ogfRect = ogfCanvasEl ? ogfCanvasEl.getBoundingClientRect() : { width: 0, height: 0 };
      const ogfParentRect = document.getElementById("ogfCanvas")?.getBoundingClientRect() || { width: 0, height: 0 };
      const ogfVerts = document.querySelector("#ogfInspector .val")?.textContent || "0";
      const ogfListCount = document.querySelectorAll("#ogfList .list-item").length;
      const tab3Text = document.getElementById("tab-ogf")?.innerText || "";
      rep.tabs.tab3_ogf = {
        canvas_w: Math.round(ogfRect.width),
        canvas_h: Math.round(ogfRect.height),
        parent_w: Math.round(ogfParentRect.width),
        parent_h: Math.round(ogfParentRect.height),
        fills_viewport:
          ogfRect.width >= ogfParentRect.width - 4 &&
          ogfRect.height >= ogfParentRect.height - 4 &&
          ogfRect.width > 700,
        ogf_verts: ogfVerts,
        ogf_list_items: ogfListCount,
        has_custom_file_btn: Boolean(document.getElementById("lblCustomOgfFileName")),
        has_german_remnants: /Modelle|Echte|suchen|Durchsuchen/i.test(tab3Text),
      };

      window.switchTab("pack");
      await sleep(250);
      const tab4Text = document.getElementById("tab-pack")?.innerText || "";
      rep.tabs.tab4_pack = {
        has_direct_db0_builder: tab4Text.includes("Direct .db0 Mod Archive Builder"),
        has_german_remnants: /Quell-Ordner|Modulare|Jetzt/i.test(tab4Text),
      };

      window.switchTab("howto");
      await sleep(250);
      const tab5Text = document.getElementById("tab-howto")?.innerText || "";
      rep.tabs.tab5_howto = {
        has_shortcuts: tab5Text.includes("Keyboard & Mouse Shortcuts"),
        has_german_remnants: /Komplettes|Klicke|Danksagungen/i.test(tab5Text),
      };

      const finalTab = params.get("tab") || "quests";
      window.switchTab(finalTab);
      await sleep(300);
    } catch (err) {
      rep.ok = false;
      rep.error = String(err);
    }
    await fetch("/api/qa_browser_report", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(rep),
    });
  }

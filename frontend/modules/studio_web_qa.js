/* =========================================================================
   ANOMALY STUDIO 1.5.3 — URL PARAMS + AUTOMATED WEB UI QA HARNESS
   frontend/modules/studio_web_qa.js  (M2.3 slice 27 of the frontend strangler split)

   Owns the boot-time URL routing (?tab=..., ?drawer=landscape, ?cam/?
   grass/?play), the QA hold image and the 14-step automated UI QA flow
   (?qa_auto=1 / ?wait_sec=), plus the window.runStudioWebQA sanity report.

   All browser globals are injected (runtime/document/fetch/timers/
   URLSearchParams/getComputedStyle) so the parameter handling and the report
   can be exercised under Node with fakes; the 14-step flow itself is a
   browser E2E script and runs against the real app. The classic monolith
   frontend/studio_pro_tabs.js keeps only the composition root and delegates.

   Usage:
     const qa = createStudioWebQa({ runtime: window, document, fetch, timers, ... });
     qa.handleUrlParamsAndQA();   // safe to call more than once (internal guards)
     qa.runStudioWebQA();         // DOM/sanity report object

   Exposed in the browser as `window.createStudioWebQa`.
   ========================================================================= */

export function createStudioWebQa(opts = {}) {
  const rt = opts.runtime
    || (typeof window !== "undefined" ? window : globalThis);
  const doc = opts.document || rt.document;
  const fetchFn = opts.fetch || rt.fetch;
  const timers = opts.timers || {
    setTimeout: rt.setTimeout || setTimeout,
    setInterval: rt.setInterval || setInterval,
    clearInterval: rt.clearInterval || clearInterval,
  };
  const URLSearchParamsCtor = opts.URLSearchParams
    || rt.URLSearchParams
    || URLSearchParams;
  const getComputedStyle = opts.getComputedStyle || rt.getComputedStyle;
  const getCformMeshes = opts.getCformMeshes || (() => rt.cformMeshes);

  function handleUrlParamsAndQA() {
    const params = new URLSearchParamsCtor(rt.location.search);
    const reqTab = params.get("tab");
    if (reqTab && typeof rt.switchTab === "function") {
      rt.switchTab(reqTab);
      if (reqTab === "quests") rt.loadQuestsAndTipsOverview?.();
      if (reqTab === "particles") rt.studioParticlesPanel?.loadCatalog();
      if (reqTab === "sdk07" && typeof rt.loadSdk07ParityTab === "function") rt.loadSdk07ParityTab();
    }
    if ((params.get("qa_auto") === "1" || params.get("wait_sec")) && !rt._qaAutoStarted) {
      rt._qaAutoStarted = true;
      const waitParam = params.get("wait_sec");
      const holdImg = doc.createElement("img");
      holdImg.src = waitParam
        ? `/api/qa_hold_until_done?timer_only=1&wait=${encodeURIComponent(waitParam)}&t=${Date.now()}`
        : `/api/qa_hold_until_done?t=${Date.now()}`;
      holdImg.style.cssText = "position:fixed;width:1px;height:1px;opacity:0;pointer-events:none;";
      doc.body.appendChild(holdImg);
      if (params.get("qa_auto") !== "1") return;
      timers.setTimeout(async () => {
        rt.studioQuestGraphInternals?.setPersistDisabled(true); // QA mutations are not author work
        rt.studioQuestGraphInternals?.setPersistReady(false);
        await rt.loadQuestsAndTipsOverview?.();
        try {
          // Switch to Dialogs sub-tab and load dm_encrypted_pda (6 phrases)
          doc.getElementById("qSubTabDialogs")?.click();
          const res = await fetchFn("/api/quests/dialog/dm_encrypted_pda");
          rt.studioQuestGraphInternals.graphIdentity = { kind: "dialog", graph_id: "dm_encrypted_pda" };
          rt.studioHistory?.clearKinds(["graph"]);
          rt.studioQuestGraphInternals.currentLayoutMode = "serpentine";
          rt.studioQuestGraphInternals.currentGraph = await res.json();
          const _qg = rt.studioQuestGraphInternals;
          const _g = _qg.currentGraph;
          rt.computeHierarchicalGraphLayout(_g.nodes || [], _g.edges || [], _qg.currentLayoutMode, rt.snapCoordToGrid);
          _qg.selectedQuestNode = (_g.nodes && _g.nodes[0]) || null;
          rt.renderBlueprintGraph?.();
          if (_qg.selectedQuestNode) await rt.selectBlueprintNode(_qg.selectedQuestNode);

          const nEls = Array.from(doc.querySelectorAll("#bpNodesContainer .bp-node"));
          const n0 = nEls[0], n1 = nEls[1], n2 = nEls[2], n3 = nEls[3], n4 = nEls[4], n5 = nEls[5];
          const results = {};

          const centerOf = (el) => {
            const r = el.getBoundingClientRect();
            return { x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) };
          };
          const hasEdge = (f, t) => (rt.studioQuestGraphInternals.currentGraph.edges || []).some((e) => e.from === f && e.to === t);

          // Test 1: Hold Left Mouse Button & Drag from OUT (phr_0) -> IN (phr_2)
          const p0Out = n0.querySelector(".bp-pin-hit-out");
          const p2In = n2.querySelector(".bp-pin-hit-in");
          const c0Out = centerOf(p0Out), c2In = centerOf(p2In);
          p0Out.dispatchEvent(new rt.MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0, clientX: c0Out.x, clientY: c0Out.y }));
          rt.dispatchEvent(new rt.MouseEvent("mousemove", { bubbles: true, clientX: Math.round((c0Out.x + c2In.x) / 2), clientY: Math.round((c0Out.y + c2In.y) / 2) }));
          const liveWireDuringDrag1 = Boolean(doc.getElementById("bpLiveDragWire"));
          rt.dispatchEvent(new rt.MouseEvent("mousemove", { bubbles: true, clientX: c2In.x, clientY: c2In.y }));
          rt.dispatchEvent(new rt.MouseEvent("mouseup", { bubbles: true, button: 0, clientX: c2In.x, clientY: c2In.y }));
          results.test1_drag_out_to_in = liveWireDuringDrag1 && hasEdge("phr_0", "phr_2");

          // Test 2: Hold Left Mouse Button & Drag from OUT (phr_1) -> Drop on Target Node Bubble body (phr_4)
          const nEls2 = Array.from(doc.querySelectorAll("#bpNodesContainer .bp-node"));
          const p1Out = nEls2[1].querySelector(".bp-pin-hit-out");
          const c1Out = centerOf(p1Out), c4Body = centerOf(nEls2[4].querySelector(".bp-node-header"));
          p1Out.dispatchEvent(new rt.MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0, clientX: c1Out.x, clientY: c1Out.y }));
          rt.dispatchEvent(new rt.MouseEvent("mousemove", { bubbles: true, clientX: c4Body.x, clientY: c4Body.y }));
          nEls2[4].dispatchEvent(new rt.MouseEvent("mouseup", { bubbles: true, button: 0, clientX: c4Body.x, clientY: c4Body.y }));
          results.test2_drag_out_to_bubble = hasEdge("phr_1", "phr_4");

          // Test 3: Reverse Hold Left Mouse Button & Drag from IN (phr_5) -> OUT (phr_0)
          const nEls3 = Array.from(doc.querySelectorAll("#bpNodesContainer .bp-node"));
          const p5In = nEls3[5].querySelector(".bp-pin-hit-in");
          const p0Out3 = nEls3[0].querySelector(".bp-pin-hit-out");
          const c5In = centerOf(p5In), c0Out3 = centerOf(p0Out3);
          p5In.dispatchEvent(new rt.MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0, clientX: c5In.x, clientY: c5In.y }));
          rt.dispatchEvent(new rt.MouseEvent("mousemove", { bubbles: true, clientX: c0Out3.x, clientY: c0Out3.y }));
          const liveWireReverse = Boolean(doc.getElementById("bpLiveDragWire"));
          rt.dispatchEvent(new rt.MouseEvent("mouseup", { bubbles: true, button: 0, clientX: c0Out3.x, clientY: c0Out3.y }));
          results.test3_reverse_drag_in_to_out = liveWireReverse && hasEdge("phr_0", "phr_5");

          // Test 4: Two-Click Connection (Click OUT on phr_2, release, move, Click IN on phr_5)
          const nEls4 = Array.from(doc.querySelectorAll("#bpNodesContainer .bp-node"));
          const p2Out = nEls4[2].querySelector(".bp-pin-hit-out");
          const p5In4 = nEls4[5].querySelector(".bp-pin-hit-in");
          const c2Out = centerOf(p2Out), c5In4 = centerOf(p5In4);
          p2Out.dispatchEvent(new rt.MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0, clientX: c2Out.x, clientY: c2Out.y }));
          rt.dispatchEvent(new rt.MouseEvent("mouseup", { bubbles: true, button: 0, clientX: c2Out.x, clientY: c2Out.y }));
          rt.dispatchEvent(new rt.MouseEvent("mousemove", { bubbles: true, clientX: c5In4.x, clientY: c5In4.y }));
          const liveWireTwoClick = Boolean(doc.getElementById("bpLiveDragWire"));
          p5In4.dispatchEvent(new rt.MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0, clientX: c5In4.x, clientY: c5In4.y }));
          results.test4_twoclick_out_to_in = liveWireTwoClick && hasEdge("phr_2", "phr_5");

          // Test 5: Reverse Two-Click Connection (Click IN on phr_3, release, Click Node Bubble on phr_0)
          const nEls5 = Array.from(doc.querySelectorAll("#bpNodesContainer .bp-node"));
          const p3In = nEls5[3].querySelector(".bp-pin-hit-in");
          const c3In = centerOf(p3In), c0Bubble = centerOf(nEls5[0].querySelector(".bp-node-header"));
          p3In.dispatchEvent(new rt.MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0, clientX: c3In.x, clientY: c3In.y }));
          rt.dispatchEvent(new rt.MouseEvent("mouseup", { bubbles: true, button: 0, clientX: c3In.x, clientY: c3In.y }));
          nEls5[0].dispatchEvent(new rt.MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0, clientX: c0Bubble.x, clientY: c0Bubble.y }));
          results.test5_reverse_twoclick_in_to_bubble = hasEdge("phr_0", "phr_3");

          // Test 6: Click SVG Wire Hit-Path to Disconnect (phr_0 -> phr_3)
          const hitEl = doc.querySelector('.bp-edge-hit[data-from="phr_0"][data-to="phr_3"]');
          hitEl?.dispatchEvent(new rt.MouseEvent("click", { bubbles: true, cancelable: true }));
          results.test6_click_wire_disconnect = Boolean(hitEl) && !hasEdge("phr_0", "phr_3");

          // Test 7: Undo & Redo restores and reapplies the disconnect + 24px Grid Alignment check
          rt.undoQuestOrDialogGraph();
          const undoRestored = hasEdge("phr_0", "phr_3");
          rt.redoQuestOrDialogGraph();
          const redoRemoved = !hasEdge("phr_0", "phr_3");
          doc.getElementById("btnSnapAllNodesToGrid")?.click();
          const allSnapped24 = (_qg.currentGraph.nodes || []).every((n) => n.x % 24 === 0 && n.y % 24 === 0);
          results.test7_undo_redo_and_grid24 = undoRestored && redoRemoved && allSnapped24;

          // Test 8: SDK Best Practices UI checks (Resizable textareas, Debug Console Input, Graph Softlock Validator, Zero Emojis in DOM)
          const allTextareasResizable = Array.from(doc.querySelectorAll("#tab-quests textarea")).every((ta) => getComputedStyle(ta).resize !== "none");
          const consoleInputExists = Boolean(doc.getElementById("v010ConsoleCmdInput"));
          const valRes = await rt.validateCurrentStudioGraph();
          const bodyEmojis = (doc.body.innerText || "").match(/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}]/gu) || [];
          // Verify Quest Template dropdown options & Apply button on a task node
          rt.studioQuestGraphInternals.activeSubTab = "tasks";
          const taskNode = { id: "esc_wolf_test_qa", title_en: "Initial Title" };
          let tplTestPassed = false;
          await rt.selectBlueprintNode(taskNode);
          const tplSel = doc.getElementById("qiTemplateSelect");
          const optTexts = tplSel ? Array.from(tplSel.options).map((o) => o.textContent.trim()).filter(Boolean) : [];
          if (tplSel && optTexts.length >= 5 && optTexts.some((t) => t.includes("Wolf"))) {
            tplSel.value = "wolf_carpark_box";
            doc.getElementById("btnApplyQuestTpl")?.click();
            await new Promise((r) => timers.setTimeout(r, 150));
            const titleVal = doc.getElementById("qiTitleEn")?.value || "";
            tplTestPassed = titleVal.includes("Wolf");
          }
          results.test8_sdk_best_practices_ui = Boolean(allTextareasResizable && consoleInputExists && valRes && typeof valRes.error_count === "number" && bodyEmojis.length === 0 && tplTestPassed);

          // Test 9: Tab 2 (3D Map), Tab 3 (3D OGF Viewer), Tab 4 (.db0 Pack), Tab 5 (Handbook) Full Viewport & Zero-German Check
          rt.switchTab("map");
          rt.dispatchEvent(new rt.Event("resize"));
          await new Promise((r) => timers.setTimeout(r, 350));
          let sdk3dPlaceOk = false;
          if (typeof rt.placeStudio3DObject === "function") {
            const pRes = await rt.placeStudio3DObject({
              x: -146.5,
              y: -19.8,
              z: -145.2,
              section: "quest_case_01",
              mesh: "dynamics\\equipments\\quest\\box_black.ogf",
              category: "item"
            });
            await new Promise((r) => timers.setTimeout(r, 250));
            const count3D = rt.studioPlacementGroup3D ? rt.studioPlacementGroup3D.children.length : 0;
            const gizmoOk = Boolean(rt.transformControl && rt.transformControl.object);
            sdk3dPlaceOk = Boolean(pRes && pRes.ok && count3D >= 1 && gizmoOk);
            if (pRes && pRes.ok && typeof rt.deleteSelectedStudio3DObject === "function") {
              await rt.deleteSelectedStudio3DObject();
            }
          }
          const mapCanvasEl = doc.querySelector("#mapCanvas canvas");
          const mapRect = mapCanvasEl ? mapCanvasEl.getBoundingClientRect() : { width: 0, height: 0 };
          const mapParentRect = doc.getElementById("mapCanvas")?.getBoundingClientRect() || { width: 0, height: 0 };
          results.test9_tab2_map_full_viewport = Boolean(
            mapRect.width >= mapParentRect.width - 4 &&
            mapRect.height >= mapParentRect.height - 4 &&
            mapRect.width > 700 &&
            sdk3dPlaceOk
          );

          rt.switchTab("ogf");
          if (typeof rt.searchOgfList === "function") await rt.searchOgfList();
          if (typeof rt.loadOgfModel === "function") {
            await rt.loadOgfModel("dynamics/weapons/wpn_ak74/wpn_ak74.ogf");
          }
          await new Promise((r) => timers.setTimeout(r, 400));
          const ogfCanvasEl = doc.querySelector("#ogfCanvas canvas");
          const ogfRect = ogfCanvasEl ? ogfCanvasEl.getBoundingClientRect() : { width: 0, height: 0 };
          const ogfParentRect = doc.getElementById("ogfCanvas")?.getBoundingClientRect() || { width: 0, height: 0 };
          const ogfInspText = doc.getElementById("ogfInspector")?.innerText || "";
          const ogfTabText = doc.getElementById("tab-ogf")?.innerText || "";
          results.test10_tab3_ogf_full_viewport_and_mesh = Boolean(
            ogfRect.width >= ogfParentRect.width - 4 &&
            ogfRect.height >= ogfParentRect.height - 4 &&
            ogfRect.width > 700 &&
            /19[,.]450/.test(ogfInspText) &&
            !/Modelle|Echte|suchen|Durchsuchen/i.test(ogfTabText)
          );

          rt.switchTab("pack");
          await new Promise((r) => timers.setTimeout(r, 150));
          const packText = doc.getElementById("tab-pack")?.innerText || "";
          rt.switchTab("howto");
          await new Promise((r) => timers.setTimeout(r, 150));
          const howtoText = doc.getElementById("tab-howto")?.innerText || "";
          results.test11_tab4_and_tab5_clean_en_ru = Boolean(
            packText.includes("Direct .db0 Mod Archive Builder") &&
            howtoText.includes("Keyboard & Mouse Shortcuts") &&
            !/Quell-Ordner|Modulare|Komplettes|Danksagungen/i.test(packText + " " + howtoText)
          );

          // Test 12: Verify all 8 user-reported Quest & 3D fixes in live Gecko DOM
          rt.switchTab("quests");
          rt.studioQuestGraphInternals.activeSubTab = "story";
          await rt.loadCampaignGraph?.("tm_escape.ltx");
          await new Promise((r) => timers.setTimeout(r, 250));
          const campLabels = Array.from(doc.getElementById("qCampaignSelect")?.options || []).map((o) => o.textContent.trim());
          const noRawTmNames = campLabels.length >= 25 && campLabels.every((lbl) => !lbl.startsWith("tm_"));

          const beforeTplTitle = doc.getElementById("qiTitleEn")?.value || "";
          const tplSel2 = doc.getElementById("qiTemplateSelect");
          if (tplSel2 && tplSel2.options.length > 1) {
            tplSel2.selectedIndex = 1;
            tplSel2.dispatchEvent(new rt.Event("change", { bubbles: true }));
          }
          const afterTplChangeOnly = doc.getElementById("qiTitleEn")?.value || "";
          const templateWaitForApply = beforeTplTitle === afterTplChangeOnly;

          doc.getElementById("btnAddQuestNode")?.click();
          await new Promise((r) => timers.setTimeout(r, 350));
          const selCard = doc.querySelector("#bpNodesContainer .bp-node.selected");
          const overlaps = (_qg.currentGraph.nodes || []).filter((n) => {
            if (!_qg.selectedQuestNode || n.id === _qg.selectedQuestNode.id) return false;
            return Math.abs((n.x || 0) - (rt.studioQuestGraphInternals.selectedQuestNode.x || 0)) < 240 && Math.abs((n.y || 0) - (rt.studioQuestGraphInternals.selectedQuestNode.y || 0)) < 95;
          });
          const newNodeNoOverlap = Boolean(selCard && rt.studioQuestGraphInternals.selectedQuestNode && overlaps.length === 0);

          if (typeof rt.spawnQuestTargetIn3DWorld === "function") {
            await rt.spawnQuestTargetIn3DWorld();
          } else {
            doc.getElementById("btnSpawnQuestItem3D")?.click();
            await new Promise((r) => timers.setTimeout(r, 800));
          }
          const spawnBadgeTxt = doc.getElementById("qiSpawnLvGvBadge")?.textContent || "";
          const spawnXYZWorked = spawnBadgeTxt.includes("LVID") && spawnBadgeTxt.includes("GVID");

          const zipRes = await rt.exportSingleQuestMo2Zip?.();
          const singleMo2ZipWorked = Boolean(zipRes && zipRes.ok && String(zipRes.zip_filename || "").endsWith(".zip"));

          rt.toggleQuestLogicGuideModal?.();
          const guideModalOpen = doc.getElementById("questLogicGuideModal")?.style?.display === "flex";
          if (params.get("show_guide") !== "1") {
            rt.toggleQuestLogicGuideModal?.();
          }

          results.test12_eight_user_fixes_verified = Boolean(
            noRawTmNames &&
            templateWaitForApply &&
            newNodeNoOverlap &&
            spawnXYZWorked &&
            singleMo2ZipWorked &&
            guideModalOpen
          );
          if (!results.test12_eight_user_fixes_verified) {
            results._t12_debug = { noRawTmNames, templateWaitForApply, newNodeNoOverlap, spawnXYZWorked, singleMo2ZipWorked, guideModalOpen };
          }

          // Test 13: Godot-Style Project Manager (project.anomaly) & In-Game Lua Spawn Generator UI Modal Playtest
          const projBtn = doc.getElementById("btnV010ProjectMgr");
          projBtn?.click();
          await new Promise((r) => timers.setTimeout(r, 450));
          const projModal = doc.getElementById("v010ProjectModal");
          const projModalOpen = Boolean(projModal && projModal.style.display === "flex");
          doc.getElementById("btnRegenLuaSpawn")?.click();
          await new Promise((r) => timers.setTimeout(r, 350));
          doc.getElementById("btnSaveProjManifest")?.click();
          await new Promise((r) => timers.setTimeout(r, 350));
          const luaTxt = doc.getElementById("txtLuaSpawnPreview")?.value || "";
          const luaPreviewValid = luaTxt.includes("alife_create") && luaTxt.includes("spawn_project_entities");
          if (params.get("show_project_modal") !== "1") {
            doc.getElementById("btnCloseProjectModal")?.click();
          }
          results.test13_project_manager_and_lua_spawn_ui = Boolean(projBtn && projModalOpen && luaPreviewValid);

          // Test 14: Lua Placer in Tab 2 (Place 3D Object -> Click #btnLuaPlacerSim3D -> Real Lua 5.5 VM ALife Simulation -> Clean up)
          rt.switchTab("map");
          await new Promise((r) => timers.setTimeout(r, 350));
          const placedRes = await rt.placeStudio3DObject?.({
            x: -145.75,
            y: -19.81,
            z: -144.25,
            rot_y: 135.0,
            section: "stalker_sim_ecolog",
            mesh: "actors\\stalker_ecologist\\stalker_ecolog.ogf",
            category: "npc",
            name: "qa_lua_placer_ecolog",
            story_id: "qa_lua_placer_ecolog_sid"
          });
          await new Promise((r) => timers.setTimeout(r, 250));
          const simBtn3D = doc.getElementById("btnLuaPlacerSim3D");
          simBtn3D?.click();
          await new Promise((r) => timers.setTimeout(r, 550));
          const statusBadge3D = doc.getElementById("lblLuaPlacerStatus3D")?.textContent || "";
          const luaPlacerPassed = Boolean(
            placedRes?.ok &&
            simBtn3D &&
            statusBadge3D.includes("PASS:") &&
            statusBadge3D.includes("0 reload duplicates")
          );
          if (placedRes?.ok && placedRes?.object?.id && params.get("keep_lua_demo") !== "1") {
            rt.selectedStudioObjectId = placedRes.object.id;
            await rt.deleteSelectedStudio3DObject?.();
            rt.refreshPlacedObjectsForLevel?.(rt.currentLevel || "l01_escape");
          }
          results.test14_lua_placer_3d_to_alife_vm = luaPlacerPassed;

          const endTab = params.get("tab") || "quests";
          rt.switchTab(endTab);
          if (endTab === "ogf" && typeof rt.loadOgfModel === "function") {
            await rt.loadOgfModel("dynamics/weapons/wpn_ak74/wpn_ak74.ogf");
          }
          if (params.get("show_guide") === "1" && doc.getElementById("questLogicGuideModal")?.style?.display !== "flex") {
            rt.toggleQuestLogicGuideModal?.();
          }
          if (endTab === "map") {
            rt.dispatchEvent(new rt.Event("resize"));
            await new Promise((r) => timers.setTimeout(r, 2500));
          } else {
            await new Promise((r) => timers.setTimeout(r, 400));
          }

          // Paket AO: honest append -- a lost QA result must toast,
          // not vanish (was a silent raw fetch).
          await rt.appendStudioLog?.("INFO",
            "QA_AUTO_RESULT:" + JSON.stringify(results),
            "QA_AUTO_RESULT:" + JSON.stringify(results), "qa_auto");
        } catch (err) {
          await rt.appendStudioLog?.("ERROR",
            "QA_AUTO_ERROR:" + String(err && err.stack || err),
            "QA_AUTO_ERROR:" + String(err), "qa_auto");
        }
      }, 900);
    }
    const reqDrawer = params.get("drawer");
    if (reqDrawer === "landscape") {
      const d = doc.getElementById("landscapeDrawer");
      if (d) d.style.display = "block";
    }
    // Wait until CFORM level 3D geometry is loaded before applying camera/grass/play QA params
    if (params.get("cam") || params.get("grass") === "1" || params.get("play") === "1") {
      let tries = 0;
      const pollTimer = timers.setInterval(() => {
        tries++;
        const ready = Boolean(getCformMeshes() && getCformMeshes()[0] && rt.mapCamera && rt.mapControls);
        if (ready || tries > 35) {
          timers.clearInterval(pollTimer);
          const camStr = params.get("cam");
          if (camStr && rt.mapCamera && rt.mapControls) {
            const nums = camStr.split(",").map(Number);
            if (nums.length >= 6) {
              rt.mapCamera.position.set(nums[0], nums[1], nums[2]);
              rt.mapControls.target.set(nums[3], nums[4], nums[5]);
              rt.mapControls.update();
            }
          }
          if (params.get("grass") === "1" && typeof rt.toggleRealTexturesAndGrass === "function") {
            rt.toggleRealTexturesAndGrass(true);
          }
          if (params.get("play") === "1") {
            rt.showStudioToast?.(
              "Play-in-Engine UI was removed in v0.2. Use the standalone live-engine smoke CLI for engine tests.",
              true);
          }
        }
      }, 150);
    }
  }

  function runStudioWebQA() {
    const workspaces = Array.from(doc.querySelectorAll(".workspace"));
    const visibleWorkspaces = workspaces.filter((w) => getComputedStyle(w).display !== "none");
    const navBtns = Array.from(doc.querySelectorAll(".nav-btn"));
    const canvas = doc.getElementById("mapCanvas");
    const rect = canvas ? canvas.getBoundingClientRect() : { width: 0, height: 0 };
    return {
      ok: visibleWorkspaces.length === 1 && navBtns.length === 8,
      totalWorkspaces: workspaces.length,
      visibleWorkspaceCount: visibleWorkspaces.length,
      activeWorkspaceId: visibleWorkspaces[0] ? visibleWorkspaces[0].id : null,
      navButtonsCount: navBtns.length,
      navButtonLabels: navBtns.map((b) => b.textContent.trim()),
      mapCanvasSize: { width: Math.round(rect.width), height: Math.round(rect.height) },
      hasEdenToolbar: !!doc.getElementById("btnToggleDirector"),
      hasLandscapeToolbar: !!doc.getElementById("btnToggleLandscape"),
      hasLandscapeDrawer: !!doc.getElementById("landscapeDrawer"),
    };
  }


  return { handleUrlParamsAndQA, runStudioWebQA };
}

if (typeof window !== "undefined" && !window.createStudioWebQa) {
  window.createStudioWebQa = createStudioWebQa;
}

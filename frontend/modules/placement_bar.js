/** frontend/modules/placement_bar.js (M2.3 placement split)
 * World-tab 3D placement bar (left pane) + placed-objects inspector bar
 * (right pane) + custom .OGF import box. Builds the §4.1-compliant toolbar
 * DOM and wires every button to `window.*` placement actions.
 */
"use strict";

const MAX_OGF_UPLOAD_BYTES = 44 * 1024 * 1024;

function tr(key) {
  const v010 = window.I18N_V010 || {};
  const dict = v010[window.currentLang] || v010.en || {};
  if (Object.prototype.hasOwnProperty.call(dict, key)) return String(dict[key]);
  if (v010.en && Object.prototype.hasOwnProperty.call(v010.en, key)) return String(v010.en[key]);
  return key;
}

const TOPBAR_KEY_TO_PRESET = {
  "quest_box": "quest_case_01|dynamics\\equipments\\quest\\box_black.ogf|item",
  "pda": "device_pda_1|dynamics\\devices\\dev_pda\\dev_pda.ogf|item",
  "ecolog": "stalker_sim_ecolog|actors\\stalker_ecologist\\stalker_ecolog.ogf|npc",
  "ak74": "wpn_ak74|dynamics\\weapons\\wpn_ak74\\wpn_ak74.ogf|weapon",
  "medusa": "af_medusa|dynamics\\artefacts\\af_medusa.ogf|artefact",
  "stash": "inv_backpack|dynamics\\equipments\\sumka1.ogf|stash",
  // Toolbar-Quick-Presets (placePresetSelect in index.html) 1:1 abbilden,
  // sonst platzierte der Place-Modus das Default-Preset statt der Auswahl.
  "stalker": "sim_default_stalker_0|actors/stalker_neutral/stalker_neutral_1.ogf|npc",
  "bandit": "sim_default_bandit_0|actors/stalker_bandit/stalker_bandit_1.ogf|npc",
  "boar": "boar_normal|monsters/boar/boar.ogf|mutant",
  "medkit": "medkit|dynamics/devices/dev_medkit/dev_medkit.ogf|item",
  "box": "box_wood_01|dynamics/box/box_wood_01.ogf|item",
  "smart_terrain": "smart_terrain||logic",
  "anomaly": "zone_mine_gravitational_weak||logic",
  "clone": "__clone_selected__"
};

// M3.2 Place palette: palette pick wins over every other preset source.
function getActivePlacementSpec() {
  const palette = window.studioPlacePaletteSpec;
  if (palette && palette.mesh) {
    return { section: palette.section || "", mesh: palette.mesh, category: palette.category || "item" };
  }
  if (window.quest3DPickState && window.quest3DPickState.active) {
    return {
      section: window.quest3DPickState.itemSection || window.quest3DPickState.targetSection || "quest_target",
      mesh: window.quest3DPickState.itemMesh || "dynamics\\equipments\\quest\\box_black.ogf",
      category: "quest_target"
    };
  }
  const topSel = document.getElementById("placePresetSelect");
  const topKey = topSel?.value;
  if (topKey === "clone") {
    const spec = typeof window.getSelectedSpawnPlacementSpec === "function"
      ? window.getSelectedSpawnPlacementSpec()
      : null;
    return spec || { section: "", mesh: "", category: "clone", cloneUnavailable: true };
  }
  if (topKey && TOPBAR_KEY_TO_PRESET[topKey] && TOPBAR_KEY_TO_PRESET[topKey] !== "__clone_selected__") {
    const [section, mesh, category] = TOPBAR_KEY_TO_PRESET[topKey].split("|");
    return { section, mesh: mesh || "", category: category || "item" };
  }
  const selEl = document.getElementById("selPlacePreset");
  const val = selEl?.value || "quest_case_01|dynamics\\equipments\\quest\\box_black.ogf|item";
  const [section, mesh, category] = val.split("|");
  return { section: section || "quest_case_01", mesh: mesh || "dynamics\\equipments\\quest\\box_black.ogf", category: category || "item" };
}

window.getActivePlacementSpec = getActivePlacementSpec;
window.MAX_OGF_UPLOAD_BYTES = MAX_OGF_UPLOAD_BYTES;

function inject3DPlacementBar() {
  const mapTab = document.getElementById("tab-map");
  if (!mapTab || document.getElementById("v010PlacementBar")) return;
  const leftSidebar = mapTab.querySelector(".sidebar");
  const inspBody = mapTab.querySelector(".sidebar-right .inspector-body");
  if (!leftSidebar || !inspBody) return;

  const shellStyle =
    "display:flex;flex-direction:column;gap:6px;padding:10px;background:#202326;border:1px solid #174b50;border-left:3px solid #8ab8b8;font-size:11.5px;";

  // M3.2 / EDITOR_UX_GUIDELINES §2.3: placement presets live in the left
  // pane (with Place palette); selection multi-tools stay in the Inspector.
  const leftBar = document.createElement("div");
  leftBar.id = "v010PlacementBar";
  leftBar.className = "stat-card";
  leftBar.style.cssText = shellStyle + "margin:6px 8px;";
  leftBar.innerHTML = `
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <strong style="color:#8ab8b8;">${tr("place_bar_title")}</strong>
            <span style="font-size:10px;color:#7d8a5f;font-family:monospace;">SDK 0.7 OGF + Raycast</span>
          </div>
          <select id="selPlacePreset" class="search-box" style="width:100%;padding:4px 6px;font-size:11px;">
            <option value="quest_case_01|dynamics\equipments\quest\box_black.ogf|item">Quest Box: Supply Case (quest_case_01)</option>
            <option value="device_pda_1|dynamics\devices\dev_pda\dev_pda.ogf|item">Quest PDA: Stalker PDA (device_pda_1)</option>
            <option value="stalker_sim_ecolog|actors\stalker_ecologist\stalker_ecolog.ogf|npc">NPC: Ecolog Stalker (stalker_sim_ecolog)</option>
            <option value="sim_default_duty_2|actors\stalker_dolg\stalker_dolg_2.ogf|npc">NPC: Duty Veteran (sim_default_duty_2)</option>
            <option value="wpn_ak74|dynamics\weapons\wpn_ak74\wpn_ak74.ogf|weapon">Weapon: AK-74 (wpn_ak74)</option>
            <option value="af_medusa|dynamics\artefacts\af_medusa.ogf|artefact">Artefact: Jellyfish (af_medusa)</option>
            <option value="inv_backpack|dynamics\equipments\sumka1.ogf|stash">Stash: Backpack (inv_backpack)</option>
          </select>
          <button class="btn" id="btnInteractivePlace3D" style="padding:5px 8px;font-size:11px;border-color:#7d8a5f;color:#7d8a5f;font-weight:600;">Click-to-Place on Terrain (R)</button>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:5px;">
            <button class="btn primary" id="btnPlace3DObj" style="padding:5px 8px;font-size:11px;" title="Place 3D object right onto terrain at camera crosshair">${tr("btn_place_obj")}</button>
            <button class="btn" id="btnMove3DObj" style="padding:5px 8px;font-size:11px;">${tr("btn_move_obj")}</button>
            <button class="btn" id="btnRot3DObj" style="padding:5px 8px;font-size:11px;" title="Rotate +45 deg and scale x1.15 (single selection). Warning: scale is editor-only -- the engine spawn has no scale, the object spawns at scale 1 in-game.">${tr("btn_rot_obj")}</button>
            <button class="btn" id="btnDel3DObj" style="padding:5px 8px;font-size:11px;border-color:#b96a55;color:#d29a86;">${tr("btn_del_obj")}</button>
          </div>
          <div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center;">
            <label style="display:inline-flex;align-items:center;gap:5px;color:#a3a49b;cursor:pointer;font-size:11px;">
              <input type="checkbox" id="chkGridSnap3D" checked> ${tr("lbl_snap_grid")}
            </label>
            <label style="display:inline-flex;align-items:center;gap:5px;color:#a3a49b;cursor:pointer;font-size:11px;">
              <input type="checkbox" id="chkCformSnap3D" checked> ${tr("lbl_snap_cform")}
            </label>
            <button class="btn" id="btnSnapSelectedGround3D" style="padding:2px 7px;font-size:10.5px;margin-left:auto;border-color:#7d8a5f;color:#a9b287;" title="Snap selected 3D object or spawn onto terrain surface (Shortcut: G)">Snap to Ground (G)</button>
          </div>
          <div style="display:grid;grid-template-columns:1fr auto;gap:5px;">
            <input type="text" id="inpPlacedSearch" class="search-box" placeholder="Search placed objects (name / section / type / group)..." style="padding:4px 6px;font-size:11px;">
            <select id="selPlacedGroupFilter" class="search-box" title="Filter by editor group/layer" style="padding:4px 6px;font-size:11px;max-width:150px;">
              <option value="">All groups</option>
            </select>
          </div>
        `;
  const placePalette = document.getElementById("placePalette");
  if (placePalette && placePalette.parentNode === leftSidebar) {
    leftSidebar.insertBefore(leftBar, placePalette.nextSibling);
  } else {
    leftSidebar.appendChild(leftBar);
  }

  const inspBar = document.createElement("div");
  inspBar.id = "v010PlacementInspectorBar";
  inspBar.className = "stat-card";
  inspBar.style.cssText = shellStyle;
  inspBar.innerHTML = `
          <div id="lblPlacedSelection" style="font-size:10.5px;color:#a3a49b;">No placed object selected. Use the left Outliner or viewport.</div>
          <div id="lblPlacedScaleWarning" style="display:none;font-size:10.5px;color:#d6a055;border:1px solid #c58a3a;background:#4a3a20;border-radius:4px;padding:4px 6px;"></div>
          <label style="display:inline-flex;align-items:center;gap:5px;color:#a3a49b;cursor:pointer;font-size:11px;" title="Layer filter: non-matching placed objects are hidden in the 3D viewport (not deleted)">
            <input type="checkbox" id="chkPlacedHideFiltered"> Hide non-matching in 3D (layer filter)
          </label>
          <div style="display:grid;grid-template-columns:1fr auto;gap:5px;">
            <input type="text" id="inpPlacedGroup" class="search-box" list="dlPlacedGroups" placeholder="Group / layer for selected (e.g. Promzone Base)..." maxlength="64" style="padding:4px 6px;font-size:11px;">
            <datalist id="dlPlacedGroups"></datalist>
            <button class="btn" id="btnSetPlacedGroup" style="padding:4px 8px;font-size:11px;border-color:#8ab8b8;color:#8ab8b8;" title="Assign all selected placed objects to this group (persisted, atomic; empty = ungrouped). New placements also use it.">Set Group</button>
          </div>
          <details id="placedMultiEdit" style="border:1px solid #174b50;border-radius:6px;padding:8px;margin-top:6px;background:#1d2123;">
            <summary style="cursor:pointer;color:#8ab8b8;font-size:11px;font-weight:600;">Multi-edit (collapsed)</summary>
            <div style="display:grid;grid-template-columns:auto 1fr 1fr 1fr auto;gap:5px;align-items:center;" title="Move all selected placed objects by this delta in metres (atomic, one undo step; locked groups refuse). Duplicate uses the same Δ fields as copy offset.">
              <span style="font-size:10.5px;color:#a3a49b;">Move Δ</span>
            <input type="text" inputmode="decimal" id="inpPlacedMoveDx" class="search-box" value="0" step="0.5" title="Delta X (metres)" style="padding:4px 6px;font-size:11px;min-width:0;">
            <input type="text" inputmode="decimal" id="inpPlacedMoveDy" class="search-box" value="0" step="0.5" title="Delta Y / height (metres)" style="padding:4px 6px;font-size:11px;min-width:0;">
            <input type="text" inputmode="decimal" id="inpPlacedMoveDz" class="search-box" value="0" step="0.5" title="Delta Z (metres)" style="padding:4px 6px;font-size:11px;min-width:0;">
            <button class="btn" id="btnMovePlacedGroup" style="padding:4px 8px;font-size:11px;border-color:#a9c8c4;color:#a9c8c4;">Move Selected</button>
          </div>
          <div style="display:grid;grid-template-columns:auto 1fr auto;gap:5px;align-items:center;" title="Rotate all selected placed objects around their selection centre (mean X/Z, height unchanged) by this angle; each object's yaw turns by the same angle. Atomic, one undo step; locked groups refuse.">
            <span style="font-size:10.5px;color:#a3a49b;">Rotate Δ°</span>
            <input type="text" inputmode="decimal" id="inpPlacedRotateDeg" class="search-box" value="45" step="15" title="Rotation angle (degrees, around the selection centre)" style="padding:4px 6px;font-size:11px;min-width:0;">
            <button class="btn" id="btnRotatePlacedGroup" style="padding:4px 8px;font-size:11px;border-color:#d6a055;color:#d6a055;">Rotate Selected</button>
          </div>
          <div style="display:grid;grid-template-columns:auto 1fr 1fr;gap:5px;align-items:center;" title="Align/Distribute act on the object origin along the chosen axis (no mesh-edge alignment). Atomic, one undo step; locked groups refuse.">
            <span style="font-size:10.5px;color:#a3a49b;">Align axis</span>
            <select id="selPlacedAlignAxis" class="search-box" title="Axis for Align/Distribute (object origin)" style="padding:4px 6px;font-size:11px;min-width:0;">
              <option value="x">X</option>
              <option value="y">Y (height)</option>
              <option value="z">Z</option>
            </select>
            <select id="selPlacedAlignMode" class="search-box" title="Align target: selection minimum, mean (centre of origins) or maximum along the axis" style="padding:4px 6px;font-size:11px;min-width:0;">
              <option value="min">to Min</option>
              <option value="mean" selected>to Centre (mean)</option>
              <option value="max">to Max</option>
            </select>
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:5px;">
            <button class="btn" id="btnAlignPlacedGroup" style="padding:4px 8px;font-size:11px;border-color:#8ab8b8;color:#a9c8c4;" title="Align all selected placed objects (at least 2) to the same axis coordinate of their object origin -- min, mean or max of the selection. Atomic, one undo step; locked groups refuse.">Align Selected</button>
            <button class="btn" id="btnDistributePlacedGroup" style="padding:4px 8px;font-size:11px;border-color:#8ab8b8;color:#a9c8c4;" title="Distribute all selected placed objects (at least 3) evenly along the axis between the current extremes; endpoints stay, order is kept. Atomic, one undo step; locked groups refuse.">Distribute Selected</button>
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:5px;">
            <button class="btn" id="btnDuplicatePlacedGroup" style="padding:4px 8px;font-size:11px;border-color:#a9b287;color:#a9b287;" title="Duplicate all selected placed objects, offset by the Move Δ values above (0/0/0 = copies on top, then Move Selected). Copies get fresh ids/names; story_id is cleared on copies so it stays unique. Atomic, one undo step; locked groups refuse. The copies become the selection.">Duplicate Selected</button>
            <button class="btn" id="btnDeletePlacedGroup" style="padding:4px 8px;font-size:11px;border-color:#b96a55;color:#d29a86;" title="Delete all selected placed objects (atomic, one undo step; locked groups refuse the whole delete).">Delete Selected</button>
          </div>
          </details>
          <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:5px;">
            <button class="btn" id="btnCopyPlacedGroup" style="padding:4px 8px;font-size:11px;border-color:#8ab8b8;color:#a9c8c4;" title="Copy all selected placed objects to the studio clipboard (Ctrl+C). The clipboard survives a level switch and a browser restart (stored in this browser only), so a built base can be pasted into another level later. story_id and AI ids are not copied.">Copy Selected</button>
            <button class="btn" id="btnPastePlacedGroup" style="padding:4px 8px;font-size:11px;border-color:#8ab8b8;color:#a9c8c4;" title="Paste the clipboard into this level, offset by the Move Δ values above (Ctrl+V). Pasted objects get fresh ids/names, story_id stays cleared, AI ids are rebound at the paste position. Atomic, one undo step; locked target groups refuse. The pasted objects become the selection.">Paste</button>
            <button class="btn" id="btnSelectAllPlaced" style="padding:4px 8px;font-size:11px;" title="Select all placed objects matching the current search/group filter on this level (Ctrl+A). Clear the filter to select everything on the level.">Select All</button>
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:5px;">
            <button class="btn" id="btnHidePlacedGroup" style="padding:4px 8px;font-size:11px;" title="Hide the selected placed objects in the 3D viewport (editor only, persisted, one undo step). They stay in the Outliner and in exports. Show them again with Solo/Show All or Undo.">Hide Selected</button>
            <button class="btn" id="btnSoloPlacedGroup" style="padding:4px 8px;font-size:11px;" title="Solo: show only the selected placed objects in 3D, hide every other placed object on this level (editor only, persisted, one undo step). Hidden objects stay in the Outliner and in exports.">Solo Selected</button>
            <button class="btn" id="btnShowAllPlaced" style="padding:4px 8px;font-size:11px;" title="Show all placed objects on this level in 3D again (clears per-object hide; group hide below is separate). Editor only, one undo step.">Show All</button>
          </div>
          <div id="lblPlacedHiddenCount" style="display:none;font-size:10.5px;color:#a3a49b;"></div>
          <div id="placedGroupStateBox" style="border:1px solid #174b50;background:#1d2123;border-radius:6px;padding:7px;display:flex;flex-direction:column;gap:5px;">
            <div style="font-size:11px;font-weight:700;color:#8ab8b8;">Group visibility / lock (editor only)</div>
            <div id="lblPlacedGroupStateTarget" style="font-size:10.5px;color:#a3a49b;">Pick a group in the left group filter to hide or lock it. Hidden/locked objects still export.</div>
            <div style="display:flex;gap:12px;flex-wrap:wrap;">
              <label style="display:inline-flex;align-items:center;gap:5px;color:#bdbcb2;cursor:pointer;font-size:11px;" title="Hide this group in the 3D viewport (persisted per level+group). Objects stay in the Outliner and in exports.">
                <input type="checkbox" id="chkPlacedGroupHidden" disabled> Hide group in 3D
              </label>
              <label style="display:inline-flex;align-items:center;gap:5px;color:#bdbcb2;cursor:pointer;font-size:11px;" title="Lock this group: its objects cannot be moved, renamed, reassigned or deleted until unlocked (persisted per level+group, enforced by the backend). Objects still export.">
                <input type="checkbox" id="chkPlacedGroupLocked" disabled> Lock group
              </label>
            </div>
          </div>
          <div id="placedQuestBindBox" style="border:1px solid #c58a3a;background:#1d2123;border-radius:6px;padding:7px;display:flex;flex-direction:column;gap:5px;">
            <div style="font-size:11px;font-weight:700;color:#d6a055;">Quest Binding (selected object / spawn)</div>
            <div id="placedQuestBindStatus" style="font-size:11px;color:#bdbcb2;">Select a placed object or spawn to see bound quests.</div>
            <div style="display:flex;gap:5px;">
              <select id="selBindQuestNode" class="search-box" style="flex:1;font-size:11px;padding:4px;min-width:0;">
                <option value="">-- Bind quest node to selection --</option>
              </select>
              <button class="btn" id="btnBindQuestToSelected" style="padding:4px 8px;font-size:11px;border-color:#c58a3a;color:#d6a055;white-space:nowrap;">Bind</button>
            </div>
          </div>
          <div style="display:grid;grid-template-columns:1fr auto;gap:5px;margin-top:2px;">
            <button class="btn primary" id="btnLuaPlacerSim3D" style="padding:5px 8px;font-size:11px;background:#3e4630;border-color:#7d8a5f;color:#e9e7de;font-weight:700;" title="Compile placed 3D objects to Lua .script and run ALife VM spawn simulation">Lua Placer: Build &amp; Simulate ALife (.script)</button>
            <button class="btn" id="btnOpenLuaPlacerCode3D" style="padding:5px 8px;font-size:11px;border-color:#8ab8b8;color:#a9c8c4;" title="Open generated Lua spawn script in Project Manager">View Lua</button>
          </div>
          <div id="lblLuaPlacerStatus3D" style="font-size:10.5px;color:#a9b287;font-family:monospace;display:none;padding:4px 6px;background:#2e3527;border:1px solid #51583b;border-radius:4px;"></div>
        `;
  inspBody.insertBefore(inspBar, inspBody.children[1] || inspBody.firstChild);

  document.getElementById("selPlacePreset")?.addEventListener("change", (ev) => {
    const val = ev.target.value || "";
    const [, mesh] = val.split("|");
    const topSel = document.getElementById("placePresetSelect");
    if (topSel) topSel.value = "";
    if (mesh) window.ensureGhostMeshLoaded(mesh);
  });

  document.getElementById("placePresetSelect")?.addEventListener("change", (ev) => {
    const key = ev.target.value;
    const mapped = TOPBAR_KEY_TO_PRESET[key];
    const sel = document.getElementById("selPlacePreset");
    if (mapped && mapped !== "__clone_selected__" && sel) {
      for (let i = 0; i < sel.options.length; i++) {
        if (sel.options[i].value === mapped) {
          sel.selectedIndex = i;
          break;
        }
      }
      const [, mesh] = mapped.split("|");
      if (mesh) window.ensureGhostMeshLoaded(mesh.replace(/\//g, "\\"));
    }
  });

  document.getElementById("btnInteractivePlace3D")?.addEventListener("click", () => {
    const nextMode = window.editorMode === "place" ? "translate" : "place";
    if (typeof window.setGizmoMode === "function") {
      window.setGizmoMode(nextMode);
    }
  });

  document.getElementById("chkGridSnap3D")?.addEventListener("change", (ev) => {
    const gSel = document.getElementById("gridSnapSelect");
    const mode = ev.target.checked ? "0.5" : "off";
    if (gSel) gSel.value = mode;
    if (typeof window.applyGridSnap === "function") window.applyGridSnap(mode);
  });
  document.getElementById("btnSnapSelectedGround3D")?.addEventListener("click", () => {
    if (typeof window.snapSelectedSpawnToGround === "function") window.snapSelectedSpawnToGround();
  });
  document.getElementById("btnPlace3DObj")?.addEventListener("click", () => window.placeStudio3DObject());
  document.getElementById("btnMove3DObj")?.addEventListener("click", () => window.moveSelectedStudio3DObject(2.0, 0.0, 2.0));
  document.getElementById("btnRot3DObj")?.addEventListener("click", () => window.rotateSelectedStudio3DObject(45.0, 1.15));
  document.getElementById("btnDel3DObj")?.addEventListener("click", () => window.deleteSelectedStudio3DObject());
  document.getElementById("btnLuaPlacerSim3D")?.addEventListener("click", () => window.runLuaPlacerSimulation());
  document.getElementById("btnOpenLuaPlacerCode3D")?.addEventListener("click", () => window.openProjectManagerModal());
  // Paket I: placed-object search/group/layer + quest binding.
  let _placedSearchTimer = null;
  const syncPlacedOutlinerAndViewport = () => {
    window.renderPlacedList?.();
    window.renderPlaced3DObjectsOnMap();
  };
  document.getElementById("inpPlacedSearch")?.addEventListener("input", () => {
    clearTimeout(_placedSearchTimer);
    _placedSearchTimer = setTimeout(syncPlacedOutlinerAndViewport, 150);
  });
  document.getElementById("selPlacedGroupFilter")?.addEventListener("change", () => {
    syncPlacedOutlinerAndViewport();
  });
  document.getElementById("chkPlacedHideFiltered")?.addEventListener("change", () => {
    window.renderPlaced3DObjectsOnMap();
  });
  document.getElementById("btnSetPlacedGroup")?.addEventListener("click", () => {
    window.setSelectedPlacedGroup?.();
  });
  document.getElementById("btnMovePlacedGroup")?.addEventListener("click", () => {
    window.moveSelectedPlacedGroup?.();
  });
  document.getElementById("btnRotatePlacedGroup")?.addEventListener("click", () => {
    window.rotateSelectedPlacedGroup?.();
  });
  document.getElementById("btnAlignPlacedGroup")?.addEventListener("click", () => {
    window.alignSelectedPlacedGroup?.();
  });
  document.getElementById("btnDistributePlacedGroup")?.addEventListener("click", () => {
    window.distributeSelectedPlacedGroup?.();
  });
  document.getElementById("btnDuplicatePlacedGroup")?.addEventListener("click", () => {
    window.duplicateSelectedPlacedGroup?.();
  });
  document.getElementById("btnDeletePlacedGroup")?.addEventListener("click", () => {
    window.deleteSelectedPlacedGroup?.();
  });
  document.getElementById("btnArrayPlacedGroup")?.addEventListener("click", () => {
    window.arraySelectedPlacedGroup?.();
  });
  document.getElementById("btnCopyPlacedGroup")?.addEventListener("click", () => {
    window.copySelectedPlacedGroup?.();
  });
  document.getElementById("btnPastePlacedGroup")?.addEventListener("click", () => {
    window.pastePlacedClipboard?.();
  });
  document.getElementById("btnSelectAllPlaced")?.addEventListener("click", () => {
    window.selectAllPlacedObjects?.();
  });
  document.getElementById("btnHidePlacedGroup")?.addEventListener("click", () => {
    window.setPlacedObjectVisibility?.("hide");
  });
  document.getElementById("btnSoloPlacedGroup")?.addEventListener("click", () => {
    window.setPlacedObjectVisibility?.("solo");
  });
  document.getElementById("btnShowAllPlaced")?.addEventListener("click", () => {
    window.setPlacedObjectVisibility?.("show_all");
  });
  document.getElementById("inpPlacedGroup")?.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") window.setSelectedPlacedGroup?.();
  });
  document.getElementById("chkPlacedGroupHidden")?.addEventListener("change", (ev) => {
    window.setPlacedGroupState?.({ visible: !ev.target.checked });
  });
  document.getElementById("chkPlacedGroupLocked")?.addEventListener("change", (ev) => {
    window.setPlacedGroupState?.({ locked: ev.target.checked });
  });
  document.getElementById("btnBindQuestToSelected")?.addEventListener("click", () => {
    window.bindSelectedObjectToQuest?.();
  });

  // Enhance Tab 3 (3D Asset & OGF Viewer) with Custom .ogf Import & Quest Item Preview shortcuts
  const ogfTab = document.getElementById("tab-ogf");
  if (ogfTab && !document.getElementById("v010OgfImportBox")) {
    const ogfSidebar = ogfTab.querySelector(".sidebar");
    const ogfToolbar = ogfTab.querySelector(".viewport-toolbar");
    if (ogfSidebar) {
      const impBox = document.createElement("div");
      impBox.id = "v010OgfImportBox";
      impBox.style.cssText = "padding:8px 10px;background:#202326;border-bottom:1px solid #174b50;display:flex;flex-direction:column;gap:6px;";
      impBox.innerHTML = `
          <div style="font-size:11px;font-weight:700;color:#8ab8b8;">Import Custom .OGF Model & Quest Items</div>
          <div style="display:flex;align-items:center;gap:6px;">
            <label for="inpCustomOgfFile" class="btn" style="padding:3px 8px;font-size:10.5px;cursor:pointer;white-space:nowrap;">Select .OGF File</label>
            <span id="lblCustomOgfFileName" style="font-size:10.5px;color:#a3a49b;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">No file selected</span>
            <input type="file" id="inpCustomOgfFile" accept=".ogf" style="display:none;">
          </div>
          <div style="display:flex;gap:4px;">
            <input type="text" id="inpCustomOgfRelPath" class="search-box" placeholder="dynamics/equipments/quest/my_item.ogf" style="flex:1;font-size:10.5px;padding:4px 6px;font-family:monospace;">
            <button class="btn primary" id="btnUploadCustomOgf" style="padding:4px 8px;font-size:10.5px;white-space:nowrap;">Import & View</button>
          </div>
          <div style="display:flex;gap:4px;flex-wrap:wrap;">
            <button class="btn" data-qogf="dynamics/equipments/quest/box_black.ogf" style="font-size:10px;padding:3px 6px;">Supply Box (x16)</button>
            <button class="btn" data-qogf="dynamics/equipments/quest/notes_document_case_1.ogf" style="font-size:10px;padding:3px 6px;">Field Case</button>
            <button class="btn" data-qogf="dynamics/devices/dev_pda/dev_pda.ogf" style="font-size:10px;padding:3px 6px;">Stalker PDA</button>
            <button class="btn" data-qogf="dynamics/artefacts/af_medusa.ogf" style="font-size:10px;padding:3px 6px;">Artifact</button>
          </div>
        `;
      ogfSidebar.insertBefore(impBox, ogfSidebar.children[1] || ogfSidebar.firstChild);

      impBox.querySelectorAll("[data-qogf]").forEach((b) => {
        b.addEventListener("click", () => {
          if (typeof window.loadOgfModel === "function") window.loadOgfModel(b.dataset.qogf);
        });
      });

      document.getElementById("inpCustomOgfFile")?.addEventListener("change", (ev) => {
        const f = ev.target.files?.[0];
        const lbl = document.getElementById("lblCustomOgfFileName");
        if (lbl) lbl.textContent = f ? f.name : "No file selected";
        if (f) {
          const relInp = document.getElementById("inpCustomOgfRelPath");
          if (relInp && !relInp.value.trim()) {
            relInp.value = `dynamics/equipments/quest/${f.name}`;
          }
        }
      });

      document.getElementById("btnUploadCustomOgf")?.addEventListener("click", async () => {
        const fileEl = document.getElementById("inpCustomOgfFile");
        const f = fileEl?.files?.[0];
        if (!f) {
          window.showStudioToast?.("Please select a local .ogf file first.", true);
          return;
        }
        if (f.size > MAX_OGF_UPLOAD_BYTES) {
          window.showStudioToast?.(
            `OGF file is too large (${f.size} bytes; limit ${MAX_OGF_UPLOAD_BYTES} bytes in browser upload).`,
            true);
          return;
        }
        const relPath = (document.getElementById("inpCustomOgfRelPath")?.value || `dynamics/equipments/quest/${f.name}`).trim();
        const btn = document.getElementById("btnUploadCustomOgf");
        if (btn) btn.disabled = true;
        try {
          const buf = await f.arrayBuffer();
          const bytes = new Uint8Array(buf);
          let binary = "";
          const chunkSize = 0x8000;
          for (let i = 0; i < bytes.byteLength; i += chunkSize) {
            binary += String.fromCharCode.apply(
              null, bytes.subarray(i, i + chunkSize));
          }
          const b64 = btoa(binary);
          const r = await fetch("/api/ogf/import_custom", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ rel_path: relPath, filename: f.name, base64_data: b64 }),
          });
          const d = await r.json().catch(() => null);
          if (r.ok && d && d.ok) {
            window.showStudioToast?.(`Imported custom OGF: ${d.rel_path} (${d.vertex_count} verts, ${d.face_count} tris)`, false);
            if (typeof window.searchOgfList === "function") await window.searchOgfList();
            if (typeof window.loadOgfModel === "function") await window.loadOgfModel(d.rel_path);
          } else {
            window.showStudioToast?.(
              `OGF import failed: ${window.studioBackendError(d, r.status)} -- nothing was imported.`, true);
          }
        } catch (e) {
          window.showStudioToast?.(
            `OGF import failed (${(e && e.message) || e}) -- nothing was imported.`, true);
        } finally {
          if (btn) btn.disabled = false;
        }
      });
    }

    if (ogfToolbar && !document.getElementById("btnPlaceOgfInWorld")) {
      const useBtn = document.createElement("button");
      useBtn.className = "btn primary";
      useBtn.id = "btnPlaceOgfInWorld";
      useBtn.style.cssText = "padding:4px 9px;font-size:11px;margin-left:auto;";
      useBtn.textContent = "Place in World";
      useBtn.title = "Switch to World, enter Place mode, and use this OGF as the placement mesh";
      useBtn.addEventListener("click", () => {
        const curOgf = document.getElementById("ogfTitle")?.textContent?.trim() || "";
        if (typeof window.placeIn3DWorld === "function") {
          window.placeIn3DWorld(curOgf);
        } else if (curOgf && typeof window.placePalettePick === "function") {
          const base = String(curOgf).split("/").pop().replace(/\.ogf$/i, "");
          const section = base.replace(/[^a-zA-Z0-9_]/g, "_") || "item";
          window.placePalettePick(section, curOgf, "item");
          if (typeof window.switchTab === "function") window.switchTab("map");
        }
        const qi = document.getElementById("qiItemSec");
        if (qi && curOgf) {
          const base = String(curOgf).split("/").pop().replace(/\.ogf$/i, "");
          qi.value = base.replace(/[^a-zA-Z0-9_]/g, "_") || qi.value;
        }
        if (curOgf) {
          window.showStudioToast?.(`Place in World: "${curOgf}" — click terrain to place (R)`, false);
        }
      });
      ogfToolbar.appendChild(useBtn);
    }
  }
}

window.inject3DPlacementBar = inject3DPlacementBar;

export {
  tr,
  TOPBAR_KEY_TO_PRESET,
  getActivePlacementSpec,
  inject3DPlacementBar,
  MAX_OGF_UPLOAD_BYTES,
};

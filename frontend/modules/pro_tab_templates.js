/* =========================================================================
   ANOMALY STUDIO 1.5.3 — TAB 5 / TAB 6 DOM TEMPLATES
   frontend/modules/pro_tab_templates.js  (M2.3 slice 27 of the frontend strangler split)

   Static markup for the two editable pro tabs:
     * Tab 5 — Quests, Storyline, Dialogs, String-Table & Loadscreen Tips
     * Tab 6 — Particle Preview (2D approximation)

   frontend/studio_pro_tabs.js keeps only the mount + wiring: it builds the
   workspace elements and delegates the markup to this module, which is the
   single source of truth for ids, labels, tooltips and the graph-reset
   dialog. The templates are pure strings (no DOM, no fetch), so they can be
   imported under Node and asserted without a browser.

   Usage:
     const t = createProTabTemplates();
     const el = document.createElement("div");
     el.id = "tab-quests";
     el.className = "workspace";
     el.innerHTML = t.questsTab();
     document.body.appendChild(el);

   Exposed in the browser as `window.createProTabTemplates` so the classic
   monolith builds its configured templates at call time (the deferred module
   loads before the monolith's DOMContentLoaded bootstrap).
   ========================================================================= */

export function createProTabTemplates() {
  return {
    questsTab() {
      return `      <div class="sidebar" style="width:320px;">
        <div class="search-box">
          <div style="display:flex;gap:4px;margin-bottom:8px;">
            <button class="btn primary" id="qSubTabStory" style="flex:1;padding:6px;font-size:11px;">Quests & Story</button>
            <button class="btn" id="qSubTabDialogs" style="flex:1;padding:6px;font-size:11px;">Dialogs</button>
            <button class="btn" id="btnNewDialog" style="padding:4px 9px;font-size:11px;border-color:#51583b;color:#a9b287;display:none;" title="Add a new custom dialog phrase on the dialog canvas">+ New Dialog</button>
            <button class="btn" id="qSubTabTips" style="flex:1;padding:6px;font-size:11px;">Loadscreen Tips</button>
          </div>
          <div id="qCampaignBox">
            <label style="font-size:11px;color:var(--muted);display:block;margin-bottom:4px;">Campaign / Storyline (Anomaly 1.5.3):</label>
            <select id="qCampaignSelect" class="search-box" style="margin-bottom:6px;"></select>
          </div>
          <input type="text" id="qSearchInput" class="search-box" placeholder="Search quest, title, dialog ID, or tip...">
        </div>
        <div class="list-scroll" id="qItemList"></div>
      </div>

      <div class="viewport-container" style="position:relative;overflow:hidden;background:#202326;">
        <div class="toolbar" style="justify-content:space-between;flex-wrap:wrap;gap:6px;padding:6px 12px;background:#1d2123;border-bottom:1px solid #303438;">
          <div id="qToolbarLeftCluster" style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
            <span class="badge" id="qGraphBadge" style="background:#202326;border:1px solid #174b50;color:#8ab8b8;padding:4px 8px;border-radius:5px;font-size:11px;font-weight:600;">Quests / Dialogs: loading…</span>
            <button class="btn" id="btnAddQuestNode" style="padding:4px 9px;font-size:11px;border-color:#3b4044;">+ New Node</button>
            <button class="btn" id="btnAddConditionNode" title="Add a Condition node: a condlist gate ({=functor(...)} / {+info}) that compiles into the wired quest cond_0 — not a task" style="padding:4px 9px;font-size:11px;border-color:#51583b;color:#a9b287;">+ Condition</button>
            <button class="btn" id="btnAddActionNode" title="Add an Action node: an effect list (%=functor(...)% / +info) that compiles into the wired quest on_complete/on_init — not a task" style="padding:4px 9px;font-size:11px;border-color:#51583b;color:#a9b287;">+ Action</button>
            <button class="btn" id="qValidationBadge" title="Live validation: softlocks, orphans, broken condlists, missing bound objects. Click to show/hide details + simulation order." style="padding:4px 9px;font-size:11px;border-color:#3b4044;color:#a3a49b;">Validation: …</button>
            <button class="btn" id="btnAutoLayoutGraph" title="Toggle between Compact S-Curve Flow and Left-to-Right Tree Layout (Undoable with Ctrl+Z)" style="padding:4px 9px;font-size:11px;border-color:#8ab8b8;color:#8ab8b8;background:rgba(138,184,184,0.1);">Auto-Layout (Tree / Flow)</button>
            <label title="Snap node bubbles to the 24px canvas grid while dragging" style="display:inline-flex;align-items:center;gap:4px;padding:4px 8px;border-radius:5px;background:#202326;border:1px solid #3b4044;color:#bdbcb2;font-size:11px;cursor:pointer;white-space:nowrap;">
              <input type="checkbox" id="chkSnapGraphGrid" checked style="margin:0;accent-color:#8ab8b8;" />
              <span>Grid Snap (24px)</span>
            </label>
            <button class="btn" id="btnSnapAllNodesToGrid" title="Align all current node bubbles to the 24px grid" style="padding:4px 8px;font-size:11px;border-color:#3b4044;color:#bdbcb2;">Align to Grid</button>
            <button class="btn" id="btnGraphUndo" title="Undo Graph / Layout Change (Ctrl+Z)" style="padding:4px 8px;font-size:11px;border-color:#3b4044;color:#bdbcb2;">Undo (0)</button>
            <button class="btn" id="btnGraphRedo" title="Redo Graph / Layout Change (Ctrl+Y)" style="padding:4px 8px;font-size:11px;border-color:#3b4044;color:#bdbcb2;">Redo (0)</button>
            <button class="btn" id="btnResetGraph" title="Reset the saved graph of this campaign/dialog/custom canvas back to the fresh config state (asks first, keeps a .bak backup, Ctrl+Z undoes)" style="padding:4px 8px;font-size:11px;border-color:#5b332a;color:#d29a86;">Reset Graph…</button>
          </div>
          <div id="qToolbarRightCluster" style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
            <button class="btn" id="btnOpenQuestLogicGuide" title="Open searchable X-Ray & Anomaly 1.5.3 Quest Logic, Section Fields & Condlist Command Reference" style="padding:4px 9px;font-size:11px;border-color:#51583b;color:#a9b287;background:rgba(168,85,247,0.12);font-weight:700;">? Quest Logic & Command Guide</button>
            <button class="btn primary" id="btnExportSingleQuestMo2Zip" title="Package ONLY the currently selected quest (+ strings + 3D spawns + MO2 meta.ini) into a ready-to-share Mod Organizer 2 / ModDB .zip file" style="background:#a9c8c4;border-color:#174b50;color:#174b50;font-weight:700;padding:4px 10px;font-size:11px;">Export Selected Quest (.zip)</button>
            <button class="btn primary" id="btnExportModZip" title="Package all custom quests, dialogs, strings, and 3D spawns into a Mod Organizer 2 / ModDB ready .zip file" style="background:#7d8a5f;border-color:#51583b;color:#2e3527;font-weight:700;padding:4px 10px;font-size:11px;">Export All Custom (.zip)</button>
          </div>
        </div>

        <div id="qValidationPanel" style="display:none;padding:7px 12px;background:#1d2123;border-bottom:1px solid #303438;font-size:11px;color:#bdbcb2;max-height:340px;overflow-y:auto;"></div>

        <!-- UE5-Style Node Canvas with SVG Arrows -->
        <div id="bpViewport" style="flex:1;position:relative;overflow:auto;background-image:radial-gradient(#303438 1px, transparent 1px);background-size:24px 24px;">
          <svg id="bpSvgEdges" style="position:absolute;top:0;left:0;width:3600px;height:2800px;pointer-events:none;z-index:2;"></svg>
          <div id="bpNodesContainer" style="position:relative;width:3600px;height:2800px;z-index:5;pointer-events:none;"></div>
        </div>

        <!-- Loadscreen Tips Full Table Overlay (shown when Loadscreen Tips subtab active) -->
        <div id="loadscreenTipsPanel" style="display:none;flex:1;overflow-y:auto;padding:18px;background:#1d2123;">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;">
            <div>
              <h3 style="font-size:16px;color:#8ab8b8;margin:0;">Loadscreen tips editor (ui_st_loadscreen.xml)</h3>
              <p style="font-size:12px;color:#a3a49b;margin:4px 0 0;">Search, edit, or add the loadscreen tips from the mounted configs (<code>ls_header</code>, <code>ls_tip_number</code>, <code>ls_tip_1</code> ..) directly; the badge above shows the real count.</p>
            </div>
            <button class="btn primary" id="btnNewLoadscreenTip">+ New Loadscreen Tip</button>
          </div>
          <div id="loadscreenTipsGrid" style="display:flex;flex-direction:column;gap:8px;"></div>
        </div>
      </div>

      <div class="sidebar-right" style="width:360px;">
        <div class="panel-header" id="qInspectorTitle">Quest, Logic & String Inspector</div>
        <div class="inspector-body" id="qInspectorBody" style="padding:12px;display:flex;flex-direction:column;gap:10px;">
          <div style="color:var(--muted);font-size:12px;">Select a storyline/quest, dialog, or loadscreen tip on the left to edit nodes, transitions, and localized strings.</div>
        </div>
      </div>

      <!-- Paket M: graph reset confirmation. Reset removes only the
           saved graph of the current identity; the text is filled in
           from the backend state (found / corrupt / none) so the
           author confirms what actually happens. -->
      <div id="qGraphResetModal" style="display:none;position:fixed;inset:0;background:rgba(5,8,15,0.82);z-index:9999;align-items:center;justify-content:center;padding:20px;">
        <div style="background:#202326;border:1.5px solid #d29a86;border-radius:10px;max-width:560px;width:100%;padding:20px 24px;color:#e9e7de;box-shadow:0 20px 50px rgba(0,0,0,0.85);">
          <h3 style="margin:0 0 10px 0;color:#d29a86;font-size:16px;">Reset saved graph?</h3>
          <div id="qGraphResetText" style="font-size:12.5px;line-height:1.6;color:#bdbcb2;"></div>
          <div style="display:flex;gap:8px;justify-content:flex-end;margin-top:18px;">
            <button class="btn" id="btnGraphResetCancel" style="padding:6px 14px;font-size:12px;">Cancel</button>
            <button class="btn" id="btnGraphResetConfirm" style="padding:6px 14px;font-size:12px;background:#5b332a;border-color:#b96a55;color:#d29a86;font-weight:700;">Reset to fresh config</button>
          </div>
        </div>
      </div>
    `;
    },

    particlesTab() {
      return `      <div class="sidebar" style="width:300px;">
        <div class="search-box">
          <label style="font-size:11px;color:var(--muted);display:block;margin-bottom:4px;">Particle Category (particles.xr):</label>
          <select id="ptCategorySelect" class="search-box" style="margin-bottom:6px;">
            <option value="">Particle catalog not loaded yet</option>
          </select>
          <input type="text" id="ptSearchInput" class="search-box" placeholder="Search particles (e.g. anomaly2, fire, electro)...">
        </div>
        <div class="list-scroll" id="ptItemList"></div>
      </div>
      <div class="viewport-container" style="position:relative;background:#202326;">
        <div class="toolbar" style="justify-content:space-between;">
          <span id="ptActiveTitle" style="font-weight:700;color:#8ab8b8;font-size:13px;">Particle Preview (2D approximation)</span>
          <div style="display:flex;gap:6px;">
            <button class="btn" id="btnPtBurst" title="Local preview only: bursts particles on this canvas, nothing in the game">Preview Burst (local)</button>
            <button class="btn primary" id="btnPtSave" title="Stores the preview parameters locally (index/particles_custom.json) and exports them as a JSON note. This does NOT edit particles.xr and has no in-game effect.">Save Preview Preset (local only)</button>
          </div>
        </div>
        <div id="ptCanvasWrap" style="flex:1;position:relative;display:flex;align-items:center;justify-content:center;">
          <canvas id="ptPreviewCanvas" width="760" height="520" style="width:100%;height:100%;display:block;background:radial-gradient(circle at center, #202326 0%, #202326 100%);"></canvas>
        </div>
      </div>
      <div class="sidebar-right" style="width:330px;">
        <div class="panel-header">Particle Emitter Parameters</div>
        <div class="inspector-body" style="padding:12px;display:flex;flex-direction:column;gap:10px;">
          <label style="font-size:12px;">Effect Path:<input type="text" id="ptNameField" class="search-box" readonly style="margin-top:4px;"></label>
          <div style="font-size:12px;">
            <div style="display:flex;justify-content:space-between;align-items:center;"><span>Max Particles:</span><input type="number" id="ptMaxInput" min="1" max="5000" step="1" value="220" style="width:72px;background:#1d2123;color:#8ab8b8;border:1px solid #3b4044;border-radius:4px;padding:2px 5px;font-size:11px;font-weight:700;text-align:right;"></div>
            <input type="range" id="ptMaxSlider" min="1" max="1000" value="220" style="width:100%;">
          </div>
          <div style="font-size:12px;">
            <div style="display:flex;justify-content:space-between;align-items:center;"><span>Emission Rate / sec:</span><input type="number" id="ptRateInput" min="1" max="2000" step="1" value="65" style="width:72px;background:#1d2123;color:#8ab8b8;border:1px solid #3b4044;border-radius:4px;padding:2px 5px;font-size:11px;font-weight:700;text-align:right;"></div>
            <input type="range" id="ptRateSlider" min="1" max="300" value="65" style="width:100%;">
          </div>
          <div style="font-size:12px;">
            <div style="display:flex;justify-content:space-between;align-items:center;"><span>Velocity (m/s):</span><input type="number" id="ptSpeedInput" min="0.1" max="100" step="0.1" value="2.4" style="width:72px;background:#1d2123;color:#8ab8b8;border:1px solid #3b4044;border-radius:4px;padding:2px 5px;font-size:11px;font-weight:700;text-align:right;"></div>
            <input type="range" id="ptSpeedSlider" min="0.1" max="20" step="0.1" value="2.4" style="width:100%;">
          </div>
          <div style="font-size:12px;">
            <div style="display:flex;justify-content:space-between;align-items:center;"><span>Particle Size:</span><input type="number" id="ptSizeInput" min="0.1" max="100" step="0.1" value="4.5" style="width:72px;background:#1d2123;color:#8ab8b8;border:1px solid #3b4044;border-radius:4px;padding:2px 5px;font-size:11px;font-weight:700;text-align:right;"></div>
            <input type="range" id="ptSizeSlider" min="0.5" max="25" step="0.5" value="4.5" style="width:100%;">
          </div>
          <label style="font-size:12px;">Color / Glow:<input type="color" id="ptColorPicker" value="#8ab8b8" style="width:100%;height:34px;margin-top:4px;border:none;background:none;"></label>
          <div id="ptSaveStatus" style="font-size:12px;color:#a9b287;"></div>
          <div id="ptPreviewNote" style="font-size:11px;color:#d6a055;background:#4a3a20;border:1px solid #d6a055;border-radius:6px;padding:7px;">Preview only: the emitter is a 2D canvas approximation and its parameters are guessed from the effect name, not read from particles.xr. Saving stores a local preset (exported as a JSON note) and does not change the game.</div>
        </div>
      </div>
    `;
    },
  };
}

if (typeof window !== "undefined") {
  window.createProTabTemplates = createProTabTemplates;
}

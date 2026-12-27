/* =========================================================================
   ANOMALY STUDIO 1.5.3 — TAB 7 / HANDBOOK / SHORTCUTS MARKUP
   frontend/modules/pro_tab_reference.js  (M2.3 slice 27 of the frontend strangler split)

   Static markup for the reference-side pro tabs:
     * Tab 7 — X-Ray SDK 0.7 shaders, PPE, actor motions & compilers (preview)
     * Tab 8 — Handbook & Keyboard Shortcuts
     * The global keyboard-shortcuts modal (H or ?)

   frontend/studio_pro_tabs.js keeps only the mount + wiring; this module owns
   the markup. Pure strings, no DOM/fetch at load time, so the content can be
   asserted under Node (ids, copy, no German UI strings, no fake data).

   Exposed in the browser as `window.createProTabReference`.
   ========================================================================= */

export function createProTabReference() {
  return {
    howtoTab() {
      return `      <div style="flex:1;overflow-y:auto;padding:24px 36px;background:#1d2123;color:#e9e7de;line-height:1.65;">
        <style>
          .sc-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:16px;}
          .sc-card{background:#202326;border:1px solid #292d30;border-radius:8px;padding:16px;}
          .sc-card h3{font-size:15px;margin:0 0 10px 0;}
          .sc-row{display:flex;gap:12px;align-items:baseline;padding:3px 0;font-size:13px;}
          .sc-keys{flex:0 0 46%;font-family:monospace;font-size:12px;color:#e9e7de;background:#303438;border:1px solid #555b57;border-radius:4px;padding:2px 7px;text-align:center;}
        </style>
        <div style="max-width:1040px;margin:0 auto;">
          <h1 style="color:#8ab8b8;font-size:24px;margin-bottom:6px;">Studio Handbook &amp; Shortcuts</h1>
          <p style="color:#a3a49b;font-size:13px;margin-bottom:16px;">Workflow reference for S.T.A.L.K.E.R. Anomaly 1.5.3 Studio (EN-only, vanilla 1.5.3). Use this tab for onboarding, troubleshooting, and the verified shortcut list. Q (Zone Director) and L (Landscape) are reserved for v0.3.</p>
          <div class="sc-card" style="margin-bottom:20px;border-color:#51583b;">
            <h3 style="color:#a9b287;margin:0 0 8px 0;">Studio Handbook &amp; Logic Guide</h3>
            <p style="font-size:13px;color:#bdbcb2;margin:0 0 10px 0;line-height:1.55;">
              <b>Typical workflow:</b> set the Anomaly path in <b>Paths &amp; Settings</b> → edit quests/dialogs (Tab 1) or place objects on the 3D World (Tab 2) → tune LTX in Config (Tab 4) → run <b>Spawn &amp; Load Check</b> → export a verified <code>.db0</code> or MO2 <code>.zip</code> (Tab 5).
              Browse every model/config via the lazy folder trees in Assets and Config — lists are never capped at 250 entries.
            </p>
            <ul style="margin:0 0 10px 18px;font-size:13px;color:#bdbcb2;line-height:1.55;">
              <li><b>Quests &amp; condlists:</b> wire nodes on the graph, validate live, export a single quest or the full campaign.</li>
              <li><b>3D placement:</b> <kbd>R</kbd> place mode, <kbd>G</kbd> ground/AI snap, camera bookmarks on the World toolbar (<b>Bookmarks ▾</b>).</li>
              <li><b>Troubleshooting:</b> open the Studio Console for spawn/load/VFS errors; run <b>Pre-Flight Check</b> before packaging.</li>
            </ul>
            <button type="button" class="btn primary" id="btnHowtoOpenLogicGuide" style="padding:6px 12px;font-size:12px;font-weight:700;" title="Open the full X-Ray quest &amp; condlist reference (same as Tab 1 ? Logic Guide)">Open full Quest Logic Guide</button>
          </div>
          <h2 style="color:#8ab8b8;font-size:20px;margin:0 0 8px 0;">Keyboard & Mouse Shortcuts</h2>
          <p style="color:#a3a49b;font-size:13px;margin-bottom:20px;">Implemented shortcuts in this build (all work outside text fields). Press <kbd>?</kbd> or <kbd>H</kbd> anywhere for the in-place cheat sheet — you stay on the current tab.</p>
          <div class="sc-grid">
            <div class="sc-card">
              <h3 style="color:#c58a3a;">3D Camera & Navigation</h3>
              <div class="sc-row"><span class="sc-keys">Left-drag</span><span>Orbit camera</span></div>
              <div class="sc-row"><span class="sc-keys">Ctrl/Cmd + Left-drag</span><span>Pan camera</span></div>
              <div class="sc-row"><span class="sc-keys">Mouse wheel</span><span>Zoom</span></div>
              <div class="sc-row"><span class="sc-keys">Hold Right Mouse + W A S D</span><span>Fly (mouse looks around)</span></div>
              <div class="sc-row"><span class="sc-keys">Hold Right Mouse + Q / E</span><span>Sink / rise while flying</span></div>
              <div class="sc-row"><span class="sc-keys">Shift (while flying)</span><span>Fast fly</span></div>
              <div class="sc-row"><span class="sc-keys">Arrow Keys</span><span>Move camera forward / back / sideways</span></div>
              <div class="sc-row"><span class="sc-keys">PgUp / PgDn</span><span>Raise / lower camera</span></div>
              <div class="sc-row"><span class="sc-keys">Shift + Arrow Keys</span><span>Fast camera movement</span></div>
              <div class="sc-row"><span class="sc-keys">F</span><span>Focus camera on the selection</span></div>
              <div class="sc-row"><span class="sc-keys">Home</span><span>Reset camera to level overview</span></div>
            </div>
            <div class="sc-card">
              <h3 style="color:#a9b287;">Gizmo, Placement & Selection</h3>
              <div class="sc-row"><span class="sc-keys">W or 1</span><span>Move mode</span></div>
              <div class="sc-row"><span class="sc-keys">E or 2</span><span>Rotate mode</span></div>
              <div class="sc-row"><span class="sc-keys">R or 3</span><span>Place mode (click terrain to place)</span></div>
              <div class="sc-row"><span class="sc-keys">S or 4</span><span>Scale mode</span></div>
              <div class="sc-row"><span class="sc-keys">Q / E (place mode)</span><span>Rotate placement ghost by 15 degrees</span></div>
              <div class="sc-row"><span class="sc-keys">Shift + Click (place mode)</span><span>Place and stay in place mode</span></div>
              <div class="sc-row"><span class="sc-keys">Shift + Left-drag</span><span>Marquee multi-select</span></div>
              <div class="sc-row"><span class="sc-keys">Ctrl/Cmd+click or Shift+click (list)</span><span>Multi-select placed objects</span></div>
              <div class="sc-row"><span class="sc-keys">G</span><span>Snap selection to ground (AI node if AI-Node Snap is on)</span></div>
              <div class="sc-row"><span class="sc-keys">N</span><span>Toggle normal align and snap to ground</span></div>
              <div class="sc-row"><span class="sc-keys">Esc</span><span>Leave place mode / detach gizmo / close menus</span></div>
            </div>
            <div class="sc-card">
              <h3 style="color:#8ab8b8;">Editing</h3>
              <div class="sc-row"><span class="sc-keys">Ctrl/Cmd + Z</span><span>Undo</span></div>
              <div class="sc-row"><span class="sc-keys">Ctrl/Cmd + Y or Ctrl/Cmd + Shift + Z</span><span>Redo</span></div>
              <div class="sc-row"><span class="sc-keys">Ctrl/Cmd + D</span><span>Clone selected spawn</span></div>
              <div class="sc-row"><span class="sc-keys">Ctrl/Cmd + C</span><span>Copy selected placed objects</span></div>
              <div class="sc-row"><span class="sc-keys">Ctrl/Cmd + V</span><span>Paste placed objects</span></div>
              <div class="sc-row"><span class="sc-keys">Ctrl/Cmd + A</span><span>Select all placed objects (current filter)</span></div>
              <div class="sc-row"><span class="sc-keys">Ctrl/Cmd + S</span><span>Save spawns</span></div>
              <div class="sc-row"><span class="sc-keys">Del / Backspace</span><span>Delete selected spawn</span></div>
            </div>
            <div class="sc-card">
              <h3 style="color:#d6a055;">Tools & View</h3>
              <div class="sc-row"><span class="sc-keys">M</span><span>Toggle 3D ruler</span></div>
              <div class="sc-row"><span class="sc-keys">V</span><span>Toggle layer menu</span></div>
              <div class="sc-row"><span class="sc-keys">Z</span><span>Toggle AI-NavMesh layer</span></div>
              <div class="sc-row"><span class="sc-keys">Alt + W</span><span>Toggle wireframe</span></div>
              <div class="sc-row"><span class="sc-keys">H or ?</span><span>Open / close shortcut window</span></div>
            </div>
            <div class="sc-card">
              <h3 style="color:#a3a49b;">Quest Graph & Dialogs</h3>
              <div class="sc-row"><span class="sc-keys">Esc</span><span>Cancel wire drag / close panel or dialog</span></div>
              <div class="sc-row"><span class="sc-keys">Enter (camera bookmark name)</span><span>Save camera view</span></div>
              <div class="sc-row"><span class="sc-keys">Enter (group field)</span><span>Set group for the selection</span></div>
            </div>
          </div>
        </div>
      </div>
    `;
    },

    sdk07Tab() {
      return `      <div class="sidebar" style="width:350px;">
        <div class="panel-header" style="display:flex;justify-content:space-between;align-items:center;">
          <span>Shaders, PPE & Engine Assets</span>
          <span class="badge" style="background:#c58a3a;color:#202326;" title="Preview: read-only index if present; inspect/validate/compile backends are not in this build (HTTP 503)">Preview</span>
        </div>
        <div class="search-box" style="display:grid;grid-template-columns:1fr 1fr;gap:5px;border-bottom:1px solid var(--border);padding-bottom:10px;">
          <button class="btn primary" id="sdkSubShaders" onclick="window.switchSdk07Sub('shaders')" style="font-size:11px;padding:6px;">Shaders (read-only)</button>
          <button class="btn" id="sdkSubPpe" onclick="window.switchSdk07Sub('ppe')" style="font-size:11px;padding:6px;">Postprocess & Env</button>
          <button class="btn" id="sdkSubOmf" onclick="window.switchSdk07Sub('omf')" style="font-size:11px;padding:6px;">Actor Motions (.omf)</button>
          <button class="btn" id="sdkSubDiag" onclick="window.switchSdk07Sub('diag')" style="font-size:11px;padding:6px;">Validator (not in build)</button>
        </div>
        <div style="font-size:11px;color:#d6a055;background:#4a3a20;border-bottom:1px solid #d6a055;padding:7px 10px;">Preview only: this tab shows a prebuilt index file if one is present. Inspecting files, the Lua/LTX validator and all compilers are not in this build (HTTP 503) and nothing here edits engine assets.</div>
        <div class="search-box">
          <input type="text" id="sdk07SearchInput" placeholder="Search shader, .ppe, lanim, .omf, material..." oninput="window.renderSdk07List()" />
        </div>
        <div class="item-list" id="sdk07ItemList" style="flex:1;overflow-y:auto;"></div>
      </div>

      <div class="center-view" style="padding:18px;overflow-y:auto;background:#202326;flex:1;">
        <div id="sdk07MainContent" style="max-width:1180px;margin:0 auto;color:#e9e7de;">
          <div style="color:#a3a49b;">Loading Engine Asset Index (shaders.xr, shaders_xrlc.xr, gamemtl.xr, lanims.xr, senvironment.xr, .ppe, .omf)...</div>
        </div>
      </div>
    `;
    },

    shortcutsModal() {
      return `      <div style="background:#202326;border:1.5px solid #8ab8b8;border-radius:10px;max-width:760px;width:100%;padding:20px 24px;color:#e9e7de;box-shadow:0 20px 50px rgba(0,0,0,0.85);">
        <div style="display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid #303438;padding-bottom:10px;margin-bottom:14px;">
          <h3 style="margin:0;color:#8ab8b8;font-size:16px;">Anomaly 1.5.3 Studio — Keyboard Shortcuts</h3>
          <button class="btn" onclick="window.toggleShortcutsModal()" style="padding:3px 9px;">Close (Esc)</button>
        </div>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:12px 24px;font-size:12px;line-height:1.6;">
          <div>
            <h4 style="margin:0 0 6px 0;color:#c58a3a;">3D Camera & Navigation</h4>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">↑</kbd> <kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">↓</kbd> <kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">←</kbd> <kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">→</kbd> Move camera forward / backward / sideways</div>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">PgUp</kbd> / <kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">PgDn</kbd> Raise / lower camera vertically</div>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">Shift</kbd> + Arrow Keys — Fast camera movement (3x speed)</div>
            <div><b>Hold Right Mouse + WASD/QE:</b> Eden fly (mouse looks, Q/E sink/rise, Shift fast); Ctrl/Cmd+LMB drag pans</div>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">F</kbd> Focus camera on selected 3D object</div>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">Home</kbd> Reset camera to full level overview</div>
          </div>
          <div>
            <h4 style="margin:0 0 6px 0;color:#7d8a5f;">3D Object Editing & Direct Terrain Drag</h4>
            <div><b>Hold Left Mouse Button on object + drag:</b> Move directly across the terrain!</div>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">W</kbd> or <kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">1</kbd> Move Mode (3D Gizmo + Direct Terrain Drag)</div>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">E</kbd> or <kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">2</kbd> Rotate Mode (3D Rotation Gizmo)</div>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">R</kbd> or <kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">3</kbd> Click-Spawn (Q/E rotate ghost in place mode)</div>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">S</kbd> or <kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">4</kbd> Scale Mode</div>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">Shift</kbd> + Left-Drag — Marquee multi-select spawns</div>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">G</kbd> Snap selected object onto terrain ground</div>
          </div>
          <div>
            <h4 style="margin:0 0 6px 0;color:#51583b;">Editor Actions</h4>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">Ctrl + D</kbd> Clone selected spawn (+1.5m offset)</div>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">Del / Backspace</kbd> Delete selected spawn</div>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">Ctrl + Z</kbd> / <kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">Ctrl + Y</kbd> Undo / Redo (up to 200 steps)</div>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">Ctrl + S</kbd> Save spawns</div>
          </div>
          <div>
            <h4 style="margin:0 0 6px 0;color:#8ab8b8;">Tools & Viewport</h4>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">M</kbd> Toggle 3D ruler (distance & elevation measurement)</div>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">V</kbd> Toggle layer menu | <kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">Z</kbd> AI-NavMesh | <kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">Alt+W</kbd> Wireframe</div>
            <div><kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">H</kbd> or <kbd style="background:#303438;padding:2px 6px;border-radius:4px;border:1px solid #555b57;">?</kbd> Open/close this shortcut window</div>
          </div>
        </div>
      </div>
    `;
    },
  };
}

if (typeof window !== "undefined") {
  window.createProTabReference = createProTabReference;
}

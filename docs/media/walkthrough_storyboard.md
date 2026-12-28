# 1440p Walkthrough Clips — Recording Script & Storyboard (Anomaly Studio v0.2)

**Status: script/storyboard only — no video was recorded in this environment.**
Recording screen video is not possible here, so this file is the prepared
shooting script: scene list, capture recipe, and narration for 1440p walkthrough
clips of Anomaly Studio v0.2. A human or a recording agent can follow it shot
by shot. English (EN) only.

## Capture recipe (2560x1440, 60 fps)

- Viewport: **2560x1440** (`WIDTHxHEIGHT`), browser window maximized, browser
  UI chrome hidden (`--window-size=2560,1440 --start-maximized`, F11 fullscreen
  inside the page where possible). Record at 60 fps, high bitrate (~20 Mbps,
  `libx264` or hardware equivalent) so gizmo drags and level load streams stay
  readable.
- Studio backend: `python3 backend/server.py` from the repo root; page at
  `http://127.0.0.1:8780`. Anomaly installation configured in **Paths &
  Settings** before recording; level `l01_escape` mounted by default.
- OBS: canvas 2560x1440, source = window capture of the browser tab, audio =
  narration mic (or record narration separately and mix in post).
- ffmpeg (X11, no OBS): `ffmpeg -f x11grab -r 60 -s 2560x1440 -i :0.0
  -c:v libx264 -preset fast -crf 18 out.mp4` — crop/scale to 2560x1440 if the
  display is larger.
- Title safe: keep UI labels inside the central 90% of the frame; the six-tab
  nav strip must stay fully visible in every clip.
- End card each clip: hold 2 s on the finished state before cut.

## Clip 0 — Intro & tabs overview (~45 s)

| Shot | Action | Narration (EN) |
|------|--------|----------------|
| 0.1 | Launch `python3 backend/server.py`, open `http://127.0.0.1:8780`. | "Anomaly Studio v0.2 loads in your browser. Loopback only, session token protected." |
| 0.2 | Click each of the six tabs in order: Story/Dialog/Quest, World, 3D Asset & OGF Viewer, LTX Config Editor, .db0 Export & Spawn Check, Handbook & Shortcuts. | "Six tabs: quest builder, 3D world editor, asset viewer, LTX editor, export, handbook." |
| 0.3 | **Paths & Settings**: show Valid Anomaly path, Save & Validate All Paths. | "Point the studio at your vanilla Anomaly 1.5.3 folder once." |

## Clip 1 — Quest & dialog builder (~90 s)

| Shot | Action | Narration |
|------|--------|-----------|
| 1.1 | Tab 1: **+ New Node**, **+ Condition**, **+ Action**; wire pins between nodes. | "Build quest logic as a visual graph: nodes, conditions, actions." |
| 1.2 | Run graph validation; show PASS summary. | "Validate live before export." |
| 1.3 | 3D Map Target Picker: pick level/position/GVID/LVID from the World tab and send it back. | "Pick 3D targets from the map and hand them to the quest." |
| 1.4 | Story/Campaign presets dropdown; Quest-Item-Cloner panel with preview. | "Presets and the item cloner panel." |

## Clip 2 — 3D World & spawn placement (~2 min)

| Shot | Action | Narration |
|------|--------|-----------|
| 2.1 | Tab 2: pick level `l01_escape` from **Levels**; camera orbit/zoom/fly (RMB + WASD). | "Open a level; navigate with the camera shortcuts." |
| 2.2 | **Place Palette**: click **Stalker**, click terrain to place (`R` place mode; `Q/E` rotate ghost 15°, `Shift+Click` stay in place mode). | "Place a stalker from the palette." |
| 2.3 | Select it; **Move (W)** drag gizmo; **Rotate (E)**; **Scale (S)** with the honest scale warning. | "Transform with the gizmo; scale is editor-only preview." |
| 2.4 | **Ground (G)** snap, **Normal-Snap (N)**, **AI-Node Snap** checkbox + G; axis lock **SDK: ZX Plane**; **Gizmo: Local**. | "Snapping: ground, normal, AI-node, axis locks." |
| 2.5 | **Focus (F)**, **Reset (Home)**, **Bookmarks ▾** save/apply. | "Camera focus, reset, bookmarks." |
| 2.6 | Inspector: edit Entity Name / LTX Section / Position / Rotation; **Open in Config**; **Open mesh**; **+ Duplicate Spawn Here**; **Delete / Del**. Universal Pick card click-to-pick. | "Inspect and edit spawn properties." |
| 2.7 | `Ctrl+Z` undo, `Ctrl+Y` redo, History panel click-through. | "Undo/redo with the history panel." |
| 2.8 | Group field: set group, group filter hide/lock, Align/Distribute multi-select. | "Groups: assign, hide, lock, align." |

## Clip 3 — Asset viewer & handoff (~45 s)

| Shot | Action | Narration |
|------|--------|-----------|
| 3.1 | Tab 3: search `ak74`, click model; **Real .DDS Textures** off/on; **Wireframe** on/off; inspector Vertices/Triangles/Bones. | "Preview OGF models with real textures or wireframe." |
| 3.2 | Click **Place in 3D World**; studio switches to Tab 2 in Add (R) mode; click terrain to place. | "One click hands the asset into the 3D world." |

## Clip 4 — LTX editor (~60 s)

| Shot | Action | Narration |
|------|--------|-----------|
| 4.1 | Tab 4: search `w_ak74`; open file; edit a value. | "Edit LTX configs from the mounted archives." |
| 4.2 | **Project Overrides** Refresh; save override; validation panel conflict warning (save blocked on duplicate-section conflict). | "Overrides with conflict validation." |
| 4.3 | Diff panel open/close. | "Diff against base." |

## Clip 5 — Pre-flight & export (~90 s)

| Shot | Action | Narration |
|------|--------|-----------|
| 5.1 | Tab 5: **Spawn & Load Check** result log PASS. | "Fast spawn check." |
| 5.2 | **Run Unified Pre-Flight Check**; expand checks/summary all green. | "Unified pre-flight across quests, spawns, bundle, assets." |
| 5.3 | Fill **Mod package name**, **Output .db0 archive name**, deployment target; **Build & verify .db0**; log shows verified TOC. | "Build and verify the .db0." |
| 5.4 | **MO2 archive version**, **Author (meta.ini)**; **Build MO2-ready .zip (pre-flight gated)**; download triggered only after green pre-flight. | "MO2-ready zip, pre-flight gated." |

## Clip 6 — Handbook & shortcuts (~30 s)

| Shot | Action | Narration |
|------|--------|-----------|
| 6.1 | Tab 6 Handbook; press `?` in-place cheat sheet. | "Handbook and shortcut cheat sheet." |

## Post-production checklist

- EN narration only; no German/Russian UI or speech anywhere in clips.
- Every label quoted in narration must match the live UI at recording time
  (see `docs/guides/` for the exact button labels).
- Clips go to `docs/media/` named `walkthrough_<NN>_<tab>.mp4` only when
  actually recorded; until then this storyboard is the deliverable.
- Vanilla Anomaly 1.5.3 only on screen; never point the studio at Zona or
  non-vanilla packs in any clip.

# World & Spawn Editor — How-To (Anomaly Studio, English)

Tab **2. World** is the 3D level editor. This How-To walks the existing workflow
end to end: open a level, place a spawn, transform it, inspect it, and save.
It describes existing behavior only.

Before you start: set your Anomaly installation in **Paths & Settings**
(see `getting_started.md`). The studio reads `.db0` archives read-only; you do
not need an unpacked `gamedata/` folder.

**Fast path:** Tab **2. World** → pick a level → open **Place Palette** → click
a preset → click terrain → select the spawn → move/rotate/scale → **Save** →
run **Spawn & Load Check** in Tab 5. Details and shortcuts follow.

## 1. Open a level

1. Open Tab **2. World**.
2. In the left sidebar under **Levels**, search or click a level (for example
   `l01_escape`, the default). The viewport loads the level geometry, CFORM
   collision, AI nodes, and spawns on demand.
3. Use the viewport toolbar groups at the top of the 3D view:

   | Group | Controls |
   |-------|----------|
   | **Layers & Visibility** (`V`) | Toggle terrain, buildings, water, trees, bushes, fake-walls, AI nodes (view only), spawns, logic zones, 3D spawn OGFs, patrol paths, wireframe (`Alt+W`), plain textures. **Load +40 3D OGF Models** loads the next batch of spawn models. |
   | **Tools** | **Move (W)** / **Rotate (E)** / **Scale (S)** / **Add (R)** select the gizmo or place mode. |
   | **Snap ▾** | Grid snap (**Snap: Off** / **0.5m / 15°** / **1.0m / 15°** / **15°**), **Ground (G)**, **Normal-Snap (N)**, **AI-Node Snap (G)**, axis lock (**Axes: XYZ / SDK: ZX Plane / X Only / Y Only (Height) / Z Only**), **Gizmo: World / Local**. |
   | **Camera** | **Focus (F)** frames the selection, **Reset (Home)** returns to the level overview, **Bookmarks ▾** saves and applies camera views. |
   | **More** | **Ruler (M)**, **Shortcuts (?)**. |

4. Camera: left-drag orbits, `Ctrl/Cmd + left-drag` pans, wheel zooms,
   hold **Right Mouse + W A S D** flies (mouse look), `Q/E` sink/rise while
   flying, `Shift` fast-fly. `PgUp/PgDn` raise/lower the camera.

## 2. Place a spawn

1. Open **Place Palette** in the left sidebar (click the header).
2. Click a preset chip: **Quest Box**, **Stalker**, **Boar**, **Medkit**,
   **Stash**, **Anomaly**, **Smart Terrain**.
3. The toolbar enters **Add (R)** place mode with a ghost model.
   Click terrain in the viewport to place the object.
   - `Q` / `E` rotate the placement ghost by 15 degrees.
   - `Shift + Click` places and stays in place mode.
   - `Esc` leaves place mode.
4. The new spawn appears in **Level Spawns** (level spawns) and
   **Placed Objects** (objects you placed this session).

## 3. Select, move, rotate, scale

1. Click a spawn or placed object in the viewport (or in the **Level Spawns** /
   **Placed Objects** lists) to select it. `F` focuses the camera on it.
2. **Move (W)**: drag the gizmo axes or the center plane.
3. **Rotate (E)**: drag the rotation rings.
4. **Scale (S)**: drag the scale handles. Editor-only: placed objects export
   without scale (the engine spawns them at scale 1), so scaling is a preview
   tool with an honest warning.
5. Multi-select: `Shift + left-drag` marquee in the viewport, or
   `Ctrl/Cmd+click` / `Shift+click` in the lists.
6. Undo / Redo: `Ctrl/Cmd+Z`, `Ctrl/Cmd+Y` (or `Ctrl/Cmd+Shift+Z`).
   The inspector's **History** panel lists steps; click an entry to undo/redo
   every step up to it.

## 4. Snapping

- **Snap: Off**, **0.5m / 15°**, **1.0m / 15°** or **15°** sets the grid and angle step.
- **Ground (G)** snaps the selected object onto ground collision.
- **Normal-Snap (N)** aligns the object to the surface normal while
  dragging/snapping.
- **AI-Node Snap (G)** checkbox: with ground snap, the object moves onto the
  nearest real AI navmesh node (`level.ai`, max 10 m) instead of a grid.
  Needs a mounted `level.ai`; without one nothing moves and an error is shown.
  While gizmo-dragging it only ground-snaps the height.
- **Axes:** lock movement to X / Y / Z / the ZX plane or keep XYZ.
- **Gizmo: World / Local** switches gizmo axes between fixed map axes and the
  object's own rotated axes. Scale is always local.

## 5. Inspector (right sidebar)

- **Universal Pick card**: click any object in the viewport — spawns, 3D
  models, patrol points, AI NavMesh, buildings/terrain — to see its type,
  coordinates, and **Technical Engine Details (Deep Info)**.
- Empty state: **No selection** with a hint to click an object in the viewport.
- With a spawn selected, edit **Selected Spawn (Entity Name)**,
  **LTX Section Name** (**Open in Config** switches to the Config tab and opens
  that section's LTX file), **3D Visual (.ogf Mesh)** (**Open mesh** opens it
  in the Assets tab), **Position (X, Y, Z)**, **Rotation (X, Y, Z in degrees)**,
  and the read-only **Game Vertex ID / Level Vertex ID**.
- **+ Duplicate Spawn Here** clones it; **Delete / Del** removes it
  (`Ctrl/Cmd+D` clones the selection, `Ctrl/Cmd+C` / `Ctrl/Cmd+V` copy and paste
  placed objects, `Ctrl/Cmd+A` selects all placed objects in the current filter).
- **Auto-Save** (on by default) saves every move/edit to disk in the
  background; **Save** (`Ctrl/Cmd+S`) saves spawns now.

## 6. Marker categories and layers

- **Marker Categories** toggles 3D markers/meshes per entity category:
  Transitions, Smart Terrains, Anomaly Zones, Logic / Restrictors, NPCs,
  Mutants, Items & Props, Props & Objects, Other.
- **Clickable Logic Zones** makes invisible logic zones
  (space_restrictor, smart_terrain, camp_zone) clickable.
- **Plain (no textures)** hides textures on level geometry, spawn OGFs and
  placed objects for readable placement; markers, rings and the placement
  ghost keep their colours. Editor-only view setting.

## 7. Placed-object groups

Select placed object(s) first (`Ctrl/Cmd+click` multi-select; new placements
use the group field too), enter a group name in the group field and press
`Enter` to **Set Group** for the selection. The group filter picks a group on
the active level; group hide/lock checkboxes persist per group, and the group
panel offers **Align Selected** / **Distribute Selected** and move / rotate /
duplicate / array / copy / delete for the selected group. Copies get fresh
AI ids; locked groups refuse edits.

## 8. Zone 3D Director — waypoints, triggers & quest targets

The **Zone 3D Director** button (with a live count badge) sits at the end of
the Map viewport toolbar. It opens the **Zone 3D Director (Quest & AI)**
panel: an Arma-Eden-style overlay for placing waypoints, trigger zones and
quest targets directly on the 3D terrain and compiling them to vanilla
Anomaly 1.5.3 configs.

1. **Open the panel.** Click **Zone 3D Director** in the viewport toolbar;
   **Close** hides the panel again.
2. **Place objects.** Click a tool, then click terrain:
   - **+Waypoint** — a 3D AI waypoint.
   - **+Trigger Zone** — a spherical trigger zone.
   - **+Quest Target** — a quest target marker pinned to the spot.

   Existing markers can be dragged with the **left mouse button**.
3. **Inspect and edit.** Click a marker to open its inspector: **Label /
   Name**, read-only **3D-Pos / AI-Node LVID / GVID**, and type-specific
   fields — triggers: **Trigger Radius (m)** (default 12) and **Trigger
   Condition (sr_idle)** (`on_actor_inside` / `on_actor_outside` /
   `on_npc_in_zone`); waypoints: **AI Waypoint Behavior** (PATROL / ASSAULT /
   STEALTH (Sneak) / GUARD); quest targets: **Quest Title (EN)** and
   **Quest Description (EN)**. **Apply** saves the edits; **Delete** removes
   the marker and its links.
4. **Link nodes.** Click **Link Nodes**, then click two objects
   (Waypoint to Waypoint or Trigger to Quest) to connect them.
5. **Compile & save.** Click **Compile & Save Campaign**
   (`POST /api/eden/save`). The backend stores the per-level campaign
   (scoped to the active project, atomic write with backup) and compiles it:
   the task LTX and EN/RU strings go into the project's canonical quest
   override store, and the level's logic script is staged so the export
   pipeline (`build_moddb_addon_zip` / the `.db0` collector) bundles it —
   Task Manager task sections, `sr_idle` trigger logic and waypoint
   patrol sections (`[walker@zone_...]`, `path_walk`, `path_look`). A
   failed save shows an honest error toast and claims nothing.
6. **Per-level loading.** Switching levels loads that level's saved campaign
   automatically (`GET /api/eden/<level>`); a failed load warns and retries
   on the next level switch. Compiled files ship with the mod through the
   normal export workflow (`pre_flight_and_export.md`).

## 9. Save and hand off

- **Save** in the inspector (or `Ctrl/Cmd+S`) persists spawns for the active
  level.
- **Open mesh** sends the spawn's `.ogf` to the Assets tab;
  **Open in Config** opens its LTX section in the Config tab.
- The 3D Map Target Picker in Tab **1. Story, Dialog & Quest Builder** can pick
  a level, position, GVID / LVID from this tab and send it back to the quest
  editor (`quest_and_dialog_editor.md`).
- When your level work is ready, run **Spawn & Load Check** and the unified
  pre-flight in Tab **5. .db0 Export & Spawn Check**
  (`pre_flight_and_export.md`).

## What is NOT in this build

- AI nodes are view only: the navmesh (xrAI) is not built or edited here.
- Only vanilla/base S.T.A.L.K.E.R. Anomaly 1.5.3 is supported. Do not point
  the studio at Zona or non-vanilla packs.
- There is no **Play Here** (F5) or **Play in Engine** button in the Studio UI.

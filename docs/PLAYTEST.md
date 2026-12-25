# Playtest Guide for Nils (Nobara + Real Anomaly Installation)

As of: Package T, 20.12.2026. Branch `experimental` (release prep on
`cursor/v020-alpha-release-prep-ee6c`). Studio version display:
`v0.2.0-alpha`.

**Why this playtest:** Everything so far ran only against add-on test data
(New Levels 0.53) without base configs and without a real engine. Whether the
Studio works on your real installation (base + your MO2 mods) and whether the
Promzone base works in-game can only be shown by this test. Honest reporting
beats “it kinda works”: if a step looks different from what is described here,
that is exactly the find.

Time estimate: about 45–90 minutes for everything; Parts 1–5 about 20 minutes.

---

## 0. Safety first (5 minutes — do not skip)

1. **Copy MO2 profile:** In Mod Organizer 2, duplicate your profile
   (e.g. `Playtest`) and work only in that copy. Your real profile stays
   untouched.
2. **Test savegame:** For the in-game part (Part 7), use a dedicated save or a
   new game — never your main save. The base spawns NPCs via Lua into the
   savegame; whether that cleans up cleanly is untested.
3. **Do not delete:** If you want to reset caches (Part 6), **rename** folders
   instead of deleting so you can roll back.
4. The Studio reads your `.db0` archives read-only. Exports land in configured
   output folders or the MO2 `mods/` folder, not in your installation — as
   long as you set paths correctly in Part 3.

## 1. Check prerequisites (Nobara)

In a terminal:

```bash
python3 --version            # must be >= 3.10
python3 -c "import PIL; print(PIL.__version__)"
```

- **Pillow is required for textures.** If it is missing, the Studio still
  starts, but levels stay gray or textures are missing (that is not a graphics
  bug but missing Pillow — still note whether the error message was clear).
  Install afterward e.g. via package manager or in a venv:

  ```bash
  python3 -m venv ~/.venvs/anomaly-studio
  ~/.venvs/anomaly-studio/bin/pip install "Pillow>=10"
  ```

  Then start the Studio with `~/.venvs/anomaly-studio/bin/python` instead of
  `python3` (see Part 2).
- Browser: a current Chromium/Firefox is enough. Note which you used for the
  report.
- **Free disk space:** The Studio materializes level/texture data from `.db0`
  into a cache (`.studio_cache`). Plan for several GB on the drive holding the
  Studio folder; if the disk is full, level load fails with HTTP 404/500 (check
  log, Part 8).
- Hardware reference for FPS: Ryzen 5 5600G (APU), 32 GB RAM.

## 2. Start the Studio

**Option A — from the Linux archive** (if you have the archive):

```bash
tar -xzf Anomaly_Studio_v0.2.0-alpha_Linux_x86_64.tar.gz
cd AnomalyStudio
./AnomalyStudio --web
```

`--web` starts the local server and opens the browser. Without `--web`, the
launcher tries the native GTK window — for playtest, `--web` is better because
you have browser console and log.

**Option B — from the repo:**

```bash
cd anomaly-153-studio
python3 backend/server.py --port 8780
```

(`./launch_anomaly_studio.sh` also works, but kills any process on port 8780
first and writes the log to `.studio_cache/server.log`.)

Then in the browser: <http://127.0.0.1:8780> — the server binds only
`127.0.0.1`, nothing goes on the network.

**Expected:** UI loads without error toast and starts on tab
“1. Story, Dialog & Quest Builder”. For the level list, switch to tab
“2. 3D World & Eden Placement”: on the left, a level list (or an honest
“no levels / set path in Settings” message if no path is set yet). **Report if:**
white page, endless spinner, toast with error, wrong/fake numbers in the level
list.

Stop: `Ctrl+C` in the terminal.

## 3. Set paths (real installation)

1. Click **Paths & Settings** at the top.
2. **1. Anomaly installation:** Root folder of your Anomaly 1.5.3 (the folder
   that contains `db/` and `bin/`). Expected:
   `Valid (N packed .db0 archives detected)` with your real count.
3. **2. MO2 path (optional, but desired for this test):** your MO2 folder or
   instance with `mods/`. Expected:
   `Valid MO2 directory (N mods found in …)`.
4. **3./4. Addons input / Mods output:** folders outside your installation,
   e.g. `~/anomaly-studio-playtest/input` and `.../output`. Created on demand.
5. Click **Save & Validate All Paths**.

**Report if:** path is rejected although it is correct; `.db0` count is
obviously wrong; MO2 mods are not found; any folder is created or changed
without confirmation.

## 4. Load levels: base + Promzone, check textures

Open tab “2. 3D World & Eden Placement”.

1. In the level list on the left, pick a **base level** (e.g.
   `l01_escape`). Note load time with a stopwatch (click → textured image +
   meta line without “loading textures … pending”).
2. **Textures:** ground, buildings, trees textured? holes/tears in the mesh?
   gray areas (missing textures)? color shifts? Take screenshots (overview +
   close on a building).
3. Same with **`promzona`** (search top left in the level list if New Levels is
   active for you). Expected order of magnitude from test data: about 3.736k
   tris, 975 spawns, 4 transitions — your numbers may differ (other mods) but
   should not be absurd. Fly to the station (arrow keys camera, mouse
   orbit/zoom): look at station grounds around tracks/office buildings,
   screenshot.
4. **Place object:** choose preset “Item: Medkit”, `R` (Add), click on the
   ground. Expected: object appears immediately in “Placed Objects” list and
   Inspector, height plausible on ground (not floating/sunk). Then `G` (Ground
   Snap), then checkbox **AI-Node Snap (G)** on + `G`: object must jump to the
   nearest navmesh node (toast names node ID + distance, max 10 m; far off-navmesh
   honest refusal instead of teleport), move, `Ctrl+Z` / `Ctrl+Y` (Undo/Redo),
   delete object again. **Align/Distribute/Hover (Package AC):** place 4
   objects, select all in the list (primary green, rest violet), **Align
   Selected** (axis X, Centre) → all same X coordinate (object origin), `Ctrl+Z`,
   **Distribute Selected** (X) → even spacing, endpoints stay. Mouse over an
   object/spawn: tooltip + amber ring; `F` frames the whole selection without
   losing selection. **Array (Package AD):** select one object, Move Δ as step
   (e.g. 2/0/0), “Array copies” 3, **Array Selected** → three copies in a row,
   copies selected, toast names AI-rebind count; step 0/0/0 refused honestly.
   Spawn list on Promzone must say at bottom “Showing first 350 of … spawns”
   instead of ending silently; zoom camera very close to object (no clipping)
   and overview again (no flicker). **Copy/Paste (Package AE):** select objects
   (or `Ctrl+A` = Select All, respects search/group filter), `Ctrl+C`, Move Δ as
   offset (e.g. 3/0/4), `Ctrl+V` → copies selected, toast names AI-rebind count;
   `story_id` is empty on copies. Then switch level and `Ctrl+V` again: paste
   lands in the other level, toast names source level, AI IDs rebound at paste
   position (without mounted `level.ai` the toast warns honestly instead of
   fake IDs). **History + Fly (Package AF):** in the right Inspector expand
   “History” → entries with kind/label; click an older entry jumps there (toast:
   step count), click a redo line jumps forward. Camera: hold right mouse +
   move mouse = look, `WASD` fly, `Q/E` sink/rise, `Shift` fast; release stops.
   `W` without RMB stays gizmo-move, pan via `Ctrl`+left-drag. **Report if:**
   look too fast/slow or pan switch bothers you. **Plain/Gizmo/Clipboard
   (Package AG):** Layers menu → **Plain (no textures)** on: buildings/terrain/spawns
   flat without textures (markers stay colored), off → textures return exactly,
   nothing stays gray. Toolbar **Gizmo: Local** on a rotated object: axes rotate
   with object (scale always local). Copy objects (`Ctrl+C`), restart browser
   completely, open Studio, `Ctrl+V`: clipboard and Gizmo-Local still there.
   **Report if:** Plain leaves something gray or clipboard is empty after
   restart. **Hide/Solo/Cancel/Cloner (Package AH):** select 3 objects, **Hide
   Selected** → list shows `[hidden]` + counter row, objects gone in 3D, export
   still includes them. **Solo Selected** on a hidden object → only that visible,
   **Show All** → everything back, Undo restores visibility. Cold-load a large
   level and abort with **Cancel load** → meta says aborted + save lock, then
   load level normally. **Item Cloner** on Quest tab → panel (no prompt
   dialogs), check preview of section/string ID, clone, check item name in-game,
   clone again → replace message. **Report if:** hidden objects missing from
   export, Cancel leaves half-loaded state, or cloned item shows wrong/no name
   in-game. **Mod archive/Bookmarks (Package AI):** Quest tab → **Export All
   Custom (.zip)** → panel (no prompt), change name e.g. “My Mod!” + version →
   preview must show exact zip filename (sanitizing announced), export → download
   + status line with size/file count (warnings shown, not hidden), install zip
   in MO2 and verify. Map tab: type bookmark name next to **Kamera-Pos**, **Save
   view**, move camera away, pick entry → jump back; same name again → refused;
   **Delete view** removes. **Honest errors (Package AK):** select 2+ objects →
   **Delete Selected** → in-app dialog (no browser dialog, Cancel focused), Esc
   → objects stay; again + **Delete** → gone, Ctrl+Z → back. Console **Copy** →
   success toast only on success. Optional: stop backend, edit graph → “Graph not
   saved … retry” toast + badge “Validation: unavailable”; start backend, edit →
   saves and validates again. **Honest loads/saves (Package AL):** stop backend,
   switch campaign in select → toast “could not be loaded … previous graph kept”,
   old graph stays visible; start backend, edit → still saves. Zone Director on
   level without `level.ai`: set entity → toast names missing AI IDs, LVID/GVID 0
   (not 1). **Compile & Save Campaign** and Quest node **Save** with backend
   stopped → error with reason instead of silence. **Honest error states (Package
   AM):** stop backend, reload Studio → overview toast “backend error, not an empty
   installation” (not “set path”), project badge “Project: ? (backend error)”.
   **Spawn & Load Check** and **Export .db0** with backend stopped → log names
   error (“not a PASS”/“Nothing was packed”), no “undefined PASS”, no stuck
   “Compiling…”. Settings → **Navigator** with backend stopped → error panel with
   Retry; folder with >250 subfolders → footnote “Showing first 250 of N”.
   **Honest stale state (Package AN):** stop backend, reload Studio → settings
   toast “setup state unknown, wizard not opened” (no first-run wizard),
   console toast “Console logs unavailable … may be stale” (once, not every 2.5
   s), after backend start “connection restored”. Custom OGF import with backend
   stopped → toast “nothing was imported”, button active again afterward. Click
   SDK07 file with backend stopped → “inspect unavailable … click it again to
   retry” instead of old content. Play mode: HUD AI node shows “—” when no
   node/backend (no stale ID). **Honest placed/pick/grass errors (Package AO):**
   stop backend, load level → toast “Placed objects … may be stale”. Drag object
   with gizmo + release → toast “Transform failed … restored to its previous
   position”, object jumps back. **Delete** with backend stopped → “Delete
   failed”, object stays. Quest 3D pick with backend stopped → banner “Pick failed
   … nothing was placed; click terrain to retry”. 3D grass toggle without
   `level.details`/backend → toast with reason, toggle back OFF. Missing spawn
   3D models/textures → one toast per level/session instead of browser console
   only. **Honest partial loads (Package AP):** load level without
   `level.geom`/`level.ai` → meta line names it (“no level.geom (plain CFORM
   buildings)” / “no level.ai (AI overlay empty)”, sampled AI points counted),
   no error toast. Stop backend during level load → toast “Level partially
   loaded: … Reload the level to retry” instead of silent plain/0-AI. Bind quest
   node to spawn beyond first 400 → bind dropdown names cap (“Showing first 400
   of N …”) and bound spawn stays selectable in dropdown. **Report if:** a dialog
   looks like browser `confirm`, “copied”/“Validation: OK” claimed when
   backend/clipboard were unreachable, or autosave never saves again after an
   outage. **Report if:** preview filename ≠ real file, warnings missing, or
   bookmark gone after browser restart although toast said “stored in this
   browser”. **Report if:** height wrong, list/inspector lag behind, Undo takes
   more/fewer than one step.

## 5. Measure FPS (editor)

Since Package T, the map tab shows measured **FPS display** bottom right
(`FPS: N (X ms)`, updated twice per second, real frame count, not a target).
Note: it is capped by monitor refresh (Vsync) — 60 FPS on a 60 Hz monitor means
“at least 60”, not “exactly 60”.

Note (each time move camera ~10 s, then read value):

| Scene | Level | FPS | ms | Note (resolution, browser) |
|---|---|---|---|---|
| Overview from above | `l01_escape` | | | |
| Close to ground | `l01_escape` | | | |
| Overview from above | `promzona` | | | |
| At station | `promzona` | | | |

**Report if:** FPS display missing/static, camera stutters despite high FPS, or
FPS drops sharply when turning.

## 6. Cold start (optional, 5 minutes)

1. Stop Studio, **rename** `.studio_cache` in the Studio folder to
   `.studio_cache.bak`.
2. Start Studio, load `promzona`, note time until textured image. Progress must
   show honest phase + seconds + pending textures, no fake percent.
3. Afterward you can rename the old cache folder back.

## 7. Promzone base in-game (the real acceptance test)

The base (free stalkers at Yuzhniy station, trader, mechanic, quests) is
described in `docs/promzone-base.md`. It has **never run in the engine** — DLTX
registration, task scan, simulation, and dialogs are pattern-copied but unproven.
This part checks exactly that. Prerequisite: New Levels is active in your MO2
profile (the base extends its Smart Terrain `prom_9`).

1. **Build MO2 zip** (in Studio repo, output outside repo):

   ```bash
   python3 tools/build_promzone_base.py \
       --output ~/anomaly-studio-playtest/promzone-export \
       --zip ~/anomaly-studio-playtest/prom_station_base_mo2.zip
   ```

   Expected: gate passed, zip with `meta.ini` + `gamedata/…` (17 files). On gate
   failure: copy output and report, do not “fix” by hand.
2. **Import in MO2:** In the copied `Playtest` profile install the zip as a mod
   (MO2: “Install a new mod from an archive”), or manually extract to
   `<MO2>/mods/prom_station_base/` so `meta.ini` and `gamedata/` sit directly in
   that folder. Enable mod and sort **after** New Levels in load order.
3. **Start game** (test save, Part 0), travel to Promzone / Yuzhniy station.
4. **Check and note:**
   - [ ] Game starts without crash, no red errors on load?
   - [ ] At station, new NPCs: trader **Vokzal** (east office), mechanic **Shpal**
         (south workshop), 3 free stalkers at campfires, 2 guards, 1 patrol?
   - [ ] New east-yard campfire, crate at office, 3 sleep spots, south workbench
         present and usable?
   - [ ] Trader dialog: intro (“A place at Yuzhniy”) and trade work? Main quest
         accepted, PDA marker to mechanic, then back to trader?
   - [ ] Repeatable quests at trader (artifact fetch, mutant hunt) and mechanic
         (mutant parts, bounty) offered, completable, reward received?
   - [ ] Abort/fail quest → can accept again (no softlock)?
   - [ ] After save + load: NPCs still there, not duplicated?
   - [ ] In-game FPS at station (your usual overlay if any; otherwise note felt
         smoothness + resolution).
5. **Afterward:** disable mod in Playtest profile. Real profile and main save were
   never touched.

**Report if:** crash (with log, Part 8), NPCs missing/duplicated, dialogs
missing, quest stuck, marker points to void, trader has no inventory, mechanic
does not repair (known open item, see `docs/promzone-base.md` §5 — still
confirm).

## 8. Report bugs (template)

Per find, copy and fill briefly — three honest lines beat a novel:

```text
What: <one sentence>
Where: <part/step above, level, tab>
Expected: <…>
Happened: <…>
Reproducible: yes/no, steps: <1. 2. 3.>
Screenshot: <filename>
Log excerpt: <see below>
```

Logs that help:

- **Studio server:** terminal output or `.studio_cache/server.log` (if started via
  `launch_anomaly_studio.sh`), last ~50 lines around the error.
- **Browser console:** `F12` → Console, copy red entries.
- **Game crash:** Anomaly log from your MO2 profile (`logs/` or
  `appdata/logs/xray_*.log` — depends on setup), last lines before crash.

Please do **not** attach game files, `.db0`, savegames, or personal
paths/usernames in logs — replace paths with `~/…` if needed.

## 9. Results table (fill in and return)

| Part | OK? | Numbers/note |
|---|---|---|
| 2 Start | | Browser: |
| 3 Paths | | `.db0` count: , MO2 mods: |
| 4 Base level | | Load time: , tris/spawns: |
| 4 Promzone | | Load time: , tris/spawns: |
| 4 Place/snap/undo | | |
| 5 FPS editor | | Table above |
| 6 Cold start | | Time: |
| 7 Base in-game | | NPCs/quests/crash: |
| 7 FPS in-game | | |

Open items this playtest does **not** have to settle (known, see
`docs/RELEASE_CHECKLIST.md` in source repo, not in archive): Windows DLL rebuild,
version bump (done on experimental for display), CI on GitHub, mechanic repair
dialog, quest balancing.
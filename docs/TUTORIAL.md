# Anomaly Studio Tutorial

## Build your first base with quests in S.T.A.L.K.E.R. Anomaly 1.5.3

![The Promzone station — your future base](tutorial-images/promzone-station.png)

*The Promzone train station. By the end of this tutorial, this place has a trader, a mechanic, guards, a patrol, and quests.*

| ⏱️ Time | 🎯 Level | 🧰 You need | 🏁 Result |
|---|---|---|---|
| ~2–3 hours, in chapters | Beginner, no modding knowledge | Anomaly 1.5.3 + New Levels addon + MO2 | A living station base with dialogs and quests, exported and playtested |

> [!TIP]
> **Work chapter by chapter.** Each chapter starts with its goal and ends with a checklist. Tick the boxes as you go — if a box stays empty, fix that before moving on. Don't stack shit on shit.

Welcome to Anomaly Studio. This tutorial is for modding beginners who want to build something real — a small living base with people, a trader, and quests — without first spending weeks learning config files and scripts by hand.

You will build, step by step:

- a small free-stalker base at the train station in the **Promzone** (from the New Levels addon),
- a trader and a mechanic with dialogs,
- one repeatable quest and one small main quest,
- and finally export everything as a Mod Organizer 2 (MO2) package or `.db0` archive that you can test in your own game.

No prior modding knowledge is required. Technical terms are explained where they first appear, and there is a glossary at the end.

> [!WARNING]
> **Honest status — please read this first**
>
> Anomaly Studio is **alpha software**. The current public release is `v0.1.1-alpha` (a tech demo); newer work described here may only exist in the source repository until the next release. Expect rough edges.
>
> - Always back up your `gamedata/` folder, your savegames, and your MO2 profile before testing exported mods in-game.
> - Test in a **copied MO2 profile** and a **separate test savegame**, never in your main playthrough.
> - New Smart Terrains and new simulation squads generally require a **new game** to appear correctly.
> - The Promzone example needs the **New Levels** addon (or another addon that provides the `promzona` level) in your installation. Without it, follow the same steps on a base-game level such as `l01_escape` (Cordon).
> - A feature that is not available in your build will say so honestly (for example `FEATURE_UNAVAILABLE`) instead of pretending to work. If a step in this tutorial does not match your screen, trust your screen and check the troubleshooting chapter.

---

## Contents

| # | Chapter | ⏱️ | You will have |
|---|---|---|---|
| 1 | [What Anomaly Studio does](#1-what-anomaly-studio-does) | 5 min | The big picture |
| 2 | [Installation and first start](#2-installation-and-first-start) | 10 min | Studio running |
| 3 | [Connect your Anomaly folder](#3-connect-your-anomaly-folder) | 5 min | Game data indexed (VFS) |
| 4 | [The interface at a glance](#4-the-interface-at-a-glance) | 5 min | Tab overview |
| 5 | [Load a level: the Promzone](#5-load-a-level-the-promzone) | 10 min | Level in 3D |
| 6 | [Camera, selection, and inspection](#6-camera-selection-and-inspection) | 10 min | Controls in your fingers |
| 7 | [Place, move, and snap your first object](#7-place-move-and-snap-your-first-object) | 15 min | First placed object |
| 8 | [Base building blocks: NPCs and Smart Terrains](#8-base-building-blocks-npcs-and-smart-terrains) | 10 min | Concepts understood |
| 9 | [Build the station base](#9-build-the-station-base) | 45 min | Base placed |
| 10 | [Create a dialog](#10-create-a-dialog) | 20 min | Trader dialog |
| 11 | [Build a quest as a Blueprint](#11-build-a-quest-as-a-blueprint) | 40 min | Repeatable + main quest |
| 12 | [Validation and pre-flight checks](#12-validation-and-pre-flight-checks) | 10 min | Green gate |
| 13 | [Export as MO2 package or .db0](#13-export-as-mo2-package-or-db0) | 10 min | Mod package |
| 14 | [Playtest in the game](#14-playtest-in-the-game) | 30 min | Base alive in-game |
| 15 | [Troubleshooting](#15-troubleshooting) | as needed | Fixes |
| 16 | [Glossary](#16-glossary) | reference | Terms |
| 17 | [Next steps](#17-next-steps) | 5 min | Ideas to grow |

**Your journey:**

```text
Install ──▶ Connect ──▶ Load level ──▶ Place ──▶ Build base ──▶ Dialog ──▶ Quests ──▶ Validate ──▶ Export ──▶ Playtest
  Ch.2       Ch.3         Ch.5         Ch.7       Ch.9         Ch.10      Ch.11       Ch.12       Ch.13      Ch.14
```

---

## 1. What Anomaly Studio does

> [!NOTE]
> 🎯 **Goal:** Understand what the Studio does for you · ⏱️ **Time:** 5 min · 🏁 **Result:** You know why you don't edit config files by hand

Modding S.T.A.L.K.E.R. Anomaly traditionally means unpacking tens of gigabytes of `.db0` archives, editing text configs (`.ltx`, `.xml`), writing Lua scripts, and compiling spawns with separate tools. One forgotten registration in one of ten files and your quest never appears in the PDA.

Anomaly Studio takes a different approach:

- It reads your Anomaly's `.db0` archives **directly and read-only** — no unpacking, no changes to your installation.
- You place objects and people visually in a 3D view of the real level.
- You build dialogs and quests as a **visual node graph** (Blueprint-style): events, conditions, and actions as connected boxes instead of code.
- A **validator** checks your work for softlocks, missing references, and incomplete registrations before export.
- Export produces a clean, isolated mod: an MO2 `.zip` package or a `.db0` archive. Your base game stays untouched, and removing the mod removes your changes.

Think of it like this: you describe *what* should exist and *what should happen*; the Studio generates and registers the technical files for you.

**✅ Chapter checklist**

- [ ] I can explain VFS, Blueprint, and validator in one sentence each

---

## 2. Installation and first start

> [!NOTE]
> 🎯 **Goal:** Get the Studio running · ⏱️ **Time:** 10 min · 🏁 **Result:** Studio window or browser UI open

### Option A: Release archive (recommended for beginners)

1. Download the archive for your system from the project's GitHub Releases page.
   - **Windows:** `Anomaly_Studio_..._Windows_x86_64.zip` — extract anywhere and launch `AnomalyStudio.exe`.
   - **Linux:** `Anomaly_Studio_..._Linux_x86_64.tar.gz` — extract and launch `./AnomalyStudio`.
2. The Studio opens as a desktop window or in your browser, depending on the build.

### Option B: From source (newest state, alpha)

You need Python 3.10 or newer. Pillow is required for textures; without it the Studio still starts, but levels stay gray.

```bash
# in the repository folder
python3 backend/server.py --port 8780
```

Then open <http://127.0.0.1:8780> in your browser. The server only binds to `127.0.0.1` (your own computer) and requires a per-start session token — foreign websites cannot call its API. Do not expose the port to your network.

Stop the server with `Ctrl+C` in the terminal.

> [!IMPORTANT]
> **Disk space:** The Studio materializes level and texture data from the `.db0` archives into a cache folder (`.studio_cache`). Plan several gigabytes of free space on that drive. A full disk is a common cause of level-loading errors.

**✅ Chapter checklist**

- [ ] Studio starts without errors
- [ ] I know how to stop it again

---

## 3. Connect your Anomaly folder

> [!NOTE]
> 🎯 **Goal:** Point the Studio at your game · ⏱️ **Time:** 5 min · 🏁 **Result:** Archives indexed, path shows Valid

On first launch, tell the Studio where your game lives:

1. Click **Paths & Settings** in the top bar.
2. **Anomaly installation:** select the root folder of your S.T.A.L.K.E.R. Anomaly 1.5.3 — the folder that contains `db/` and `bin/`.
   - Expected result: `Valid (N packed .db0 archives detected)` with your real archive count.
3. **MO2 path (optional, recommended):** select your Mod Organizer 2 folder or instance containing `mods/`. This lets the Studio see your active mods and export into your MO2 `mods/` folder.
4. **Addons input / Mods output:** choose folders *outside* your installation for imports and exports.
5. Click **Save & Validate All Paths**.

The Studio now indexes your archives in the background. This index is the **VFS** (Virtual File System): a map of every file inside every `.db0`, so the Studio can stream levels, models, textures, and configs on demand without unpacking anything.

![Paths & Settings](tutorial-images/export-spawn-check.png)

*Screenshot note: the export tab. A dedicated settings screenshot for the current design is still pending — see the placeholder list at the end of this tutorial.*

**✅ Chapter checklist**

- [ ] Anomaly path shows Valid with archive count
- [ ] MO2 path set (or consciously skipped)

---

## 4. The interface at a glance

> [!NOTE]
> 🎯 **Goal:** Know where everything lives · ⏱️ **Time:** 5 min · 🏁 **Result:** You can name all five tabs

The Studio is organized in tabs. You will use all of them in this tutorial:

| Tab | What it is for |
|---|---|
| **1. Story, Dialog & Quest Builder** | Visual node graph for dialogs and quests, with inspector and validation |
| **2. 3D World & Eden Placement** | The level in 3D: place objects and NPCs, move them with a gizmo, snap to ground |
| **3. 3D Asset & OGF Viewer** | Browse and preview models (`.ogf`) and textures (`.dds`) from the archives |
| **4. .db0 Export & Spawn Check** | Pre-flight validation and export as MO2 package or `.db0` |
| **5. Handbook & Shortcuts** | In-app help and keyboard shortcuts |

Below the work area is the **console**: a log that tells you honestly what happened — including errors. When something does not work, the console is the first place to look. `Ctrl+Z` / `Ctrl+Y` undo and redo almost everything, across all tabs, with a shared history.

![Story, Dialog & Quest Builder](tutorial-images/story-quest-builder.png)

*Tab 1: dialogs and quests as a visual node graph.*

**✅ Chapter checklist**

- [ ] I found the console
- [ ] I know Ctrl+Z / Ctrl+Y work everywhere

---

## 5. Load a level: the Promzone

> [!NOTE]
> 🎯 **Goal:** See the Promzone in 3D · ⏱️ **Time:** 10 min · 🏁 **Result:** Station visible, spawns listed

1. Open tab **2. 3D World & Eden Placement**.
2. In the level list on the left, search for `promzona` and click it.
   - No Promzone? The level comes from the New Levels addon. If it is not in your installation, pick `l01_escape` (Cordon) instead and follow along there — every step works the same.
3. Wait for the level to load. The first load builds geometry and texture caches and takes longer; later loads are much faster. The inspector shows loading progress honestly — if textures are still building, it says so.

You should now see the Promzone terrain, buildings, and the train station area. Existing spawns from the game (campfires, level changers, Smart Terrains) are listed on the left and shown in the 3D view. The Studio reads them from `all.spawn` / `level.spawn`, so you can see who and what already lives on the map before you build next to them.

![Promzone loaded](tutorial-images/promzone-station.png)

*The Promzone loaded in tab 2 — terrain, station, and existing spawns.*

> [!TIP]
> **Gray buildings?** Missing textures usually mean the texture belongs to a part of the game or addon that is not mounted, or Pillow is missing in a source install. See [Troubleshooting](#15-troubleshooting).

**✅ Chapter checklist**

- [ ] Level loaded with textures
- [ ] Existing spawns visible in list and 3D

---

## 6. Camera, selection, and inspection

> [!NOTE]
> 🎯 **Goal:** Move and inspect confidently · ⏱️ **Time:** 10 min · 🏁 **Result:** Camera controls feel natural

Learn these controls now; you will use them constantly:

| Action | Control |
|---|---|
| Orbit around a point | Left-drag |
| Zoom | Mouse wheel |
| Pan (slide sideways) | `Ctrl` + left-drag |
| Fly like in Eden | Hold right mouse button + `WASD`, mouse looks around, `Q`/`E` sink/rise, `Shift` = fast |
| Focus selection | `F` |
| Select object/spawn | Click it in 3D or in the list |
| Multi-select | `Shift` + drag a box, or `Ctrl`+click in the list |
| Undo / Redo | `Ctrl+Z` / `Ctrl+Y` |

Click any existing spawn — for example a campfire near the station. The **inspector** on the right shows what it is: name, section, position, and technical IDs. You do not need to understand every field; the important idea is: *everything on the map can be clicked, inspected, and understood.*

Fly to the train station. In the Promzone, the station is the Smart Terrain `prom_9` ("Yuzhniy train station") — it already has campfires, sitting points, guard paths, and a surge hideout. Our base will *add* life to this place instead of replacing what is there. That is the golden rule of good modding: **extend, don't overwrite.**


**✅ Chapter checklist**

- [ ] I can orbit, zoom, pan, and fly
- [ ] I clicked a spawn and read the inspector

---

## 7. Place, move, and snap your first object

> [!NOTE]
> 🎯 **Goal:** Place and adjust one object · ⏱️ **Time:** 15 min · 🏁 **Result:** Object placed, snapped, undo tested

Before building the whole base, place one object and learn the tools.

1. In the inspector's placement section, choose a preset — for example **Item: Medkit** or a quest box.
2. Click **Place on Terrain**, then click on the ground near the station. The object appears immediately in the 3D view, in the **Placed Objects** list, and in the inspector.
   - Alternative: press `R` (Click-Spawn) and click the ground; `Q`/`E` rotate the ghost preview before placing.
3. **Move it:** drag it with the gizmo arrows, or select **Move** (`W`) and drag on the terrain.
4. **Snap to ground:** press `G`. The object drops exactly onto the terrain surface — no floating, no sinking.
   - With **AI-Node Snap** enabled, `G` instead snaps to the nearest navigation node (the invisible network NPCs walk on) and tells you the node and distance. Far away from any node, it honestly refuses instead of teleporting your object somewhere wrong.
5. **Rotate / scale:** `E` rotates, `S` scales. Rotation is shown in degrees in the inspector.
6. **Undo / redo:** `Ctrl+Z` takes the last step back, `Ctrl+Y` redoes it. The **History** panel in the inspector lists every step; click an entry to jump straight there.
7. Delete the test object again, or keep it — your choice. Everything you place is part of your project and will be exported later.

![Object placed and snapped](tutorial-images/placed-snapped.png)

*Placed, moved, snapped: the gizmo and inspector stay in sync.*

Useful habits from the start:

- **Group related objects** (for example everything belonging to the trader corner) so you can hide, lock, or move them together.
- **Name things clearly.** `station_trader` will still make sense in a month; `object_17` will not.
- **Save often.** The Studio autosaves, but an explicit save before big changes is cheap insurance.

**✅ Chapter checklist**

- [ ] Object placed on terrain
- [ ] Snap to ground with G works
- [ ] Undo/redo tested

---

## 8. Base building blocks: NPCs and Smart Terrains

> [!NOTE]
> 🎯 **Goal:** Understand NPCs, routines, Smart Terrains · ⏱️ **Time:** 10 min · 🏁 **Result:** You know what makes a base alive

A base is more than placed objects. Three concepts make it alive:

### NPCs and routines

An **NPC** (non-player character) needs a *section* (what kind of person they are: trader, mechanic, guard), a *position*, and a *routine* (where they stand, sit, walk, and what they do there). In the Studio you place NPCs like objects and give them simple routine points: stand here, look there, walk this loop, sit at this campfire.

### Smart Terrains

A **Smart Terrain** is a place the game's simulation understands: a camp, a base, a lair. It has jobs (guard, patrol, campfire, sleep) that NPC squads can fill, a population limit, and respawn rules. Without a Smart Terrain, NPCs you place are decoration; with one, the simulation sends people there, replaces losses, and lets squads wander between places.

The Promzone station already has one (`prom_9`), so our base reuses it: existing campfires, sitting points, guard paths, and the surge hideout keep working, and we add our own people and routines alongside.

### Global registration

For the game to know your base exists, several registries must agree: simulation, PDA map markers, dialogs, tasks, faction relations. Doing this by hand means editing many files and forgetting one. In the Studio, these registrations are generated and checked at export — the validator complains if, for example, a quest target points nowhere or a dialog is not registered.

> [!WARNING]
> **New game warning:** New Smart Terrains and simulation squads are baked into a savegame when it is created. Plan on starting a **new game** to test a new base. This is normal for Anomaly mods, not a Studio limitation.

**✅ Chapter checklist**

- [ ] I know why prom_9 is reused, not replaced
- [ ] New-game requirement understood

---

## 9. Build the station base

> [!NOTE]
> 🎯 **Goal:** Build the whole station base · ⏱️ **Time:** 45 min · 🏁 **Result:** Trader, mechanic, stalkers, guards, patrol placed

Now the real thing. Our design is small and cozy, like the rookie village in the Cordon:

| Who / what | Where | Job |
|---|---|---|
| Trader | Station office (east) | Buys and sells, gives quests |
| Mechanic | Workshop corner (south) | Repairs and upgrades, gives quests |
| 3 free stalkers | Campfires | Sit, drink, tell stories — the soul of the base |
| 2 guards | East and west entrances | Watch the approaches |
| 1 patrol | Loop around the station | Walks east yard → platform → west camp → south |
| Campfire, personal box, 3 sleep places | Near the office | Player comfort: rest and stash |

Step by step:

1. **Create a project** for the base (for example `prom_station_base`) so your work stays separate from experiments.
2. **Place the comfort objects** first: campfire, personal box (`inventory_box`), sleep places. Snap each to the ground with `G`.
3. **Place the trader** in the office area and the **mechanic** at the workshop corner. Give them clear names (`prom_station_trader`, `prom_station_mechanic`).
4. **Place the three stalkers** at the existing campfires and give them sitting/waiting routines.
5. **Place the two guards** at the entrances, looking outward.
6. **Create the patrol route:** place the patrol NPC and define its loop points around the station.
7. **Check distances to danger:** keep placements away from anomalies and radiation. The validator checks hazard distances at export, but eyeballing it now saves a round trip.
8. **Save the project.**

![Station base layout](tutorial-images/station-base-layout.png)

*Top-down layout of the finished example base: trader and sleep places in the east, stalkers and guards in the west, mechanic in the south, patrol loop around everything.*

Design tips that make a base feel alive:

- **Reasons to stay:** trader + mechanic + bed + stash turn a location into a home.
- **People need routines:** sitting, guarding, patrolling. Standing still forever looks broken.
- **Small is fine.** Eight people with routines feel more alive than thirty statues.
- **Leave room to grow.** You can add a second faction base at the other end of the map later and let patrols clash in the middle.

**✅ Chapter checklist**

- [ ] All people and comfort objects placed and snapped
- [ ] Patrol loop defined
- [ ] Project saved

---

## 10. Create a dialog

> [!NOTE]
> 🎯 **Goal:** Give the trader a voice · ⏱️ **Time:** 20 min · 🏁 **Result:** Intro dialog with choices

Dialogs are conversations: lines, choices, and effects (start a quest, give an item, set a flag). Build the trader's introduction:

1. Open tab **1. Story, Dialog & Quest Builder**.
2. Create a new dialog for the trader, for example `prom_station_trader_intro`.
3. Add nodes:
   - **NPC line:** "New face at Yuzhniy. You looking for work, or just passing through?"
   - **Player choices:** "Looking for work." / "Just passing through." / "What is this place?"
   - **Branch answers** for each choice, ending the dialog politely.
4. In the inspector, set the dialog's owner/conditions so it belongs to your trader.
5. Save. The graph persists with your project; **Reset Graph…** returns to the fresh state if you ever want to start over (it keeps a backup).

Keep dialogs short and functional at first. You can add flavor later; a working three-line dialog beats a broken novel.

![Quest and dialog graph](tutorial-images/story-quest-builder.png)

*Nodes and typed wires: if a wire refuses, the message says why.*

**✅ Chapter checklist**

- [ ] Dialog graph saved
- [ ] Choices branch and end cleanly

---

## 11. Build a quest as a Blueprint

> [!NOTE]
> 🎯 **Goal:** Build quests as Blueprints · ⏱️ **Time:** 40 min · 🏁 **Result:** Repeatable quest + main quest wired

Quests in the Studio are **Blueprint graphs**: boxes (nodes) connected by wires. The main node types are:

- **Event** — something happens (dialog choice, entering an area, picking up an item).
- **Condition** — a check (has item? flag set? NPC alive?).
- **Action** — something changes (give reward, set flag, spawn, update PDA marker).

Pins are **typed**: a wire only connects where it makes sense, and the validator complains immediately when a connection or reference is wrong. This is the same idea as UE5 Blueprints, adapted to Anomaly's quest system.

### 11.1 A repeatable quest: artifact fetch

1. In the Quest Builder, create a new quest for the trader, for example `prom_station_trader_task_1`.
2. Add nodes in this flow:
   - **Event:** Player accepts the job in dialog.
   - **Action:** PDA marker on an anomaly field; objective "Bring me an artifact."
   - **Condition:** Player has the artifact and talks to the trader.
   - **Action:** Take artifact, pay reward, increase goodwill with free stalkers.
   - **Action:** Set a cooldown so the quest becomes repeatable later instead of disappearing forever.
3. Connect the pins. If a wire refuses to connect, read the message — it tells you which types mismatch.
4. Run the simulation/validation in the graph view to walk the quest logic without starting the game.

Repeatable quests are the daily bread of a base: artifact fetch, mutant hunt, supply run, bounty. Rotate targets and rewards so they stay fresh.

### 11.2 A small main quest: "A place at Yuzhniy"

Now a short story in three beats:

1. **Arrival:** The trader's intro dialog offers a small favor — fetch a supply crate from the mechanic. Accepting sets a flag (`prom_station_intro_done`) and starts the quest.
2. **The errand:** PDA marker points to the mechanic. His dialog hands over the crate and sets `prom_station_supply_delivered`; the marker switches back to the trader.
3. **Belonging:** Deliver the crate. Reward: money, goodwill, and the feeling that the base is now partly yours. The personal box and sleep place you placed earlier suddenly mean something.

Important design rule: **every quest must be finishable and failable without softlocking.** If the player cancels or fails, the quest should become available again or end cleanly — never leave the player stuck with an impossible objective. The validator checks exactly this.

**✅ Chapter checklist**

- [ ] Artifact-fetch quest validated in graph
- [ ] Main quest beats connected
- [ ] Cancel/retake path exists

---

## 12. Validation and pre-flight checks

> [!NOTE]
> 🎯 **Goal:** Let the validator protect you · ⏱️ **Time:** 10 min · 🏁 **Result:** Pre-flight green

Before export, let the Studio check your work:

1. In the Quest Builder, run **Pre-Flight** / validation. Read every message:
   - **Errors** block export. Fix them first — they are real problems (missing target, broken reference, softlock).
   - **Warnings** deserve a look but may be acceptable (for example a value that cannot be verified without the full game data).
2. In tab **4. .db0 Export & Spawn Check**, run the **Spawn & Load Check**.
3. Fix, re-run, repeat until the gate is green.

This gate is your friend. A blocked export with a clear message is the Studio protecting your savegame. Never work around it by editing exported files by hand unless you know exactly why.

![Export and spawn check](tutorial-images/export-spawn-check.png)

*Tab 4: pre-flight gate and export. Green means go.*

**✅ Chapter checklist**

- [ ] No errors left
- [ ] Warnings read and understood

---

## 13. Export as MO2 package or .db0

> [!NOTE]
> 🎯 **Goal:** Export your mod · ⏱️ **Time:** 10 min · 🏁 **Result:** MO2 package or .db0 in output folder

1. Open tab **4. .db0 Export & Spawn Check**.
2. Choose the format:
   - **MO2 package (`.zip`)** — recommended. Install it in Mod Organizer 2 like any other mod; enable/disable per profile; nothing touches your game folder.
   - **`.db0` archive** — for sharing or manual installation into `db/mods/`.
3. Export. The validator runs again as part of the export; if it blocks, read the message and fix the cause (see Troubleshooting).
4. Check the output folder: you should see your mod with `gamedata/` contents (configs, dialogs, tasks, spawn script) and, for MO2, a `meta.ini`.

Your exported mod contains only *your* additions — no game assets are copied or redistributed. Anyone using it needs their own Anomaly installation (and New Levels for the Promzone).

**✅ Chapter checklist**

- [ ] Export finished without blocked gate
- [ ] Package contents checked

---

## 14. Playtest in the game

> [!NOTE]
> 🎯 **Goal:** See your base alive · ⏱️ **Time:** 30 min · 🏁 **Result:** Playtest notes written

Time to see your base alive:

1. **Copy your MO2 profile** (for example `Playtest`) and enable your exported mod only there. Keep your main profile untouched.
2. **Start a new game** — new Smart Terrain population and simulation entries need it.
3. Travel to the Promzone station. Check, in order:
   - Are the trader, mechanic, stalkers, guards, and patrol present?
   - Do routines look right (sitting, guarding, patrolling) or is someone stuck in geometry?
   - Does the trader dialog open? Does trade work?
   - Accept the repeatable quest. Does the PDA marker appear? Can you finish and get paid?
   - Play the main quest start to finish. Try cancelling it once — can you take it again?
   - Sleep, use the personal box, wait for night. Does the base feel safe and alive?
4. Write down everything that looks wrong, with screenshots if possible. "Trader stands inside the desk" is a fixable report; "base broken" is not.
5. Fix in the Studio, re-export, retest. This loop — build, validate, export, playtest — is the whole craft.

> [!IMPORTANT]
> **Removing your mod:** Disable it in MO2 and start a fresh savegame. NPCs spawned by script into an existing savegame may not disappear cleanly from that save — another reason to test in a separate profile and save.

**✅ Chapter checklist**

- [ ] New game in copied MO2 profile
- [ ] Dialog, trade, both quests tested
- [ ] Issues written down with screenshots

---

## 15. Troubleshooting

| Symptom | First check |
|---|---|
| Gray / missing textures | Pillow installed? Addon mounted? |
| Level does not load | Console log, disk space, Anomaly path |
| Export blocked | Read the validation message literally |
| Quest softlocks | Reachable target? Cancel/retake path? |
| NPCs do not appear | New game? Mod enabled in launched profile? |
| `FEATURE_UNAVAILABLE` | Module not in your build yet — honest answer, not a bug |


### Textures are gray or missing

- **Pillow missing** (source install): install Pillow and restart the Studio.
- **Addon not mounted:** the level's textures may belong to an addon (for example New Levels) that is not active in your MO2 profile or not found via the MO2 path. Check **Paths & Settings**.
- **Cache incomplete:** let the first load finish; texture building continues in the background and the inspector says so.

### A level does not load

- Check the console log for the real error.
- Check free disk space for `.studio_cache`.
- Verify the Anomaly path points at the folder containing `db/` and `bin/`.

### Export is blocked

Read the validation message literally; it names the problem:

- **Missing mesh/item:** you placed or referenced something that is not in the mounted data. Remove it or mount the addon that provides it.
- **Quest error:** a target, dialog, or reward reference is broken. Open the graph and follow the highlighted node.
- **Unverifiable value (warning):** some IDs can only be checked against full game data. Warnings do not block; errors do.

### A quest softlocks in-game

- Did every objective have a reachable target and a PDA marker?
- Can the quest be cancelled and retaken? Test this deliberately.
- Run the graph validation/simulation again and walk every branch, including failure branches.

### NPCs do not appear

- Did you start a **new game** after enabling the mod?
- Is the mod enabled in the MO2 profile you launched?
- Is the Smart Terrain population limit already full with existing squads?

### The Studio says FEATURE_UNAVAILABLE

That module is not part of your build yet. The Studio answers honestly instead of faking results. Check the Handbook tab and the audit documentation for the current state.

---

## 16. Glossary

| Term | Meaning |
|---|---|
| **.db0** | Anomaly's archive format. The Studio reads these directly, read-only. |
| **ALife** | The simulation that moves NPCs and mutants around the Zone, online near you and offline far away. |
| **Blueprint** | Visual node graph for quest logic: events, conditions, actions connected by typed wires. |
| **CFORM** | Collision geometry of a level — what you can stand on and bump into. |
| **DLTX** | A config system that merges small override files instead of replacing whole configs. |
| **GVID / LVID** | Game Vertex ID / Level Vertex ID: addresses in the global and local navigation graphs. NPCs use them to know where things are. |
| **Infoportion** | A named flag the game remembers ("intro done", "crate delivered"). Quests are built from these. |
| **LTX** | Anomaly's text config format. The Studio generates these for you. |
| **MO2** | Mod Organizer 2, the mod manager. Exporting as an MO2 package keeps your game folder clean. |
| **OGF** | The 3D model format of the X-Ray/Monolith engine. |
| **Pre-flight** | Validation run before export: references, softlocks, spawn/load checks. |
| **Smart Terrain** | A simulation place (camp/base/lair) with jobs, population, and respawn. |
| **Softlock** | A quest state where the player can neither finish nor fail — the validator's main enemy. |
| **Spawn** | Anything placed into the world: NPC, item, campfire, level changer. |
| **VFS** | Virtual File System: the Studio's index over all `.db0` archives. |

---

## 17. Next steps

You built a base, dialogs, a repeatable quest, and a main quest — and exported and playtested them. From here:

1. **Grow the base:** more routines, a second trader, night guards, a wounded-stalker event.
2. **Add a rival base:** mercenaries at the other end of the map, patrols clashing in the middle. Two poles make a map feel alive.
3. **More quest templates:** escort, defense, bounty, supply run — reuse your Blueprint patterns.
4. **Other levels:** apply the same recipe to Grimwood, Collaider, or a base-game level. Every empty map is an invitation.
5. **Share your mod:** export as MO2 package, write a short description (requirements, new game needed, known issues), and credit the tools and addons you built on.

And remember the workshop rules that built this Studio:

- *Don't stack shit on shit.* Fix the foundation before adding features.
- *Reporting sets you free.* Write down every bug you find, honestly.
- *Everything goes in the docs.* Future you is a stranger; leave them notes.

Good hunting, stalker. See you at the station.

---

## Screenshot placeholders (to be captured)

The following screenshots are referenced in spirit but not yet captured for the current design; capture them before publishing the tutorial:

1. **Paths & Settings dialog** with a valid Anomaly path and archive count.
2. **Level list search** for `promzona` before loading.
3. **Inspector sections** (Selection / Placement / Transform) with a placed object.
4. **Blueprint graph** of the artifact-fetch quest with typed pins visible.
5. **Pre-flight result** with one error and one warning, showing honest messages.
6. **MO2 export result** and the exported package contents.
7. **In-game shot** of the finished station base at dusk (requires playtest on a real installation).

*Tutorial version: 2026-12-20, for Anomaly Studio alpha (source state after the Promzone base showcase). UI labels follow the English interface; if your build differs, the Handbook tab in the Studio is the source of truth.*

# Anomaly Studio Tutorial

## Build your first living base in S.T.A.L.K.E.R. Anomaly 1.5.3

![The Promzone train station](tutorial-images/promzone-station.png)

*The Promzone train station. This empty place will become your base.*

> **Please read first — early alpha tech demo:** Anomaly Studio is not a finished product. It can bug, crash, or lose work, and some features are incomplete. That is normal at this stage — you are testing it and giving feedback. So: back up your savegames and mods, use a separate test profile in Mod Organizer 2, save often, and please report bugs you find.

You will build a small free-stalker base at the Promzone station: a trader, a mechanic, stalkers, guards, a patrol, a dialog and two quests. Then you export it as a mod and test it in the game. No experience needed. About 2–3 hours, chapter by chapter.

Work from top to bottom. Every chapter has a goal and a checklist at the end. If a box does not fit yet, fix that first. Do not build on a broken step.

**Contents:** 1 What is Anomaly Studio? · 2 Start the Studio · 3 Tell the Studio where your game is · 4 The six tabs · 5 Open the Promzone · 6 Move the camera · 7 Place your first object · 8 People and places · 9 Build the station base · 10 Give the trader a dialog · 11 Make two quests · 12 Let the Studio check your work · 13 Export your mod · 14 Test it in the game · 15 When something goes wrong · 16 Words explained · 17 What next?

---

## 1. What is Anomaly Studio?

Normally, modding Anomaly is hard work. The game files are packed in big archives. Quests need many text files. One small mistake, and your quest never shows up in the game.

Anomaly Studio makes this easier:

- **It reads your game files directly.** You do not unpack anything. Your game folder is not changed.
- **You build in 3D.** You see the real level. You place people and objects with the mouse.
- **Quests are pictures, not code.** You connect boxes with lines. Like building blocks.
- **It checks your work.** Before export, the Studio looks for errors and tells you what is wrong.
- **Export is clean.** You get one mod package. Remove the package, and your changes are gone.

Simple idea: you say *what* should exist and *what* should happen. The Studio writes the technical files for you.

**You need:** S.T.A.L.K.E.R. Anomaly 1.5.3 · the New Levels addon (it adds the Promzone map) · Mod Organizer 2 (recommended) · a few gigabytes of free disk space for the cache.

No Promzone? Use a normal game map instead, for example Cordon (`l01_escape`). Every step works the same way.

- [ ] I know what the Studio does for me
- [ ] I have the game and MO2 ready

## 2. Start the Studio

Remember: this is an **early alpha tech demo**, not a finished product. Expect bugs, crashes and incomplete features. Back up your savegames and mods, and test in a separate MO2 profile.

There are two ways to start. **Way A is easy.** Way B is for people who want the newest code.

### Way A: Download the ready-made version (recommended)

1. Go to the project page on GitHub: **EternalPainModding / anomaly-153-studio**.
2. Open **Releases** and download the file for your system.
3. Unpack the file. Put the folder anywhere you like, for example on your Desktop.

| System | File | Start it like this |
|---|---|---|
| **Windows** | `..._Windows_x86_64.zip` | Double-click `AnomalyStudio.exe` |
| **Linux** | `..._Linux_x86_64.tar.gz` | Double-click `AnomalyStudio`, or in a terminal: `./AnomalyStudio` |

That is all. No Python. No setup. The Studio window opens.

> **Honest note:** The ready-made version is older than the newest code. Some things in this tutorial may look a little different, or may not exist yet in your download. If a button is missing, that is why. Way B always has the newest state.

### Way B: Start from the code (newest state)

For this you need **Python 3.10 or newer**. It is free from python.org. On Windows, tick **“Add Python to PATH”** during installation. That one tick saves a lot of trouble.

You also want **Pillow**. Without Pillow the Studio starts, but levels have no textures and stay gray.

**Windows:** Open the Studio folder. Click in the address bar of the Explorer, type `cmd` and press Enter. A black window opens. Type these two lines:

```bat
py -m pip install Pillow
py backend\server.py
```

**Linux:** Open a terminal in the Studio folder and type:

```bash
python3 -m pip install Pillow
./launch_anomaly_studio.sh
```

The Linux script starts the Studio and opens your browser for you. If you prefer, `python3 backend/server.py` works too.

**macOS:** There is no ready-made download. Use Way B with `python3 backend/server.py`. It is not officially tested.

### What happens when it starts?

The Studio is a small program on your own computer. It opens in your browser at `http://127.0.0.1:8780`. `127.0.0.1` means “this computer”. Nothing goes to the internet. Nobody else can reach it. The black window (terminal) must stay open while you work. That is normal — it *is* the Studio.

### Stop the Studio

| How you started | How you stop |
|---|---|
| Ready-made version (Way A) | Close the Studio window. |
| Windows / Linux with `server.py` | Click the black window, press `Ctrl + C`. |
| Linux script | `kill $(cat .studio_cache/server.pid)` |

### Start problems — quick fixes

| You see | Do this |
|---|---|
| “python is not recognized” (Windows) | Python is not in PATH. Use `py` instead of `python`, or install Python again with the PATH tick. |
| “AnomalyStudio.exe not found” | You unpacked only part of the download. Unpack the whole ZIP again. |
| “Port 8780 is already in use” | The Studio is probably already running. Open the address in your browser. Or stop the old one first. |
| Browser shows nothing | Wait a few seconds. Check the black window for an error message. Then reload the page. |
| Levels are gray, no textures | Pillow is missing. Install it (see Way B) and restart the Studio. |
| Windows asks about the firewall | Allow it for private networks. The Studio only talks to your own computer. |

- [ ] The Studio is open on my screen
- [ ] I know how to stop it again

## 3. Tell the Studio where your game is

The Studio must know where Anomaly is installed. You do this once.

1. Click **Paths & Settings** at the top.
2. For **Anomaly installation**, choose your Anomaly folder. It is the folder that contains `db` and `bin`.
3. The Studio should now say **Valid** and show how many archives it found.
4. Optional but good: choose your **MO2 folder** too. Then the Studio can see your mods and export into MO2.
5. Click **Save**.

Now the Studio makes a list of all files inside the game archives. This list has a technical name: **VFS**. You do not need to remember it. Just know: the Studio can now find every level, model and texture — without unpacking your game.

The first start takes longer. The Studio builds its cache. Later starts are much faster.

- [ ] My Anomaly folder shows “Valid”
- [ ] MO2 is set, or I skipped it on purpose

## 4. The six tabs

![The six tabs at the top: Tab 1 is Story, Tab 2 is the 3D world, Tab 5 is export](tutorial-images/tabs-overview.png)

| Tab | What it is for |
|---|---|
| **1. Story, Dialog & Quest Builder** | Dialogs and quests as boxes with lines. |
| **2. World** | The map in 3D. Place people and objects here. |
| **3. 3D Asset & OGF Viewer** | Look at models and textures from the game. |
| **4. LTX Config Editor** | Edit configs and project overrides. |
| **5. .db0 Export & Spawn Check** | Check your work and export your mod. |
| **6. Handbook & Shortcuts** | Help inside the Studio. |

![Tab 1, the quest builder: task list on the left, quest boxes in the middle, Validation: OK at the top](tutorial-images/quest-nodes-pins.png)

At the bottom is the **console**. It writes down what happens — also errors. If something does not work, look there first.

Two keys work everywhere: `Ctrl + Z` = undo, `Ctrl + Y` = redo.

- [ ] I found the console at the bottom
- [ ] I know Ctrl+Z and Ctrl+Y

## 5. Open the Promzone

1. Open tab **2. 3D World**.
2. On the left is the list of maps. Search for `promzona`.
3. Click it. Wait while it loads. The first time takes a while.

![The Promzone station from above: station building in the middle, train and tracks on the left](tutorial-images/promzone-station.png)

You now see the land, the buildings and the station. On the left is a list of everything that already exists on this map: campfires, doors to other maps, camps. Click an entry and the Studio shows you where it is.

> **No Promzone in the list?** The map comes from the New Levels addon. Install it in MO2, or use Cordon (`l01_escape`) instead. The steps are the same.
>
> **Buildings gray?** Textures are missing. Check Pillow (Chapter 2) and that the addon is active in MO2.

- [ ] The map is loaded with textures
- [ ] I can see the station

## 6. Move the camera

| What | How |
|---|---|
| Turn around a point | Hold left mouse button, drag |
| Zoom in / out | Mouse wheel |
| Slide sideways | `Ctrl` + left mouse button, drag |
| Fly | Hold right mouse button + `W A S D`. Mouse = look. `Q`/`E` = down/up. `Shift` = fast |
| Jump to selected thing | `F` |
| Select something | Click it in 3D, or click its name in the list |
| Select many | `Shift` + drag a box around them |

Fly to the station. Click a campfire. On the right, the **inspector** shows what it is. You do not need to understand every field. The idea is simple: **everything on the map can be clicked and inspected.**

The station already has a camp with campfires and guard paths. We will **add** our base to it. We do not delete what is there. Golden rule: **extend, do not overwrite.**

- [ ] I can turn, zoom and fly
- [ ] I clicked something and read the inspector

## 7. Place your first object

1. On the right, in the placement area, choose a preset. For example a medkit or a box.
2. Click **Place on Terrain**. Then click on the ground near the station. Done — the object is there.
3. **Move it:** drag the colored arrows. Or press `W` and drag it over the ground.
4. **Put it on the ground:** press `G`. No floating. No sinking.
5. **Turn it:** press `E`. **Bigger or smaller:** press `S`.
6. **Undo:** `Ctrl + Z`. Try it. Then `Ctrl + Y` to bring it back.

![A placed object selected: Personal stash label and coloured move arrows in the middle, inspector on the right](tutorial-images/placed-object-gizmo.png)

Good habits: give clear names (`station_trader`, not `object_17`) · save often · group things that belong together.

- [ ] I placed an object
- [ ] G puts it on the ground
- [ ] Undo and redo work

## 8. People and places

![A placed trader selected, coloured move arrows at his feet; people stand in a T-pose in the editor and move in the game](tutorial-images/npc-close.png)

A base is not just objects. Three ideas make it alive.

**1. People need a job.** A person in the game is called an **NPC**. Every NPC needs three things: **who** they are (trader, mechanic, guard), **where** they stand, and **what they do** (sit at the fire, watch the gate, walk a patrol).

**2. Places need a camp.** The game simulation only understands places that are registered as a camp. The technical name is **Smart Terrain**. A camp has jobs, a limit for people, and rules for replacements when someone dies. The station already has such a camp. We use it.

**3. The game must know your base.** A base must be registered in several lists: simulation, map markers, dialogs, quests. By hand, this is where most mods break. In the Studio, these registrations are made for you at export — and checked before.

> **Important:** New camps and new people only appear in a **new game**. Your old savegame does not know them. That is normal in Anomaly, not a Studio bug.

- [ ] I know why we use the existing camp
- [ ] I know I need a new game for testing

## 9. Build the station base

Our base is small and cozy, like the rookie village in Cordon:

| Who / what | Where | Job |
|---|---|---|
| Trader | Station office | Buys, sells, gives quests |
| Mechanic | Workshop corner | Repairs, upgrades, gives quests |
| 3 free stalkers | At the campfires | Sit, drink, talk — the soul of the base |
| 2 guards | Both entrances | Watch who comes in |
| 1 patrol | Loop around the station | Walks and keeps the area safe |
| Campfire, box, 3 beds | Near the office | Sleep and store your things |

1. **Make a project** for the base, for example `prom_station_base`.
2. **Place the comfort things first:** campfire, personal box, beds. Press `G` for each one.
3. **Place the trader** in the office and the **mechanic** in the workshop. Give clear names.
4. **Place the three stalkers** at the campfires. Give them sitting routines.
5. **Place the two guards** at the entrances, looking outward.
6. **Make the patrol route:** place the patrol person and set the loop points around the station.
7. Keep away from anomalies and radiation. Then **save the project**.

![Top-down plan of the finished base: trader, mechanic, guards, patrol route, campfire, stash and sleeping places](tutorial-images/station-base-layout.png)

What makes a base feel alive? Reasons to stay: trader + mechanic + bed + box. People with routines. Eight people with routines beat thirty statues.

## 10. Give the trader a dialog

A dialog is a conversation: the NPC says something, you choose an answer, something happens.

1. Open tab **1. Story, Dialog & Quest Builder**.
2. Make a new dialog for the trader. Name it `prom_station_trader_intro`.
3. Add a **trader line**: “New face at Yuzhniy. Looking for work, or just passing through?”
4. Add **player answers**: “Looking for work.” / “Just passing through.” / “What is this place?”
5. For each answer, add a short trader reply. End the dialog politely.
6. Connect the boxes with lines. Save.

![Quest boxes up close, each with title, text and connection points](tutorial-images/quest-nodes-pins.png)

Keep it short. A working three-line dialog is better than a broken novel.

- [ ] Dialog saved
- [ ] Every answer leads somewhere and ends cleanly

## 11. Make two quests

Quests in the Studio are boxes with lines. Three kinds of boxes:

| Box | Meaning | Example |
|---|---|---|
| **Event** | Something happens | Player accepts the job |
| **Condition** | A check | Does the player have the artifact? |
| **Action** | Something changes | Pay the reward, set a map marker |

Lines only connect where they make sense. If a line refuses, read the message — it tells you why.

### Quest 1: Bring me an artifact (repeatable)

1. Make a new quest for the trader: `prom_station_trader_task_1`.
2. **Event:** player accepts the job in the dialog.
3. **Action:** map marker on an anomaly field. Text: “Bring me an artifact.”
4. **Condition:** player has the artifact and talks to the trader.
5. **Action:** take the artifact, pay money, trader likes you more.
6. **Action:** wait some time, then the quest can be taken again. That makes it repeatable.

### Quest 2: A place at Yuzhniy (main quest)

1. The trader asks a favor: fetch a supply crate from the mechanic.
2. Map marker points to the mechanic. He gives you the crate.
3. Marker points back to the trader. You deliver the crate.
4. Reward: money and goodwill. The base is now partly yours.

> **The golden quest rule:** The player must always be able to finish, fail or cancel a quest. Never leave the player stuck. The Studio checks this for you in the next chapter.

- [ ] Artifact quest is connected
- [ ] Main quest has start, middle and end
- [ ] Cancel and retake is possible

## 12. Let the Studio check your work

1. In tab 1, run **Validation / Pre-Flight**.
2. Read every message. **Errors** stop the export. They are real problems. Fix them.
3. **Warnings** are “please look at this”. They do not stop you.
4. In tab 5, run the **Spawn & Load Check**.
5. Fix, check again, repeat — until it is green.

![Tab 5, export: Run Pre-Flight Check first, then Export MO2 Mod Package](tutorial-images/export-preflight.png)

A blocked export is not the Studio being mean. It is the Studio protecting your savegame. Read the message. It names the problem.

- [ ] No errors left
- [ ] I read and understood the warnings

## 13. Export your mod

1. Open tab **5. .db0 Export & Spawn Check**.
2. Choose the format:
   - **MO2 package (.zip)** — recommended. Install it in MO2 like any mod. Turn it on or off per profile. Your game folder stays clean.
   - **.db0 archive** — for sharing, or manual install into `db/mods`.
3. Click **Build MO2-ready .zip (pre-flight gated)** for an MO2 package, or **Build & verify .db0** for a `.db0` archive. The Studio runs pre-flight again. If it stops, read the message and fix the cause.
4. Look in the output folder. Your mod is there.

Your package contains only **your** work. No game files are copied. Anyone who uses your mod needs their own Anomaly — and New Levels for the Promzone.

- [ ] Export finished
- [ ] I looked inside the package

## 14. Test it in the game

1. **Copy your MO2 profile.** Name the copy `Playtest`. Turn your mod on only there. Your main profile stays untouched.
2. **Start a new game.** New people and camps need it (Chapter 8).
3. Travel to the Promzone station. Check one by one:
   - Are trader, mechanic, stalkers, guards and patrol there?
   - Do they sit, guard and walk — or is someone stuck in a wall?
   - Does the trader dialog open? Can you trade?
   - Take the artifact quest. Is there a map marker? Can you finish and get paid?
   - Play the main quest. Cancel it once on purpose. Can you take it again?
   - Sleep. Use your box. Wait for night. Does it feel safe?
4. **Write down** everything that looks wrong. Take screenshots. “Trader stands inside the desk” can be fixed. “Base broken” cannot.
5. Fix in the Studio. Export again. Test again.

That loop — **build, check, export, test** — is the whole craft.

> **Removing your mod:** Turn it off in MO2 and start a fresh savegame. People spawned into an old savegame may not disappear cleanly. One more reason for the separate test profile.

- [ ] New game in the copied profile
- [ ] Dialog, trade and both quests tested
- [ ] Problems written down

## 15. When something goes wrong

| Problem | First check |
|---|---|
| Studio does not start | Chapter 2, quick fixes table. |
| Map is gray, no textures | Pillow installed? Addon active in MO2? Restart the Studio. |
| Promzone not in the list | New Levels addon installed and active? Or use Cordon. |
| Map does not load | Read the console at the bottom. Check free disk space. Check the Anomaly folder in Paths & Settings. |
| Export is blocked | Read the message word for word. It names the broken thing. Fix it, do not work around it. |
| Quest cannot be finished | Is the target reachable? Is there a map marker? Can the player cancel and retake? Run validation again. |
| People do not appear in game | New game started? Mod on in the profile you launched? Camp already full? |
| “FEATURE_UNAVAILABLE” | That part is not in your version yet. The Studio says so honestly instead of faking it. |

Asking for help: say what you did, what you expected, what happened, and add a screenshot plus the console text. Good reports get good answers.

## 16. Words explained

| Word | Simple meaning |
|---|---|
| **.db0** | The game's archive files. The Studio reads them directly. |
| **ALife** | The simulation that moves people and mutants around the Zone. |
| **Blueprint** | Quest logic as boxes with lines. No code. |
| **Cache** | Files the Studio builds to load faster next time. Safe to delete. |
| **Dialog** | A conversation with an NPC. |
| **Export** | Turning your project into a mod package. |
| **Infoportion** | A flag the game remembers, like “intro done”. Quests use these. |
| **MO2** | Mod Organizer 2. Installs mods without touching your game folder. |
| **NPC** | A person in the game who is not you. |
| **OGF** | The 3D model format of the game engine. |
| **Pre-flight** | The check before export. Finds errors early. |
| **Smart Terrain** | A registered camp/base the simulation understands. |
| **Softlock** | A quest you can neither finish nor fail. The validator hunts these. |
| **Spawn** | Anything placed in the world: person, item, campfire. |
| **VFS** | The Studio's list of all files inside the game archives. |

## 17. What next?

You built a base, a dialog, a repeatable quest and a main quest. You checked it, exported it and tested it in the game. That is real modding.

1. **Grow the base:** night guards, a second trader, a wounded stalker event.
2. **Add a rival base:** mercenaries at the other end of the map. Patrols meet in the middle. Two poles make a map feel alive.
3. **More quest types:** escort, defense, bounty, supply run. Reuse your quest patterns.
4. **Other maps:** Grimwood, Collaider, or a normal game map. Every empty place is an invitation.
5. **Share your mod:** export as MO2 package, write what it needs (Anomaly, New Levels, new game), and credit the tools you used.

**The workshop rules**

- **Do not stack shit on shit.** Fix the foundation before you add more.
- **Reporting sets you free.** Write down every bug you find.
- **Everything goes in the docs.** Future you is a stranger. Leave notes.

Good hunting, stalker. See you at the station.

---

*Anomaly Studio Tutorial · December 2026 · Alpha software — back up before testing. A polished PDF version of this tutorial is available as `anomaly-studio-tutorial.pdf`.*

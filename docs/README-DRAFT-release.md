<!--
DRAFT for the next release. Do not publish as the live README yet.
When releasing: move to README.md, fix image paths (drop the ../ and
tutorial-images/ prefixes as needed), fill in the version and download
links, and re-check every claim against the actual release build.
-->

# S.T.A.L.K.E.R. Anomaly 1.5.3 Studio

![Anomaly Studio banner](../frontend/assets/anomaly_studio_banner_yellow_black.png)

> **Early alpha / tech demo — please read this first**
>
> Anomaly Studio is an early alpha and more of a tech demo than a finished
> product. It can bug, crash, and produce broken exports. Nothing here is
> guaranteed to work on your installation. Always back up your `gamedata/`
> folder, your savegames, and your Mod Organizer 2 profiles before testing
> anything exported with this tool, and test in a copied MO2 profile with a
> separate savegame — never in your main playthrough.

Anomaly Studio is a standalone, open-source modding tool for
**S.T.A.L.K.E.R. Anomaly 1.5.3**. The goal: build living levels, bases,
quests, and eventually whole campaigns without deep prior knowledge of the
engine's file formats.

Instead of unpacking tens of gigabytes of `.db0` archives first, the Studio
reads your Anomaly installation's `.db0` files directly (read-only) and
exports your work as a Mod Organizer 2 package or a `.db0` archive.

![Editor tabs overview](tutorial-images/tabs-overview.png)

## What is in this build

- **3D level editor** — view Anomaly levels with textured geometry, trees,
  terrain, spawn points, and NPC/item meshes; place objects and NPCs with a
  transform gizmo, snap-to-ground, groups, multi-selection, and undo.
- **Quest & dialog builder** — visual node graph with typed pins,
  validation, and simulation, so broken quest logic is caught before export.
- **Base building showcase** — the Promzone station base and the Mercenary
  gas-station base were built with the Studio as test cases, including
  traders, guards, patrols, and repeatable quests.
- **Asset viewer** — browse `.ogf` models and `.dds` textures straight from
  the game archives.
- **Export with pre-flight checks** — MO2 `.zip` or `.db0` export with a
  validation gate that reports unresolved references instead of silently
  shipping them.
- **Shortcuts tab** — in-app keyboard shortcut overview (the full handbook
  comes later).

![Promzone station in the 3D editor](tutorial-images/promzone-station.png)

![Placed object with gizmo](tutorial-images/placed-object-gizmo.png)

![Quest nodes with typed pins](tutorial-images/quest-nodes-pins.png)

## Honest limitations

- Early alpha: expect bugs and crashes, in the editor and possibly in-game.
- Some panels are previews without a working backend; they say so instead of
  faking results.
- Exported bases/quests need playtesting on a real installation — validation
  passing is not proof that the engine accepts everything.
- Vanilla spawn deletions and a few engine formats (e.g. `shaders.xr`) are
  not fully handled yet. See `docs/AUDIT.md` for the open list.

## Install

### Windows

1. Download the Windows archive from the
   [releases page](https://github.com/EternalPainModding/anomaly-153-studio/releases)
   and extract it anywhere.
2. Launch `AnomalyStudio.exe`.
3. In **Paths & Settings**, select your S.T.A.L.K.E.R. Anomaly 1.5.3 folder
   (the one containing `db/` and `bin/`), optionally your MO2 folder, then
   **Save & Validate All Paths**.

### Linux

1. Download the Linux archive from the
   [releases page](https://github.com/EternalPainModding/anomaly-153-studio/releases)
   and extract it.
2. Launch `./AnomalyStudio`, or run from source (below).
3. Set your Anomaly folder as described above.

### From source (Windows / Linux)

Requires Python 3.10+; Pillow is needed for textures (without it the Studio
starts, but levels may stay gray).

```bash
python3 -m venv ~/.venvs/anomaly-studio
~/.venvs/anomaly-studio/bin/pip install "Pillow>=10"
~/.venvs/anomaly-studio/bin/python backend/server.py
# then open http://127.0.0.1:8780
```

The web mode binds to `127.0.0.1` only and requires a per-start session
token. Do not expose the port to your network.

New to the tool? The [tutorial](TUTORIAL.md) builds a first base step by
step. The [playtest guide](PLAYTEST.md) explains how to test safely.

## License

MIT — see [LICENSE](../LICENSE) and [NOTICE](../NOTICE).

## Credits

- **EternalPain** — author and lead developer.
- **GSC Game World** — S.T.A.L.K.E.R. and its assets are their property.
- **S.T.A.L.K.E.R. Anomaly Team** — Anomaly and the Monolith Engine.

This is an unofficial, fan-made modding tool. It is not affiliated with,
endorsed by, or connected to GSC Game World or the Anomaly Team. No game
assets are included in this repository; the tool only reads files you
already have. Third-party components are credited in
[CREDITS.md](../CREDITS.md).

Parts of this codebase were created and refactored with the assistance of
AI coding tools, under human direction and review.

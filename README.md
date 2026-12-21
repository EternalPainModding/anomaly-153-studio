# S.T.A.L.K.E.R. Anomaly 1.5.3 Studio (`v0.1.1-alpha` release · `experimental` → `v0.2.0-alpha`)

![Anomaly Studio Banner](./frontend/assets/anomaly_studio_banner_yellow_black.png)

**Official Discord:** [Join the Anomaly Studio Discord](https://discord.gg/dCGf3zP8fR) · **Latest Download:** [GitHub Releases (`v0.1.1-alpha`)](https://github.com/EternalPainModding/anomaly-153-studio/releases/tag/v0.1.1-alpha) · **Author:** `EternalPain`

> **Early Alpha / Tech Demo Notice (`v0.1.1-alpha`)**  
> This release is an **early Alpha build and technical preview**, not a finished SDK. Expect rough edges and unfinished features. Always back up your `gamedata/` folder, savegames, and Mod Organizer 2 profiles before testing exported mods in-game.

---

## What is Anomaly Studio?

**Anomaly Studio** is a standalone, open-source modding tool built specifically for **S.T.A.L.K.E.R. Anomaly 1.5.3** (**64-bit Monolith Engine**).

Normally, modding Anomaly requires unpacking tens of gigabytes of `.db0` archives first. Anomaly Studio reads the `.db0` files directly from your Anomaly 1.5.3 folder in read-only mode and exports your work as a clean `.db0` archive or a ready-to-install **Mod Organizer 2 (`.zip`)** mod package.

---

## Quick Start

New to modding? Start with the step-by-step [Anomaly Studio Tutorial](docs/TUTORIAL.md): build your first base with dialogs and quests, validate it, export it as an MO2 package, and playtest it safely.

### 1. Download & Unpack
Go to [**Releases (`v0.1.1-alpha`)**](https://github.com/EternalPainModding/anomaly-153-studio/releases/tag/v0.1.1-alpha) and download the archive for your system:
- **Windows (`x86_64`):** Download `Anomaly_Studio_v0.1.1-alpha_Windows_x86_64.zip`, extract it anywhere, and launch **`AnomalyStudio.exe`**.
- **Linux (`x86_64`):** Download `Anomaly_Studio_v0.1.1-alpha_Linux_x86_64.tar.gz`, extract it, and launch **`./AnomalyStudio`**.

### 2. Set Your Anomaly 1.5.3 Folder (First Launch)
1. Click **Paths & Settings** in the top bar.
2. Select your **S.T.A.L.K.E.R. Anomaly 1.5.3** root folder (the folder that contains `db/` and `bin/`).
3. *(Optional)* Select your **Mod Organizer 2 (MO2)** folder if you want to load active mods or export directly into your MO2 `mods/` folder.
4. Click **Save & Mount VFS**. Anomaly Studio will immediately index all 68 `.db0` archives in the background.

### 3. First Steps in the Editor
- **Tab 1 — Story, Dialog & Quest Builder:** Create or edit quests and NPC dialogs in a visual node graph, edit conditions in the right-hand Inspector, or pick 3D target coordinates directly from the map.
- **Tab 2 — 3D World & Eden Placement:** Pick any Anomaly level (e.g. `l01_escape`), click any 3D object or spawn to inspect it, or place new objects with **Snap to Ground (`G`)** and **Surface Normal (`N`)**.
- **Tab 3 — 3D Asset & `.OGF` Viewer:** Browse and preview `.ogf` models and `.dds` textures directly from the `.db0` archives.
- **Tab 4 — `.db0` Export & Spawn Check:** Run the pre-flight/spawn checks in the Console, then export your mod as a `.db0` file or MO2 `.zip` package. **Tab 5** is the in-app Handbook & Shortcuts; further panels (particles, shaders/engine assets, landscape, LTX) are hidden lab previews: the LTX editor reads/saves real files, the particle/shader/landscape panels have no working backend in this build and say so (disabled controls, HTTP 503) instead of faking results.

<details>
<summary><b>Running from Source (Optional — Python 3.10+)</b></summary>

If you prefer running directly from the repository instead of the standalone release archive:
```bash
# Launch native desktop window (Linux GTK/WebKit2):
python3 backend/native_desktop_app.py

# Or launch local web mode on http://127.0.0.1:8780 (Windows / Linux):
python3 backend/server.py
```
</details>

---

## Current Features in `v0.1.1-alpha` (Tech Demo)

- **Direct `.db0` Virtual File System (VFS):** Streams levels, `.ogf` meshes, `.dds` textures, `.ltx` configs, and `.xml` dialogs directly from Anomaly's `db/*.db0` archives without unpacking.
- **Visual Quest & Dialog Graph (Tab 1):** Drag-and-drop node connections, resizable property inspector, pre-flight syntax & softlock checks, and 3D map target picker (`LVID` / `GVID`).
- **3D Level & Placement Preview (Tab 2):** Renders `level.cform` collision geometry, `level + level.geom` textured static meshes, 3D trees, `level.ai` navigation nodes, and `.ogf` spawns with a 3D Transform Gizmo (`Move`, `Rotate`, `Scale`, `Snap to Ground [G]`, `Surface Normal [N]`, `Grid Snap`) and automatic `alife_create` Lua spawn script generation.
- **`.OGF` Viewer & `.db0` / MO2 Exporter (Tabs 3 & 4):** Live `.ogf` + `.dds` model preview, pre-flight validation console, `Ctrl+Z` / `Ctrl+Y` Undo/Redo, crash-recovery autosave, and standalone `.db0` / `.zip` export.
- **Interface Languages:** English (`EN` primary) + Russian (`RU (Exp)` experimental preview).

---

## Development status (`experimental` branch)

The **latest downloadable release** above is still **`v0.1.1-alpha`**. The
`experimental` branch targets the next **`v0.2.0-alpha`** milestone (see
[`CHANGELOG.md`](CHANGELOG.md) *Unreleased* and
[`docs/BUG_REPORT_EXPERIMENTAL.md`](docs/BUG_REPORT_EXPERIMENTAL.md) for
verified fixes on that branch). Work since `v0.1.1-alpha` (security
hardening, typed quest-graph pins with Condition/Action nodes, live
validation + simulation, whole-graph persistence per project with
**Reset Graph…** back to the fresh config state and a selectable
**Custom graph**, config-reference index, placed-object groups with
persisted hide/lock, Promzone base showcase, and much smaller level
payloads — packed geometry/CFORM formats with block-quantised
positions and delta/varint indices, multi-page texture
atlas, byte-budget caches, faster cold level loads with honest
load progress) is
**not in a release yet** — see the `Unreleased` section of
[`CHANGELOG.md`](CHANGELOG.md) and the honest audit/blocker list in
[`docs/AUDIT.md`](docs/AUDIT.md) (source repository only —
not in the slim release archive). Running from source (above) gets
you that state; treat it as alpha and keep backups.

---

## Credits & Community

- **Author & Lead Developer:** `EternalPain`
- **Discord Community & Bug Reports:** [Join the Anomaly Studio Discord](https://discord.gg/dCGf3zP8fR)

---

## Development & Security

- **Tests:** `python3 -m unittest discover -s tests` (standard library only,
  no game files needed; `tests/` ships in the source repository only,
  not in the slim release archive). CI runs the suite plus syntax checks on Linux and
  Windows for Python 3.10/3.11/3.12.
- **Local API:** the web mode binds to `127.0.0.1` only and requires a
  per-start session token; foreign websites cannot call the API. Do not
  expose the port to your network.
- **Offline UI:** Three.js is vendored under `frontend/vendor/` (MIT,
  hashes documented there) — the editor needs no CDN at runtime.
- **Audit:** the full Phase 1.5 audit (findings, fixes, open risks,
  3D-editor usability, checklist for testing on a real installation)
  lives in [`docs/AUDIT.md`](docs/AUDIT.md) (source repository only).
- **Honest status:** this is an early alpha. Some advertised modules are
  not part of the repository yet; those endpoints answer
  `FEATURE_UNAVAILABLE` instead of pretending to work. Treat foreign mods
  and archives as untrusted input and keep backups of your `gamedata/`,
  savegames, and MO2 profiles.

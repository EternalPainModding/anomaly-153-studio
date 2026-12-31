# S.T.A.L.K.E.R. Anomaly 1.5.3 Studio (`v0.2.0-alpha` · `experimental` branch)

![Anomaly Studio Banner](./frontend/assets/anomaly_studio_banner_yellow_black.png)

**Official Discord:** [Join the Anomaly Studio Discord](https://discord.gg/dCGf3zP8fR) · **Author:** `EternalPain`

> **Early Alpha / Tech Demo Notice (`v0.2.0-alpha`)**  
> This release is an **early Alpha build and technical preview**, not a finished SDK. Expect rough edges and unfinished features. Always back up your `gamedata/` folder, savegames, and Mod Organizer 2 profiles before testing exported mods in-game.

---

## What is Anomaly Studio?

**Anomaly Studio** is a standalone, open-source modding tool built specifically for **S.T.A.L.K.E.R. Anomaly 1.5.3** (**64-bit Monolith Engine**).

Normally, modding Anomaly requires unpacking tens of gigabytes of `.db0` archives first. Anomaly Studio reads the `.db0` files directly from your Anomaly 1.5.3 folder in read-only mode and exports your work as a clean `.db0` archive or a ready-to-install **Mod Organizer 2 (`.zip`)** mod package.

---

## Quick Start

### 1. Download & Unpack

Get the latest build from the [GitHub Releases page](https://github.com/EternalPainModding/anomaly-153-studio/releases) and download the archive for your system:

- **Windows (`x86_64`):** The latest published GitHub release is `v0.1.1-alpha`; `v0.2.0-alpha` is upcoming / in pre-release QA and has no published release archive yet. Download `v0.1.1-alpha` from the [GitHub Releases page](https://github.com/EternalPainModding/anomaly-153-studio/releases), extract it anywhere, and launch **`AnomalyStudio.exe`**.
- **Linux (`x86_64`):** The latest published GitHub release is `v0.1.1-alpha`; `v0.2.0-alpha` is upcoming / in pre-release QA and has no published release archive yet. Download `v0.1.1-alpha` from the [GitHub Releases page](https://github.com/EternalPainModding/anomaly-153-studio/releases), extract it, and launch **`./AnomalyStudio`**.

*(Version strings and archives are only created at release time; the `experimental` branch carries the pre-release state.)*

### 2. Set Your Anomaly 1.5.3 Folder (First Launch)

1. Click **Paths & Settings** in the top bar.
2. Select your **S.T.A.L.K.E.R. Anomaly 1.5.3** root folder (the folder that contains `db/` and `bin/`).
3. *(Optional)* Select your **Mod Organizer 2 (MO2)** folder if you want to load active mods or export directly into your MO2 `mods/` folder.
4. Click **Save & Validate All Paths**. Anomaly Studio will save your
   paths and validate them.

### 3. First Steps in the Editor

The editor shell (`frontend/index.html`, served by `backend/server.py` on `http://127.0.0.1:8780`) holds all editor tabs. Only **English (EN)** is available as the UI language; game-data parsing (cp1251/Cyrillic `.xml`/`.ltx` for vanilla Anomaly 1.5.3) is unchanged — only Studio UI strings are English.

| Tab | Label | Purpose |
|-----|-------|---------|
| `quests` | 1. Story, Dialog & Quest Builder | Create/edit quests and NPC dialogs in a visual node graph, edit conditions in the Inspector, pick 3D target coordinates from the map, run quest-graph validation, and export quest mods. |
| `map` | 2. World | Browse levels, place and edit spawns, view AI nodes and logic zones, use the 3D viewport with gizmo tools (Move/Rotate/Scale/Place, snap-to-ground, surface normal, AI-node snap), placed-object groups, and undo/redo. |
| `ogf` | 3. 3D Asset & OGF Viewer | Browse and preview `.ogf` models and `.dds` textures directly from the `.db0` archives, with real-texture/wireframe toggles and mesh/UV/bone details. |
| `ltx` | 4. LTX Config Editor | Browse LTX configs, edit project overrides, save LTX files, view validation conflicts and diffs, DLTX override rules. |
| `pack` | 5. .db0 Export & Spawn Check | Run pre-flight checks (quests, spawns, bundle, assets), build & verify a `.db0` archive, and build a pre-flight-gated MO2 `.zip`. |
| `howto` | 6. Handbook & Shortcuts | In-app keyboard-shortcut overview and editor handbook. |

The default header shows these **six** tabs. Optional **Experimental Labs** tabs (Particle Editor, Shaders/PPE/SDK 0.7 preview) appear only when you enable *Show experimental labs* in **Paths & Settings**; they are preview/local-only and are not part of the default workflow.

- **Tab 1 — Story, Dialog & Quest Builder:** Create or edit quests and NPC dialogs in a visual node graph, edit conditions in the right-hand Inspector, or pick 3D target coordinates directly from the map.
- **Tab 2 — World (3D Map & Spawn Editor):** Pick any Anomaly level (e.g. `l01_escape`), click any 3D object or spawn to inspect it, or place new objects with **Snap to Ground (`G`)** and **Surface Normal (`N`)**.
- **Tab 3 — 3D Asset & `.OGF` Viewer:** Browse and preview `.ogf` models and `.dds` textures directly from the `.db0` archives.
- **Tab 5 — `.db0` Export & Spawn Check:** Run the pre-flight/spawn checks in the Console, then export your mod as a `.db0` file or MO2 `.zip` package. Tab 6 is the in-app Handbook & Shortcuts. Panels without a working backend (particle/shader/landscape static-prop/navmesh builders) are disabled or marked preview-only and say so instead of faking results.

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

## Current Features in `v0.2.0-alpha`

- **Direct `.db0` Virtual File System (VFS):** Streams levels, `.ogf` meshes, `.dds` textures, `.ltx` configs, and `.xml` dialogs directly from Anomaly's `db/*.db0` archives without unpacking.
- **Visual Quest & Dialog Graph (Tab 1):** Drag-and-drop node connections, resizable property inspector, pre-flight syntax & softlock checks, and 3D map target picker (`LVID` / `GVID`).
- **3D Level & Placement Preview (Tab 2):** Renders `level.cform` collision geometry, `level + level.geom` textured static meshes, 3D trees, `level.ai` navigation nodes, and `.ogf` spawns with a 3D Transform Gizmo (`Move`, `Rotate`, `Scale`, `Snap to Ground [G]`, `Surface Normal [N]`, `Grid Snap`) and automatic `alife_create` Lua spawn script generation.
- **`.OGF` Viewer & `.db0` / MO2 Exporter (Tabs 3 & 5):** Live `.ogf` + `.dds` model preview, pre-flight validation console, `Ctrl+Z` / `Ctrl+Y` Undo/Redo, crash-recovery autosave, and standalone `.db0` / `.zip` export.
- **LTX Config Editor (Tab 4):** Real LTX reading/editing with conflict validation, DLTX override rules, project overrides bundled into exports, and Reference Index invalidation on save.
- **Interface Languages:** English (`EN`) only.

---

## Honest status — what is NOT in this build

- **No Play Here / Play in Engine in the Studio UI.** The Play Here (F5) and Play in Engine buttons were removed from the Studio UI (PR #14). The Studio does **not** launch or modify the S.T.A.L.K.E.R. game engine from a tab. A CLI helper `backend/play_in_engine.py` may still exist for manual engine launching outside the Studio, but it is not a Studio feature and is not documented here as a working tab. Live engine verification goes through `cli/live_engine_smoke_test.py`, which is a standalone harness, not part of the Studio UI.
- **M5.2 live engine smoke test passed.** On 25 Dec 2026, `cli/live_engine_smoke_test.py` completed a silent run against vanilla Anomaly 1.5.3 via Proton 10-28 with exit code 0 in 17 seconds. `studio_smoke_result.json` reported `ok: true`, and all 4 Lua assertions were true (`game_started`, `actor_exists`, `engine_dir_exists`, `level_name_non_empty`). The vanilla Anomaly SHA-256 manifest was unchanged (`52bb987344c0222303c30d5a6dc309ae7cc6ecd22883c716d0e1779571d03599`). This verifies the standalone harness launch; it is not a Studio UI feature.
- **M5.3 QA sign-off is not claimed.** The adversarial QA challenge and QA sign-off are still unchecked.
- Building/editing the level navmesh (xrAI) is view-only: AI nodes can be shown in the viewport, but the navmesh itself is not built or edited here.
- Only vanilla/base S.T.A.L.K.E.R. Anomaly 1.5.3 is supported. Do not point the studio at Zona or non-vanilla packs.
- There is no cloud or multi-user export; exports are local to your machine.

---

## Development status (`experimental` branch)

The **latest downloadable release** above is still **`v0.1.1-alpha`**. The `experimental` branch targets the next **`v0.2.0-alpha`** milestone (see [`CHANGELOG.md`](CHANGELOG.md) *Unreleased* and [`docs/BUG_REPORT_EXPERIMENTAL.md`](docs/BUG_REPORT_EXPERIMENTAL.md) for verified fixes on that branch). Work since `v0.1.1-alpha` (security hardening, typed quest-graph pins with Condition/Action nodes, live validation + simulation, whole-graph persistence per project with **Reset Graph…** back to the fresh config state and a selectable **Custom graph**, config-reference index, placed-object groups with persisted hide/lock, Promzone base showcase, and much smaller level payloads — packed geometry/CFORM formats with block-quantised positions and delta/varint indices, multi-page texture atlas, byte-budget caches, faster cold level loads with honest load progress) is **not in a release yet** — see the `Unreleased` section of [`CHANGELOG.md`](CHANGELOG.md) and the honest audit/blocker list in [`docs/AUDIT.md`](docs/AUDIT.md) (source repository only — not in the slim release archive). Running from source (above) gets you that state; treat it as alpha and keep backups.

---

## Credits & Community

- **Author & Lead Developer:** `EternalPain`
- **Discord Community & Bug Reports:** [Join the Anomaly Studio Discord](https://discord.gg/dCGf3zP8fR)

---

## Transparency (how we build & test)

Anomaly Studio is **human-directed** (vanilla Anomaly 1.5.3 scope, UX, and domain rules) with a structured **AI-assisted engineering** workflow: implementation agents, independent read-only audits, **2,200+** automated tests on Linux and Windows CI, and local verification against vanilla Anomaly 1.5.3.

The automation pipeline behind the project — job runner, model routing, verification gates, monolith guard and guardrails — is documented in [`docs/ENGINEERING_AUTOMATION.md`](docs/ENGINEERING_AUTOMATION.md).

- **Tested on:** **Nobara Linux 44** (Fedora-based, KDE Plasma 6) with vanilla Anomaly 1.5.3 via **Proton 10-28**.
- **Windows build:** **Experimental** — built and unit-tested in GitHub Actions; not yet verified on a physical Windows desktop by the maintainer team.
- **Feedback:** Honest bug reports, UX notes, and Windows playtest results are welcome via [GitHub Issues](https://github.com/EternalPainModding/anomaly-153-studio/issues).

See also [`DISCLAIMER.md`](DISCLAIMER.md).

---

## Development & Security

- **Tests:** `python3 -m unittest discover -s tests` (standard library only, no game files needed; `tests/` ships in the source repository only, not in the slim release archive). CI runs the suite plus syntax checks on Linux and Windows for Python 3.10/3.11/3.12.
- **Local API:** the web mode binds to `127.0.0.1` only and requires a per-start session token; foreign websites cannot call the API. Do not expose the port to your network.
- **Offline UI:** Three.js is vendored under `frontend/vendor/` (MIT, hashes documented there) — the editor needs no CDN at runtime.
- **Audit:** the full Phase 1.5 audit (findings, fixes, open risks, 3D-editor usability, checklist for testing on a real installation) lives in [`docs/AUDIT.md`](docs/AUDIT.md) (source repository only).
- **Honest status:** this is an early alpha. Some advertised modules are not part of the repository yet; those endpoints answer `FEATURE_UNAVAILABLE` instead of pretending to work. Treat foreign mods and archives as untrusted input and keep backups of your `gamedata/`, savegames, and MO2 profiles.
- **Contributing:** see [`CONTRIBUTING.md`](CONTRIBUTING.md).
- **Security:** see [`SECURITY.md`](SECURITY.md) — please report vulnerabilities privately, not in a public issue.

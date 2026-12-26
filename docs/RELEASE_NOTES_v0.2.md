# S.T.A.L.K.E.R. Anomaly 1.5.3 Studio — v0.2.0-alpha Release Notes (DRAFT)

**Draft only — not published, not tagged, no GitHub Release.**  
Describes the **actual current `v0.2` codebase on the `experimental` branch**, not planned features. English (EN) only.

---

## What this release is

Anomaly Studio `v0.2.0-alpha` is an early Alpha / technical preview modding tool for **S.T.A.L.K.E.R. Anomaly 1.5.3** (64-bit Monolith Engine). It reads your Anomaly installation's `.db0` archives directly in read-only mode (no unpacking required) and exports your work as a `.db0` archive or a ready-to-install **Mod Organizer 2 (`.zip`)** package.

This is **not** a finished SDK. Expect rough edges and unfinished features. Always back up your `gamedata/` folder, savegames, and MO2 profiles before testing exported mods in-game.

---

## Transparency

### How Anomaly Studio is built

Human product direction and S.T.A.L.K.E.R. Anomaly domain decisions are combined with a structured AI-assisted engineering workflow: strict separation between implementation agents and independent read-only Lead Engineer audits, **1,600+** automated unit/integration tests across Linux and Windows CI, and local live verification against vanilla S.T.A.L.K.E.R. Anomaly 1.5.3.

### Platform & testing status

- **Tested on:** **Nobara Linux 44** (Fedora-based, KDE Plasma 6) running vanilla S.T.A.L.K.E.R. Anomaly 1.5.3 via **Proton 10-28**.
- **Windows build:** **Experimental** — built and unit-tested automatically via GitHub Actions CI (Windows Python 3.10–3.12 and the Windows release archive builder), not yet verified on a physical Windows desktop.

### Community feedback

Honest bug reports, UX critique, and real-world Windows testing reports are welcome via [GitHub Issues](https://github.com/EternalPainModding/anomaly-153-studio/issues). Please include your OS, how you launched the Studio, and steps to reproduce; screenshots and log excerpts help. We especially welcome Windows testers reporting what works and what breaks. We prefer accurate reports over hype.

---

## Editor tabs (what exists and works)

The editor shell (`frontend/index.html`, served by `backend/server.py` on `http://127.0.0.1:8780`) holds all editor tabs. UI language: **English (EN) only**.

| Tab | Label | What it does |
|-----|-------|--------------|
| `quests` | 1. Story, Dialog & Quest Builder | Visual node graph for quests/NPC dialogs, conditions in the Inspector, 3D map target picker (`LVID`/`GVID`), quest-graph validation, story/campaign presets, Quest-Item-Cloner, quest mod export. |
| `map` | 2. World | Browse levels, place/edit spawns, view AI nodes and logic zones, 3D viewport with gizmo tools (Move/Rotate/Scale/Place, snap-to-ground `G`, surface normal `N`, AI-node snap), placed-object groups, undo/redo. |
| `ogf` | 3. 3D Asset & OGF Viewer | Browse and preview `.ogf` models and `.dds` textures from the `.db0` archives, real-texture/wireframe toggles, mesh/UV/bone details. |
| `ltx` | 4. LTX Config Editor | Browse LTX configs, edit project overrides, save LTX files, conflict validation and diffs, DLTX override rules. |
| `pack` | 5. .db0 Export & Spawn Check | Pre-flight checks (quests, spawns, bundle, assets), build & verify a `.db0` archive, build a pre-flight-gated MO2 `.zip`. |
| `howto` | 6. Handbook & Shortcuts | In-app keyboard-shortcut overview and editor handbook. |

The default header shows these **six** tabs. Optional **Experimental Labs** tabs (Particle Editor, Shaders/PPE/SDK 0.7 preview) appear only when you enable *Show experimental labs* in **Paths & Settings**.

## Key features in v0.2

- **Direct `.db0` Virtual File System (VFS):** levels, `.ogf` meshes, `.dds` textures, `.ltx` configs, `.xml` dialogs streamed read-only from `db/*.db0` archives.
- **Visual Quest & Dialog Graph:** typed pins (event/condition/action), Condition/Action nodes, live validation + info-portion simulation, whole-graph persistence per project, Reset Graph / Custom graph, config-reference index.
- **3D Level & Placement Preview:** `level.cform`, `level.geom`, `level.ai`, `.ogf` spawns, transform gizmo, snap-to-ground, normal align, `alife_create` Lua spawn script generation.
- **LTX Config Editor:** real reading/editing, conflict validation (save blocked on duplicate-section conflicts), DLTX override rules, overrides bundled into exports.
- **Export with pre-flight gate:** unified pre-flight (`/api/preflight`) across quests/spawns/bundle/assets as a dry run; `.db0` archive build refuses unverified output; MO2 `.zip` export is pre-flight gated.
- **Undo/Redo & Autosave:** one shared history across spawns, placed objects, visuals and the quest graph; crash-safe autosave (temp-file + `fsync` + atomic replace).
- **Offline UI:** Three.js vendored locally (`frontend/vendor/`), no CDN at runtime.
- **Local API security:** binds to `127.0.0.1` only, per-start session token, path-traversal/injection fixes, atomic writes with `.bak` backups.

## What is NOT in this build

- **No Play Here / Play in Engine in the Studio UI.** The Play Here (F5) and Play in Engine buttons were removed from the Studio UI (PR #14). The Studio does **not** launch or modify the S.T.A.L.K.E.R. game engine from a tab. A CLI helper `backend/play_in_engine.py` may still exist for manual engine launching outside the Studio, but it is not a Studio feature and is not presented as a working tab.
- **Building/editing the level navmesh (xrAI)** is view-only: AI nodes can be shown in the viewport, but the navmesh itself is not built or edited here.
- **Panels without a working backend** (particle/shader/landscape/static-prop/navmesh builders) are disabled or marked preview-only and say so instead of faking results.
- **Only vanilla/base S.T.A.L.K.E.R. Anomaly 1.5.3** is supported. Do not point the studio at Zona or non-vanilla packs.
- **No cloud or multi-user export**; exports are local to your machine.

## Milestone status (honest)

| Milestone | Status | Notes |
|-----------|--------|-------|
| M5.1 — Full-SDK headless Playwright walkthrough & responsive matrix | `[x]` Done | `node tests/m51_responsive_matrix.mjs` → `ok: true`, `failures: 0` (7/7). |
| M5.2 — Isolated MO2 staging & live Anomaly 1.5.3 engine smoke test | `[x]` Passed | On 25 Dec 2026, `cli/live_engine_smoke_test.py` completed a silent run against vanilla Anomaly 1.5.3 via Proton 10-28 with exit code 0 in 17 seconds. `studio_smoke_result.json` reported `ok: true`, and all 4 Lua assertions were true (`game_started`, `actor_exists`, `engine_dir_exists`, `level_name_non_empty`). The vanilla Anomaly SHA-256 manifest was unchanged (`52bb987344c0222303c30d5a6dc309ae7cc6ecd22883c716d0e1779571d03599`). |
| M5.3 — Adversarial QA challenge & sign-off | `[ ]` Unchecked | QA sign-off is **not claimed**. |
| M5.4 — English docs, guides & release notes | This draft | English docs and `docs/RELEASE_NOTES_v0.2.md` only. |

## Verification

- `python3 -m pytest -q` → **1679 passed, 4 skipped, 148 subtests passed** (0 failures, 0 errors, 0 warnings).
- `python3 -m unittest discover -s tests` → **1683 tests ran, OK (skipped=4)**.
- `python3 cli/release_gate_check.py` → **[STAGE 1 PASS]** (484 tracked files verified).
- `python3 cli/build_releases.py --check` → **[RELEASE CHECK PASS]** for the Linux archive (built and verified in a temporary directory). The Windows runtime is not present on this check machine, so the check explicitly skipped Windows and verified Linux only. No archive was written to `exports/releases`, and no tag or GitHub Release was created.
- `node --check frontend/*.js frontend/modules/*.js` → exit 0; all runnable `tests/*_node_test.js` pass (the fixture-only `payload_decode_node_test.js` is invoked with its fixture directory by the Python payload tests).

## Installation

> **Draft status:** these notes describe an unpublished `v0.2.0-alpha` draft. There is no v0.2.0-alpha archive, git tag, or GitHub Release yet; the current published release is `v0.1.1-alpha`. When a v0.2.0-alpha release is published, use the links below. Until then, run from source (below) or use the published v0.1.1-alpha.

### Windows

1. When a v0.2.0-alpha release is published, download the Windows archive from the [releases page](https://github.com/EternalPainModding/anomaly-153-studio/releases) and extract it anywhere.
2. Launch `AnomalyStudio.exe`.
3. In **Paths & Settings**, select your S.T.A.L.K.E.R. Anomaly 1.5.3 folder (the one containing `db/` and `bin/`), optionally your MO2 folder, then **Save & Mount VFS**.

### Linux

1. When a v0.2.0-alpha release is published, download the Linux archive from the [releases page](https://github.com/EternalPainModding/anomaly-153-studio/releases) and extract it.
2. Launch `./AnomalyStudio`, or run from source (below).
3. Set your Anomaly folder as described above.

### From source (Windows / Linux)

Requires Python 3.10+; Pillow is needed for textures (without it the Studio starts, but levels may stay gray).

```bash
python3 -m venv ~/.venvs/anomaly-studio
~/.venvs/anomaly-studio/bin/pip install "Pillow>=10"
~/.venvs/anomaly-studio/bin/python backend/server.py
# then open http://127.0.0.1:8780
```

The web mode binds to `127.0.0.1` only and requires a per-start session token. Do not expose the port to your network.

---

## License

MIT — see [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE).

## Credits

- **EternalPain** — author and lead developer.
- **GSC Game World** — S.T.A.L.K.E.R. and its assets are their property.
- **S.T.A.L.K.E.R. Anomaly Team** — Anomaly and the Monolith Engine.

This is an unofficial, fan-made modding tool. It is not affiliated with, endorsed by, or connected to GSC Game World or the Anomaly Team. No game assets are included in this repository; the tool only reads files you already have. Third-party components are credited in [`CREDITS.md`](CREDITS.md).

Parts of this codebase were created and refactored with the assistance of AI coding tools, under human direction and review.

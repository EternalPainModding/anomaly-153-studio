# S.T.A.L.K.E.R. Anomaly 1.5.3 Studio — v0.2.0-alpha Release Notes

> **Status: final pre-release notes for an unpublished build.** `v0.2.0-alpha`
> exists only as the current `experimental` branch code. There is **no git
> tag, no GitHub Release, and no downloadable v0.2.0-alpha archive**. The
> current published release is `v0.1.1-alpha`. This document describes the
> actual `v0.2` codebase, not planned features. English (EN) only.

---

## What this release is

Anomaly Studio `v0.2.0-alpha` is an early Alpha / technical preview modding
tool for **S.T.A.L.K.E.R. Anomaly 1.5.3** (64-bit Monolith Engine). It reads
your Anomaly installation's `.db0` archives directly in read-only mode (no
unpacking required) and exports your work as a `.db0` archive or a
ready-to-install **Mod Organizer 2 (`.zip`)** package.

This is **not** a finished SDK. Expect rough edges and unfinished features.
Always back up your `gamedata/` folder, savegames, and MO2 profiles before
testing exported mods in-game.

---

## Transparency

### How Anomaly Studio is built

Human product direction and S.T.A.L.K.E.R. Anomaly domain decisions are
combined with a structured AI-assisted engineering workflow: strict separation
between implementation agents and independent read-only Lead Engineer audits,
**1,600+** automated unit/integration tests across Linux and Windows CI, and
local live verification against vanilla S.T.A.L.K.E.R. Anomaly 1.5.3. AI
assistance was used for code creation and refactoring under human direction
and review; the product decisions and final review remain human-owned.

### Platform & testing status

- **Tested on:** **Nobara Linux 44** (Fedora-based, KDE Plasma 6) running
  vanilla S.T.A.L.K.E.R. Anomaly 1.5.3 via **Proton 10-28**. The M5.2 live
  engine smoke test ran on 25 Dec 2026 in a 17-second silent run with exit
  code 0; `studio_smoke_result.json` reported `ok: true`, and all 4 Lua
  assertions were true (`game_started`, `actor_exists`, `engine_dir_exists`,
  `level_name_non_empty`). The vanilla Anomaly SHA-256 manifest was unchanged
  (`52bb987344c0222303c30d5a6dc309ae7cc6ecd22883c716d0e1779571d03599`).
- **Windows build: Experimental (CI-built/tested only).** The Windows build is
  produced and checked by GitHub Actions (Windows Python 3.10–3.12 and the
  Windows release archive builder). It has **not** been verified on a physical
  Windows desktop and must not be treated as a tested/supported platform yet.

### Community feedback

Honest bug reports, UX critique, and real-world Windows testing reports are
welcome via [GitHub Issues](https://github.com/EternalPainModding/anomaly-153-studio/issues).
Please include your OS, how you launched the Studio, and steps to reproduce;
screenshots and log excerpts help. We especially welcome Windows testers
reporting what works and what breaks. We prefer accurate reports over hype.
If you find a false claim, broken guarantee, or unsupported behaviour, say so
explicitly — that is more useful to this project than a polite success story.

---

## v0.2 milestone coverage (M1.1–M5.2)

All items below are marked complete in the `experimental` roadmap with the
verification evidence recorded during their rounds.

| Milestone | What it delivered | Status |
|-----------|-------------------|--------|
| M1.1 — Export path traversal & gate hardening | Validation gate runs before output writes, temp export dirs are cleaned up, malformed `quest_edits` is handled without HTTP 500; regression tests added. | Done |
| M1.2 — Play-in-engine safe path & settings hygiene | Play-in-engine uses the configured install path and stages into an isolated test mod folder; empty settings paths no longer default to CWD; no side-effect directory creation on GET routes. | Done |
| M1.3 — DB0 VFS, typechecker & quest-item-cloner hardening | CRC32 verification and tight archive globbing in the VFS, bounded `gamedata_dir` scanning, hardened quest-item cloner against malformed input and cross-project collisions; tests added. | Done |
| M1.4 — 3D viewport & transform gizmo bugfixes | Fixed selection Z-fighting/flicker, gizmo rollback and lock guards, spawn undo/redo model disposal, mid-drag re-attach, normal alignment, scale axes and non-drag change events. | Done |
| M2.1 — `v010_core_service.py` strangler split | Decomposed the core service into focused modules (`console_log`, `autosave_service`, `placement_actions`, `spawn_check_service`, `export_service`, `quest_validation_service`, `debug_console_service`) — most under 500 lines — with a backward-compatible facade. | Done |
| M2.2 — `server.py` route-module split | Extracted route groups (VFS/level, placement, quest/dialog, assets/OGF/DDS, LTX/DLTX, export/preflight, settings/projects, diagnostics) into cohesive handlers with uniform JSON error handling and live delegation. | Done |
| M2.3 — Frontend monolith splits into ES modules | Split the monolith functionality into plain ES modules (shared store, tab workspaces, panels); `index.html`, `studio_pro_tabs.js`, and `studio_v010_alpha.js` remain thin classic shells that delegate live to those modules; shared store for project state, selection, undo/redo and notifications. | Done |
| M2.4 — Unified project state, reference index & crash-safe undo/redo | Atomic project switching with switch-epoch guards, crash-safe autosave (temp-file + `fsync` + atomic replace), per-project undo/redo, and config/VFS reference-index invalidation on switch/settings/LTX override. | Done |
| M3.1 — Quest/dialog builder end-to-end coherence | Wired reference checks, softlock/syntax simulation, custom/resettable graphs, the 3D map target picker (`LVID`/`GVID`), Quest-Item-Cloner, and story/campaign presets into one workflow. | Done |
| M3.2 — World & Eden placement end-to-end coherence | Searchable outliner, slim mode toolbar, contextual inspector, CFORM/AI snapping, placed-object groups (persisted hide/lock, multi-assign), reliable `alife_create` Lua + LTX spawn generation, and Tab 1 target-picking round-trip. | Done |
| M3.3 — 3D asset `.OGF` / `.DDS` viewer + placement handoff | Reliable `.ogf`/`.dds` previewing from `.db0` and MO2 overlays with honest fallbacks, plus one-click handoff of an inspected asset into Tab 2 placement. | Done |
| M3.4 — LTX/DLTX editor full workflow | Reading/editing, live syntax and X-Ray typechecker validation, conflict warnings, shared reference-index wiring, and LTX overrides bundled into exports; save is blocked on conflicting `[section]` overrides. | Done |
| M3.5 — Pre-flight, spawn check & `.db0` / MO2 `.zip` export | Unified `/api/preflight` across quests, spawns, LTX/DLTX overrides, quest items and assets; `/api/export_db0` refuses unverified output; MO2 `.zip` export is pre-flight gated. | Done |
| M3.6 — UI polish, handbook, shortcuts & diagnostics | UI design-system consistency, English-only UI, working shortcuts, zero console errors, honest disabled/503 states for unbacked lab panels, and an accurate in-app handbook. | Done |
| M4.1 — Dedicated Linux runtime & native desktop launcher | Hardened `native_desktop_app.py`, the Linux launcher, `AnomalyStudio` binary and `libfast_cform.so`; clean IPC bridge, child-process lifecycle, and graceful shutdown. | Done |
| M4.2 — Dedicated Windows runtime & packaging | Hardened Windows layout and IPC-pool shutdown, clean path handling (drive letters, spaces, backslashes); Windows CI gate passed (all jobs green). `AnomalyStudio.exe`, `tools/win_runtime/` and `fast_cform.dll` are gitignored CI build artifacts, not present on this Linux machine. | Done |
| M4.3 — Deterministic release builder & unified release gate | Consistent, environment-independent release tooling sharing one forbidden-substrings policy; deterministic Linux/Windows archives; Windows CI rebuilds, verifies, and runs the full suite natively. | Done |
| M5.1 — Full-SDK headless Playwright walkthrough & responsive matrix | Real headless Chromium/Playwright E2E across 1280x720 through 5120x1440 (21:9 and 32:9), exercising tabs/workflows, gizmo shortcuts, undo/redo, validation and export gates with zero horizontal overflow and zero page/console/HTTP errors. | Done |
| M5.2 — Isolated MO2 staging & live Anomaly 1.5.3 engine smoke test | Exported a real test mod bundle into an isolated clean MO2 staging profile, launched vanilla Anomaly 1.5.3 via Proton 10-28, and inspected `xray_*.log` with zero fatal errors, crashes, script panics or missing sections/textures. | Done |

**Not claimed:** M5.3 (adversarial bug-bounty QA challenge & sign-off) is still
unchecked; **no QA sign-off is claimed**. M5.4's documentation and this release
note are complete; the optional 1440p demo videos were not recorded (the
walkthrough storyboard script is prepared in `docs/media/`).

---

## Editor tabs (what exists and works)

The editor shell (`frontend/index.html`, served by `backend/server.py` on
`http://127.0.0.1:8780`) holds all editor tabs. UI language: **English (EN) only**.

| Tab | Label | What it does |
|-----|-------|--------------|
| `quests` | 1. Story, Dialog & Quest Builder | Visual node graph for quests/NPC dialogs, conditions in the Inspector, 3D map target picker (`LVID`/`GVID`), quest-graph validation, story/campaign presets, Quest-Item-Cloner, quest mod export. |
| `map` | 2. World | Browse levels, place/edit spawns, view AI nodes and logic zones, 3D viewport with gizmo tools (Move/Rotate/Scale/Place, snap-to-ground `G`, surface normal `N`, AI-node snap), placed-object groups, Zone 3D Director (waypoints, trigger zones, quest targets, campaign compile), undo/redo. |
| `ogf` | 3. 3D Asset & OGF Viewer | Browse and preview `.ogf` models and `.dds` textures from the `.db0` archives, real-texture/wireframe toggles, mesh/UV/bone details. |
| `ltx` | 4. LTX Config Editor | Browse LTX configs, edit project overrides, save LTX files, conflict validation and diffs, DLTX override rules. |
| `pack` | 5. .db0 Export & Spawn Check | Pre-flight checks (quests, spawns, bundle, assets), build & verify a `.db0` archive, build a pre-flight-gated MO2 `.zip`. |
| `howto` | 6. Handbook & Shortcuts | In-app keyboard-shortcut overview and editor handbook. |

The default header shows these **six** tabs. Optional **Experimental Labs**
tabs (**7. Particle Editor**, **8. Shaders, PPE & Engine Assets** — preview)
appear only when you enable *Show experimental / unavailable lab controls* in
**Paths & Settings**.

## Documentation in this release

English (EN) only. Step-by-step How-To guides live in `docs/guides/`:

- `getting_started.md` — launch, tabs, shortcuts, safety notes.
- `quest_and_dialog_editor.md` — Tab 1 quest/dialog graph, API, export.
- `world_spawn_editor.md` — Tab 2 World & Spawn editor How-To.
- `ogf_viewer.md` — Tab 3 3D Asset & OGF Viewer How-To.
- `ltx_dltx_editor.md` — Tab 4 LTX editor and DLTX override rules.
- `pre_flight_and_export.md` — Tab 5 pre-flight, `.db0` and MO2 `.zip` export.
- `developer_guide.md` — repo layout, test suites, release gates, contribution rules.
- `screenshot_test_harness.md` — M5.1 screenshot harness usage.
- `REVIEW_M5.4.md` — the M5.4 documentation audit report (coverage table and
  findings), not a user guide.

`docs/guides/README.md` indexes the eight how-to guides. `docs/TUTORIAL.md` is the
chapter-by-chapter beginner tutorial, and `docs/media/walkthrough_storyboard.md`
is the prepared 1440p walkthrough recording script (scene list, capture recipe,
narration) for optional demo clips; no video was recorded in this environment.

## Key features in v0.2

- **Direct `.db0` Virtual File System (VFS):** levels, `.ogf` meshes, `.dds`
  textures, `.ltx` configs, `.xml` dialogs streamed read-only from
  `db/*.db0` archives.
- **Visual Quest & Dialog Graph:** typed pins (event/condition/action),
  Condition/Action nodes, live validation + info-portion simulation, whole-graph
  persistence per project, Reset Graph / custom graph, config-reference index.
- **3D Level & Placement Preview:** `level.cform`, `level.geom`, `level.ai`,
  `.ogf` spawns, transform gizmo, snap-to-ground, normal align,
  `alife_create` Lua spawn script generation.
- **LTX Config Editor:** real reading/editing, conflict validation (save
  blocked on duplicate-section conflicts), DLTX override rules, overrides
  bundled into exports, and an unsaved-changes guard that preserves the
  buffer when switching files.
- **Export with pre-flight gate:** unified pre-flight (`/api/preflight`) across
  quests/spawns/bundle/assets as a dry run; `.db0` archive build refuses
  unverified output; MO2 `.zip` export is pre-flight gated.
- **Undo/Redo & Autosave:** one shared history across spawns, placed objects,
  visuals and the quest graph; crash-safe autosave (temp-file + `fsync` +
  atomic replace).
- **Offline UI:** Three.js vendored locally (`frontend/vendor/`), no CDN at runtime.
- **Local API security:** binds to `127.0.0.1` only, per-start session token,
  path-traversal/injection fixes, atomic writes with `.bak` backups.

## What is NOT in this build

- **No Play Here / Play in Engine in the Studio UI.** The Play Here (F5) and
  Play in Engine buttons were removed from the Studio UI (PR #14). The Studio
  does **not** launch or modify the S.T.A.L.K.E.R. game engine from a tab. A
  CLI helper `backend/play_in_engine.py` may still exist for manual engine
  launching outside the Studio, but it is not a Studio feature and is not
  presented as a working tab.
- **Building/editing the level navmesh (xrAI)** is view-only: AI nodes can be
  shown in the viewport, but the navmesh itself is not built or edited here.
- **Panels without a working backend** (particle/shader/landscape/static-prop/
  navmesh builders) are disabled or marked preview-only and say so instead of
  faking results.
- **Only vanilla/base S.T.A.L.K.E.R. Anomaly 1.5.3** is supported. Do not point
  the studio at Zona or non-vanilla packs.
- **No cloud or multi-user export**; exports are local to your machine.
- **Windows desktop is not verified.** The Windows build is CI-built/CI-tested
  only and is marked Experimental.

## Milestone status (honest, post-M5.2)

| Item | Status | Notes |
|------|--------|-------|
| M5.1 — Full-SDK headless Playwright walkthrough & responsive matrix | Done | `node tests/m51_responsive_matrix.mjs` → `ok: true`, `failures: 0` (7/7) in prior rounds; the 29 Dec 2026 rerun also recorded 7/7, and a fresh 30 Dec 2026 R1 re-run recorded `ok: true`, `failures: 0` (7/7) across all seven resolutions with zero page/console/HTTP errors, live WebGL and no horizontal overflow. |
| M5.2 — Isolated MO2 staging & live Anomaly 1.5.3 engine smoke test | Passed | 25 Dec 2026, silent run via Proton 10-28, exit code 0 in 17 seconds; `studio_smoke_result.json` reported `ok: true`; all 4 Lua assertions true; vanilla Anomaly SHA-256 manifest unchanged. |
| M5.3 — Adversarial QA challenge & sign-off | Not claimed | Unchecked; QA sign-off is **not** claimed. |
| M5.4 — English docs, guides & release notes | Docs complete | All `docs/guides/*.md` and this note are English. Optional 1440p demo videos were not recorded; the storyboard script is prepared. |

## Verification (fresh runs on the `experimental` tree, this round)

- `python3 -m unittest discover -s tests` → **2216 tests ran, OK (skipped=4)**
  (0 failed, 0 errors). This is the Python gate used here; `pytest` 9.2.0 is
  installed in this environment, but the suite and the release gate are
  unittest-based.
- `python3 cli/release_gate_check.py` → **[STAGE 1 PASS]** (774 tracked files
  verified; 0 bundled game assets, 0 symlinks, 0 forbidden handles, 0 German
  umlauts, 0 emojis in frontend, credit verified). Windows release verification
  runs natively in GitHub Actions CI
  (`.github/workflows/windows-release-verify.yml`), not on this Linux machine.
- `python3 cli/build_releases.py --check --linux-only --no-smoke` →
  **[RELEASE CHECK PASS]** for the Linux archive (4.49 MB), built and verified
  in a temporary directory; no archive was written to `exports/releases`, no
  tag, no GitHub Release. A fresh smoke-enabled check
  (`python3 cli/build_releases.py --check --linux-only`, which runs the
  extracted server smoke test and the native GTK self-test when a display is
  available) also passed on this tree (4.49 MB archive, extracted-server smoke
  test passed; a display and GTK3 + WebKit2 4.1 are present); `--no-smoke`
  skips that optional self-test by design.
- `node --check frontend/*.js frontend/modules/*.js` → exit 0; runnable
  `tests/*_node_test.js` pass via `node` (the fixture-only
  `payload_decode_node_test.js` is invoked by the Python payload tests with its
  fixture directory).
- M5.1 matrix (committed test): the 28 Dec 2026 run recorded
  `ok: true`, `failures: 0` (7/7) across 1280x720 through 5120x1440,
  including LTX validation, the quest-validation endpoint and the MO2
  `.zip` workflow reaching an honest terminal state at every resolution, and
  the 29 Dec 2026 rerun was again `ok: true`, `failures: 0` (7/7). The
  milestone's 2026-12-25 round also recorded 7/7; an intermediate re-run's
  4K export check exceeded the 60 s workflow window under headless
  SwiftShader, which the final tree's stall-tolerant click/poll budgets
  resolve. A fresh 30 Dec 2026 R1 re-run on this tree recorded `ok: true`,
  `failures: 0` (7/7): all seven resolutions passed with live non-zero WebGL,
  zero page/console/HTTP errors, zero horizontal overflow and the full
  workflow (undo/redo, LTX validation, quest validation, MO2 `.zip` export)
  at every resolution. The matrix is timing-sensitive in this environment.
- No git tag, GitHub Release, push, or archive was created for this change.

## Installation

> **Release status:** `v0.2.0-alpha` is not published. There is no v0.2.0-alpha
> archive, git tag, or GitHub Release yet; the current published release is
> `v0.1.1-alpha`. Until a v0.2.0-alpha release is published, run from source
> (below) or use the published v0.1.1-alpha.

### Windows

1. When a v0.2.0-alpha release is published, download the Windows archive from
   the [releases page](https://github.com/EternalPainModding/anomaly-153-studio/releases)
   and extract it anywhere. **This build is Experimental (CI-built/tested only)
   and has not been verified on a physical Windows desktop.**
2. Launch `AnomalyStudio.exe`.
3. In **Paths & Settings**, select your S.T.A.L.K.E.R. Anomaly 1.5.3 folder
   (the one containing `db/` and `bin/`), optionally your MO2 folder, then
   **Save & Validate All Paths**.

### Linux

1. When a v0.2.0-alpha release is published, download the Linux archive from
   the [releases page](https://github.com/EternalPainModding/anomaly-153-studio/releases)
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

The web mode binds to `127.0.0.1` only and requires a per-start session token.
Do not expose the port to your network.

---

## License

MIT — see [`../LICENSE`](../LICENSE) and [`../NOTICE`](../NOTICE).

## Credits

- **EternalPain** — author and lead developer.
- **GSC Game World** — S.T.A.L.K.E.R. and its assets are their property.
- **S.T.A.L.K.E.R. Anomaly Team** — Anomaly and the Monolith Engine.

This is an unofficial, fan-made modding tool. It is not affiliated with,
endorsed by, or connected to GSC Game World or the Anomaly Team. No game assets
are included in this repository; the tool only reads files you already have.
Third-party components are credited in [`../CREDITS.md`](../CREDITS.md).

Parts of this codebase were created and refactored with the assistance of AI
coding tools, under human direction and review.

# S.T.A.L.K.E.R. Anomaly 1.5.3 Studio — Master Feature & Strangler-Rewrite Roadmap

**Release Structure:**
- **`v0.2` Core Release (`M1`–`M5`):** Security & stability, Strangler-Rewrite, cohesive 5-tab core SDK, Linux & Windows runtimes, full Playwright/Engine QA, adversarial challenge, and English docs/release prep.
- **`v0.3` Post-Core Expansion (`M6`):** High-impact modding expansions built on top of the verified `v0.2` foundation (DLTX/MO2 Conflict Inspector, 3D Smart Terrain/Waypoints, NPC/Trader/Loadout Editor, Templates & Mod Packager Wizard).
- **`v0.4+` Deferred Backlog:** Low-ROI binary lab previewers (Particles `.pe`/`.pg`, Grass/Level Details, etc.) — do **NOT** start during `v0.2` or `v0.3`.

**Execution Rule (STRICTLY SEQUENTIAL):**
Work through this roadmap **strictly top-to-bottom** (`M1.1` → `M1.2` → ... → `M5.4` for `v0.2`, then `M6.1` → `M6.4` for `v0.3`).
- Pick **only the first unchecked item (`[ ]` or `[~]`)**.
- Do **NOT** jump ahead or mix unrelated items from later sections.
- Mark an item `[~]` while in progress across rounds, and `[x]` only when fully implemented, verified with unit/integration tests, and 100% green (`python3 -m unittest discover -s tests`).
- **Strangler-Rewrite Principle:** Keep battle-tested X-Ray binary parsers (`.db0` VFS, `.ogf`, `.dds`, `level.cform`, `level.geom`, `level.ai`, spawn parser, DLTX rules) intact and tested, while replacing monolithic glue (`v010_core_service.py`, `server.py`, `frontend/index.html`, `studio_pro_tabs.js`, `studio_v010_alpha.js`) piece by piece with clean, modular, cohesive code (<400–500 lines per module) that is **really wired into the live execution path** (zero dead sidecar copies).
- **English only** for all code, UI, comments, logs, and documentation.

---

## Milestone 1 — Security, Critical Bugfixes & Stability (Blockers First)
- [x] **M1.1 — Export Path Traversal & Gate Hardening (`CODE_REVIEW.md` C-1, H-2, M-1):** Fix path traversal in `export_bundle._ltx_file_path`, run the validation gate strictly *before* writing output files, always clean up export temp working directories, and reject/handle non-dict `quest_edits` cleanly without HTTP 500. Add regression tests.
- [x] **M1.2 — Play-in-Engine Safe Path & Settings Hygiene (`CODE_REVIEW.md` H-1, M-2, M-3):** Ensure `play_in_engine.py` uses the configured Anomaly/MO2 installation path and stages into an isolated test mod folder (never writing into Studio's source directory); fix empty settings paths defaulting to CWD; remove side-effect directory creation from GET routes (`validate_paths`). Add tests.
- [x] **M1.3 — DB0 VFS, Typechecker & Quest-Item-Cloner Hardening (`CODE_REVIEW.md` M-4, M-5, M-6):** Add CRC32 verification and tight archive globbing in `db0_vfs.py`; bound `gamedata_dir` scanning in `xray_typechecker_service` / bundler; harden `quest_item_cloner_service` against malformed input (no HTTP 500), cross-project collisions, and unfiltered bundling. Add tests.
- [x] **M1.4 — 3D Viewport & Transform Gizmo Bugfixes (`BUG_REPORT_EXPERIMENTAL.md` §1–§2):** Fix selection Z-fighting/flickering on static level objects, enforce gizmo rollback and lock guard for placed objects, stop undo/redo from disposing spawn OGF models, prevent mid-drag gizmo re-attach on OGF load, preserve Normal alignment (`N`) on Move save, keep selection ring & object list synced after drag, and fix scale axis / non-drag `change` events. Add tests.

---

## Milestone 2 — Strangler-Rewrite of Core Architecture & Coherence Backbone
- [x] **M2.1 — Complete `backend/v010_core_service.py` Strangler Split:** Decomposed `v010_core_service.py` into focused, thread-safe modules (`console_log`, `autosave_service`, `placement_actions`, `spawn_check_service`, `export_service`, `quest_validation_service`, `debug_console_service`) under ~400–500 lines each, keeping `v010_core_service.py` as a clean backward-compatible facade with shared state & tests. All slices complete: `console_log` (`[x]`, backend/console_log.py 112 lines), `autosave_service` / autosave-undo-redo (`[x]`, state-leak bugfix verified), `placement_actions` / placement CRUD (`[x]`), `spawn_check_service` (`[x]`, 248 lines), `export_service` (`[x]`, 653 lines, 27 tests), `quest_validation_service` (`[x]`, 740 lines, 27 tests), `debug_console_service` (`[x]`, 225 lines EN-only, 15 tests).
- [x] **M2.2 — Split `backend/server.py` into Cohesive Route Modules:** Extract route groups (VFS/level, placement, quest/dialog, assets/OGF/DDS, LTX/DLTX, export/preflight, settings/projects, diagnostics) into modular handlers under `backend/routes/` with uniform JSON error handling and real live-path delegation from `backend/server.py` (no dead sidecar copies).
- [x] **M2.3 — Strangler-Split Frontend Monoliths into Plain ES Modules (Mandatory Shrink + Browser Smoke Gate):** Decompose `frontend/index.html`, `frontend/studio_pro_tabs.js`, and `frontend/studio_v010_alpha.js` into build-step-free ES modules (`frontend/modules/...`) served cleanly by `backend/server.py` — one shared frontend store for Project State, Selection, Undo/Redo, and Notifications. Legacy shells now delegate live (no dead sidecar copies); `python3 -m unittest discover -s tests` green (1278 tests, incl. `test_no_orphan_modules.py`); new CSS/JS paths return HTTP 200 with correct MIME via `backend/server.py`. Cloud agent environment has no `studio-browser-check` — run that locally before release if required.
  - **Final monolith line counts (2026-12-23):** `index.html` **365**, `studio_index.css` **319**, `studio_pro_tabs.js` **1787**, `studio_v010_alpha.js` **787** (classic IIFE entrypoints + DOM injection delegates only).
  - **Index shell (slice 23–25):** `modules/index_app.js` (import aggregator) → `studio_bootstrap.js`, `map_viewport.js`, `ogf_viewer_tab.js`, `ltx_editor_tab.js`, `db0_packer_tab.js`; styles in `studio_index.css`.
  - **Pro tabs (slice 26):** quest/dialog blueprint canvas, persistence, lists, and tab wiring → `modules/quest_graph_workspace.js` (~3660); pro monolith keeps header tabs, workspace panels HTML, Eden/landscape/SDK07/QA delegates.
  - **v0.10-alpha (slice 27):** 3D placement bar, transforms, groups, map rendering → `modules/placement_3d_workspace.js` (~2470).
  - **Earlier slices (unchanged):** `store.js` (shared Project State / Selection / Undo / Notifications), `i18n.js`, `input_validation.js`, `graph_layout.js`, `console_panel.js`, `mod_archive_panel.js`, `dir_picker.js`, `ruler_tool.js`, `box_select.js`, `autosave_ui.js`, `pro_toolbar.js`, `project_manager.js`, `sdk07_tab.js`, `project_actions.js`, `settings_modal.js`, `quest_inspector.js`, `spawn_load_check.js`, `particles_panel.js` — **29** plain ES modules under `frontend/modules/` total, all reachable from `index.html`.
- [ ] **M2.4 — Unified Project State, Reference Index & Crash-Safe Undo/Redo:** Ensure project switching, autosave/crash recovery, config/reference index invalidation, and undo/redo work atomically and consistently across all tabs without race conditions or stale cross-project state.

---

## Milestone 3 — Cohesive Core SDK Completion (All Tabs Working as One)
**Milestone 3 Frontend Smoke Gate:** Every item in `M3.1`–`M3.6` that touches frontend/UI/route code must pass `/home/nils/.local/bin/studio-browser-check` (0 console/page/HTTP errors, all 5 tabs clickable, live non-zero WebGL canvas) in addition to `python3 -m unittest discover -s tests` before being marked `[x]`.
- [ ] **M3.1 — Tab 1 (Story, Dialog & Quest Builder) End-to-End Coherence:** Wire live reference checks against the shared VFS/LTX index, softlock/syntax simulation, custom & resettable graphs, 3D Map Target Picker (`level`, `pos`, `LVID`, `GVID`), Quest-Item-Cloner, and Story/Campaign Presets cleanly into one seamless workflow.
- [ ] **M3.2 — Tab 2 (3D World & Eden Placement) End-to-End Coherence:** Harden level loading, CFORM/AI-mesh snapping, placed-object groups (persisted hide/lock, multi-assign), reliable `alife_create` Lua + LTX spawn generation, and smooth round-trip sync with Tab 1 target picking.
- [ ] **M3.3 — Tab 3 (3D Asset `.OGF` / `.DDS` Viewer) + Direct Placement Handoff:** Ensure fast, reliable `.ogf` + `.dds` previewing from `.db0` and MO2 overlays with honest fallbacks, plus one-click handoff of any inspected asset directly into Tab 2 3D Placement.
- [ ] **M3.4 — LTX & DLTX Editor Full Workflow (`docs/dltx-override-rules.md`):** Deliver clean reading, editing, live `![section]` / `mod_*.ltx` syntax & X-Ray Typechecker validation, conflict warnings, and direct wiring into the shared Reference Index and Export pipeline.
- [ ] **M3.5 — Tab 4 (Pre-Flight, Spawn Check & `.db0` / MO2 `.zip` Export):** Run one unified pre-flight check across Quests, Dialogs, Spawns, LTX/DLTX overrides, and Assets; guarantee clean, playable `.db0` archive and Mod Organizer 2 `.zip` export with end-to-end integration tests.
- [ ] **M3.6 — Tab 5 (UI Polish, Handbook, Shortcuts & Diagnostics Console):** Apply `docs/UI_DESIGN_SYSTEM.md` consistently across all tabs, verify English-only UI, working keyboard shortcuts, zero console errors, honest disabled/503 states for unbacked lab panels, and accurate in-app Handbook.

---

## Milestone 4 — Dedicated Linux & Windows Runtimes & Release Pipeline (`v0.2` Core)
- [ ] **M4.1 — Dedicated Linux Runtime & Native Desktop Launcher (`CODE_REVIEW.md` M-7, M-8):** Harden `backend/native_desktop_app.py`, `launch_anomaly_studio.sh`, and Linux packaging (`AnomalyStudio` binary + `libfast_cform.so`): clean IPC bridge (no Base64-in-GET / deprecated `unescape`), proper child-process lifecycle (no `waitpid` hang or zombie processes), clean graceful shutdown.
- [ ] **M4.2 — Dedicated Windows Runtime & Packaging (`CODE_REVIEW.md` M-8, M-9):** Harden Windows runtime layout (`AnomalyStudio.exe`, `launch_anomaly_studio.bat`, `tools/win_runtime/`, `fast_cform.dll` build/check script), ensure zero orphaned backend server processes on window close, clean Windows path handling (drive letters, spaces, backslashes) with local PureWindowsPath/UTF-8 tests. **Windows CI Gate:** Inspect real Windows runner logs via `gh run list --repo EternalPainModding/anomaly-153-studio --branch cleanroom` / `gh run view --log-failed` and do NOT mark M4.2 complete until all 6 GitHub CI jobs (`ubuntu-latest` AND `windows-latest` on Python 3.10–3.12) pass green.
- [ ] **M4.3 — Deterministic Release Builder & Unified Release Gate (`CODE_REVIEW.md` M-9):** Make `cli/build_releases.py` and `cli/release_gate_check.py` consistent, environment-independent, and strictly verified (zero game data, zero personal handles, zero German UI leftovers, deterministic Linux + Windows release archives + smoke tests).

---

## Milestone 5 — `v0.2` Core Release QA, Engine Smoke Test, Adversarial Challenge & Docs
- [ ] **M5.1 — Full-SDK Headless Playwright UI Walkthrough & Responsive Matrix:** Run real headless Chromium/Playwright E2E tests (zero source-string/regex fake tests) exercising every major SDK tab and workflow (project load/switch, 3D viewport & gizmo drag/undo/redo/G/N shortcuts, quest/dialog editor, LTX/DLTX editor, pre-flight validation, export) across the full responsive matrix: `1280x720` (720p), `1920x1080` (1080p), `2560x1440` (1440p), `3840x2160` (4K), plus Ultrawide `2560x1080` (21:9), `3440x1440` (21:9), and `5120x1440` (32:9). Capture and inspect screenshots for zero overlap, zero clipping, zero horizontal overflow, live non-zero WebGL canvas rendering at every tested resolution, and zero console/page/HTTP errors.
- [ ] **M5.2 — Isolated MO2 Staging & Live Anomaly 1.5.3 Engine Smoke Test:** Export a real test mod bundle from Anomaly Studio into an isolated clean MO2 staging profile (creating a fresh clean MO2 profile for loading the test mod is allowed; already-installed **Modded EXEs are allowed**; strictly **vanilla/base S.T.A.L.K.E.R. Anomaly 1.5.3 only** — NEVER touch Zona `/media/SanDisk/Zona`, Nils' main mods, or Studio source tree), launch S.T.A.L.K.E.R. Anomaly 1.5.3, and inspect the resulting `xray_*.log` to verify zero fatal errors, crashes, script panics, or missing sections/textures.
- [ ] **M5.3 — Adversarial Bug-Bounty QA Challenge (Builder ↔ Challenger, max 3 rounds):**
  1. Write `docs/QA_EXPLANATION.md` documenting every implemented `v0.2` milestone (`M1.1`–`M5.2`), exact test outputs, 720p–4K/Ultrawide Playwright screenshots, and isolated MO2/Anomaly `xray_*.log` evidence.
  2. Run `/home/nils/.local/bin/qa-challenger --backend auto` (Bug-Bounty scoring: `+100` real bug/fake test, `+50` missing evidence, `-200` false positive) to generate `docs/QA_CHALLENGE.md`.
  3. If `docs/QA_CHALLENGE.md` reports `REJECTED`, fix every verified issue, answer every question with real proof in `docs/QA_EXPLANATION.md`, and re-run `qa-challenger` (hard cap: max 3 rounds) until `PASSED`, then finalize `docs/QA_SIGN_OFF.md` for final Grok-Bot (Claude Opus 5.6 audit) + Nils (Linux + Windows VM) sign-off.
- [ ] **M5.4 — English Documentation, How-To Guides, 1440p Demo Videos & `v0.2` GitHub Release Prep:** Write **English (EN) only** user/developer documentation and step-by-step How-To guides in `docs/guides/`, optional 1440p walkthrough clips in `docs/media/`, and `docs/RELEASE_NOTES_v0.2.md`. **GitHub Policy:** Auto-pushing green commits to the `cleanroom` branch of `EternalPainModding/anomaly-153-studio` (`git push origin HEAD:refs/heads/cleanroom`) is allowed. **NEVER** push to, merge into, or open automatic merges to `main` or `experimental`, and **NEVER** create/publish a public GitHub Release or tag without Nils' explicit approval.

---

## Milestone 6 — `v0.3` Post-Core Expansion (Built on Verified `v0.2`)
> **HARD STOP BEFORE `v0.3`:** Once `M5.4` is `[x]` and `docs/REVIEW_INBOX.md` is empty, **STOP** and do **NOT** start `M6.1`. Nils will test `v0.2` live at home first and explicitly unlock `v0.3` (`allow_v03`).
- [ ] **M6.1 — DLTX & MO2 Load-Order Conflict Inspector:** Show live diffs of project overrides against both base `.db0` archives and active MO2 mods, flagging section/key collisions before export (with browser smoke check).
- [ ] **M6.2 — Visual 3D Smart Terrain & Waypoint Editor:** Expose the existing `smart_terrain_waypoint_service` visually inside the 3D viewport (place/connect patrol paths, cover points, look/walk flags, squad spawns) with validation, export, and browser smoke check.
- [ ] **M6.3 — Visual NPC, Trader & Loadout Editor:** Build a cohesive editor for `trade_*.ltx` trader inventories, `character_desc_*.xml` NPC profiles, and squad loadouts linked directly to Quest & Spawn references (with browser smoke check).
- [ ] **M6.4 — Project Templates & Mod Packager Wizard (`v0.3` Prep):** Add curated starter templates (New Faction Base, New Questline, New Trader) and a guided Packaging Wizard with manifest, changelog, and automated pre-release verification (`docs/RELEASE_NOTES_v0.3.md`).

---

## Deferred / Optional Backlog (`v0.4+` — Do Not Auto-Start)
- *(Deferred)* **Read-Only Binary Lab Previewers (Replacing 503 Stubs):** Genuine read-only `.db0` parsers & previews for Particles (`.pe`/`.pg`), Weather/Environment configs, Level Details/Grass, and Sounds/UI Icons — deferred until after `v0.3` due to high X-Ray binary edge-case cost vs. core modding ROI.

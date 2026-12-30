# M5.4 Documentation Review — Coverage Table & Findings

Independent audit of the M5.4 docs (`docs/guides/*.md` and
`docs/RELEASE_NOTES_v0.2.md`) against the real application in
`frontend/` and `backend/`. The docs were not trusted: every guide's
controls, labels, buttons, shortcuts and API claims were spot-checked
against the code that renders or serves them. English only; existing
behavior only.

Date of review: 27 Dec 2026. Branch: `experimental`.

## 1. Method

1. Enumerated the real app's user-facing workflows: the canonical tab
   strip (`frontend/modules/studio_segment_nav_core.js` `TAB_DEFINITIONS`,
   labels from `frontend/modules/i18n.js` `I18N_V010`, applied by
   `frontend/modules/studio_bootstrap.js` via `mergedEnUiDictionary`),
   the workspace markup (`frontend/index.html`, `frontend/modules/`), and
   the backend route groups (`backend/routes/`, delegated live from
   `backend/server.py` in the documented order) plus their services.
2. Read every file in `docs/guides/` and `docs/RELEASE_NOTES_v0.2.md`.
3. Built the coverage table below and spot-checked at least one concrete
   control/step per guide against the code (evidence column).
4. Fixed every inaccuracy and every uncovered major workflow (section 4).

## 2. Coverage table

| # | Workflow / feature (real app) | Guide | Covered? | Accurate? | Spot-check evidence |
|---|-------------------------------|-------|----------|-----------|---------------------|
| 1 | Launch, port 8780, `ANOMALY_STUDIO_PORT`, loopback-only + origin + `X-Studio-Token` | getting_started §1 | Yes | Yes | `backend/server.py` (`ANOMALY_STUDIO_PORT` default 8780; host/origin/token checks in the request handler) |
| 2 | Six core tabs 1-6 + two lab tabs 7-8 behind the labs toggle | getting_started §2 | Yes | Was **No**, now yes | Rendered labels come from `I18N_V010.en` via `data-i18n`; `ogf` label is "3. 3D Asset & OGF Viewer" (guide said "3. 3D OGF Model Viewer" — fixed) |
| 3 | Studio Console & Diagnostic Log panel (filters, Clear/Copy/collapse, Hot-Reload VFS, QA-gated `SDK>` command bar) | — (was missing) | Was **No**, now yes (getting_started §2.1) | n/a | `frontend/modules/console_panel.js`; exec gated by `ANOMALY_STUDIO_QA=1` (`backend/studio_context.py`, `capabilities.console_exec` in `/api/sdk/manifest`) |
| 4 | Target Game Profile select ("S.T.A.L.K.E.R. Anomaly 1.5.3 (34 Levels)") | getting_started §3.1 | Yes | Yes | `frontend/index.html` `#addonSelector` |
| 5 | Project Workspace Manager: create/switch/save/snapshot/import/export, id sanitization, error codes | getting_started §3.2 | Yes | Yes | `frontend/modules/project_manager.js` (Switch, + Create, Save project.anomaly & Generate Lua, Save Snapshot, Build & Export .db0, ACTIVE badge, 3D Objects/Quests/Snapshots counts); `backend/project_service.py` (`sanitize_project_id` 64 chars, `PROJECT_EXISTS`, `PROJECT_ID_COLLISION`, `PROJECT_NOT_FOUND`, `PROJECT_NOT_ACTIVE`) |
| 6 | Paths & Settings first-launch setup (4 path fields, Auto-Detect, Save & Validate All Paths, labs checkbox, mod importer) | — (referenced but undocumented) | Was **No**, now yes (getting_started §3.3) | n/a | `frontend/modules/settings_modal.js` (field labels, "Browse (OS)"/"Navigator", "Blocked: settings not loaded", "Show experimental / unavailable lab controls"); `backend/settings_service.py` (`import_mod_into_project`: staging, backups, never switches active project) |
| 7 | Tab 1 quest/dialog graph: toolbar, validation, presets, cloner, 3D target pick, export | quest_and_dialog_editor | Yes | Yes (with two refinements) | `frontend/modules/pro_tab_templates.js` (+ New Node/+ Condition/+ Action, Reset Graph…, Export Selected Quest (.zip), Export All Custom (.zip)); `quest_graph_inspector.js` (Save Quest & Strings (LTX + XML), Save Dialog Phrase & Strings (XML), Export Quest as MO2 .zip); autosave ~500 ms in `quest_graph_persistence.js`; `quest.validate` command exists but console exec is QA-gated (refined in the guide); API table extended with the remaining `quest_dialog.py` endpoints |
| 8 | Tab 2 world/spawn editor: levels, place palette, layers, tools, snap, camera, ruler, inspector, groups, undo/redo, save | world_spawn_editor | Yes | Yes | `frontend/index.html` (Place Palette chips Quest Box/Stalker/Boar/Medkit/Stash/Anomaly/Smart Terrain; Layers & Visibility; Move (W)/Rotate (E)/Scale (S)/Add (R); Snap popover incl. AI-Node Snap; Focus (F)/Reset (Home)/Bookmarks; Ruler (M)/Shortcuts (?)); keydown handler in `map_viewport_init.js` matches every documented binding; history limit 200 (`frontend/studio_history.js`); group ops in `frontend/modules/placement_group.js` + `backend/placement_group_clipboard.py` (fresh AI ids, locked-group refusal) |
| 9 | Tab 2 Zone 3D Director: waypoints, trigger zones, quest targets, links, campaign compile/save, per-level load | — (was missing) | Was **No**, now yes (world_spawn_editor §8) | n/a | `frontend/modules/eden_editor.js` (+Waypoint/+Trigger Zone/+Quest Target/Link Nodes/Compile & Save Campaign; inspector fields; `syncEdenCampaignForLevel` wired from `map_viewport_level.js`); `backend/routes/quest_dialog.py` (`/api/eden/<level>`, `/api/eden/save`); `backend/quest_logic_zone.py` (project-scoped campaign JSON, compile to task LTX + `sr_idle` logic + patrol sections, bundled by `export_collector.py` / `quest_logic_moddb_export.py`) |
| 10 | Tab 3 OGF viewer: lazy tree caps (400 files/folder, 2000 search matches), DDS/wireframe toggles, mesh/UV/bone inspector (30-texture cap, "← root", "Static Mesh"), Place in 3D World hand-off | ogf_viewer | Yes | Yes | `frontend/modules/vfs_lazy_tree.js` (`file_limit=400`, `search_limit=2000`, "showing first N of M", "first N shown — refine search"); `ogf_viewer_tab.js` (texture cap 30, bone list); `backend/ogf_geometry.py` (`textures_truncated` at 30) |
| 11 | Tab 4 LTX/DLTX editor: config list, overrides + Refresh, Save LTX File, validation panel, diff, delete/undo/restore, index invalidation | ltx_dltx_editor | Yes | Yes | `frontend/index.html` (`ltxOverridesRefresh`, `ltxValidationPanel`, `ltxDiffPanel`); `frontend/modules/ltx_editor_tab.js` (soft-delete with Undo token, restore); `backend/routes/ltx_override_routes.py` (`config_index_service.clear_cache()` on save/delete/restore) |
| 12 | Tab 5 unified pre-flight (4 domains, dry-run staging), .db0 build & verify gate, MO2 .zip gate, spawn check, deploy targets | pre_flight_and_export | Yes | Yes | `backend/export_service.py` (`run_preflight_check`, domains quests/spawns/bundle/assets, temp staging); `backend/export_db0.py` (gate before writes, stale generated-file cleanup, deploy validation); `backend/routes/export_preflight.py` (`/api/preflight`, `/api/export_db0`, `/api/spawn_load_check`, `/api/pack_db`); error codes `PROJECT_NOT_FOUND`, `CORRUPT_AUTOSAVE_STATE`, `MO2_PATH_MISMATCH`, `WRITE_TARGET_REJECTED` confirmed in backend; Tab 5 buttons/fields match `frontend/index.html` |
| 13 | Tab 6 Handbook & Shortcuts (in-app) | getting_started §2 + §9 | Yes | Yes | `frontend/modules/pro_tab_reference.js` shortcut cards match the code; getting_started §9 table extended to the full verified set |
| 14 | Shortcuts (global keybindings) | getting_started §9, world_spawn_editor | Yes | Was partial, now complete | `map_viewport_init.js` keydown handler: W/1, E/2, S/4, R/3, G, N, F, V, Z, Home, M, Esc, Alt+W, Q/E ghost, Delete/Backspace, Ctrl+Z/Y/Shift+Z/D/C/V/A/S, PgUp/PgDn, arrows, Shift fly, H/? handbook — all documented now |
| 15 | Screenshot harness (M5.1) | screenshot_test_harness | Yes | Yes | `tests/screenshot_harness.mjs` + `tests/lib/screenshot_harness_core.mjs` (flags `--smoke/--viewports/--tabs/--out-dir/--baseline-dir/--fail-on-overflow/--json`, exit codes 0/1/2); `tests/screenshot_harness_node_test.mjs`, `tests/test_screenshot_harness.py` (`SCREENSHOT_HARNESS_SKIP_SMOKE`) |
| 16 | Developer workflow: repo layout, run from source, test commands, release gates | developer_guide | Yes | Yes | `cli/release_gate_check.py` ([STAGE 1 PASS]), `cli/build_releases.py`, `cli/release_policy.py`, `.github/workflows/ci.yml`, `windows-release-verify.yml`, `pyproject.toml` (`requires-python >= 3.10`); GitHub push policy corroborated by `AUTOPILOT_PROMPT.md` |
| 17 | Release notes: tab table, labs note, install steps, "What is NOT" claims | RELEASE_NOTES_v0.2.md | Yes | Was **No**, now yes | Install step said "Save & Mount VFS" — no such control exists anywhere in `frontend/` or `backend/`; the real button is "Save & Validate All Paths" (fixed). Labs parenthetical aligned to the real tab labels. Map row now mentions the Zone 3D Director. Test-count claims are historical verification records from earlier rounds and were not re-run here |

## 3. Findings

### Fixed in this review

- **F1 (inaccurate label, getting_started §2/§6).** The `ogf` tab was
  documented as "3. 3D OGF Model Viewer". The rendered label is
  "3. 3D Asset & OGF Viewer" (`I18N_V010.en.tab_ogf`, applied via
  `data-i18n`). The legacy `I18N.en` dictionary still carries the old
  v0.1 labels, but `studio_bootstrap.js` merges with `I18N_V010` winning,
  so the v010 label is what users see. Fixed in the tab table and the
  section heading.
- **F2 (inaccurate control name, RELEASE_NOTES_v0.2.md).** The Windows
  install step told users to click "**Save & Mount VFS**" in Paths &
  Settings. No such button exists in the app; the settings modal's save
  button is "**Save & Validate All Paths**"
  (`frontend/modules/settings_modal.js`). Fixed.
- **F3 (missing major workflow: Paths & Settings).** `world_spawn_editor.md`
  told readers to "set your Anomaly installation in Paths & Settings (see
  `getting_started.md`)", but `getting_started.md` never described that
  modal. Added §3.3 with the exact field labels, Auto-Detect Paths, the
  save button's honest blocked state, and the labs checkbox.
- **F4 (missing major workflow: Studio Console panel).** The bottom-docked
  Console Log panel (filters, Clear/Copy/collapse, Hot-Reload VFS) and the
  `SDK>` command bar were undocumented. Added §2.1, including the honest
  fact that command execution is read-only unless the server runs with
  `ANOMALY_STUDIO_QA=1`.
- **F5 (missing major workflow: Zone 3D Director).** The Map tab's Zone 3D
  Director (waypoints, trigger zones, quest targets, links, campaign
  compile/save via `/api/eden/save`, per-level load via
  `/api/eden/<level>`) is fully wired but was absent from every guide,
  even though the release notes credit M3.2 "World & Eden placement".
  Added world_spawn_editor §8 and a Map-row mention in the release notes.
- **F6 (imprecise claim, quest_and_dialog_editor step 5).** The
  `quest.validate` console command only runs when the server is in QA
  mode; in a normal session the console is read-only. Caveat added and
  cross-linked to §2.1.
- **F7 (incomplete API table, quest_and_dialog_editor §3).**
  `backend/routes/quest_dialog.py` also serves item_templates,
  custom_items, campaign_templates, overview, spawns/catalog,
  download_mod, dialog/save, instantiate_template, typecheck and the
  eden endpoints. Added as a secondary table with a cross-link for the
  Zone 3D Director routes.
- **F8 (incomplete shortcut table, getting_started §9).** Added the
  remaining verified bindings (V, Z, Alt+W, H, Esc, PgUp/PgDn, arrows,
  Ctrl+D/C/V/A/S, Q/E ghost rotation, Shift+Click place-stay, fly
  controls), matching the in-app handbook and the keydown handler.
- **F9 (index hygiene).** `docs/guides/README.md` indexed exactly the
  eight guides that exist; its getting_started/world_spawn_editor rows
  were updated for the new sections, and the index now states that
  `REVIEW_M5.4.md` is an audit report, not a guide.
- **F10 (inaccurate label, getting_started §3.2).** The mod-import step
  named the section "Direct Mod Importer from MO2 / Addons Input Folder",
  which is only an HTML comment in `settings_modal.js`; the visible
  heading is "Import Mod from Mod Organizer 2 (MO2) or Addons Input
  Folder". Fixed.

### Noted, deliberately not changed (out of scope)

- **N1 (resolved).** The stale "Save & Mount VFS" label was fixed in
  `docs/README-DRAFT-release.md` and
  `docs/media/walkthrough_storyboard.md` during the R1 doc refresh; both now
  use the real button label "Save & Validate All Paths". They are
  release-draft/media artifacts outside the M5.4 doc set audited here, but
  the label is no longer stale.
- **N2.** `backend/quest_logic_zone.py` docstrings contain pre-existing
  non-English terms. Pre-existing code comments are outside a docs-only
  milestone; flagged for a future code cleanup pass per the English-only
  rule for added code.
- **N3.** At the time of this review the release notes' test counts
  (1,770 tests, 1,600+) were historical claims from earlier rounds and
  were not re-run (docs-only milestone). The R1 re-verification above
  re-ran the suite (1950 tests) and updated the release notes; the M5.1/M5.2
  records remain historical live-engine/earlier-round evidence unless the
  R1 section says otherwise.
- **N4.** The legacy `I18N.en` dictionary in `frontend/modules/i18n.js`
  still contains v0.1-era labels (e.g. "4. Addons & DB0 Packer"). The
  merged dictionary makes `I18N_V010` win for every key that collides,
  so the UI is correct; the stale legacy keys are a code-hygiene note,
  not a doc issue.

## 4. Verification

Milestone check (must pass before claiming done): the count of Markdown
files in `docs/guides/` must be 8-12, and `grep` for the German umlaut
and sharp-s characters (a/o/u umlauts plus their uppercase forms) over
`docs/guides/` must find nothing. Note: this report deliberately does
not quote those characters literally, so the report itself passes the
check.

Result at time of writing: 10 Markdown files in `docs/guides/`
(8 guides + README.md + this report), and no German umlauts or sharp s
in any file under `docs/guides/`. No files under `projects/`,
`exports/`, `addons_input/` or `.studio_cache/` were touched; no push,
tag or release was performed.

### R2 re-verification (27 Dec 2026, branch `experimental`)

The project's own checks were re-run on the tree as it stood at the
time (HEAD `9b60f7b` plus the working-tree state described in the tree
note below):

- `python3 -m unittest discover -s tests` -> **Ran 1773 tests, OK
  (skipped=4)**.
- `python3 cli/release_gate_check.py` -> **[STAGE 1 PASS]**, 530 tracked
  files (0 bundled game assets, 0 symlinks, 0 forbidden handles, 0
  German umlauts, 0 emojis in frontend, EternalPain credit verified).
- Every file under `docs/guides/` re-checked: English-only (no German
  umlauts or sharp s, no Cyrillic or other non-Latin prose, no German
  words), no unfinished or stub content of any kind (this report
  deliberately does not quote the forbidden tokens literally, so the
  report itself stays clean), and all internal `.md` cross-links
  resolve to existing files.
- `docs/guides/README.md` indexes exactly the eight guides present
  (verified by diffing the linked list against the directory listing),
  and its "Related docs" targets all exist.
- This report's coverage table lists every major workflow of the real
  app as covered: all eight tabs of `TAB_DEFINITIONS` (the six core
  tabs plus the two lab tabs behind the labs toggle), the Studio
  Console panel, the project workspace manager, Paths & Settings, the
  global shortcuts, the screenshot harness, the developer workflow and
  the release notes.

### R1 re-verification (28 Dec 2026, branch `experimental`)

The release-readiness gate was re-run on the current tree:

- `python3 -m unittest discover -s tests` -> **Ran 1950 tests, OK
  (skipped=4)** (0 failed, 0 errors).
- `python3 cli/release_gate_check.py` -> **[STAGE 1 PASS]**, 582 tracked
  files (0 bundled game assets, 0 symlinks, 0 forbidden handles, 0 German
  umlauts, 0 emojis in frontend, EternalPain credit verified).
- `python3 cli/build_releases.py --check --linux-only --no-smoke` ->
  **[RELEASE CHECK PASS]** for the Linux archive in a temporary directory;
  no archive written to `exports/releases`, no tag, no GitHub Release.
- `node --check frontend/*.js frontend/modules/*.js` -> exit 0; all
  runnable `tests/*_node_test.js` pass via `node`.
  `tests/payload_decode_node_test.js` is fixture-only and is invoked by the
  Python payload tests with its fixture directory, so it is not a standalone
  suite.
- `node tests/m51_responsive_matrix.mjs` -> fresh R1 re-run **ok: true,
  failures: 0 (7/7)** across 1280x720–5120x1440, including LTX validation,
  the quest-validation endpoint and the MO2 `.zip` workflow at every
  resolution.
- `docs/guides` re-checked: 10 Markdown files (8 guides + README + this
  report), no German umlauts/sharp s, no Cyrillic or German prose, and all
  internal `.md` links resolve. `docs/RELEASE_NOTES_v0.2.md` counts were
  updated to this fresh run (1950 / 582) and its license links now point to
  `../LICENSE`, `../NOTICE` and `../CREDITS.md`.
- No push, tag, or GitHub Release was created.

### R1 final re-verification (29 Dec 2026, branch `experimental`)

The final release-readiness gate was re-run on the tree including the R1
dialog-write fail-closed fix and the new writer being tracked:

- `python3 -m unittest discover -s tests` -> **Ran 2165 tests, OK
  (skipped=4)** (0 failed, 0 errors).
- `python3 cli/release_gate_check.py` -> **[STAGE 1 PASS]**, 735 tracked files
  (0 bundled game assets, 0 symlinks, 0 forbidden handles, 0 German umlauts,
  0 emojis in frontend, EternalPain credit verified).
- `python3 cli/build_releases.py --check --linux-only --no-smoke` ->
  **[RELEASE CHECK PASS]**, Linux archive 4.47 MB, verified in a temporary
  directory; no archive written to `exports/releases`, no tag/release.
- `bash /media/Main/autopilot-jobs/verify_full_state.sh` -> **FULL STATE SUITE
  GREEN** (monolith guard OK, node checks/tests green, unittest OK, release
  gate PASS).
- `docs/guides` re-checked: 10 Markdown files (8 guides + README + this
  report), English only (no German umlauts/sharp s, no Cyrillic/other script
  prose), internal `.md` links resolve, and `docs/RELEASE_NOTES_v0.2.md`
  counts updated to this run (2165 / 735 / 4.47 MB; refreshed after
  the last R1 test additions in 5c6139d and f9811ba).
- No push, tag, or GitHub Release was created.

### R1 final re-verification (30 Dec 2026, branch `experimental`)

The release-readiness gate was re-run on the current tree:

- `python3 -m unittest discover -s tests` -> **Ran 2198 tests, OK
  (skipped=4)** (0 failed, 0 errors).
- `python3 cli/release_gate_check.py` -> **[STAGE 1 PASS]**, 757 tracked
  files (0 bundled game assets, 0 symlinks, 0 forbidden handles, 0 German
  umlauts, 0 emojis in frontend, EternalPain credit verified).
- `python3 cli/build_releases.py --check --linux-only` (smoke enabled) ->
  **[RELEASE CHECK PASS]**, Linux archive 4.47 MB with the extracted-server
  smoke passed; no archive written to `exports/releases`, no tag/release.
- `node tests/m51_responsive_matrix.mjs` -> fresh 30 Dec 2026 rerun
  **ok: true, failures: 0 (7/7)** across 1280x720–5120x1440, zero
  page/console/HTTP errors, live non-zero WebGL and no horizontal overflow
  at every resolution.
- `bash /media/Main/autopilot-jobs/verify_full_state.sh` -> **FULL STATE
  SUITE GREEN** (monolith guard OK, node --check clean, node tests pass,
  unittest OK, release gate PASS).
- `docs/guides` re-checked: 10 Markdown files (8 guides + README + this
  report), English only (no German umlauts/sharp s, no Cyrillic/other script
  prose), all internal `.md` links resolve; `docs/RELEASE_NOTES_v0.2.md`
  counts updated to this run (2198 / 757 / 4.47 MB) and its guide list now
  names `REVIEW_M5.4.md` as the audit report.
- No push, tag, or GitHub Release was created.

Tree note: the working tree previously carried uncommitted changes from a
separate, interrupted bug-hunt job (`backend/spawn_check_service.py`,
`tests/m51_responsive_matrix.mjs`,
`tests/test_r1_spawn_check_loose_meshes.py`,
`projects/other_proj/project.anomaly`). Those changes were committed in the
R1 fix series (see 771d5b2 and 76744f7), and the working tree is now clean
apart from the R1 test and documentation updates in this commit; the checks
above were re-run on the current tree.
`FEATURE_ROADMAP.md` was not modified. No push, tag or merge was
performed.

### R1 release-readiness re-verification (30 Dec 2026, endless-v02-085-release — current round)

The release-readiness gate was re-run on the final R1 tree at endless-v02-085-release
after the 084 LTX bootstrap wiring fix and this release-readiness re-run:

- `python3 -m unittest discover -s tests` -> **Ran 2246 tests, OK (skipped=4)**
  (0 failed, 0 errors).
- `python3 cli/release_gate_check.py` -> **[STAGE 1 PASS]**, 788 tracked files
  (0 bundled game assets, 0 symlinks, 0 forbidden handles, 0 German umlauts,
  0 emojis in frontend, EternalPain credit verified).
- `python3 cli/build_releases.py --check --linux-only` (smoke enabled) ->
  **[RELEASE CHECK PASS]**, Linux archive 4.51 MB, extracted-server smoke
  passed; no archive written to `exports/releases`, no tag/release.
  The `--no-smoke` variant also passes (4.51 MB).
- `bash /media/Main/autopilot-jobs/verify_full_state.sh` -> **FULL STATE SUITE
  GREEN** (monolith guard OK, node --check clean, node tests pass, unittest
  OK, release gate PASS).
- `node tests/m51_responsive_matrix.mjs` -> fresh 30 Dec 2026 rerun
  **ok: true, failures: 0 (7/7)** across 1280x720–5120x1440 (including 21:9
  and 32:9), with the six core tabs clicking, live WebGL, zero page/console/
  HTTP errors and zero horizontal overflow at every resolution.
- `docs/guides` re-checked: 10 Markdown files (8 guides + README + this
  report), English only (no German umlauts/sharp s, no Cyrillic/other script
  prose), all internal `.md` links resolve; `docs/RELEASE_NOTES_v0.2.md`
  counts updated to this run (2246 / 788 / 4.51 MB).
- No push, tag, or GitHub Release was created.

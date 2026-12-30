# How-To Guide Index — Anomaly Studio (English)

This directory is the user/developer documentation hub for Anomaly Studio
v0.2 (vanilla S.T.A.L.K.E.R. Anomaly 1.5.3). Every guide is English-only and
describes existing behavior; planned v0.3/M6 features are not documented here.

## Guides

| Guide | Workflow | Read it when |
|-------|---------|--------------|
| [getting_started.md](getting_started.md) | Launch, UI shell, tabs, console log, game profile, Paths & Settings first-launch setup, project create/switch/import, shortcuts | You are new or need to load a project |
| [quest_and_dialog_editor.md](quest_and_dialog_editor.md) | Quest/dialog graph canvas, API, quest-item cloner, export | You are building or debugging a quest |
| [world_spawn_editor.md](world_spawn_editor.md) | Level/spawn editing, snapping, inspector, groups, Zone 3D Director, save | You are placing or editing objects in the 3D world |
| [ogf_viewer.md](ogf_viewer.md) | OGF/DDS browsing, inspector, hand-off to the world | You are inspecting or placing a 3D model |
| [ltx_dltx_editor.md](ltx_dltx_editor.md) | LTX/DLTX editor, override rules, export wiring | You are editing configs or generating DLTX overrides |
| [pre_flight_and_export.md](pre_flight_and_export.md) | Unified pre-flight, `.db0` build, MO2 `.zip`, spawn check | You are validating and packaging a mod |
| [screenshot_test_harness.md](screenshot_test_harness.md) | Deterministic captures, viewport matrix, baselines, tests | You are running visual/layout CI |
| [developer_guide.md](developer_guide.md) | Layout, run from source, tests, release gates, contribution rules | You are developing or releasing Studio |

This index lists exactly the eight guides above. `REVIEW_M5.4.md` in this
directory is the M5.4 documentation audit report (coverage table and
findings), not a user guide.

## Maintenance checklist

1. English only; no German/Russian UI strings or umlauts in prose (game-data
   filenames/keys may stay as they are).
2. Describe existing behavior only; no planned v0.3/M6 promises.
3. Numbered step-by-step actions with exact control labels and expected results.
4. A "What is NOT in this build" section when the workflow has limits.
5. Cross-link related guides instead of duplicating API/backend detail.
6. Between 8 and 12 Markdown files in this directory and no German umlauts in
   any guide before committing (the milestone check).
7. Do not touch `projects/`, `exports/`, `addons_input/`, `.studio_cache/`;
   do not push, tag or publish releases without explicit approval.

## Related docs

- `docs/TUTORIAL.md` — narrative tutorial.
- `docs/UI_DESIGN_SYSTEM.md` — UI/design rules.
- `docs/EDITOR_UX_GUIDELINES.md` — editor UX guidelines.
- `docs/dltx-override-rules.md` — DLTX override rules and the prom_9 failure.
- `docs/RELEASE_CHECKLIST.md` / `docs/RELEASE_NOTES_v0.2.md` — release prep.
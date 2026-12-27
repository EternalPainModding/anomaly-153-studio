# Quest & Dialog Editor — Anomaly Studio (English)

This guide describes the existing Quest / Dialog / Story behavior in Anomaly Studio. It covers how the editor talks to the backend, what the graph canvas does, and what validation and export do. It describes existing behavior only — nothing here is a planned or promised feature.

## 1. Where the quest/dialog editor lives

The quest/dialog editor is part of the shared editor shell served by `backend/server.py` on `http://127.0.0.1:8780`. The frontend quest-graph code lives in plain ES modules under `frontend/modules/`:

- `quest_graph_workspace.js` — thin live shell that delegates to the focused quest-graph modules below.
- `quest_graph_state.js`, `quest_graph_overview.js`, `quest_graph_sidebar.js`, `quest_graph_persistence.js`, `quest_graph_validation.js`, `quest_graph_wire.js`, `quest_graph_render.js`, `quest_graph_inspector.js`, `quest_graph_events.js`, `quest_graph_bind.js`.

The backend route group `backend/routes/quest_dialog.py` owns the quest/dialog API and is wired into `server.py` (GET delegation: diagnostics → vfs_level → quest_dialog → ltx_dltx → settings_projects → studio_catalog → level_spawns_read; POST delegation: diagnostics → placement → quest_dialog → assets → ltx_dltx → export_preflight → settings_projects → studio_catalog → landscape_routes).

## 2. Step-by-step: build, validate and export a quest

This is the practical workflow; the API surface it uses is in section 3.

1. **Open Tab 1 — Story, Dialog & Quest Builder.** The canvas shows the active project's current graph (a Story/Campaign preset or the custom graph). Use the preset selector or **Reset Graph…** when you want a clean starting canvas; the reset asks for confirmation, keeps a `.bak` backup, and Ctrl+Z can undo it.
2. **Add nodes.** Click **+ New Node** for a task/node, **+ Condition** for a condlist gate (`{=functor(...)}` / `{+info}`) that compiles into the wired quest `cond_0`, or **+ Action** for an effect list (`%=functor(...)%` / `+info`) that compiles into `on_init` / `on_complete`. Give every node a unique, meaningful id; duplicate ids are validation errors.
3. **Set the node fields.** Select a node and use the Inspector (right sidebar) for its id, title/text, target functor, condition, `on_init` / `on_complete` / `on_fail`, bound object and other fields. Save the node with **Save Quest & Strings (LTX + XML)** or **Save Dialog Phrase & Strings (XML)** when the inspector offers that action for the node kind; the whole graph also autosaves ~0.5 s after edits and flushes on tab close.
4. **Wire the graph.** Drag from a source pin to a target pin to create edges. Use conditions/actions as gates/effects on the wired quest. Validation checks duplicate ids, missing ids, self-loops, orphan nodes (warn vs info), no-entry softlocks, condlist syntax errors, dangling edges, missing bound references and give_task playthrough gating.
5. **Validate.** The validation badge/panel refreshes automatically ~0.5 s after edits. Fix every error; warnings/infos are advisory unless the gate says otherwise. The `quest.validate` console command re-runs the full DAG cycle/softlock verification across the active campaign graph — console command execution is only enabled when the Studio server runs with `ANOMALY_STUDIO_QA=1`; in a normal session the console stays a read-only log (see `getting_started.md` §2.1).
6. **Pick 3D targets.** Use the 3D Map Target Picker: switch to Tab 2, pick a level/position/GVID/LVID (or use the picker in Tab 1), and send the target back to the story/dialog editor.
7. **Export.** Click **Export All Custom (.zip)** in the Quest toolbar to package all custom quests, dialogs, strings and 3D spawns into a MO2/ModDB-ready `.zip`; or select a quest node and use **Export Quest as MO2 .zip** in the Inspector or **Export Selected Quest (.zip)** in the toolbar for a single quest. Both export panels run the unified pre-flight first and refuse to export when it has errors. The archive is written to `exports/` and downloaded; inspect the log for included files and warnings.
8. **Ship it.** The broader `.db0` / MO2 `.zip` pipeline and the pre-flight domain details are in `pre_flight_and_export.md`; LTX/DLTX overrides are covered in `ltx_dltx_editor.md`.

## 3. Quest / dialog API endpoints (existing)

These endpoints are served by `backend/routes/quest_dialog.py` and delegated live from `server.py`:

| Method | Endpoint | Existing behavior |
|--------|----------|-------------------|
| GET | `/api/quests/graph` | Return the stored quest graph. |
| GET | `/api/quests/campaign/<file>` | Return a campaign file. The path segment is URL-decoded. |
| GET | `/api/quests/dialog/<id>` | Return a dialog graph by id. |
| GET | `/api/loadscreen_tips` | Return loadscreen tips. |
| POST | `/api/quests/graph` | Create / update a quest graph (query and body passed through with defaults). |
| POST | `/api/quests/graph/reset` | Reset the quest graph. |
| POST | `/api/quests/validate_graph` | Validate the quest/dialog graph against the stored references (softlock, missing ids, cycles, dangling edges). Enriched via `spawn_data_service` where available. |
| POST | `/api/quests/save_node` | Save a single graph node. |
| POST | `/api/quests/save` | Save a quest graph. Rejects missing identity (400); maps `ok` → 200, `!ok` → `http_status or 400`. |
| POST | `/api/quests/export_mod` | Export a quest mod bundle; maps `ok` → 200 with `download_url`, `!ok` → `http_status or 400`. |
| POST | `/api/quests/clone_item` | Clone a quest item. Field-name normalization is applied (`new_section` → `section_id`, `inv_name` → `name_en`/`name_de`, `description` → `descr_en`/`descr_de`, `base_section`/`template_id` → `template_id`). Original keys are retained alongside normalized ones. Returns 503 when `quest_item_cloner_service` is not available. |
| POST | `/api/save_loadscreen_tip` | Save a loadscreen tip. |

Unknown paths return `False` with nothing sent.

The same route group also serves these existing endpoints (not part of the
core graph workflow above):

| Method | Endpoint | Existing behavior |
|--------|----------|-------------------|
| GET | `/api/quests/item_templates` | Quest-item cloner templates. |
| GET | `/api/quests/custom_items` | Custom quest items of the active project. |
| GET | `/api/quests/campaign_templates` | Story/campaign preset templates. |
| GET | `/api/quests/overview` | Quest overview data for the Tab 1 landing view. |
| GET | `/api/spawns/catalog` | Verified spawn catalog (optional category / query filter). |
| GET | `/api/quests/download_mod/<file>` | Download a previously built quest mod archive. |
| POST | `/api/quests/dialog/save` | Save a dialog graph. |
| POST | `/api/quests/instantiate_template` | Instantiate a campaign/quest template. |
| POST | `/api/quests/typecheck` | Same VFS-backed pre-flight engine as Tab 5 (`POST /api/preflight`). |
| GET / POST | `/api/eden/<level>` / `/api/eden/save` | Zone 3D Director campaign load/compile — see `world_spawn_editor.md` §8. |

## 4. Graph canvas (existing behavior)

The quest graph canvas supports:
- Nodes, conditions, and actions (+ New Node / + Condition / + Action groups in the Quest toolbar).
- Custom and resettable graphs.
- Graph validation with the quest-graph gate: duplicate ids, missing ids, self-loops, orphan nodes (warn vs info), no-entry softlock, condlist syntax errors, dangling edges, missing bound references, and give_task playthrough gating.
- 3D Map Target Picker integration: pick a level, position, GVID / LVID from the 3D Map tab and send it back to the story/dialog editor.
- Story / Campaign Presets.

## 5. Quest-Item-Cloner

Item cloning goes through `quest_item_cloner_service`. It validates input (400-style on invalid input such as a non-object payload), scopes items per project, and validates the gamedata target before bundling. If the service module is absent, the clone route returns an honest 503 instead of fabricating a result.

## 6. Export

Quest export is served by `/api/quests/export_mod` via `quest_dialog.py`, delegated from `server.py`. On success it returns HTTP 200 with a `download_url`; on failure it returns the service's `http_status` or 400.

The broader export pipeline (`.db0` archive build, pre-flight gate, MO2 `.zip`) is covered in `pre_flight_and_export.md`.

## 7. What is NOT in this build

- There is no multi-user or cloud sync; graphs are stored per project in local state.
- No AI navmesh (xrAI) building or editing — AI nodes are view-only in the 3D viewport.
- Only vanilla/base S.T.A.L.K.E.R. Anomaly 1.5.3 is supported. Do not point the studio at Zona or non-vanilla packs.

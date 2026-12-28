# Promzone Station Base (Package C, Showcase/Acceptance Test)

Status: 20 Dec 2026 (night). Branch `refactor/phase1-6-hardening`, no
push/tag. Built with the Studio APIs (Placement, Project/Lua,
Dialog bundle, Smart-Terrain generator, Quest validator, Export gate),
not by hand-editing configs. Reproducible:

```bash
python3 tools/build_promzone_base.py \
    --output /tmp/promzone-base-export \
    --all-spawn <New-Levels>/gamedata/spawns/all.spawn \  # optional, read-only
    --zip /tmp/prom_station_base_mo2.zip                   # optional, MO2 package
```

Package S (acceptance): `--zip` packages the gate-verified export tree as
an MO2-installable archive (`meta.ini` + `gamedata/…`, deterministic,
game-data extensions are rejected). Acceptance run: 17 files, zip 18
entries / 13,844 B / sha256 `0b455fe9…53bbc`, reference gate 5/5,
quest graph 22/30 with no errors (details in `docs/AUDIT.md` Package S).

The export lives outside the repo (`/tmp/promzone-base-export/`,
17 files, only `gamedata/` text files, no game data). In the repo there
are only code, tests, this document and the project manifest
`projects/prom_station_base/project.anomaly` (no game data;
project autosave/gamedata/snapshots are gitignored).

## 1. Location analysis (Package-B parser, New Levels 0.53, read-only)

The station is the Smart Terrain **`prom_9` = "Promzone. Yuzhniy train
station"** (string `st_prom_9_name`), center
**(-154.1, -28.5, 22.1)**, GVID 5401, LVID 165511. The whole Promzone:
759 all.spawn entities (+216 level.spawn-only), 15 Smart Terrains,
11 campfires, 215 graph vertices (GVID 5345–5559), 4 level changers
(→ `l07_military`, → `k02_trucks_cemetery`, → `collaider`,
→ `bunker_a1`). Within the 90 m radius of prom_9 there are 32 entities.

What already exists at the station (reused, not duplicated):

| Item | Details |
|---|---|
| Smart Terrain prom_9 | `max_population = 2`, respawn `freedom_sim_squad_*`, simulation: `freedom_sim_squad_advanced = 1` |
| 3 campfires | `prom_9_campfire_1` (-169.7, 28.7), `_2` (-182.2, 36.5), `_3` (-166.7, -23.5) |
| 5 animpoints | `prom_9_animpoint_1..5` around campfire 1/2 |
| 2 camp zones + surge hide | `prom_9_camp_zone_1/2`, `prom_9_surge_hide` (registered in the surge list) |
| patrols | `prom_9_guard_1..3_walk/look`, `prom_9_surge_1..9_walk/look` |
| East office props | notebook/monitor/lamp/radio around (-128…-134, 24…28) |
| 3 inventory boxes | e.g. (-160.7, -22.6) south, (-105.8, 17.9) east |
| hazards | nearest anomaly/radiation ≥ 35.9 m from any new placement |

Decision: the base **extends** prom_9 (the Freedom simulation stays
untouched, no New Levels file is overwritten) with a loner occupant
(faction `stalker`, neutral) in the same station — similar to the
cordon village north of the bridge, but without displacing the existing
population. All new LVIDs are the next `level.ai` nodes (≤ ~1.2 m
spacing, 893,360 nodes), all GVIDs the next Promzone graph vertices
(5396/5397/5402/5403).

Neighboring Smart Terrains for context: prom_8 "Grove at the train
station" (-301, -35, Ecolog-exclusive + weak mutants), prom_11
"Wagon camp" (-62, -142), prom_6 "Intertrack" (-178, 132,
Freedom-exclusive), prom_10 "Lawn under hill" (41, 33).

## 2. What was built

Studio project `prom_station_base` (entry level `promzona`), 15
placements via the Placement API, spawns as delta Lua
(`alife_create`, storage key `studio_spawns_prom_station_base_v1`,
spawn IDs = story IDs so a rebuild in an existing savegame does not
duplicate them — the Lua generator was fixed for this, see below).

Objects (7): new east-yard campfire (-145, 16; the three existing
fires west/south remain), personal storage box `inventory_box` at the
office (-137, 30), 3 sleeping places `itm_sleepbag` (-140…-142,
34…37), workbench `box_wood_01` + Gunsmith toolkit at the south
fire point (-161.5, -20.5).

NPCs (8, all `community = stalker`, own sections with
`custom_data` logic in the `beh` schema like New Levels' own logic
files, `meet` with a 3 m usage radius, traders with `trade_enable`):

| NPC | Section (parent) | Placement / routine |
|---|---|---|
| Station trader | `prom_station_trader` (`sim_default_stalker_trader`) | East office (-136, 24), trading + ordered tasks |
| Shpal, mechanic | `prom_station_mechanic` (`sim_default_stalker_mechanic`) | South workshop (-160, -16) |
| 3 free stalkers | `prom_station_stalker_1..3` | Campfire 1/2/south, `use_camp`, sit/wait routine |
| 2 guards | `prom_station_guard_east/west` | On existing `prom_9_guard_3/2_walk` points, look at `_look` |
| 1 patrol | `prom_station_patrol` | Loop east yard → north platform → west camp → south |

Daily routine: `beh` points with wait times + loops, camp stalkers at
the existing campfires/animpoints, the surge hide and camp zones of
prom_9 are reused. The waypoint chains (guard/patrol/camp) additionally
run through the Studio Smart-Terrain generator (3 jobs, 4 chains
validated) — its LTX is **not** bundled because a new Smart-Terrain
entity or new patrol paths cannot reach the engine without an
all.spawn compiler (see limits).

## 3. Quests and dialogues

Task IDs follow the `<character_id>_task_<n>` convention of the
ordered-task dialogues. Functors are the generic ones from
`tm_poselok_ug.ltx` (New Levels) — no invented engine functions.
Texts EN + RU (`st_prom_station.xml`), PDA markers via
`target`/`target_functor`, rewards money/storage/goodwill `stalker`.

Repeatable (4):

1. `prom_station_trader_task_1` — artifact fetch (`general_fetch_task`,
   `artefacts:1:1`, repeat 21,200 s).
2. `prom_station_trader_task_2` — mutant hunt/defense
   (`validate/setup_assault_task`, repeat 43,200 s).
3. `prom_station_mechanic_task_1` — resupply mutant parts
   (`mutant_meat:4:6`, repeat 16,200 s).
4. `prom_station_mechanic_task_2` — bounty on station raiders
   (`general_bounty_task`, repeat 21,000 s).

Main quest (1): `prom_station_trader_task_3` "A place at Yuzhniy"
(storyline) — the trader intro dialogue sets `prom_station_intro_done`
(precondition), pick up the box at the mechanic (dialogue sets
`prom_station_supply_delivered`, PDA target switches mechanic →
trader), hand it over at the trader. Abandon/fail only resets
`main_started`, the quest is acceptible again — no softlock
(quest/dialog graph checked with the Studio validator: 22 nodes,
30 edges, 0 errors).

Dialogues (Studio dialogue bundle API, verified): trader intro +
"How is the station doing?", mechanic intro + supply. Plus the
verified generic dialogues `dm_init_trader`,
`dm_ordered_task_*`, `buy_route`, `actor_break_dialog` at the trader,
ordered-task dialogues at the mechanic.

An escort was deliberately **not** built: there was no verified
pattern for companion/escort logic in the available data.

## 4. Global integration

| Hookup | Implementation | Status |
|---|---|---|
| Task registration | `configs/misc/task/tm_prom_station.ltx` | Pattern like New Levels `tm_poselok_ug.ltx`; engine scan not verifiable here |
| Dialogue registration | DLTX `mod_system_prom_station.ltx`: `![dialogs] >files = dialogs_prom_station` | Pattern like `mod_system_new_levels_npcs.ltx` |
| NPC profiles | `![profiles] >files/>specific_characters_files`, `character_desc_/npc_profile_prom_station.xml` | same |
| Simulation | DLTX `mod_simulation_prom_station.ltx`: `![prom_9] stalker_sim_squad_novice = 1` (DLTX override; prom_9 already exists in simulation.ltx; plain = duplicate-section crash, found in playtest 21 Dec 2026) (the Freedom entry stays, `max_population = 2` fits) | merge semantics not verified in engine |
| Smart Terrain | existing prom_9 (campfires, animpoints, surge hide, guard patrols) | reused |
| Faction | `community = stalker` (free/neutral), goodwill `stalker` | — |
| PDA markers/texts | `target`/`target_functor`, EN+RU string tables | — |
| Sound/function | none of its own; generic voices via `snd_config` | open |

Export gate honestly passed: definition validator (incl. GVID range
5345–5559 and hazard distances against the real parsed data),
quest/dialog softlock validator, dialogue bundle verification and
reference gate (5/5 checks) are green; warnings: GVIDs 5396/5397/
5402/5403 are not verifiable in the bundled base index (checked
against all.spawn, see above) and the Smart-Terrain generator yields
GVID 0 for Promzone (index without New Levels).

Two gate errors had to be fixed (with tests):
`gvid_check` reported every GVID as valid for unknown levels via a
fallback range 0–65535 (false pass) — now an "unverifiable" warning,
and an error only for a GVID of another known level;
the quest zip export always checked references against `l01_escape`
instead of the active level.

## 5. Limits / open points (honest, not fabricated)

- **Not tested in the engine** (no Anomaly installation here):
  DLTX registrations, tm scan, simulation merge, `beh` routines,
  ordered-task binding, sleeping-place usability and trader inventory
  are patterns copied but unproven. Playtest on Nils' PC is the next step.
- No all.spawn writes: no new patrol paths, no new Smart-Terrain
  entity, no exclusive jobs in prom_9. The Studio-generated
  Smart-Terrain LTX is a design artifact.
- Trader/mechanic are Lua story NPCs without respawn (the simulation
  squad would respawn; both together would spawn twice). Only the
  generic loner simulation squad respawns.
- Mechanic repair dialogue: the generic ID (`dm_init_mechanic` etc.)
  is not verifiable from the data, so it was not registered —
  the mechanic offers work/supply, repair is open.
- The Studio quest save API (`save_quest_and_text`) was not used: it
  writes to the global tracked index store and mixes projects. Quests
  come from the definitions in `backend/promzone_base_service.py` and
  are validator-checked.
- The dialogue linker service is still not wired into the export;
  its bundle API was used, the fragments are wrapped in
  `dialogs_prom_station.xml` and registered via DLTX instead of
  overwriting a `dialogs_promzona.xml`.
- Balancing (prices, repeat timers, rewards) follows
  `tm_poselok_ug.ltx` and was not playtested.

## 6. Tests

`tests/test_promzone_base.py`: 16 new tests (definitions, roles,
softlock graph, dialogue bundles, smart design, location analysis with
a synthetic parser fixture, export tree + gate, gate blocking without
Lua, stable spawn IDs, GVID check unknown/known level).
Full suite: 343 → **359 green** (1 env-gated skip without test data).

Playtest crash 21 Dec 2026: duplicate section 'prom_9' (plain instead
of DLTX override `![prom_9]`) — root cause and rules in
`docs/dltx-override-rules.md`, regression test
`tests/test_dltx_simulation_override.py`.
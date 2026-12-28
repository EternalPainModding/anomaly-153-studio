# Promzone Mercenary Base + Living Ecosystem

Status: 20 Dec 2026. Branch `refactor/phase1-6-hardening`, no push/tag.
Reproducible:

```bash
python3 tools/build_promzone_merc_base.py \
    --output /tmp/promzone-merc-export \
    --all-spawn <New-Levels>/gamedata/spawns/all.spawn \
    --new-levels-gamedata <New-Levels>/gamedata \
    --zip /tmp/prom_merc_base_mo2.zip
```

## Location and collision check (critical)

Merc base: **`prom_12` "Promzone. Gas station"**
(-17.5, -28.7, -334.5), 381.8 m south of the Yuzhniy station base
(prom_9) — a different map end, as Nils requested.

Verified against New Levels 0.53 (loose configs/scripts + parsed
all.spawn):

- The Redemption storyline uses prom_1/5/6/7/8/10/15 in Promzone.
  **prom_12 is referenced by no quest, no dialogue and no script.**
- prom_12 is a `default_base` Smart Terrain (max_population 1, no
  respawn, no simulation squad in
  `mod_simulation_newlevels.ltx`), with existing guard/walker/surge
  patrols and surge hide — the same extension pattern as prom_9 at
  the station base.
- Nearest anomaly/radiation ≥ 71 m from every placement, level changer
  to Trucks Cemetery ~59 m south (access stays free, guards stand
  north/west on the prom_12 guard points).
- All new IDs use the `prom_merc_*` namespace. Collision gate in the
  build: 35 own IDs against 8,401 IDs from the New Levels files plus
  station-base IDs — **0 collisions**. Registration is additive via
  DLTX (`mod_system_prom_merc.ltx`,
  `mod_simulation_prom_merc.ltx`,
  `mod_simulation_objects_props_prom_merc.ltx`), with its own
  `tm_prom_merc.ltx`/dialogue/profile/string files. No New Levels or
  station file is overwritten.

## Base

13 placements (Studio project `prom_merc_base`, delta Lua
`alife_create`, stable story IDs): Commander Major Flint
(`sim_default_killer_4`), Medic Suture (`sim_default_killer_medic`),
Trader Ledger (`sim_default_killer_trader`, trading), 2 guards on the
prom_12 guard points, 2 fighters at the fire, 1 patrol, campfire,
storage box, 2 sleeping places, workbench. Faction `killer`, merc
meshes verified from the real data (`actors/stalker_merc/…`).

Patrol route: gas station → wagon camp (prom_11) → map center →
station outpost (-140, 10, where it meets the station patrol) → back.
Encounters/fights in the center are thus set up; faction relations
(killer vs. stalker) are engine-side and to be checked in playtest.

Quests (4, repeatable, generic functors like the station base):
Commander Recon/Bounty Bandits, Commander Defense
(mutant assault), Trader artifact fetch, Medic mutant parts. Dialogues
Commander (intro sets `prom_merc_intro_done`) + Medic, EN/RU, goodwill
`killer`.

## Living ecosystem (garbage scale)

Nils' requirement: a map full of life like Garbage/Wild Territory,
density like vanilla maps on a normal PC — not APU-optimized, not
absurd.

| Location | Role | Simulation (additive) |
|---|---|---|
| prom_9 Yuzhniy Station | loner base + Freedom (existing) | station base package |
| prom_11 Wagon Camp | conflict point like Garbage hangar | bandit + loner squad advanced |
| prom_12 Gas Station | merc base | merc squad advanced + novice |
| prom_13 Radar Camp | contested east | loner + bandit squad novice |
| prom_14 Radar Station | contested east | bandit advanced + merc novice |
| prom_1–8/10/15 | mutant lairs/anomalies (New Levels) | unchanged, respawn stays |

Roaming: `killer = 1` in the simulation props of prom_11/12/13/14
(DLTX modify) so mercs move between bases; loner/bandit/Freedom/Duty
availability comes from the New Levels props. Respawn via simulation
squads, story NPCs do not respawn — no base is permanently wiped by
simulation alone. Redemption smarts are not touched.

## Export / verification

Export gate green: definitions (GVID range 5345–5559, hazard
distances, distance to the station), collision check, quest/dialog
graph, smart-terrain design, reference gate (88 references, 56 own +
32 external, 0 unresolved). 18 files, MO2 zip deterministic, no game
data in the package.

## Limits (honest)

- Not tested in the engine: DLTX merge, `beh` long route (~300 m),
  faction relations, balancing, roaming behavior. Playtest on Nils' PC
  from 25 Dec is the next step.
- No all.spawn writes, no new Smart-Terrain entity; prom_12
  max_population stays 1 (simulation squads count against it
  engine-side — observe in playtest).
- Escort quest deliberately not built (no verified pattern);
  Recon/Defense/Bounty cover the hooks.

DLTX override rules (prom_11–14 plain in simulation.ltx but `[...]` in
the props; playtest crash prom_9 on 21 Dec 2026):
`docs/dltx-override-rules.md`.
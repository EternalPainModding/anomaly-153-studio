# Promzone-Bahnhof-Basis (Paket C, Showcase/Abnahmetest)

Stand: 20.12.2026 (Nacht). Branch `refactor/phase1-6-hardening`, kein
Push/Tag. Gebaut mit den Studio-APIs (Placement, Projekt/Lua,
Dialog-Bundle, Smart-Terrain-Generator, Quest-Validator, Export-Gate),
nicht von Hand in Configs. Reproduzierbar:

```bash
python3 tools/build_promzone_base.py \
    --output /tmp/promzone-base-export \
    --all-spawn <New-Levels>/gamedata/spawns/all.spawn \  # optional, read-only
    --zip /tmp/prom_station_base_mo2.zip                   # optional, MO2-Paket
```

Paket S (Endabnahme): `--zip` verpackt den gate-geprüften
Export-Baum als MO2-installierbares Archiv (`meta.ini` +
`gamedata/…`, deterministisch, Game-Data-Endungen werden
abgelehnt). Endabnahme-Lauf: 17 Dateien, Zip 18 Einträge /
13.844 B / sha256 `0b455fe9…53bbc`, Referenz-Gate 5/5,
Quest-Graph 22/30 ohne Fehler (Details `docs/AUDIT.md` Paket S).

Der Export liegt außerhalb des Repos (`/tmp/promzone-base-export/`,
17 Dateien, nur `gamedata/`-Textdateien, keine Spieldaten). Im Repo
liegen nur Code, Tests, diese Doku und das Projekt-Manifest
`projects/prom_station_base/project.anomaly` (keine Spieldaten;
Autosave/Gamedata/Snapshots des Projekts sind gitignored).

## 1. Standort-Analyse (Paket-B-Parser, New Levels 0.53, read-only)

Der Bahnhof ist das Smart Terrain **`prom_9` = „Promzone. Yuzhniy
train station“** (String `st_prom_9_name`), Zentrum
**(-154.1, -28.5, 22.1)**, GVID 5401, LVID 165511. Promzone gesamt:
759 all.spawn-Entities (+216 level.spawn-only), 15 Smart Terrains,
11 Campfires, 215 Graph-Vertices (GVID 5345–5559), 4 Level-Changer
(→ `l07_military`, → `k02_trucks_cemetery`, → `collaider`,
→ `bunker_a1`). Im 90-m-Radius um prom_9 stehen 32 Entities.

Was am Bahnhof schon existiert (wird wiederverwendet, nicht doppelt
gebaut):

| Bestand | Details |
|---|---|
| Smart Terrain prom_9 | `max_population = 2`, Respawn `freedom_sim_squad_*`, Simulation: `freedom_sim_squad_advanced = 1` |
| 3 Campfires | `prom_9_campfire_1` (-169.7, 28.7), `_2` (-182.2, 36.5), `_3` (-166.7, -23.5) |
| 5 Animpoints | `prom_9_animpoint_1..5` um Campfire 1/2 |
| 2 Camp Zones + Surge Hide | `prom_9_camp_zone_1/2`, `prom_9_surge_hide` (in der Surge-Liste registriert) |
| Patrouillen | `prom_9_guard_1..3_walk/look`, `prom_9_surge_1..9_walk/look` |
| Büro-Props Ost | Notebook/Monitor/Lampe/Radio um (-128…-134, 24…28) |
| 3 Inventory Boxes | u. a. (-160.7, -22.6) Süd, (-105.8, 17.9) Ost |
| Gefahren | nächste Anomalie/Radiation zu jeder neuen Platzierung ≥ 35,9 m |

Entscheidung: Die Basis **ergänzt** prom_9 (Freedom-Simulation bleibt
unangetastet, keine New-Levels-Datei wird überschrieben) um eine
Loner-Besetzung (Fraktion `stalker`, neutral) im selben Bahnhof —
ähnlich Kordon-Dorf nördlich der Brücke, aber ohne die vorhandene
Bevölkerung zu verdrängen. Alle neuen LVIDs sind die nächsten
`level.ai`-Knoten (≤ ~1,2 m Abstand, 893.360 Knoten), alle GVIDs die
nächsten Promzone-Graph-Vertices (5396/5397/5402/5403).

Nachbar-Smart-Terrains zur Einordnung: prom_8 „Grove at the train
station“ (-301, -35, Ecolog-Exclusive + schwache Mutanten), prom_11
„Wagon camp“ (-62, -142), prom_6 „Intertrack“ (-178, 132,
Freedom-Exclusive), prom_10 „Lawn under hill“ (41, 33).

## 2. Was gebaut wurde

Studio-Projekt `prom_station_base` (Entry-Level `promzona`), 15
Platzierungen über die Placement-API, Spawn als Delta-Lua
(`alife_create`, Storage-Key `studio_spawns_prom_station_base_v1`,
Spawn-IDs = story_ids, damit ein Rebuild im vorhandenen Savegame
nicht dupliziert — dafür wurde der Lua-Generator gefixt, s. u.).

Objekte (7): neues Lagerfeuer Osthof (-145, 16; die drei vorhandenen
Feuer West/Süd bleiben), persönliche Kiste `inventory_box` am Büro
(-137, 30), 3 Schlafplätze `itm_sleepbag` (-140…-142, 34…37),
Werkbank `box_wood_01` + Gunsmith-Toolkit an der Süd-Feuerstelle
(-161.5, -20.5).

NPCs (8, alle `community = stalker`, eigene Sections mit
`custom_data`-Logik im `beh`-Schema wie New Levels' eigene
Logic-Dateien, `meet` mit 3-m-Nutzung, Händler mit `trade_enable`):

| NPC | Section (Parent) | Platz / Routine |
|---|---|---|
| Vokzal, Händler | `prom_station_trader` (`sim_default_stalker_trader`) | Büro Ost (-136, 24), Handel + Ordered Tasks |
| Shpal, Mechaniker | `prom_station_mechanic` (`sim_default_stalker_mechanic`) | Süd-Werkstatt (-160, -16) |
| 3 freie Stalker | `prom_station_stalker_1..3` | Campfire 1/2/Süd, `use_camp`, Sitz-/Warte-Routine |
| 2 Wachen | `prom_station_guard_east/west` | auf den vorhandenen `prom_9_guard_3/2_walk`-Punkten, Blick auf `_look` |
| 1 Patrouille | `prom_station_patrol` | Loop Osthof → Nordbahnsteig → Westcamp → Süd |

Tagesroutine: `beh`-Punkte mit Wartezeiten + Loop, Camp-Stalker an
den vorhandenen Campfires/Animpoints, Surge Hide und Camp Zones von
prom_9 werden mitgenutzt. Die Waypoint-Chains (Guard/Patrol/Camp)
laufen zusätzlich durch den Studio-Smart-Terrain-Generator
(3 Jobs, 4 Chains validiert) — dessen LTX wird **nicht** mitgeliefert,
weil ein neues Smart-Terrain-Entity bzw. neue Patrol-Pfade ohne
all.spawn-Compiler nicht in die Engine kommen (s. Grenzen).

## 3. Quests und Dialoge

Task-IDs folgen der `<character_id>_task_<n>`-Konvention der
Ordered-Task-Dialoge. Functors sind die generischen aus
`tm_poselok_ug.ltx` (New Levels) — keine erfundenen Engine-Funktionen.
Texte EN + RU (`st_prom_station.xml`), PDA-Marker über
`target`/`target_functor`, Belohnungen Geld/Stash/Goodwill `stalker`.

Wiederholbar (4):

1. `prom_station_trader_task_1` — Artefakt-Fetch (`general_fetch_task`,
   `artefacts:1:1`, Repeat 21.200 s).
2. `prom_station_trader_task_2` — Mutantenjagd/Verteidigung
   (`validate/setup_assault_task`, Repeat 43.200 s).
3. `prom_station_mechanic_task_1` — Nachschub Mutantenteile
   (`mutant_meat:4:6`, Repeat 16.200 s).
4. `prom_station_mechanic_task_2` — Kopfgeld auf Bahnhof-Raider
   (`general_bounty_task`, Repeat 21.000 s).

Mainquest (1): `prom_station_trader_task_3` „A place at Yuzhniy“
(storyline) — Intro-Dialog beim Händler setzt `prom_station_intro_done`
(Precondition), Kiste beim Mechaniker abholen (Dialog setzt
`prom_station_supply_delivered`, PDA-Ziel wechselt Mechaniker →
Händler), Abgabe beim Händler. Abbrechen/Fail setzt nur
`main_started` zurück, die Quest ist erneut annehmbar — kein Softlock
(Quest-/Dialog-Graph mit dem Studio-Validator geprüft: 22 Knoten,
30 Kanten, 0 Fehler).

Dialoge (Studio-Dialog-Bundle-API, verifiziert): Händler Intro +
„How is the station doing?“, Mechaniker Intro + Supply. Dazu die
verifizierten generischen Dialoge `dm_init_trader`,
`dm_ordered_task_*`, `buy_route`, `actor_break_dialog` am Händler,
Ordered-Task-Dialoge am Mechaniker.

Eskorte wurde bewusst **nicht** gebaut: Für Companion-/Eskort-Logik
gab es in den verfügbaren Daten kein verifiziertes Muster.

## 4. Globale Einbindung

| Anschluss | Umsetzung | Status |
|---|---|---|
| Task-Registrierung | `configs/misc/task/tm_prom_station.ltx` | Muster wie New Levels `tm_poselok_ug.ltx`; Engine-Scan nicht hier verifizierbar |
| Dialog-Registrierung | DLTX `mod_system_prom_station.ltx`: `![dialogs] >files = dialogs_prom_station` | Muster wie `mod_system_new_levels_npcs.ltx` |
| NPC-Profile | `![profiles] >files/>specific_characters_files`, `character_desc_/npc_profile_prom_station.xml` | dito |
| Simulation | DLTX `mod_simulation_prom_station.ltx`: `![prom_9] stalker_sim_squad_novice = 1` (DLTX-Override, prom_9 existiert bereits in simulation.ltx; plain = Duplicate-Section-Crash, im Playtest 21.12.2026 gefunden) (Freedom-Eintrag bleibt, `max_population = 2` passt) | Merge-Semantik nicht in Engine geprüft |
| Smart Terrain | vorhandenes prom_9 (Campfires, Animpoints, Surge Hide, Guard-Patrouillen) | wiederverwendet |
| Fraktion | `community = stalker` (frei/neutral), Goodwill `stalker` | — |
| PDA-Marker/Texte | `target`/`target_functor`, EN+RU String Tables | — |
| Sound/Funk | keine eigenen; generische Stimmen über `snd_config` | offen |

Export-Gate ehrlich bestanden: Definition-Validator (inkl. GVID-Range
5345–5559 und Hazard-Abständen gegen die echten geparsten Daten),
Quest-/Dialog-Softlock-Validator, Dialog-Bundle-Verifikation und
Referenz-Gate (5/5 Checks) sind grün; Warnungen: GVIDs 5396/5397/
5402/5403 sind im gebündelten Basis-Index nicht verifizierbar (gegen
all.spawn geprüft, s. o.) und der Smart-Terrain-Generator liefert für
Promzone GVID 0 (Index ohne New Levels).

Dafür mussten zwei Gate-Fehler gefixt werden (mit Tests):
`gvid_check` meldete für unbekannte Level per Fallback-Range
0–65535 jeden GVID als gültig (Fake-Pass) — jetzt Warnung
„unverifiable“, Fehler nur bei GVID eines bekannten anderen Levels;
der Quest-Zip-Export prüfte Referenzen immer gegen `l01_escape`
statt gegen das aktive Level.

## 5. Grenzen / offene Punkte (ehrlich, nicht gefakt)

- **Nicht in der Engine getestet** (keine Anomaly-Installation hier):
  DLTX-Registrierungen, tm-Scan, Simulation-Merge, `beh`-Routinen,
  Ordered-Task-Bindung, Schlafplatz-Nutzbarkeit und Händler-Inventar
  sind Muster-übernommen, aber unbewiesen. Playtest an Nils' PC ist
  der nächste Schritt.
- Kein all.spawn-Schreiben: keine neuen Patrol-Pfade, kein neues
  Smart-Terrain-Entity, keine Exclusive-Jobs in prom_9. Die
  generierte Smart-Terrain-LTX des Studios ist Design-Artefakt.
- Händler/Mechaniker sind Lua-Story-NPCs ohne Respawn (Simulation-
  Squad würde respawnen, beides zusammen würde doppelt spawnen).
  Nur die generische Loner-Simulation-Squad respawnt.
- Mechaniker-Reparatur-Dialog: generische ID (`dm_init_mechanic` o. ä.)
  aus den Daten nicht verifizierbar, deshalb nicht eingetragen —
  Mechaniker gibt Arbeit/Supply, Reparatur ist offen.
- Quest-Save-API des Studios (`save_quest_and_text`) wurde nicht
  benutzt: sie schreibt in den globalen, getrackten Index-Store und
  vermischt Projekte. Quests kommen aus der Definition in
  `backend/promzone_base_service.py` und sind validator-geprüft.
- Dialog-Linker-Service ist weiterhin nicht in den Export verdrahtet;
  benutzt wurde seine Bundle-API, die Fragmente werden in
  `dialogs_prom_station.xml` gewrappt und per DLTX registriert statt
  eine `dialogs_promzona.xml` zu überschreiben.
- Balancing (Preise, Repeat-Timer, Belohnungen) ist an
  `tm_poselok_ug.ltx` angelehnt, nicht playgetestet.

## 6. Tests

`tests/test_promzone_base.py`: 16 neue Tests (Definition, Rollen,
Softlock-Graph, Dialog-Bundles, Smart-Design, Standort-Analyse mit
synthetischem Parser-Fixture, Export-Tree + Gate, Gate-Blockade ohne
Lua, stabile Spawn-IDs, GVID-Check unbekanntes/bekanntes Level).
Gesamtsuite: 343 → **359 grün** (1 env-gated Skip ohne Testdaten).

Playtest-Crash 21.12.2026: Duplicate section 'prom_9' (plain
statt DLTX-Override `![prom_9]`) — Root Cause und Regeln in
`docs/dltx-override-rules.md`, Regressionstest
`tests/test_dltx_simulation_override.py`.

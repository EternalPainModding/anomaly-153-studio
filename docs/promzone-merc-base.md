# Promzone Mercenary Base + Living Ecosystem

Stand: 20.12.2026. Branch `refactor/phase1-6-hardening`, kein
Push/Tag. Reproduzierbar:

```bash
python3 tools/build_promzone_merc_base.py \
    --output /tmp/promzone-merc-export \
    --all-spawn <New-Levels>/gamedata/spawns/all.spawn \
    --new-levels-gamedata <New-Levels>/gamedata \
    --zip /tmp/prom_merc_base_mo2.zip
```

## Standort und Kollisionsprüfung (kritisch)

Merc-Basis: **`prom_12` „Promzone. Gas station"**
(-17.5, -28.7, -334.5), 381,8 m südlich der Yuzhniy-Stationsbasis
(prom_9) — anderes Kartenende, wie von Nils gewünscht.

Gegen New Levels 0.53 verifiziert (lose Configs/Scripts +
geparstes all.spawn):

- Die Redemption-Storyline nutzt in Promzona prom_1/5/6/7/8/10/15.
  **prom_12 wird von keiner Quest, keinem Dialog und keinem Script
  referenziert.**
- prom_12 ist `default_base`-Smart-Terrain (max_population 1, kein
  Respawn, keine Simulations-Squad in
  `mod_simulation_newlevels.ltx`), mit vorhandenen Guard-/Walker-/
  Surge-Patrouillen und Surge Hide — gleiches Ergänzungs-Muster wie
  prom_9 bei der Stationsbasis.
- Nächste Anomalie/Radiation ≥ 71 m zu jeder Platzierung,
  Level-Changer nach Trucks Cemetery ~59 m südlich (Zugang bleibt
  frei, Wachen stehen Nord/West auf den prom_12-Guard-Punkten).
- Alle neuen IDs im `prom_merc_*`-Namespace. Kollisions-Gate im
  Build: 35 eigene IDs gegen 8.401 IDs aus den New-Levels-Dateien
  plus Stationsbasis-IDs — **0 Kollisionen**. Registrierung additiv
  per DLTX (`mod_system_prom_merc.ltx`,
  `mod_simulation_prom_merc.ltx`,
  `mod_simulation_objects_props_prom_merc.ltx`), eigene
  `tm_prom_merc.ltx`/Dialog-/Profil-/String-Dateien. Keine
  New-Levels- oder Stations-Datei wird überschrieben.

## Basis

13 Platzierungen (Studio-Projekt `prom_merc_base`, Delta-Lua
`alife_create`, story_ids stabil): Commander Major Flint
(`sim_default_killer_4`), Medic Suture (`sim_default_killer_medic`),
Trader Ledger (`sim_default_killer_trader`, Handel), 2 Wachen auf
den prom_12-Guard-Punkten, 2 Fighter am Feuer, 1 Patrouille,
Campfire, Personal Box, 2 Schlafplätze, Werkbank. Fraktion
`killer`, Merc-Meshes aus den echten Daten verifiziert
(`actors/stalker_merc/…`).

Patrouillenroute: Tankstelle → Wagon Camp (prom_11) → Kartenmitte
→ Stations-Außenposten (-140, 10, trifft dort die
Stations-Patrouille) → zurück. Begegnungen/Kämpfe in der Mitte
sind damit angelegt; Fraktions-Relationen (killer vs. stalker)
sind engine-seitig und im Playtest zu prüfen.

Quests (4, wiederholbar, generische Functors wie Stationsbasis):
Commander Recon/Bounty Banditen, Commander Verteidigung
(Mutanten-Assault), Trader Artefakt-Fetch, Medic Mutantenteile.
Dialoge Commander (Intro setzt `prom_merc_intro_done`) + Medic,
EN/RU, Goodwill `killer`.

## Lebendiges Ökosystem (Garbage-Maßstab)

Nils' Vorgabe: Karte voller Leben wie Garbage/Wild Territory,
Dichte wie Vanilla-Karten auf normalem PC — nicht
APU-optimiert, nicht absurd.

| Ort | Rolle | Simulation (additiv) |
|---|---|---|
| prom_9 Yuzhniy Station | Loner-Basis + Freedom (bestehend) | Stationsbasis-Paket |
| prom_11 Wagon Camp | Konfliktpunkt wie Garbage-Hangar | Bandit- + Loner-Squad advanced |
| prom_12 Gas Station | Merc-Basis | Merc-Squad advanced + novice |
| prom_13 Radar Camp | umkämpfter Osten | Loner- + Bandit-Squad novice |
| prom_14 Radar Station | umkämpfter Osten | Bandit advanced + Merc novice |
| prom_1–8/10/15 | Mutanten-Lairs/Anomalien (New Levels) | unverändert, Respawn bleibt |

Roaming: `killer = 1` in den Simulation-Props von
prom_11/12/13/14 (DLTX-Modify), damit Mercs zwischen den Basen
wandern; Loner/Banditen/Freedom/Duty-Verfügbarkeit kommt aus den
New-Levels-Props. Respawn über Simulations-Squads, Story-NPCs
respawnen nicht — keine Basis wird allein durch Simulation
dauerhaft ausgelöscht. Redemption-Smarts werden nicht angefasst.

## Export / Verifikation

Export-Gate grün: Definition (GVID-Range 5345–5559,
Hazard-Abstände, Distanz zur Station), Kollisions-Check,
Quest-/Dialog-Graph, Smart-Terrain-Design, Referenz-Gate
(88 Referenzen, 56 eigene + 32 externe, 0 unaufgelöst).
18 Dateien, MO2-Zip deterministisch, keine Spieldaten im Paket.

## Grenzen (ehrlich)

- Nicht in der Engine getestet: DLTX-Merge, beh-Langroute
  (~300 m), Fraktions-Relationen, Balancing, Roaming-Verhalten.
  Playtest an Nils' PC ab 25.12. ist der nächste Schritt.
- Kein all.spawn-Schreiben, kein neues Smart-Terrain-Entity;
  prom_12 max_population bleibt 1 (Simulation-Squads zählen
  engine-seitig dagegen — im Playtest beobachten).
- Eskort-Quest bewusst nicht gebaut (kein verifiziertes Muster),
  Recon/Verteidigung/Bounty decken die Hooks ab.

DLTX-Override-Regeln (prom_11–14 plain in simulation.ltx, aber
`![...]` in den Props; Playtest-Crash prom_9 am 21.12.2026):
`docs/dltx-override-rules.md`.

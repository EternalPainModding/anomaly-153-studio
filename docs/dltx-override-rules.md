# DLTX override rules — root cause of the prom_9 playtest crash

Playtest 2026-12-21 (Nils, MO2 + Zona/New Levels): the game
crashed hard on load with

```
Duplicate section 'prom_9' wasn't marked as override in simulation.ltx
```

## Root cause

`mod_simulation_prom_station.ltx` (station base) contained a
plain section header:

```ini
[prom_9]
stalker_sim_squad_novice = 1
```

But `prom_9` already exists in the merged `simulation.ltx`:
New Levels 0.53 defines it in
`gamedata/configs/misc/mod_simulation_newlevels.ltx`
(`[prom_9] freedom_sim_squad_advanced = 1`). A DLTX patch file
(`mod_<base>_<slug>.ltx`) that re-declares an existing section
without the override marker is a hard engine error, not a merge.

The generator (`backend/promzone_base_service.py`,
`_render_simulation_patch`) emitted the plain header. The merc
generator had the same latent bug pattern: it rendered every
ecosystem smart plain, which only happened to be correct because
`prom_11`..`prom_14` do not exist in `simulation.ltx` yet.

## The rules

For every section a generated DLTX patch file touches, decide
against the **merged base config** (base game + every addon the
package targets, here New Levels 0.53):

| Situation | Header | Example |
|---|---|---|
| Section already exists in base config, patch modifies/adds keys | `![section]` (mandatory) | `![prom_9]`, `![dialogs]`, `![profiles]` |
| Section is genuinely new | `[section]` plain | `[prom_11]`..`[prom_14]` in `mod_simulation_prom_merc.ltx`, own NPC/task sections |
| List-valued key appended in an override section | `>key = value` | `>files = dialogs_prom_station` |

Failure modes, both directions:

- Plain duplicate of an existing section → engine aborts:
  "Duplicate section 'X' wasn't marked as override".
- `![section]` for a section that does not exist in the base
  config → override of nothing; do not emit it. New sections
  stay plain.

Trap: existence is **per target file**, not per smart terrain.
`prom_11`..`prom_14` are new in `simulation.ltx` (plain in
`mod_simulation_prom_merc.ltx`) but already exist in
`simulation_objects_props.ltx` via New Levels'
`mod_simulation_objects_props_newlevels.ltx` (`prom_1`..`prom_15`),
so the props patch must use `![prom_11]` etc. Checking only one
of the two files gives the wrong answer for the other.

Verified base sections (New Levels 0.53):

- `simulation.ltx` (via `mod_simulation_newlevels.ltx`):
  `prom_9`, `grim_2`, `posug_1/2/10/13/14/16/17/22/23/28/32/35/36/37`,
  `collaider_1/2/3/5/6`.
- `simulation_objects_props.ltx`: `prom_1`..`prom_15` (and the
  other New Levels smarts).

## How the generator prevents it now

- Station base: `_render_simulation_patch` emits `![prom_9]`
  with a comment explaining why the `!` is mandatory.
- Merc base: `EXISTING_SIMULATION_SECTIONS` in
  `backend/promzone_merc_service.py` lists the base
  `simulation.ltx` sections above; `_render_simulation_patch`
  prefixes `!` exactly for those and leaves new sections plain,
  so adding an existing smart to `ECOSYSTEM_SIMULATION` later
  cannot reintroduce the crash. The props patch already used
  `![...]` and stays that way.
- Regression test: `tests/test_dltx_simulation_override.py`
  renders both simulation patches and the props patch and
  asserts the prefix rule against the verified base section
  lists (existing → `!`, new → plain), in both directions.

## Checklist for future generated DLTX patches

1. Identify the target base file (`simulation.ltx`,
   `simulation_objects_props.ltx`, `system.ltx`, …).
2. List its sections after all targeted addons merge — from the
   actual addon files, not from memory.
3. Existing section → `![section]`; new section → `[section]`;
   list appends inside overrides → `>key`.
4. Add/extend a prefix-rule test with the base section list
   before shipping the package. A package that was never run in
   the engine is unproven — say so in its docs.

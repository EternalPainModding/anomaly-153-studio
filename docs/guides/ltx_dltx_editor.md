# LTX & DLTX Editor — Anomaly Studio (English)

This guide describes the existing LTX Config Editor (Tab 4 in the six-tab shell) and the DLTX override rules enforced by Anomaly Studio. It describes existing behavior only — nothing here is a planned or promised feature.

## 1. LTX Config Editor (Tab 4)

Open Tab 4 **LTX Config Editor** in the studio shell (`http://127.0.0.1:8780`).

Existing UI behavior:
- **LTX Configs** — searchable list of mounted LTX configs (filter by name, e.g. `w_ak74`, `m_stalker`).
- **Project Overrides** — list of your project's LTX overrides, with a **Refresh** button to reload the override list.
- **Editor** — shows the current LTX path (for example `weapons/w_ak74.ltx`), a code editor for the file contents, and a **Save LTX File** button.
- **Validation panel** — shown before save. It blocks save on plain-duplicate-section conflicts (engine abort risk) and flags **override-of-nothing** warnings. Warnings never block save on their own; only real conflicts do.
- **Diff panel** — shows a diff of the override against its pre-edit snapshot (or the mounted original for a new override) when opened.
- **Dirty-state guard** — while the editor differs from the last loaded/saved content, the header shows an **Unsaved changes** badge and marks the path with `*`. Opening another LTX file asks whether to discard the changes; **Keep editing** keeps the buffer and the dirty state. Override delete/undo-restore flows skip this prompt because they already asked for confirmation. The save button shows **Saving...** and is disabled while a save request is in flight.

## 2. DLTX override rules

When Studio generates or edits a DLTX patch file (`mod_<base>_<slug>.ltx`), every section header it touches is decided against the **merged base config** (base game + every addon the package targets — for example New Levels 0.53). Existence is checked **per target file**, not per smart terrain.

| Situation | Header | Example |
|-----------|--------|---------|
| Section already exists in the base config; the patch modifies or adds keys | `![section]` (mandatory) | `![prom_9]`, `![dialogs]`, `![profiles]` |
| Section is genuinely new (does not exist in the base config) | `[section]` plain | `[prom_11]`..`[prom_14]` |
| List-valued key appended inside an override section | `>key = value` | `>files = dialogs_prom_station` |

Failure modes, both directions:
- Plain duplicate of an existing section → engine aborts: `Duplicate section 'X' wasn't marked as override`.
- `![section]` for a section that does not exist in the base config → override of nothing; do not emit it. New sections stay plain.

**Verified base sections (New Levels 0.53):**
- `simulation.ltx` (via `mod_simulation_newlevels.ltx`): `prom_9`, `grim_2`, `posug_1/2/10/13/14/16/17/22/23/28/32/35/36/37`, `collaider_1/2/3/5/6`.
- `simulation_objects_props.ltx`: `prom_1`..`prom_15` (and the other New Levels smarts).

Trap: `prom_11`..`prom_14` are new in `simulation.ltx` (plain header) but already exist in `simulation_objects_props.ltx` via New Levels' `mod_simulation_objects_props_newlevels.ltx` (`prom_1`..`prom_15`), so the props patch must use `![prom_11]` etc. Checking only one of the two files gives the wrong answer for the other.

## 3. Reference Index and export wiring

On LTX save, delete, or restore, `config_index_service.clear_cache()` invalidates the shared Reference Index so the index stays consistent with the edited configs. LTX overrides are bundled into the `.db0` archive by the export pipeline (see `pre_flight_and_export.md`), so a saved override ships with the mod.

## 4. Step-by-step: edit a config and ship a project override

1. **Open Tab 4 — LTX Config Editor.** The left sidebar lists mounted LTX configs (search `w_ak74`, `m_stalker`, etc.) and the project's overrides. Click **Refresh** next to Project Overrides to reload after an external change.
2. **Open a config.** Click a config in **LTX Configs** (or search it). The header shows the relative path (for example `weapons/w_ak74.ltx`) and the editor is filled with the mounted content. Mounted base data is read-only; a save creates a project override instead of modifying the `.db0`.
3. **Edit the content.** Change the keys/sections you need in the code editor. For a new or changed section, follow the DLTX rules in section 2: existing sections get `![section]`, genuinely new sections stay `[section]`, and list appends use `>key = value`. Existence is checked per target file, not per smart terrain.
4. **Review validation before saving.** The validation panel shows the current result and is refreshed on the save attempt. It blocks the save on plain-duplicate-section conflicts (engine abort risk) and flags **override-of-nothing** warnings for `![section]` on a section absent from the base. Warnings alone never block; real conflicts do. If validation cannot run, the save is blocked honestly.
5. **Save.** Click **Save LTX File**. The editor writes the project override and reports the save/export path and byte count. The shared Reference Index cache is cleared so indexes stay consistent. The override appears in **Project Overrides**, and the status line says it exports as `gamedata/configs/<rel>`.
6. **Compare and manage.** Open the diff panel to see the override against its pre-edit snapshot (or the mounted original for a new override). Use the override list to delete an override (undo available) or restore a previous version. Saved overrides are bundled into the `.db0` by the export pipeline (see `pre_flight_and_export.md`).
7. **Verify in the export.** After the next export, confirm the override is present in the produced `.db0`/`.zip` and that the game loads it without a duplicate-section abort. The `prom_11`..`prom_14` trap (new in `simulation.ltx` but existing in `simulation_objects_props.ltx`) is the classic failure mode; check the target file before emitting headers.

## 5. What is NOT in this build

- There is no live two-way sync between the 3D Map tab and LTX section contents beyond what the existing override list exposes.
- Only vanilla/base S.T.A.L.K.E.R. Anomaly 1.5.3 is supported. Do not point the studio at Zona or non-vanilla packs.

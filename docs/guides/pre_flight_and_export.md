# Pre-Flight Check & Export — Anomaly Studio (English)

This guide describes the existing pre-flight validation and `.db0` / MO2 `.zip` export behavior in Anomaly Studio (Tab 5, **.db0 Export & Spawn Check**). It describes existing behavior only — nothing here is a planned or promised feature.

## 1. Unified Pre-Flight Check

Run it from Tab 5 with **Run Unified Pre-Flight Check** (or the backend route `POST /api/preflight`).

The pre-flight runs the full export validation gate **as a dry run**:
- Against a temporary staging tree — it writes nothing to your project tree and packs no archive.
- Across five domains: **Quests** (quest-graph validation gate), **Spawns** (spawn / load check against the indexed Anomaly install), **Bundle** (spawn overrides + quest items + LTX/DLTX overrides), **Assets** (reference / typechecker validation: gvid, dialog, lua, string_table, ogf_visual), and staging integrity.

It returns a result shaped like:

```json
{
  "ok": true,
  "checks": [
    { "domain": "quests", "ok": true, "error_count": 0, "warn_count": 0, "errors": [], "warnings": [] },
    { "domain": "spawns", "ok": true, "error_count": 0, "warn_count": 0, "errors": [], "warnings": [] },
    { "domain": "bundle", "ok": true, ... },
    { "domain": "assets", "ok": true, ... }
  ],
  "summary": { "error_count": 0, "warn_count": 0, "checks_run": 4, "checks_passed": 4 },
  "errors": [],
  "warnings": []
}
```

Key behavior:
- A domain reports `ok: false` when it has errors; the overall `ok` is false if any error exists anywhere.
- **Healthy `PASS` spawn checks are never counted as warnings or errors.** Only `FAIL` becomes an error and `WARN` becomes a warning.
- Non-active project: if you request a project that is not the active one, Studio requires `projects/<project>/project.anomaly` to exist (otherwise it returns an honest `PROJECT_NOT_FOUND` error → HTTP 400) and reads *that* project's autosave state (`autosave/state_latest.json`) for `quest_edits` and `active_level`. It never reads the active project's in-memory quest edits, so there is no cross-project data leak. A corrupt autosave state returns `CORRUPT_AUTOSAVE_STATE`.
- The staging tree is always cleaned up after the check.

## 2. Build & Verify `.db0` Archive

From Tab 5, fill in:
- **Mod Package Name**
- **Output `.db0` Archive Name** (for example `zzz_anomaly_studio_custom_mod.db0`)
- **Deployment Target**: Studio `exports/` folder only / deploy directly to Anomaly `/mods/` / deploy directly to MO2 `/mods/<ModName>/db/` / both
- **MO2 Archive Version** and **Author** (written into `meta.ini` / readme)

Then click **Build & Verify .db0 Archive Now**.

Existing behavior:
- The build runs the pre-flight gate first and refuses to pack an unverified `.db0`. A failed gate returns HTTP 400 and writes no archive.
- A blocked export leaves existing `gamedata`, manifest, and any previous `.db0` byte-identical and produces no new archive; staging directories are always removed.
- On `mod_name` change, stale generated task LTX files are removed.
- `mod_name` is length-bound and sanitized; archive traversal is neutralized.
- Deploy targets are validated against the configured Anomaly/MO2 paths; a mismatch or a system directory is rejected (`MO2_PATH_MISMATCH` / `WRITE_TARGET_REJECTED`).

## 3. MO2-ready `.zip` (Pre-flight gated)

Click **Build MO2-ready .zip (Pre-flight gated)**.

Existing behavior:
- `buildMo2Zip()` runs `/api/preflight` first.
- Only if pre-flight passes does it POST to `/api/quests/export_mod` (`build_moddb_addon_zip`) and trigger a browser download of the produced archive.
- The produced `.zip` contains `meta.ini` and `README_ModDB.txt`, built in a temp directory (never the real `exports/` folder in tests).
- Failed pre-flight, `!res.ok`, and network failures are handled without crashing; no `ReferenceError` is thrown.

## 4. Run Pre-Flight Spawn & Load Check

The standalone **Run Pre-Flight Spawn & Load Check** button runs just the spawn/load check domain against the active level (default `l01_escape`), without the full quest/bundle/assets gate. Use it for a fast spawn-oriented sanity check before the full unified pre-flight.

## 5. What is NOT in this build

- Studio does not launch or modify the S.T.A.L.K.E.R. game engine itself. There is no Play Here / Play in Engine button in the Studio UI (removed in PR #14); engine launching is not a Studio tab feature.
- Only vanilla/base S.T.A.L.K.E.R. Anomaly 1.5.3 is supported. Do not point the studio at Zona or non-vanilla packs.
- There is no cloud or multi-user export; exports are local to your machine.

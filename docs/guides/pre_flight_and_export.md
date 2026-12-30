# Pre-Flight Check & Export — Anomaly Studio (English)

This guide describes the existing pre-flight validation and `.db0` / MO2 `.zip` export behavior in Anomaly Studio (Tab 5, **.db0 Export & Spawn Check**). It describes existing behavior only — nothing here is a planned or promised feature.

## 1. Unified Pre-Flight Check

Run it from Tab 5 with **Run Unified Pre-Flight Check** (or the backend route `POST /api/preflight`).

The pre-flight runs the full export validation gate **as a dry run**:
- Against a temporary staging tree — it writes nothing to your project tree and packs no archive.
- Across four domains: **Quests** (quest-graph validation gate), **Spawns** (spawn / load check against the indexed Anomaly install), **Bundle** (spawn overrides + quest items + LTX/DLTX overrides, including staging integrity), and **Assets** (reference / typechecker validation: gvid, dialog, lua, string_table, ogf_visual).

If staging fails, the error is reported in the **Bundle** and **Assets** domains; there is no separate fifth check.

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
- **Mod package name**
- **Output .db0 archive name** (for example `zzz_anomaly_studio_custom_mod.db0`)
- **Deployment target (.db0)**: Studio `exports/` folder only / Deploy directly to Anomaly 1.5.3 `/mods/` / Deploy directly to Mod Organizer 2 (MO2) `/mods/<ModName>/db/` / Deploy to both Anomaly `/mods/` and MO2
- **MO2 archive version** and **Author (meta.ini)** (written into `meta.ini` / readme)

Then click **Build & verify .db0**.

Existing behavior:
- The build runs the pre-flight gate first and refuses to pack an unverified `.db0`. A failed gate returns HTTP 400 and writes no archive.
- A blocked export leaves existing `gamedata`, manifest, and any previous `.db0` byte-identical and produces no new archive; staging directories are always removed.
- On `mod_name` change, stale generated task LTX files are removed.
- `mod_name` is length-bound and sanitized; archive traversal is neutralized.
- Deploy targets are validated before anything is written: an unknown target
  mode returns `INVALID_DEPLOY_TARGET`, a missing Anomaly `/mods/` or MO2
  `/mods/` directory returns `DEPLOY_TARGET_INVALID`, and a failure during
  the deploy copy returns `DEPLOY_COPY_FAILED` (the archive may still exist,
  but `ok` is false and `deploy_failures` is populated). `MO2_PATH_MISMATCH`
  and `WRITE_TARGET_REJECTED` are used by other services (play-in-engine
  and settings), not by this Tab 5 deploy path.

## 3. MO2-ready `.zip` (Pre-flight gated)

Click **Build MO2-ready .zip (pre-flight gated)**.

Existing behavior:
- `buildMo2Zip()` runs `/api/preflight` first.
- Only if pre-flight passes does it POST to `/api/quests/export_mod` (`build_moddb_addon_zip`) and trigger a browser download of the produced archive.
- The produced `.zip` contains `meta.ini` and `README_ModDB.txt`, built in a temp directory (never the real `exports/` folder in tests).
- Failed pre-flight, `!res.ok`, and network failures are handled without crashing; no `ReferenceError` is thrown. Every terminal state rewrites the log and summary (`BUILD OK`, `BLOCKED`, `PARTIAL`, or `ERROR`), and empty or whitespace-only mod/archive names abort with `BLOCKED` before any fetch (MO2 checks the mod name before pre-flight).

## 4. Run Pre-Flight Spawn & Load Check

The standalone **Spawn & Load Check** button runs just the spawn/load check domain against the active level (default `l01_escape`), without the full quest/bundle/assets gate. Use it for a fast spawn-oriented sanity check before the full unified pre-flight.

## 5. End-to-end export walkthrough (recommended order)

1. **Choose the project and level.** Tab 5 validates the active project by default. To ship a different project, switch to it in the Project Workspace Manager (see `getting_started.md` §3.2); otherwise pass `project` explicitly to `POST /api/preflight`. The level defaults to `l01_escape` or the project's `active_level`.
2. **Fill the pack form.** In the right pane, set **Mod package name**, **Output .db0 archive name**, **Deployment target (.db0)**, **MO2 archive version** and **Author (meta.ini)**. Use a safe archive name; the build sanitizes it and neutralizes archive traversal.
3. **Fast spawn check (optional).** Click **Spawn & Load Check** for a quick spawn/load result on the active level without the full quest/bundle/assets gate. Use it as a sanity check, not as a replacement for the unified gate.
4. **Run the unified pre-flight.** Click **Run Unified Pre-Flight Check**. Expand the per-domain checks and the summary. Resolve every error; warnings are advisory but review them. The dry run writes nothing to your project tree and packs no archive.
5. **Build and verify the .db0.** With a green pre-flight, click **Build & verify .db0**. The backend runs the gate again and refuses to pack on failure (HTTP 400, no archive). On success the log shows the verified TOC and the output path. If a previous archive exists, a blocked export leaves it byte-identical and produces no new archive.
6. **Build the MO2-ready .zip.** Click **Build MO2-ready .zip (pre-flight gated)**. It runs `/api/preflight` first, then POSTs to `/api/quests/export_mod` (`build_moddb_addon_zip`) and triggers a browser download of the produced `.zip`. The zip contains `meta.ini` and `README_ModDB.txt`, built in a temp directory. Failed pre-flight, `!res.ok` and network failures are handled without crashing.
7. **Deploy.** Choose the deployment target when building the `.db0`
   (`exports/` only, Anomaly `/mods/`, MO2 `/mods/<ModName>/db/`, or both),
   or install the MO2-ready `.zip` through MO2. Deploy targets are validated
   before anything is written: an unknown target mode returns
   `INVALID_DEPLOY_TARGET`, a missing Anomaly/MO2 `mods` directory returns
   `DEPLOY_TARGET_INVALID`, and a copy failure returns
   `DEPLOY_COPY_FAILED`.
8. **Verify the result.** Re-open the target install/mod folder, confirm the archive/TOC and that the mod loads in a clean test profile, and check the build log for warnings. For a repeatable UI check, use the screenshot harness or the m51 matrix (see `screenshot_test_harness.md`).

### Troubleshooting

| Symptom | Meaning / fix |
|---------|---------------|
| `PROJECT_NOT_FOUND` (HTTP 400) | The requested project is not active and has no `projects/<project>/project.anomaly`. Switch to/create it or pass the active project. |
| `CORRUPT_AUTOSAVE_STATE` | The other project's autosave JSON is invalid. Restore/repair it before pre-flighting; the studio does not silently use the active project's state. |
| `INVALID_DEPLOY_TARGET` / `DEPLOY_TARGET_INVALID` | The requested deploy target mode is unknown, or the configured Anomaly `/mods/` or MO2 `/mods/` directory does not exist. Fix Paths & Settings or choose `exports/` only. |
| `DEPLOY_COPY_FAILED` | The archive was packed and committed, but copying it to the Anomaly/MO2 deploy location failed. Check the target permissions/path; `ok` is false and `deploy_failures` lists the failure. The archive may still exist in `exports/`. |
| HTTP 400 on build with no archive | The pre-flight gate failed. Read the per-domain errors in the log, fix them and rebuild. |

## 6. What is NOT in this build

- Studio does not launch or modify the S.T.A.L.K.E.R. game engine itself. There is no Play Here / Play in Engine button in the Studio UI (removed in PR #14); engine launching is not a Studio tab feature.
- Only vanilla/base S.T.A.L.K.E.R. Anomaly 1.5.3 is supported. Do not point the studio at Zona or non-vanilla packs.
- There is no cloud or multi-user export; exports are local to your machine.

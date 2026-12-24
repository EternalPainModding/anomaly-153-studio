# Anomaly Studio — Overnight Pack Findings (nemo-docs-side)

**Branch:** `nemo-docs-side` (NOT `cleanroom`).  
**Source of changes:** open changes copied from the cleanroom working tree into this side checkout.  
**Round scope:** Pack 1 only — "Check the copied open changes before changing them." No code was rewritten just to rewrite it. No milestones marked done, no push, no cleanroom edit.

## Pack 1 — Check the copied open changes (verified, no changes required)

All four code checks were inspected against the copied working tree. Each is already correct; nothing was changed.

### 1. `frontend/index.html` must not load `ltx_editor_tab.js` a second time
- **Finding: already correct — no duplicate load.**
- `frontend/index.html` contains **zero** references to `ltx_editor_tab.js` (no `<script>` tag, no module import).
- `frontend/index.html:425` loads `/modules/index_app.js?v=m23_slice_30`.
- `frontend/modules/index_app.js:8` contains exactly one import: `import "./ltx_editor_tab.js";`.
- Result: `ltx_editor_tab.js` is loaded exactly once (via `index_app.js`). No duplicate script tag to remove.

### 2. Keep `window.validateLtx = validateLtx;` in `frontend/modules/ltx_editor_tab.js`
- **Finding: already correct — line present.**
- `frontend/modules/ltx_editor_tab.js:479`: `window.validateLtx = validateLtx;` (inside the `if (typeof window !== "undefined")` block).
- Retained as copied; not removed or altered.

### 3. `tests/m51_responsive_matrix.mjs` — honest `/api/preflight` 400 console line suppression rule
- **Finding: already correct — matches the required rule exactly.**
- `page.on('console')` handler ignores an error line **only** when the text includes `Failed to load resource` AND `status of 400` AND the console-message URL includes `/api/preflight` (message names `/api/preflight`). Those go to `ignoredPreflightConsole`.
- `page.on('response')` counts only `status === 400 && res.url().includes('/api/preflight')` into `preflight400Responses` (matching response is status 400) and excludes them from `httpErrors`.
- After the pre-flight workflow, the pack reads `packResultLog` (`preflightLogShowsOutcome`) and restores the ignored console lines to `consoleErrors` **unless** `preflight400Responses > 0 && preflightLogShowsOutcome` (the pre-flight result log shows the validation outcome).
- Therefore every other 400 (not `/api/preflight`) still fails via `httpErrors`, and every other console error still fails via `consoleErrors`. No swallowing of unrelated failures.

### 4. `tests/test_audit_frontend.py` — `_run_esm_import` uses `(ROOT / module).as_uri()`
- **Finding: already correct.**
- `tests/test_audit_frontend.py` `_run_esm_import` emits `await import('{(ROOT / module).as_uri()}');` — the Windows file-URL fix (raw drive-letter paths fail Node ESM import on Windows; `as_uri()` produces a `file:///` URL).

## Syntax verification (all green)

- `node --check frontend/modules/ltx_editor_tab.js` → OK
- `node --check tests/m51_responsive_matrix.mjs` → OK
- `python3 -m py_compile tests/test_audit_frontend.py` → OK

## What was changed

Nothing. All four Pack 1 items were already implemented correctly in the copied open changes; this round only verified them and recorded the findings. Per the overnight pack rule ("Do not rewrite working parts just to rewrite them"), no source was touched.

## Pack 2 — Run the unit tests and fix only real failures in the copied files

### `python3 -m unittest discover -s tests` (full suite)
- Result: **1468 ran, OK (skipped=1), 0 failed.** (Full output written to `/tmp/opencode/pack2_full_tests.log`; read in full — not tail.)
- No real failures found in any copied file. No test weakened or skipped.

### `tests.test_audit_frontend.TestLevelLoadRace` / `test_level_load_imports_resolve_to_real_exports`
- This is the Windows file-URL test referenced by Pack 2 (`tests/test_audit_frontend.py:95`).
- Running `python3 -m unittest tests.test_audit_frontend.TestLevelLoadRace` from the repo root raises `ModuleNotFoundError: No module named 'pro_tabs_sources'` because `tests/pro_tabs_sources.py` is not on `sys.path` from that working directory — an **invocation-path artifact, not a real test failure**.
- Running correctly with `tests/` on `sys.path` (`cd tests && python3 -m unittest test_audit_frontend.TestLevelLoadRace`): **7 tests, OK** (includes `test_level_load_imports_resolve_to_real_exports`, which asserts the `import ... from "./map_viewport_state.js"` / `"./map_viewport_view.js"` blocks resolve to real exports via a real Node ESM `import()` under a fake window).
- The full `discover -s tests` run already covers this (start dir `tests` puts `tests/` on `sys.path`) — result above is green.

## Pack 3 — Run the full responsive matrix once and read the whole log

- **Command:** `node tests/m51_responsive_matrix.mjs`, started in the background, full output written to `/tmp/opencode/pack3_responsive_matrix.log`.
- **Wait:** waited until the Node process exited naturally (~14 min total). A command timeout was **not** treated as a hang at 3440x1440 or above 1440p — headless Chromium rendered 4K and 32:9 fine.
- **Read:** the whole log was read with `cat` (217 lines), not `tail`. Every resolution entry was checked.
- **Result:** `"ok": true`, `"failures": 0` across all 7 resolutions:
  - `1280x720 (720p)` ok, `1920x1080 (1080p)` ok, `2560x1440 (1440p)` ok, `3840x2160 (4K)` ok, `2560x1080 (21:9)` ok, `3440x1440 (21:9)` ok, `5120x1440 (32:9)` ok.
  - `webglSupported: true` on every resolution; `horizontalOverflow: false` on every resolution; `errors: []` on every resolution (zero page/console/HTTP errors).
  - LTX editor workflow at every resolution: loaded `alife.ltx` (1383 chars), non-empty editor content, `validation.ok === true`, `conflicts` array present (length 0).
- **Fixes needed:** none. The matrix passed as copied. Per Pack 3, no pre-flight or backend behavior was changed to hide an honest `/api/preflight` 400; no fix was required because there were no failures.
- **Evidence:** `/tmp/opencode/pack3_responsive_matrix.log` (full JSON report); screenshots in `/tmp/studio-browser-check/m51/m51_*_<res>.png` (not opened — vision deferred per the inbox rule).

## Still open for M5.1 (per Pack 12/Pack 14 of the overnight pack, to be recorded in later rounds)

- M5.1 responsive matrix: **done** (Pack 3, green, logged above).
- Windows CI gate (M4.2) and release-builder consistency (M4.3) remain unverifiable on this Linux machine and are left as `[~]`, not `[x]`.
- No milestone is marked done; M5.2/M5.3/M5.4/v0.3 are not started.

# Anomaly Studio — Overnight Pack Findings (nemo-docs-side)

**Branch:** `nemo-docs-side` (NOT `cleanroom`).  
**Scope this round:** Pack 4 — prepare tomorrow's cleanroom review report.  
**Rules honored:** do not merge or push to `cleanroom`, `main`, or `experimental`; do not mark roadmap milestones done; do not start M5.2, M5.3, M5.4, or M6; do not open PNG/JPG files.

---

## What was already correct (Packs 1–3, verified)

- **`frontend/index.html` does not load `ltx_editor_tab.js` twice.** `index.html` has zero direct `<script>`/`import` references to `ltx_editor_tab.js`. `frontend/modules/index_app.js:8` imports `./ltx_editor_tab.js` exactly once. `node --check frontend/modules/ltx_editor_tab.js` → OK.
- **`window.validateLtx = validateLtx;` retained.** `frontend/modules/ltx_editor_tab.js:479` keeps it inside the `if (typeof window !== "undefined")` block; not removed or altered.
- **Honest `/api/preflight` 400 suppression rule.** `tests/m51_responsive_matrix.mjs` ignores a console line only when it is `Failed to load resource` AND `status of 400` AND the message URL includes `/api/preflight`; the response handler counts only status-400 `/api/preflight`. Every other 400 and every other console error still fails. `node --check tests/m51_responsive_matrix.mjs` → OK.
- **Windows file-URL fix in ESM import.** `tests/test_audit_frontend.py` `_run_esm_import` emits `await import('{(ROOT / module).as_uri()}');` so Node ESM gets a `file:///` URL instead of a raw drive-letter path. `python3 -m py_compile tests/test_audit_frontend.py` → OK.

## What I changed on this side branch

Nothing in product code. Packs 1–3 verified the copied open changes are already correct; per "do not rewrite working parts just to rewrite them," no frontend/backend/test/cli source file was touched on `nemo-docs-side`. This round (Pack 4) only rewrites/consolidates this report (`docs/OVERNIGHT_PREP.md`) into the short English review format requested for Pack 4.

## Test results

- **`python3 -m unittest discover -s tests` → 1468 ran, OK (skipped=1), 0 failed.** Full output read with `cat` (`/tmp/opencode/pack2_full_tests.log`), not tail. No real failures in any copied file; no test weakened or skipped.
- **`node tests/m51_responsive_matrix.mjs` → `"ok": true`, `"failures": 0` across all 7 resolutions:**
  - `1280x720 (720p)`, `1920x1080 (1080p)`, `2560x1440 (1440p)`, `3840x2160 (4K)`, `2560x1080 (21:9)`, `3440x1440 (21:9)`, `5120x1440 (32:9)` — all `ok: true`, `webglSupported: true`, `horizontalOverflow: false`, `errors: []`.
  - Full log read with `cat` (`/tmp/opencode/pack3_matrix.log`, 217 lines), not tail.
  - LTX editor workflow green at every resolution: loaded `alife.ltx` (1383 chars), non-empty editor content, `validation.ok === true`, `conflicts` array present (length 0).
  - Screenshots in `/tmp/studio-browser-check/m51/` not opened — vision deferred per the inbox rule.

## Windows CI point

Raw Windows paths (drive-letter paths such as `D:\...`) fail Node ESM `import()` on Windows (`ERR_UNSUPPORTED_ESM_URL_SCHEME: Received protocol 'd:'`). Linux accepts them, Windows rejects them. The intended fix is `Path.as_uri()`, which produces a `file:///` URL that Node ESM accepts on every platform. Applied in `tests/test_audit_frontend.py` `_run_esm_import` (`await import('{(ROOT / module).as_uri()}')`).

## What is still open for M5.1

- The responsive-matrix slice of M5.1 is done and green (above).
- Remaining M5.1 workflow-interaction slices are NOT done: gizmo drag, undo/redo, `G`/`N` shortcuts, quest/dialog editor, LTX/DLTX editor, pre-flight validation, and export exercised per resolution, plus screenshot overlap/clipping inspection.
- Screenshot visual inspection is deferred until after Friday 25 December 2026 13:17 (done by Grok); no PNG was opened here.
- Windows CI gate (M4.2) and release-builder consistency (M4.3) cannot be verified on this Linux machine and remain `[~]`, not `[x]`.

## Milestone status

No roadmap milestone (`M4.2`, `M4.3`, `M5.1`, `M5.2`, `M5.3`, `M5.4`, M6) is marked `[x]`. M5.2/M5.3/M5.4/v0.3 are not started. This side-branch result is left for tomorrow's cleanroom review; nothing is merged or pushed.

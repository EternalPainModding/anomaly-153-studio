# Anomaly 1.5.3 Studio — agent guardrails

This repository is **S.T.A.L.K.E.R. Anomaly 1.5.3 Studio** (vanilla toolchain only). Follow these rules on every change.

## Truth sources (read before you edit)

1. Branch **`experimental`** — implementation baseline (not `main` for feature work).
2. **`FEATURE_ROADMAP.md`** — milestone scope and acceptance.
3. **`docs/REVIEW_INBOX.md`** — review findings and verified fixes.

## Product constraints

- **Vanilla Anomaly 1.5.3 only.** Do not depend on Zona or non-vanilla packs.
- **Never modify:** `projects/`, `exports/`, `addons_input/`, `.studio_cache/`.
- **English-only Studio surface:** UI labels, logs, toasts, comments in code you add, and agent-written docs. Game data may keep `msg_ru` / German fields where they are **game data** (label them as such).

## “Done” means live, not just green tests

- `window.studioStore` must exist in the browser after bootstrap (`getState` callable).
- Prefer a real browser / headless check for regressions that Node fakes miss (load order, tab races, console panel).
- Node module tests must **await** async checks; no `process.exit(0)` before promises settle.

## Frontend architecture

- **ES modules** under `frontend/modules/`. Respect load order: shared state (`store.js`) before `index_app.js` / `studio_bootstrap.js`.
- **Single implementation:** one module owns each feature; legacy `window.*` shims call the module, not duplicate logic.
- **Backend:** one Python entry path for APIs used in production; no “shadow” handlers.

## Verification checklist (every PR)

Run and report results:

```bash
node --check frontend/*.js frontend/modules/*.js
for f in tests/*_node_test.js; do
  case "$f" in *payload_decode_node_test.js) continue;; esac
  node "$f" || exit 1
done
python3 -m unittest discover -s tests
python3 cli/release_gate_check.py   # expect STAGE 1 PASS
```

If a browser is available: load the app, confirm `typeof window.studioStore === "object"`, `#studioConsoleBody` renders without errors, default tab is **quests** (~2s after load) unless `?tab=` is set.

## Tests

- **No fake-green async runners** — use `tests/node_test_harness.js` or an equivalent `_chain` that awaits each check.
- **No source-concatenation / regex-only** tests for behaviour that belongs in module or browser tests.
- Fix failures the harness reveals; do not weaken assertions to hide bugs.

## Pull requests

- Open PRs against **`experimental`** unless explicitly told otherwise.
- Keep diffs minimal and match existing style in the file you touch.
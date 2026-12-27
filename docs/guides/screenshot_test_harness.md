# Screenshot Test Harness (M5.1)

Deterministic, reusable PNG captures of the Studio UI across the M5.1 responsive matrix, with automated layout telemetry and optional baseline comparison.

## Requirements

- Python 3 (for `backend/server.py`)
- Node.js 18+
- `playwright-core` plus a Chromium build (same as the M5.1 responsive matrix). On Nils' machine this is provided by `studio-browser-check`; elsewhere install Chromium via Playwright and point to it with `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` if needed.

## Quick smoke (one viewport)

```bash
node tests/screenshot_harness.mjs --smoke
```

Or:

```bash
node tools/screenshot_harness.mjs --smoke
```

## Full M5.1 viewport matrix

```bash
node tests/screenshot_harness.mjs --viewports all --fail-on-overflow
```

Default output directory: `tmp/screenshot-harness/` (gitignored).

## Useful flags

| Flag | Purpose |
| --- | --- |
| `--viewports 1280x720,1920x1080` | Subset of resolutions (`WIDTHxHEIGHT[:label]`) |
| `--tabs LTX,Quest` | Only tabs whose label contains a filter substring |
| `--out-dir PATH` | Where to write `manifest.json`, `report.md`, and `screenshots/` |
| `--baseline-dir PATH` | Compare PNG dimensions and SHA-256 hashes to a baseline tree |
| `--fail-on-overflow` | Treat horizontal `scrollWidth > clientWidth` as a hard failure |
| `--json` | Print full `manifest.json` to stdout |

## Inspecting results

1. Open `tmp/screenshot-harness/report.md` for a viewport × tab table (pass / warn / fail, overflow and overlap counts, error counts, PNG paths).
2. Review PNGs under `tmp/screenshot-harness/screenshots/`.
3. Use `manifest.json` for CI or Grok vision passes (hashes, telemetry, baseline diff).

## CI / exit codes

- `0` — all captured viewports/tabs passed (or the manifest has `ok: true`).
- `1` — at least one failure: layout overflow with `--fail-on-overflow`, missing tab/workspace content, a browser/console error, or a harness error.
- `2` — invalid CLI arguments.

`--smoke` uses a single `1280x720` viewport; the full matrix uses `--viewports all`.

## Tests

```bash
node tests/screenshot_harness_node_test.mjs
python3 -m unittest tests.test_screenshot_harness -v
```

The Python suite runs the Node unit tests and, when Playwright/Chromium is available, a `--smoke` capture. Set `SCREENSHOT_HARNESS_SKIP_SMOKE=1` to skip the browser smoke in constrained environments.

## Relationship to `tests/m51_responsive_matrix.mjs`

- **m51** — full workflow E2E (gizmo, shortcuts, pre-flight, export) across all resolutions; gates CI behaviour today.
- **Screenshot harness** — focused on deterministic screenshots, layout integrity telemetry, manifests, and baseline diffs for visual review (M5.1 human/Grok sign-off). Does not replace m51.

M5.1 is marked `[x]` in `FEATURE_ROADMAP.md` after the full matrix + screenshot harness smoke + visual review (see `AUTOPILOT_PROGRESS.md`).
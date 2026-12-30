# Developer Guide — Anomaly Studio (English)

This guide documents the existing repository layout and the verified developer
workflow: how to run the studio from source, how to run the test suites, and
what the release gates expect. English (EN) only, vanilla S.T.A.L.K.E.R.
Anomaly 1.5.3 only.

## 1. Repository layout (existing)

| Path | Purpose |
|------|---------|
| `backend/server.py` | Single Python entry point; serves `frontend/` and the API on `http://127.0.0.1:8780`. Loopback-only, origin checks, per-start session token. |
| `backend/routes/` | Route groups (VFS/level, placement, quest/dialog, assets/OGF/DDS, LTX/DLTX, export/pre-flight, settings/projects, diagnostics) delegated live from `server.py`. |
| `backend/v010_core_service.py` | Backward-compatible facade; extracted slices live in focused modules (`console_log`, `autosave_service`, `placement_actions`, `spawn_check_service`, `export_service`, `quest_validation_service`, `debug_console_service`, ...) and are delegated live. |
| `frontend/index.html` | Single UI shell; classic entrypoints delegate to plain ES modules under `frontend/modules/` (shared store `store.js`, tab workspaces, panels). No build step, no npm. |
| `frontend/studio_index.css`, `frontend/vendor/` | Styles and vendored Three.js (offline UI, no CDN at runtime). |
| `tests/` | Python unit/integration tests (`python3 -m unittest discover -s tests`) and Node suites (`tests/*_node_test.js`) for the ES modules. |
| `cli/release_gate_check.py`, `cli/build_releases.py` | Static release gate and deterministic release builder; both share `cli/release_policy.py` as the single source for forbidden substrings. |
| `.github/workflows/` | `ci.yml` (Linux/Windows Python matrix) and `windows-release-verify.yml` (native Windows release verification, no GitHub Release/tag). |
| `launch_anomaly_studio.sh` (Linux), `launch_anomaly_studio.bat` (Windows) | Native desktop launchers; `AnomalyStudio` binary / `AnomalyStudio.exe` are build artifacts. |

## 2. Run the studio from source

Requires Python 3.10+; Pillow is needed for textures (without it the studio
starts, but levels may stay gray).

```bash
python3 -m venv ~/.venvs/anomaly-studio
~/.venvs/anomaly-studio/bin/pip install "Pillow>=10"
~/.venvs/anomaly-studio/bin/python backend/server.py
# then open http://127.0.0.1:8780
```

The web mode binds to `127.0.0.1` only and requires a per-start session token.
Do not expose the port to your network. `--port` / `ANOMALY_STUDIO_PORT` change
the port.

## 3. Test suites (verified commands)

```bash
python3 -m unittest discover -s tests          # Python suite; expect OK, 0 failed
node --check frontend/*.js frontend/modules/*.js
for f in tests/*_node_test.js; do
  case "$f" in *payload_decode_node_test.js) continue;; esac
  node "$f" || exit 1
done
python3 cli/release_gate_check.py              # expect [STAGE 1 PASS]
```

Node suites must await async checks; no `process.exit(0)` before promises
settle. The fixture-only `tests/payload_decode_node_test.js` is invoked by the
Python payload tests with its fixture directory instead of standalone (it needs
a fixture directory argument and has no defaults).

Frontend regressions that Node fakes miss (load order, tab races, console
panel) are checked in a real browser with the local `studio-browser-check`
helper when a browser/Chromium is available: 0 page/console/HTTP errors, all
six core tabs clickable, and a live non-zero WebGL canvas. The M5.1 responsive
matrix adds zero horizontal overflow, a per-resolution workflow pass (gizmo,
shortcuts, validation, pre-flight and the MO2 `.zip`) and screenshots. The
AGENTS.md browser checklist additionally confirms `window.studioStore` exists
with a callable `getState` and that the default tab is `quests` ~2s after
load unless `?tab=` is set.

Note: the legacy `studio-browser-check` helper uses a fixed 3 s click timeout
and can abort on SwiftShader render stalls after the World tab loads. The M5.1
matrix's `clickReal` helper retries with a stall-tolerant budget and is the
authoritative browser gate; such a helper timeout is an environment/timing
artifact, not a tab-wiring regression.

## 4. Release gates (existing)

- `python3 cli/release_gate_check.py` → **[STAGE 1 PASS]**: tracked files
  verified (no bundled game assets, no symlinks, no forbidden handles, no
  German umlauts, no emojis in frontend, credit verified).
- `python3 cli/build_releases.py --check` dry-run builds and verifies the
  release archive in a temporary directory without writing to `exports/`.
  On machines without the Windows toolchain the Windows runtime is skipped
  honestly and Linux is verified only.
- **GitHub policy:** do not push to any branch, create tags, or publish
  GitHub Releases without explicit approval. NEVER push to, merge into, or
  open automatic merges to `main`.

## 5. Contribution rules (existing)

- **English only** for all code, UI, comments, logs, and documentation.
- **Vanilla Anomaly 1.5.3 only.** Do not depend on Zona or non-vanilla packs.
- Never modify `projects/`, `exports/`, `addons_input/`, `.studio_cache/`.
- Strangler-Rewrite targets: keep battle-tested X-Ray binary parsers intact;
  replace monolithic glue with clean modular code (<400–500 lines per module)
  really wired into the live execution path (zero dead sidecar copies).
- One module owns each feature; legacy `window.*` shims call the module, not
  duplicate logic. Backend: one Python entry path for APIs used in production.
- Tests: no fake-green async runners; no source-concatenation/regex-only tests
  for behaviour that belongs in module or browser tests; fix failures the
  harness reveals instead of weakening assertions.
- Open PRs against `experimental` unless told otherwise; keep diffs minimal
  and match the style of the file you touch.

## 6. Documentation guide map and maintenance rules

The user How-Tos live in `docs/guides/`; `docs/guides/README.md` is the index
and the maintenance checklist. Rules for every guide:

- English only, with no German/Russian UI strings or umlauts in prose. Game-data
  filenames, keys and section names may stay as they are.
- Describe existing behavior only. Do not document planned v0.3/M6 features or
  promise workflows that are not implemented.
- Be step-by-step: numbered actions, exact control labels, expected result, and
  a "What is NOT in this build" section when the workflow has limits.
- Cross-link related guides instead of duplicating API/backend detail; keep the
  API table in the guide that owns the surface.
- Before committing, run the milestone check: between 8 and 12 Markdown
  files in `docs/guides/` and no German umlauts in that directory.
- Do not touch `projects/`, `exports/`, `addons_input/`, `.studio_cache/`; do
  not push, create tags or publish releases without explicit approval.

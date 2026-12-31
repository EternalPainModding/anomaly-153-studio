# Release Readiness — v0.2.0-alpha

**Status: NO-GO for tag/release.** Code, tests and release preparation are in place on `experimental`, but the release is not ready to be tagged or published. This page is the single honest status report for `v0.2.0-alpha`; it is not a sign-off. This milestone did **not** push, tag or create a GitHub Release.

| Field | Value |
|---|---|
| Release | `v0.2.0-alpha` — pre-release, not published |
| Branch | `experimental` |
| Base release commit | `042a116d260abdcc1e0f5ce04a87152d4ec70de4` — `fix(release): align remaining v0.2.0-alpha version strings`; this report is committed on top of it on `experimental` |
| Ahead of `origin/experimental` | 9 commits at the commit containing this report: 3 M1 test/CI commits (`b56dcf6`, `48f97d8`, `0dfdcf8`), 1 version-alignment commit (`042a116`), 4 release-document commits (`c57f800`, `2bc4b2f`, `b329b87`, `77fb074`) and this final documentation commit. All unpushed; pushed tip is `003ff1e2a7668baa017d65deb7c48a6e5f6ab8f6`. |
| Last full-state gate | exit 0, `FULL STATE SUITE GREEN` (re-run after the final edit; see section 4) |
| Date | 2026-12-31 |
| Scope of this milestone | Write this report, run `bash /media/Main/autopilot-jobs/verify_full_state.sh`, commit on `experimental`. No push, tag or release. |

## 1. Ready / verified

Each row is backed by the exact command or artifact shown.

### 1.1 Test and static checks

| Item | Proof | Result |
|---|---|---|
| Python suite | `python3 -m unittest discover -s tests` | `Ran 2265 tests` / `OK (skipped=4)` |
| Node syntax | `node --check frontend/*.js frontend/modules/*.js` | exit 0, no diagnostics |
| Node behavior | sweep of `tests/*_node_test.js` (excluding `payload_decode_node_test.js`, which needs a fixture directory and is exercised by `tests/test_paket_f_payload.py`, `test_paket_o_positions.py`, `test_paket_p_cform_varint_coldstart.py`, `test_paket_q_geom_batch_checkpoint.py`) | 76/76 files pass |
| Monolith guard | `python3 /media/Main/autopilot-jobs/monolith_guard.py` | `monolith guard OK: 355 files checked, biggest=1213 lines` |
| Static release gate | `python3 cli/release_gate_check.py` | `[STAGE 1 PASS] Static Gate: 799 tracked files verified (0 bundled game assets, 0 symlinks, 0 forbidden handles, 0 German umlauts, 0 emojis in frontend, EternalPain credit verified).` exit 0 |
| Release gate in full-state gate | `bash /media/Main/autopilot-jobs/verify_full_state.sh` | exit 0, `FULL STATE SUITE GREEN` (section 4) |

The full-state gate runs the monolith guard, `node --check`, the 76-file Node sweep, the full Python suite and the static release gate. `payload_decode_node_test.js` is skipped by that sweep because it requires a fixture directory argument; the Python tests listed above invoke it with the real encoded payloads.

### 1.2 Linux archive build and verification

Command (run from the repository root):

```
python3 cli/build_releases.py --linux-only --out-dir /home/nils/.hermes/profiles/rea/cache/scratch/opencode/relcheck
```

Result:

```
[LINUX ARCHIVE PASS] Anomaly_Studio_v0.2.0-alpha_Linux_x86_64.tar.gz (4.53 MB) verified: launcher +x, clean default settings, no game assets, 0 OPSEC leaks, extracted server smoke test passed.
```

The archive contains **470 entries** (rebuilt from the current tree after this document's final content, so it includes this document) and was verified with the extracted-server smoke test (it starts the unpacked server on `127.0.0.1`, fetches the UI, and stops). It excludes `tests/`, `.github/`, `docs/AUDIT.md`, `docs/RELEASE_CHECKLIST.md`, the builder and the release gate. It includes `docs/PLAYTEST.md`, `docs/promzone-base.md`, `tools/build_promzone_base.py`, `cli/anomaly_db_tool.py` and the launcher sources. The builder stages `git ls-files` only, so the untracked local `projects/default/spawns/` is not packaged and is not a release input.

`python3 cli/build_releases.py --verify-only --out-dir <that directory>` reports the Linux archive as `PASS`, then fails only on the missing Windows archive (`Anomaly_Studio_v0.2.0-alpha_Windows_x86_64.zip`), which is blocker B3.

Caveat (packaging consistency, not a functional blocker): the current builder output is 4.53 MB / 470 entries. The earlier Package U measurement of 1.32 MB / 106 entries predates later tracked files (index catalogs, tutorial images, `docs/REVIEW_INBOX.md`, `AUTOPILOT_PROGRESS.md`). The slim-size target in the checklist should be re-checked before the final asset list is frozen.

### 1.3 Linux native packer library

```
python3 tools/build_fast_cform.py --verify backend/libfast_cform.so
```

Result: `format=elf machine=None exports=9 missing=[]` / `VERIFY OK`, exit 0.

The checked-in `backend/fast_cform.dll` (v0.1.0-era build) does **not** verify (blocker B2): it exports the three required legacy entry points plus CRT/toolchain symbols (51 symbols total) but not the six packer exports:

```
python3 tools/build_fast_cform.py --verify backend/fast_cform.dll
backend/fast_cform.dll: format=pe machine=34404 exports=51 missing=['pack_f32_s8', 'pack_f32_u8', 'pack_f32_s16', 'pack_indices_local_u16', 'pack_positions_u16_blocks', 'pack_indices_delta_varint'] ...
VERIFY FAILED: missing packer exports -- rebuild with this script
```

Exit 1. Windows therefore still serves legacy GEO2/CFRM payloads.

### 1.4 Version consistency (in-tree)

| Site | Current value |
|---|---|
| `pyproject.toml` | `version = "0.2.0a0"` |
| `cli/build_releases.py` | `VERSION = "v0.2.0-alpha"` |
| `backend/v010_core_service.py` | `"sdk_version": "0.2.0"` |
| `frontend/index.html` | `<title>... (v0.2.0-alpha)</title>` |
| `frontend/studio_v010_alpha.js` | header comment `Anomaly Studio v0.2.0-alpha` |
| `README.md` / `DISCLAIMER.md` | dev tree shows `v0.2.0-alpha`; download section still cites published `v0.1.1-alpha` until the release assets exist |
| `CHANGELOG.md` | `## [Unreleased] — next alpha in preparation (not released, no tag)` — intentionally not renamed |

The static release gate passes; the live manifest stage (`sdk_version` `0.2.0`, `schema_version` `1.0.0`) requires a running isolated instance and was not part of this milestone's static gate.

## 2. Blockers that a human must clear

### B1 — Playtest on a real Anomaly 1.5.3 installation

Everything so far ran against add-on test data without base configs (0 campaigns/dialogs); the base has never been run in the engine, and no FPS claim is possible on Nils' hardware (only headless SwiftShader, 0–4 FPS, is not a 5600G APU measurement).

Acceptance list: [`docs/RELEASE_CHECKLIST.md` — “Playtest on Nils’ install (blocker 1)”](docs/RELEASE_CHECKLIST.md#playtest-on-nils-install-blocker-1). Step-by-step procedure, report template and results table: [`docs/PLAYTEST.md`](docs/PLAYTEST.md).

A human must back up the install/MO2 profile, start Studio from the branch with the server local only, work through the checklist (start/setup, base + Promzone textures, placement/snap/undo, campaign/dialog graph reset, groups/array/copy-paste/history, plain textures, PIE sync, honest error paths, LTX on real configs, Promzone base in-game, cold start), and record the results. Until then the playtest blocker remains open.

### B2 — Rebuild `fast_cform.dll` for Windows

Exact command:

```
python3 tools/build_fast_cform.py --target windows
```

The checked-in DLL is from v0.1.0 and exports the three legacy entry points (plus CRT/toolchain symbols; 51 symbols total), not the six packer exports; the verify above fails and Windows ships legacy payloads (Promzone-scale roughly 239 + 111 MB instead of GEO5/CFR4 79 + 50 MB, per the checklist). The build script builds to a temp file, pins nine exports via a generated `.def`, and replaces the DLL only after export/x64 verification passes. After the rebuild on Windows/MSVC or MinGW, `--verify backend/fast_cform.dll` must pass and a level smoke test must show GEO5/CFR4 payload statistics.

### B3 — Windows release archive (`AnomalyStudio.exe` + `tools/win_runtime/`)

Neither exists in the repo or on this machine: `git ls-files` contains no `.exe`, `tools/win_runtime/` is absent (it is gitignored/local-only), and `AnomalyStudio.exe` is not tracked. The builder refuses honestly:

```
python3 cli/build_releases.py --windows-only --check
[RELEASE CHECK FAILED] Missing Windows launcher binary: /media/Main/anomaly-studio-cleanroom/AnomalyStudio.exe
```

exit 1. A human must provide/build the Windows launcher and embedded runtime, then build and verify both archives, unpack and smoke-test them, and run the release gate against an isolated instance. The `--full-qa` release-gate mode also needs an isolated instance with `ANOMALY_STUDIO_QA_MUTATING=1` and both archives; it cannot pass until the Windows archive exists. Known Windows-only launcher risks (Unicode paths, fixed sleep instead of health check, orphan server process, no signing) remain to be resolved on Windows.

### B4 — Adversarial QA sign-off (M5.3, separate QA job)

The independent challenger round and sign-off are not done. `docs/QA_CHALLENGE.md` and `docs/QA_SIGN_OFF.md` do not exist, and [`docs/QA_EXPLANATION.md`](docs/QA_EXPLANATION.md) states that the `qa-challenger` run and `QA_SIGN_OFF.md` were not created; only the builder’s B3 adversarial edge-case work exists. The separate job is tracked at `/media/Main/autopilot-jobs/jobs/studio-m53-adversarial-qa.md` (M5.3, rounds capped at 3). A human/QA agent must run the challenger rounds, resolve findings at the root cause, and produce the sign-off. This report claims no QA verdict.

### B5 — Tag/release itself, only with Nils’ explicit approval

No `v0.2.0-alpha` tag exists (`git tag -l 'v0.2.0-alpha'` is empty; the version tags are `v0.1.0-alpha` and `v0.1.1-alpha`, plus two `backup/*` tags), and no GitHub Release for it exists (`gh release list --limit 5` shows only `v0.1.1-alpha` and `v0.1.0-alpha`; the latest published release is `v0.1.1-alpha`). `CHANGELOG.md` remains `[Unreleased]`, and README download links still point at `v0.1.1-alpha`. At the real release moment, and only after Nils’ explicit approval: rename the CHANGELOG section, create the tag, publish the archives with release notes, and verify the download links. This milestone does none of that.

### B6 — Green GitHub CI on the pushed commit

The pushed tip `003ff1e` has a red CI run: `gh run view 52963218651` shows all six jobs `failure` (ubuntu-latest/Python 3.12, windows-latest/Python 3.11, ubuntu-latest/Python 3.10, windows-latest/Python 3.10, ubuntu-latest/Python 3.11, windows-latest/Python 3.12), SHA `003ff1e2a7668baa017d65deb7c48a6e5f6ab8f6`. Nine commits are on top of the pushed tip at the commit containing this report: three M1 commits (including the launcher-contract fix), one version-alignment commit, four release-document commits, and this final documentation commit. All are unpushed, so the current `experimental` HEAD has no CI run yet. A human must push/open the PR and get a green run on that exact pushed commit; otherwise the release remains blocked. This milestone does not push.

## 3. Explicitly out of scope

- **Anything `v0.3` / `M6.x`** (including M6.1–M6.4): not started, not touched, not part of this milestone or this report’s claims.
- **The actions listed as blockers B1–B6** are not performed by this milestone: no playtest, no DLL rebuild, no Windows build/runtime, no QA challenger/sign-off, no tag/release, no push.
- Per the checklist’s “not blockers for an alpha” list, the following are not alpha blockers and are not fixed here: flat groups, functor gates marked not evaluated, RU experimental, cold-start remainder (first materialization from `.db0`), and zlib payload sections (the decoder is synchronous).
- Packaging polish beyond the verified result (for example re-checking the slim archive size/entry target) is not a functional release blocker, but the size caveat in section 1.2 should be resolved before assets are frozen.

## 4. Full-state gate result (final)

Command:

```
bash /media/Main/autopilot-jobs/verify_full_state.sh
```

Result (re-run after the final documentation edit): **exit 0**, ending with:

```
== monolith guard ==
monolith guard OK: 355 files checked, biggest=1213 lines
== node --check ==
== node tests ==
== unittest ==
----------------------------------------------------------------------
Ran 2265 tests

OK (skipped=4)
== release gate ==
FULL STATE SUITE GREEN
```

(The exact wall-clock time varies between runs; the count and result are stable.)

The gate also runs the static release gate (exit 0, `[STAGE 1 PASS]`), the Node syntax check, the 76-file Node sweep, the full Python suite (2265 tests, OK, 4 skipped) and the monolith guard (355 files, largest 1213 lines). The Node test output includes expected logged error-path warnings from negative tests; those are test fixtures, not failures.

No sign-off is claimed. Nils must clear B1–B6 before a tag/release is considered. This milestone's own verification (the full-state gate above) passes; the work is committed on `experimental`, and the final full-state gate passes on that tree.

## 5. Reproduction / next actions

1. Review this page and the linked checklist/playtest guide.
2. Clear B1 (real playtest) and record the results in the checklist/playtest report.
3. Clear B2 (rebuild and verify `fast_cform.dll`), B3 (Windows archive + runtime), B4 (M5.3 QA challenger/sign-off), B6 (push and get green CI on the pushed commit).
4. Only after B1–B6 are clear and Nils gives explicit release approval, handle B5 (CHANGELOG rename, tag, GitHub Release, asset links).
5. Re-run `bash /media/Main/autopilot-jobs/verify_full_state.sh` on the final commit and report the final gate line and test count.

This document is the basis for human review, not a substitute for it.

**M4 final gate (2026-12-31):** `bash /media/Main/autopilot-jobs/verify_full_state.sh` → exit 0, `FULL STATE SUITE GREEN`; `Ran 2265 tests`, `OK (skipped=4)`; no regressions since M3.
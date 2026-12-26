# QA Explanation — M5.3 Adversarial Edge-Case Round (B3)

**Status:** B3 step 1 is complete for the work performed in this round. The
independent `qa-challenger` round and `QA_SIGN_OFF.md` were **not** run/created
in B3; see [Honest gaps](#7-honest-gaps--not-claimed). No verdict, score, or
warning-free claim is made that was not produced by an actual run.

- **Repository:** `/media/Main/anomaly-studio-cleanroom`
- **Branch:** `qwen/autonomous-hardening` (local; no push, tag, release, or force-push)
- **Base commit:** `877b54e` ("Fix M5.1 E2E timeout ..."), 2 commits ahead of `origin/experimental`
- **Round date:** 2026-12-26
- **Scope:** adversarial edge-case unit tests + honest QA documentation only. No M6.1/v0.3/v0.4 work,
  no changes under `/media/SanDisk/Anomaly-1.5.3-Full.2`, no Zona paths, no pushes.

> **Revision note:** an untracked draft of this file described modules/tests that
> were not present in the working tree at review time and cited counts that did
> not match a run. This revision was rewritten from the final tree and fresh
> commands; every number below was produced by a run shown here.

---

## 1. Ground truth at the start of B3

- `ls docs/QA_*.md` returned one file, `docs/QA_EXPLANATION.md`, and it was
  **untracked** (`git status`: `?? docs/QA_EXPLANATION.md`). Its claimed
  modules/tests/commit state were not in the tree; see the revision note.
- `docs/REVIEW_INBOX.md` had **0** open `[ ]`/`[~]` P0/P1 items
  (`grep -cE '^\s*\[[ ~]\]'` → `0`).
- `FEATURE_ROADMAP.md` M5.3 has three numbered steps. B3 implements step 1
  (this explanation) plus the adversarial tests that back its claims.
  Steps 2 (`qa-challenger` → `docs/QA_CHALLENGE.md`) and 3 (`QA_SIGN_OFF.md`
  after a PASSED challenger) are **not** claimed here.
- `python3 cli/release_gate_check.py` before B3: not re-run as a baseline; the
  final run after staging is recorded in section 6.

Commands used for the final verification (full outputs saved outside the repo;
summaries below are from those runs):

```bash
python3 -W error -m pytest -q \
  tests/test_b3_adversarial_edge_cases.py \
  tests/test_b3_zip_undo_boundaries.py \
  tests/test_no_orphan_modules.py \
  tests/test_sdk_viewer.py \
  tests/test_cli_release.py
python3 -m pytest -q
python3 -m unittest discover -s tests -t .
python3 -m py_compile <changed/new .py files>
node --check frontend/*.js frontend/modules/*.js
python3 cli/release_gate_check.py
```

---

## 2. What B3 added (production hardening + tests)

### 2.1 New small modules (no monoliths)

- `backend/ltx_syntax.py` (187 lines): pure LTX text-syntax checks —
  duplicate section headers inside one file, unclosed section headers, empty
  section names (`[]`/`![ ]`), NUL/control characters, and leading UTF-8 BOM
  stripping. Returns the same conflict dictionaries as the section validator.
- `backend/zip_entries.py` (105 lines): zip member name validation
  (rejects empty/NUL/absolute/drive/`..`/backslash tricks) and a single
  duplicate guard (`build_zip_entries`, default hard error; explicit `last`
  only for callers that have documented precedence).

### 2.2 Existing files changed

- `backend/routes/ltx_section_validation.py`
  - `parse_ltx_sections` strips one leading U+FEFF and can report an empty
    section name (regex allows `[]`).
  - `validate_full_file_ltx_sections` / `validate_mod_dltx_patch_sections` add
    duplicate/empty-header conflicts.
  - `validate_ltx_content(..., text=None)` merges `ltx_syntax.syntax_conflicts`
    when the raw text is supplied.
- `backend/routes/ltx_override_routes.py`
  - `/api/ltx/validate` now passes the raw `content` to the validator, so
    unclosed headers/NUL/empty names/BOM-prefixed headers are rejected by the
    editor's save gate.
- `backend/ltx_syntax.py`
  - `syntax_conflicts` strips a leading BOM before scanning, so a malformed
    first line after a BOM is not invisible (fixed in this round).
- `backend/path_security.py`
  - `safe_join` rejects NUL components with `PathTraversalError` instead of
    leaking a `ValueError`/HTTP 500.
  - `validate_write_target` rejects NUL paths with `WriteTargetError`.
- `backend/quest_logic_service.py` (`build_moddb_addon_zip`)
  - Builds the member list with explicit precedence: **custom compiled LTX
    blocks > explicit export files (custom landscapes/scripts) > generated
    collector entries**. Known collisions are resolved and recorded as
    warnings; any duplicate that survives (e.g. two generated sources) returns
    `ok:false` / `ZIP_ENTRY_COLLISION` before writing.
  - `included_files` is generated from the final unique member list, so it
    cannot contain duplicates; the README count matches the archive.
  - `zip_entries.build_zip_entries` is the choke point; `zipfile` never sees a
    duplicate member from this exporter.
- `tests/test_cli_release.py`
  - `TestGateTokenClient.tearDownClass` now calls `server.server_close()` in
    addition to `shutdown()`, closing the listening socket that was leaking a
    `ResourceWarning` at interpreter exit.
- `tests/test_sdk_viewer.py`
  - Replaced deprecated Pillow `Image.getdata()` with `getcolors(maxcolors=...)`
    to remove a DeprecationWarning (assertions unchanged).
- `tests/test_no_orphan_modules.py`
  - The orphan guard scans `backend/**/*.py` recursively and recognizes
    relative imports (`from . import x`, `from .x import y`), so the new live
    `ltx_syntax` module is not falsely flagged.

### 2.3 New adversarial tests (47 test methods, 47 subtests)

`tests/test_b3_adversarial_edge_cases.py` (30 tests, 472 lines)
and `tests/test_b3_zip_undo_boundaries.py` (17 tests, 442 lines),
shared hermetic setup in `tests/b3_support.py` (54 lines).

- **Malformed `.ltx`** (`TestMalformedLtxSyntax`, 9 tests):
  duplicate plain/override/mixed headers in one file, unclosed header, empty
  `[]`, NUL/control char, leading BOM on a valid file, BOM before a malformed
  first-line header (new regression), valid CRLF/comments/inline semicolons,
  new vs override-of-existing, and the live `/api/ltx/validate` route returning
  `ok:false` with the exact codes (including a BOM-prefixed unclosed header).
- **Missing/invalid paths** (`TestLtxPathValidation`, 5 tests +
  `TestPathSecurityEdges`, 8 tests):
  `save_ltx_override` traversal/absolute/drive/backslash/NUL/empty/non-LTX
  rejection, symlink escape outside the root, missing override returns `None`,
  project component containment, `/api/ltx/validate` NUL path returns **400**
  (previously 500), `safe_join`/sanitizer/`validate_write_target`/
  `validate_gamedata_target` edge cases.
- **Special characters in project names** (`TestProjectNameEdges`, 8 tests):
  sanitization, lossy IDs rejected (space, slash, backslash, `..`, `.`,
  `_alpha_`, NUL, 65 chars, trailing dot), surrounding whitespace trimmed,
  title-only IDs with `: # & !` and Unicode (ASCII-safe dir + original Unicode
  title preserved), 64-char accepted/65 rejected, snapshot labels
  (`../../evil;rm -rf`, `../..//`) cannot escape `snapshots/`, and a directory
  with content but no manifest is not adopted.
- **Duplicate ZIP entry guards** (`TestDuplicateZipEntryGuards`, 7 tests):
  the real `build_moddb_addon_zip` regression where mod_name
  `Anomaly Studio Custom` makes the collector generate the same arc as the
  custom LTX block (unique members, custom content wins,
  `included_files == zf.namelist()`); explicit custom landscape overrides a
  generated arc with the same name; a scoped string table colliding with a
  collector entry fails closed with `ZIP_ENTRY_COLLISION` before writing;
  helper duplicate rejection, deterministic `last`, name normalization, unsafe
  names, non-string names, unknown `on_duplicate` mode, and non-bytes payloads.
- **Undo/redo boundaries** (`TestUndoRedoBoundaries`, 10 tests + subtests):
  empty undo/redo no-ops, one-entry round trip to the 0/2 boundary, new action
  clears redo, 60-entry cap drops oldest while keeping newest, deep-copy
  snapshots, redo isolation from later mutations, project switch clears both
  stacks and bumps generation, redo after a full undo/redo cycle stays within
  the cap and restores the newest state, redo churn near the cap keeps both
  stacks bounded, and a 20-thread concurrent undo batch followed by 20 redos
  is serialized exactly once.

---

## 3. Bugs found and fixed (with evidence)

1. **BOM before a malformed header escaped validation (real, fixed in B3).**
   - `parse_ltx_sections` stripped the BOM, but the raw-text syntax pass did
     not, so `\ufeff[grim_2` was dropped and validated clean.
   - Reproduction: with the BOM strip removed from
     `ltx_syntax.syntax_conflicts`, both
     `test_bom_before_malformed_first_line_header_is_rejected` and the
     BOM case inside `test_route_rejects_duplicate_and_unclosed_with_400_free_200_payload`
     fail (`ok=True`); with the fix they pass.
   - Fix: `syntax_conflicts` strips one leading BOM before scanning.
2. **Duplicate ZIP member + silent content loss (real, fixed earlier in B3).**
   - Repro before the fix: `build_moddb_addon_zip` with
     `mod_name="Anomaly Studio Custom"` and a collector file at
     `gamedata/configs/misc/task/tm_anomaly_studio_custom.ltx` produced
     **4 entries / 3 unique names**, a `zipfile` `UserWarning: Duplicate name`,
     `included_files` with a duplicate, and the **generated** content won over
     the user's custom block.
   - After the fix: the same scenario produces **3 unique entries** (custom LTX,
     `meta.ini`, `README_ModDB.txt`), the custom content wins, a warning records
     the precedence, and `included_files == zf.namelist()` uniquely.
   - Regression test:
     `TestDuplicateZipEntryGuards::test_generated_task_ltx_collision_with_custom_block_keeps_custom_content`.
   - Guard mutation check: changing the generated-entry call from
     `on_duplicate="error"` to `"last"` makes
     `test_export_fails_closed_on_duplicate_generated_member` fail (the export
     then succeeds with a silently deduped member); with `"error"` it fails
     closed with `ZIP_ENTRY_COLLISION` before writing.
3. **NUL in a path returned HTTP 500 (real, fixed earlier in B3).**
   - Before: `POST /api/ltx/validate` with `path="a\x00b.ltx"` returned
     `500 BACKEND_POST_ERROR ... ValueError: lstat: embedded null character`.
   - After: `400 INVALID_LTX_PATH`. Regression test:
     `TestLtxPathValidation::test_validate_route_returns_400_not_500_for_nul_path`.
4. **Duplicate/unclosed/empty/NUL LTX headers were silently dropped (real, fixed earlier in B3).**
   - Before: `[prom_9] ... [prom_9]` with an empty base returned `conflicts=[]`;
     `[grim_2`, `[]`, and `x = 1\x00y` produced no conflicts.
   - After: `DLTX_DUPLICATE_SECTION_IN_FILE`, `DLTX_MALFORMED_SECTION_HEADER`,
     `DLTX_EMPTY_SECTION_NAME`, and `DLTX_CONTROL_CHAR` respectively, with line
     numbers, including through `/api/ltx/validate`.
5. **Leaked test server socket (test hygiene, fixed in B3).**
   - `TestGateTokenClient.tearDownClass` called `shutdown()` but not
     `server_close()`, leaving a listening socket open and emitting one
     `ResourceWarning: unclosed <socket.socket>` at interpreter exit.
   - After: `server_close()` is called; the full unittest warning count drops
     from 109 (base) to 108, and the socket warning is gone. The remaining 108
     are pre-existing Python 3.14 `TemporaryDirectory` implicit-cleanup
     warnings, identical in kind on the base commit (see section 6).

**Not a bug:** the redo stack cannot grow the undo stack past 60 in normal
operation. `push_undo_snapshot` caps undo at 60 and clears redo; undo/redo are
inverses, so `len(UNDO_STACK) + len(REDO_STACK) <= 60` while the cap is active.
A stress run (300 pushes, 5000 mixed undo/redo operations, then full undo/redo)
observed max undo 60 / max redo 60. The two new cap tests
(`test_redo_after_full_undo_never_exceeds_the_undo_cap`,
`test_redo_churn_keeps_both_stacks_bounded`) lock this invariant in; no
production change was made for it.

---

## 4. Test results (exact, from the final runs)

B3-relevant targeted run, warnings as errors:

```text
86 passed, 1 skipped, 47 subtests passed in 3.51s
```

The single skip is `tests/test_cli_release.py:364`
(`fast_cform.dll PE verify runs on Windows hosts`) — a platform skip, not a
failure or warning. The 47 B3 test methods and 47 B3 subtests are included.

Full suite — pytest:

```text
1658 passed, 4 skipped, 144 subtests passed in 136.87s
```

No warnings summary. 1658 + 4 skipped = 1662 total, matching the unittest count.

Full suite — unittest:

```text
Ran 1662 tests in 119.818s

OK (skipped=4)
```

Warnings: 108 `ResourceWarning: Implicitly cleaning up <TemporaryDirectory ...>`
lines. These are pre-existing Python 3.14 implicit-cleanup warnings from
unrelated tests (54 unique temp paths), not failures, not errors, and not
introduced by B3. Baseline comparison on `877b54e` in a clean worktree:
1615 tests, OK (skipped=4), 109 ResourceWarnings including the leaked test
server socket. B3 fixes that socket (108) and adds 47 tests (1662); the
remaining 108 tempdir warnings are unchanged in kind/count.

Warnings policy: the B3-targeted run and the full pytest run are warning-free.
The full unittest run is reported verbatim above; its 108 warnings are
pre-existing interpreter/test-hygiene items, not B3 regressions, and are not
claimed as fixed.

`py_compile` was clean for every changed/new Python file.
`node --check frontend/*.js frontend/modules/*.js` → clean (no frontend files
were changed by B3; the existing Node wrappers are included in the full pytest
run).

---

## 5. M1.1–M5.2 coverage (full-suite inclusion)

The full suites include every pre-existing test, so a green full run is the
current evidence for all previously implemented milestones. Historical
per-milestone counts recorded in `FEATURE_ROADMAP.md` /
`AUTOPILOT_PROGRESS.md` at the time of each milestone are listed for
traceability; they are **not** re-stated as new B3 measurements.

| Milestone | Status | Historical verification (as recorded) | B3 full-suite coverage |
|---|---|---|---|
| M1.1 Export path traversal/gate hardening | `[x]` | Regression tests added; release gate PASS | included |
| M1.2 Play-in-engine safe path/settings hygiene | `[x]` | Tests added; CI green | included |
| M1.3 DB0/typechecker/quest-item hardening | `[x]` | Tests added; CI green | included |
| M1.4 3D viewport/gizmo bugfixes | `[x]` | Tests added | included |
| M2.1 Core service strangler split | `[x]` | 1295 OK (skipped=18) at the time | included |
| M2.2 `server.py` route-module split | `[x]` | 1218 OK (skipped=1) at the time | included |
| M2.3 Frontend monolith splits | `[x]` | 1460 OK (skipped=1) at the time | included |
| M2.4 Unified state/undo-redo/crash-safe autosave | `[x]` | 1295 OK (skipped=18) at the time | included |
| M3.1 Quest/dialog/quest-builder E2E | `[x]` | 1321 ran, OK (skipped=1) | included |
| M3.2 3D World/Eden placement | `[x]` | 1349 ran, OK (skipped=1) | included |
| M3.3 OGF/DDS viewer + handoff | `[x]` | Part of M3.2/M3.4 verification runs | included |
| M3.4 LTX/DLTX editor workflow | `[x]` | 1371 ran, OK (skipped=1) | included |
| M3.5 Pre-flight/spawn/.db0/MO2 zip | `[x]` | 1447 ran, OK (skipped=1) | included |
| M3.6 UI polish/handbook/shortcuts | `[x]` | Part of M3.5/M4 verification runs | included |
| M4.1 Linux runtime/launcher | `[x]` | CI/build verification recorded | included |
| M4.2 Windows runtime/packaging | `[x]` | 1468 ran, OK (skipped=1); Windows CI green | included |
| M4.3 Deterministic release builder/gate | `[x]` | STAGE 1 PASS; release archive tests | included |
| M5.1 Playwright matrix/responsive | `[x]` | 1488 ran, OK (skipped=19); matrix 7/7, screenshots recorded | included |
| M5.2 Isolated MO2/Anomaly engine smoke | `[x]` | Live smoke exit 0, 4/4 Lua assertions, SHA unchanged | included (existing tests); engine re-run not repeated in B3 |

M5.3 is this round; M5.4 (release prep/docs) and M6.1–M6.4 were **not** started,
per the hard rules.

---

## 6. M5.3 step 1 evidence map and release gate

- Malformed `.ltx` → `TestMalformedLtxSyntax` (9 tests) + `/api/ltx/validate`
  route cases, including the BOM regression.
- Missing/invalid paths → `TestLtxPathValidation` (5) + `TestPathSecurityEdges` (8).
- Special characters in project names → `TestProjectNameEdges` (8).
- Duplicate ZIP entry guards → `TestDuplicateZipEntryGuards` (7), including the
  mutation-verified fail-closed generated-duplicate test.
- Undo/redo boundaries → `TestUndoRedoBoundaries` (10) + concurrency test.
- New production modules: `backend/ltx_syntax.py`, `backend/zip_entries.py`.
- Test-hygiene fixes: `tests/test_cli_release.py` (socket close),
  `tests/test_sdk_viewer.py` (Pillow deprecation), `tests/test_no_orphan_modules.py`
  (recursive orphan guard).

Final release gate (final committed tree):

```text
[STAGE 1 PASS] Static Gate: 482 tracked files verified (0 bundled game assets, 0 symlinks, 0 forbidden handles, 0 German umlauts, 0 emojis in frontend, EternalPain credit verified).
```

The count is 482 after the B3 files were staged/committed; the pre-commit
staged-tree run reported 481 (before `docs/QA_EXPLANATION.md` was staged).
The post-commit gate is re-run in section 8.

---

## 7. Honest gaps / not claimed

- **`qa-challenger` was not run in B3**, so `docs/QA_CHALLENGE.md` does not
  exist and no Bug-Bounty score/verdict is claimed. `docs/QA_SIGN_OFF.md` was
  not created because there was no PASSED challenger report to sign off on.
  This is deliberate: the B3 task scope was tests, full-suite runs, and docs,
  not the external challenger round.
- **No browser/Playwright re-run and no screenshot inspection** was performed
  in B3 (no frontend/UI files changed). M5.1 screenshot artifacts and the
  M5.2 `xray_*.log`/engine smoke evidence exist from prior rounds as recorded
  in `AUTOPILOT_PROGRESS.md`; B3 did not re-open or re-run them and does not
  claim to have inspected them.
- **No live MO2/Anomaly engine smoke** was repeated in B3; the existing suite
  covers the export/zip/undo/path code paths hermetically.
- **Full unittest warning count is 108**, all pre-existing Python 3.14
  `TemporaryDirectory` implicit-cleanup warnings from unrelated tests; the base
  commit had 109 including the leaked test socket fixed here. B3 does not claim
  a warning-free full unittest run; it claims 0 failures/errors and reports the
  warnings verbatim. The B3-targeted run (`-W error`) and the full pytest run
  are warning-free.
- `/api/save_ltx` remains a raw write endpoint; the editor UI blocks saves on
  `/api/ltx/validate` conflicts (including the new syntax conflicts). B3 did
  not change that server-side save policy.
- The prior untracked draft's claim that "all changes are committed in one
  clean commit" was not true at review time; this revision is written before
  the final commit and the commit/verification state is recorded in section 8.

---

## 8. Commit/verification state

- All changes are committed on `qwen/autonomous-hardening` in one clean commit
  ("B3: adversarial edge-case hardening for LTX, paths, ZIP entries,
  undo/redo"), amended only for this post-commit verification note (doc-only;
  no push). The commit contains 13 files: 2 new backend modules
  (`ltx_syntax.py`, `zip_entries.py`), 4 modified backend files, 3 new test
  files (`b3_support.py` + 2 B3 test modules), 3 modified test files
  (`test_cli_release.py`, `test_no_orphan_modules.py`, `test_sdk_viewer.py`),
  and this doc.
- Post-commit full suites (run on the committed code tree):

  ```text
  python3 -m pytest -q
  1658 passed, 4 skipped, 144 subtests passed in 136.87s   (exit 0, 0 warnings)

  python3 -m unittest discover -s tests -t .
  Ran 1662 tests in 119.818s
  OK (skipped=4)                                          (exit 0)
  108 pre-existing Python 3.14 TemporaryDirectory ResourceWarnings (same as
  pre-commit; the leaked test-server socket was fixed in this commit)
  ```

- Post-commit B3-targeted run with warnings as errors:

  ```text
  86 passed, 1 skipped, 47 subtests passed in 3.51s   (exit 0, 0 warnings)
  ```

  The skip is the Windows-only `fast_cform.dll` PE verify test.

- Post-commit release gate:

  ```text
  [STAGE 1 PASS] Static Gate: 482 tracked files verified (0 bundled game assets, 0 symlinks, 0 forbidden handles, 0 German umlauts, 0 emojis in frontend, EternalPain credit verified).
  ```

- Final `git status` is clean (no `__pycache__`, no stray files; ignored runtime
  caches removed before the final status check). No push, tag, release, or
  force-push was performed. `main` was not touched. Hard-rule paths
  (`/media/SanDisk/Anomaly-1.5.3-Full.2`, Zona) were not modified.
- The post-commit full suites ran before this doc-only amend; the amend changes
  only this document's verification wording, not code or tests, so the section
  4 numbers remain the measured results for the committed code tree.
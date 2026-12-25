# Anomaly Studio — Independent Code Review (`experimental`)

**Date:** 2026-12-21  
**Reviewed snapshot:** `/home/nils/Downloads/anomaly-studio-experimental/anomaly-153-studio-experimental`  
**Relation:** Supplement to `docs/AUDIT.md` and `docs/BUG_REPORT_EXPERIMENTAL.md` (known open items are referenced and not restated in full).

## Scope and methodology

- Read in full or in large part: `backend/server.py`, `path_security.py`, `atomic_io.py`, `export_bundle.py`, `v010_core_service.py` (export, placement, manifest, debug console), `db0_vfs.py`, `play_in_engine.py`, `settings_service.py`, `project_service.py`, `texture_pipeline.py`, `ogf_geometry.py`, `fast_cform.c`, `cform_service.py`, `native_desktop_app.py`, `xray_typechecker_service.py` (entry/OGF check), `quest_logic_service.py` (export ZIP), `quest_item_cloner_service.py` (clone/bundle), `level_details_grass_service.py`, `studio_context.py`, `studio_root.py`, `project_scope.py`, `parser_caps.py`, `cache_registry.py`.
- CLI/tools: `cli/build_releases.py`, `cli/release_gate_check.py`, `cli/anomaly_db_tool.py`, launchers in `tools/`, `tools/build_fast_cform.py`.
- Frontend: `frontend/studio_utils.js`, relevant parts of `studio_v010_alpha.js`, `studio_play_mode.js`, `studio_pro_tabs.js`, `index.html` (LTX overrides, export, OGF upload, settings); XSS heuristic across all JS files and `index.html`.
- Tests/CI: test layout, CI workflow, `pyproject.toml`, local test run.
- Additional service modules (`spawn_parser`, `config_index_service`, `dialog_dxml_linker_service`, `promzone_*`, `graph_persistence`, `level_geometry`, `ai_graph`, etc.) were checked via grep for public entry points, path/write patterns, and obvious bugs, not line-by-line.

### Test baseline

```text
Python 3.14.10, Node v24.22.2
python3 -m unittest discover -s tests
Ran 933 tests in 11.523s — OK (skipped=1)
```

Locally the run reported a `ResourceWarning: unclosed <socket.socket ...>` (non-blocking; CI tests Python 3.10–3.12). CI also runs `compileall`, `release_gate_check.py`, Node syntax checks including the inline script from `index.html`, and Ruff with the narrow rule set (`E9`, `F63`, `F7`, `F82`).

### Executive summary

The core is surprisingly well hardened for an experimental project: centralized path checks (`path_security.py`), atomic writes (`atomic_io.py`), validation before opening ZIP archives, size/count caps, careful escaping in the frontend, and 933 passing tests. The most serious issues sit where these patterns are bypassed: a custom path helper with a traversal hole in the LTX override code, a Play-in-Engine path that ignores the configured game install, and an export that never cleans its `gamedata` working directory.

| ID | Severity | Area | Summary |
|----|----------|------|---------|
| C-1 | **Critical** | Security / LTX overrides | `_ltx_file_path` allows `..` traversal: read, diff, move `*.ltx` outside the base |
| H-1 | **High** | Play in Engine | Uses Studio `ROOT` instead of `anomaly_path`/`mo2_path`; unchecked MO2 path, non-atomic `modlist.txt` |
| H-2 | **High** | Export | `projects/<p>/gamedata` is never cleaned; blocked exports leave already-written files/manifest changes |
| M-1 | Medium | Export | Crash (HTTP 500) on non-dict `quest_edits` in the string-table step |
| M-2 | Medium | Settings | Empty path becomes `Path("")` = current working directory; wrong “valid” display |
| M-3 | Medium | Settings | `validate_paths` creates directories and is called from GET routes (B07 violation) |
| M-4 | Medium | DB0 VFS | CRC32 not verified on read; archive glob `*.db*` is too broad |
| M-5 | Medium | Typechecker / bundling | Payload-driven `gamedata_dir` may lie under home/`/tmp`/studio root; uncapped `rglob`; write side effects |
| M-6 | Medium | Quest item cloner | Unchecked type coercion → 500; cross-project overwrite and bundling of foreign items |
| M-7 | Medium | Native desktop | IPC bridge turns every POST into GET + Base64 query; length limits, deprecated `unescape`, lost options |
| M-8 | Medium | Native launcher | `waitpid` infinite loop, unreaped `xdg-open` process, orphaned Windows server |
| M-9 | Medium | Release/QA | Gate and builder drift apart; `git` dependency; `assert`-based QA; hardcoded paths |
| N-1…N-8 | Low | various | See section “Low / cleanup” |

---

## Critical

### C-1 — Path traversal in `export_bundle._ltx_file_path`

**Files/lines:** `backend/export_bundle.py:705–721` (function), `:386–392` (`_validate_ltx_rel`), callers `:430–453`, `:444–453`, `:511–538`, `:644–701`; HTTP entry points `backend/server.py:1115–1145` (`GET /api/ltx_overrides/diff`), `:1713–1813` (delete/restore).

**Root cause:** `_ltx_file_path` is meant to stop a `rel` path from leaving the base without resolving a final symlink. The code checks:

```python
candidate = resolved_base / rel
...
if resolved_base not in candidate.parents:
    raise PathTraversalError(...)
```

`candidate` is neither normalized nor resolved. When `rel` contains `..` segments, `resolved_base` is still lexically in `candidate.parents` (the `Path` parent chain includes prefix components) even though the real filesystem path leaves the base. The symlink loop also walks only lexical parts and does not prevent that. `_validate_ltx_rel` checks only the `.ltx` suffix; `..` segments are not rejected.

**Verified (reproduction):**

```python
# root/projects/p/ltx_overrides/configs is the base
export_bundle.load_ltx_override(root, "p", "../../../../secret.ltx")
# -> b'SECRET'

export_bundle.restore_ltx_override(root, "p", "../../../../outside.ltx",
                                   "20260101-000000-deadbeef")
# -> moves root/projects/outside.ltx to root/outside.ltx
#    (and may create target directories)
```

**Impact:**

- `ltx_override_diff` (`GET /api/ltx_overrides/diff?path=../../...`) returns a real unified diff for matching original/override pairs outside the project base; `load_ltx_override`/`load_ltx_original` read arbitrary `*.ltx` files.
- `delete_ltx_override` uses `_ltx_file_path` for the source and `safe_join` for the destination; traversal is blocked at the destination there but acts as an existence oracle.
- `restore_ltx_override` uses `_ltx_file_path` for **source and destination**. Because the trash directory is one level deeper than the override directory (`.../ltx_overrides_trash/<token>/configs` vs. `.../ltx_overrides/configs`), the same `rel` can move a file between predictable parent directories. The token need only match `^\d{8}-\d{6}-[0-9a-f]{8}$`; the trash directory need not exist. Target directories are also created via `mkdir(parents=True)`.
- Limitation: only `.ltx` files are affected; POST routes require the session token. Within the local token model (website protection, not protection against local processes) this is a clear break of the central path guarantee.

**Recommended fix:**

1. In `_validate_ltx_rel` (or better centrally before any join) reject `..` segments and absolute paths; the function already normalizes backslashes and leading slashes.
2. Additionally in `_ltx_file_path` build components one by one and check each for symlinks without allowing `..`; only at the end verify with `resolve()` that the path stays inside the base.
3. Alternatively integrate symlink protection into `safe_join` (`os.open`/`O_NOFOLLOW` or per-component `lstat` checks) and remove this special function.
4. Add regression tests for `../`, `..\\`, `/abs.ltx`, symlink components, and delete/restore/diff with traversal (such tests are missing today in `tests/test_paket_w_ltx_diff.py` / `test_paket_v_ltx_overrides_ui.py`).

---

## High

### H-1 — Play in Engine ignores the configured Anomaly/MO2 install and writes into the Studio source tree

**File/lines:** `backend/play_in_engine.py:18`, `:56–75`, `:117–147`, `:158–202`, `:204–213`, `:240–284`; route `backend/server.py:1857–1859`.

**Finding:**

- `play_in_engine.py` imports `ROOT` from `studio_context` (studio root) instead of using `settings_service.load_settings()`. It never loads settings.
- Teleport files are written to `UNPACKED_DIR/configs/scripts/studio_play_here.ltx`, `ROOT/gamedata/configs/scripts/studio_play_here.ltx`, and `ROOT/gamedata/scripts/studio_play_here.script` (`:117–147`). That is not the Anomaly game install but the Studio source tree or VFS mount cache. The actual game install (`anomaly_path`) is neither read nor written.
- Binary search (`:204–213`) and working directory (`:253`) use `ROOT`, i.e. `ROOT/bin/AnomalyDX11AVX.exe`, etc. With a normal install the game lives under `anomaly_path`; launch fails or starts the wrong install. The frontend still reports “Teleport hook synchronized for Direct Launch (Vanilla gamedata/)” (`frontend/studio_play_mode.js:1537–1550`) although files only landed in the Studio tree.
- MO2: body parameter `mo2_path` is only checked with `is_system_path` (`:56–59`), not against saved settings. Any existing user folder that is not a system folder is accepted as the MO2 directory once `mo2_dir.is_dir()` holds; `mods/ZZZ_Anomaly_Studio_Live_PIE/...` is created there (`:149–180`). Saved `mo2_path` from settings is ignored; instead a fixed candidate list including `~/Downloads/Mod.Organizer-2.5.2` is tried.
- `profiles/<profile>/modlist.txt` is edited with direct `read_text`/`write_text` (`:181–197`) — not atomic, no backup, no awareness of a running MO2. After writing mod files, a failure can leave a half-synced state.
- `env_launch.setdefault("DISPLAY", ":0")` (`:272`) guesses an X display when none is set. That can trigger a pointless launch attempt on headless systems; the environment should be inherited or launch rejected cleanly.

**Recommended fix:**

- Use `anomaly_path` and `mo2_path` from `settings_service` as primary sources; accept body overrides only when they match settings or are explicitly validated as a confirmed override.
- Put teleport files in a Studio cache and/or the active MO2 mod; never write into `ROOT/gamedata`. Use the VFS mount only as a source.
- Search `bin/` under `anomaly_path` and start the process with `cwd=anomaly_path`.
- Run MO2 writes via temp files + `os.replace` with backup and update `modlist.txt` atomically only when needed; optionally warn when MO2 is running.
- Do not synthesize `DISPLAY`.
- Tests: set a temporary `anomaly_path` and `mo2_path` layout and verify writes happen only there and Studio `ROOT` stays unchanged.

### H-2 — Export working directory is never cleaned; validation gate runs only after writes

**File/lines:** `backend/v010_core_service.py:3313–3390` (writes under `projects/<project>/gamedata`), `:3355` (`save_manifest`), `:3356` (`generate_lua_spawn_script(write_to_disk=True)`), `:3400–3475` (gate), `:3503` (`pack_directory_to_db0`), `backend/db0_vfs.py:745–754` (pack all files under `root_for_rel`).

**Finding:**

1. `gd_dir = projects/<project>/gamedata` is only created with `mkdir` and then filled. There is no cleanup of old generated files. If e.g. `mod_name` changes, `configs/misc/task/tm_<old_name>.ltx`, `configs/text/<lang>/st_<old_name>.xml`, `scripts/mod_studio_spawns_<old_slug>.script` remain. Removed quest items, spawn overrides, or meshes also stay. `pack_directory_to_db0(gd_dir, ...)` then packs **all** files in that tree into the new `.db0`. That yields stale or contradictory content in the shipped mod.
2. The validation gate (`gate_errors and not payload.get("force")`) runs only after writing task LTX, manifest update, Lua spawn script, string tables, and bundling quest items/overrides. An export rejected with `EXPORT_VALIDATION_FAILED` reports “export blocked” but has already changed project files. A later successful export packs those leftovers. `save_manifest(project, {"archive_name": archive_name})` also updates the manifest before it is known whether export will succeed.

**Recommended fix:**

- Build export in a fresh staging directory (e.g. a temp subdirectory under `projects/<p>/` or `tempfile.TemporaryDirectory`), run all validations and reference checks there first, and only on success copy into the final `gamedata` tree or pack directly from staging.
- Run manifest and Lua spawn writes only after the gate passes, or prepare them in staging too.
- Tests: change mod name and verify old files are no longer in the archive; export with an intentionally failing gate and verify `gamedata`, manifest, and existing `.db0` stay unchanged.

---

## Medium

### M-1 — Export crashes on non-dict `quest_edits` (HTTP 500)

**File/lines:** `backend/v010_core_service.py:3105–3169` (`_validate_quest_edits_for_export`), `:3326–3351` (task LTX), `:3368–3372` (string tables); `backend/server.py:1196–1208` (generic POST error).

`_validate_quest_edits_for_export` treats non-dict entries as WARN and exports them “with defaults”, and the task-LTX loop assigns `tdata = {}` locally. The string-table step however calls `tdata.get(...)` unguarded. If stored state contains e.g. `quest_edits: {"q1": "broken"}` or `null`, export fails with `AttributeError`; the route returns 500 (`BACKEND_POST_ERROR`). Because of ordering, task LTX and manifest are already written by then (see H-2).

**Fix:** Normalize `quest_edits_snapshot` once centrally (non-dict → `{}` or skip) and use the same normalized structure in all steps; catch type errors at the state boundary; regression test with `null`/string/list as quest value.

### M-2 — Settings validation treats empty paths as the current working directory

**File/lines:** `backend/settings_service.py:253–274`, return `:291–307`; callers `backend/server.py:525–544`, `backend/settings_service.py:455–467`.

```python
anom_p = Path(anomaly_path).expanduser() if anomaly_path else Path("")
mo2_p = Path(mo2_path).expanduser() if mo2_path else Path("")
```

`Path("")` is `Path(".")`. With empty `anomaly_path`, `./db` relative to the process CWD (usually Studio root) is checked. If a `db` folder with any `*.db*` file exists there, `validate_paths` reports `anomaly_valid: true` and `anomaly_db_dir: "db"` although no path is configured. Similarly for empty `mo2_path`: `Path("").is_dir()` is true; if a `mods` folder exists in the CWD (e.g. from `/api/pack_db` under `ROOT/mods`), `mo2_valid: true` and `mo2_mods_dir: "mods"` are returned.

Verified with temporary CWD containing `db/x.db0` and `mods/`:

```text
validate_paths("", "") -> anomaly_valid=True, anomaly_db_dir='db',
                         mo2_valid=True, mo2_mods_dir='mods'
```

**Fix:** Reject empty paths before building paths (`if not anomaly_path: anom_valid = False`, `anom_db = None`, etc.) and never interpret `Path("")` as an install path. Test with empty path and matching directories in CWD.

### M-3 — GET routes create directories (`validate_paths` with side effects)

**File/lines:** `backend/settings_service.py:279–286` (`in_p.mkdir`, `out_p.mkdir`), calls from `validate_paths` including `GET /api/settings` (`backend/server.py:525–532`) and `GET /api/settings/importable_mods` (`server.py:522–523` → `settings_service.py:461–467`).

`_load_settings_uncached` explicitly documents (B07) that GETs must not create directories; `validate_paths` does exactly that for `addons_input_path` and `mods_output_path` (and runs on every settings GET and when loading importable mods). Comments at `:120–123` and `validate_paths` contradict each other. Besides the unwanted side effect, GETs can create directories at user-configured paths before any write action.

**Fix:** `validate_paths(..., create_dirs=False)` as default; only `save_settings` or explicit setup actions call `ensure_dirs()`/`mkdir`. `input_valid`/`output_valid` should check existence and writability without creating (or clearly distinguish “exists” vs. “could be created”). Tests: `GET /api/settings` in an empty temp root leaves no new directories.

### M-4 — DB0 VFS does not verify CRC32 and finds archives via an overly broad glob

**File/lines:** `backend/db0_vfs.py:297` (`Db0Entry.crc`), `:346`, `:374` (TOC parsing), `:417–467` (`extract_db0_entry`), `:784–797` (CRC when packing), `:538–542` and `:266` (`*.db*` glob); `backend/settings_service.py:266` also `*.db*`.

- The packer writes a CRC32 per entry in the TOC. `extract_db0_entry` reads compressed bytes, decompresses with LZO (native or Python) or LZHUF, but does not check `entry.crc` or that the result is intact. Corrupt or inconsistent archives can yield silent garbage (or later parser errors that are hard to attribute). Size checks catch length errors only, not bit errors.
- `glob("*.db*")` matches any file whose name contains `.db` followed by arbitrary text, e.g. `x.db0.tmp`, `x.dbx`, `x.db.bak`, or `foo.db0.bak` (the latter is avoided for `.db0` by `backup_path_for` as `x.bak`, but other `.db*` names remain). Temp/backup files in `db/` or `mods/` can be indexed as archives. `pack_directory_to_db0` skips only dotfiles, not `.bak` files; a `foo.ltx.bak` in a source tree would be packed.
- `extract_db0_entry` decompresses multiple times on failure (native, Python, LZHUF) and logs only at debug; for bad archives a clear error with CRC/size info would help.

**Fix:** After decompression check `zlib.crc32(result) & 0xFFFFFFFF` against `entry.crc` (when CRC ≠ 0; document if 0 means “unset”) and raise `RuntimeError`/`Db0CorruptError` with path and archive on mismatch. Restrict archive search to `re.fullmatch(r".*\.db\d+", name, re.I)` or `Path.glob("*.db[0-9]*")` with post-filter; exclude `.bak`/`.tmp`/dotfiles; ignore `.bak`/temp files in the packer too. Test: tampered archive byte → extraction fails with CRC error; `x.db0.tmp` is not indexed.

### M-5 — Payload-driven `gamedata_dir` in typechecker/quest-item bundler is too permissive; uncapped directory scan

**File/lines:** `backend/xray_typechecker_service.py:1035–1053` (`validate_write_target(..., allowed_roots=[ROOT_DIR])`, `rglob("*")`), `:780–828` (`ogf_visual_check` copies meshes to `<gamedata_dir>/meshes`), `backend/quest_item_cloner_service.py:467–469`, `:499–502` (`allowed_roots=[ROOT]`); `backend/server.py:1530–1539` (`POST /api/quests/typecheck`), `:1544–1558`; `backend/path_security.py:227–231` (also allows home, `/mnt`, `/media`, `/tmp`).

- `validate_write_target` accepts `$HOME`, `/mnt`, `/media`, and `/tmp` in addition to explicitly allowed roots. A request with `gamedata_dir` (or on clone) can pick any directory under home or `/tmp` as “gamedata”. The typechecker recursively reads all files there and copies meshes into `<target>/meshes/` when `visual` entries match. The quest-item bundler writes LTX/DLTX and copies meshes into the chosen tree.
- `any(p.is_file() for p in gd_dir.rglob("*"))` (`:1053`) is an uncapped full tree walk; on a large or deep directory a single request can block the server for a long time. Other code already uses `glob_capped`/parser caps.
- Fallback in `server.py` without `gamedata_dir` picks the newest `exports/*/gamedata`; that is fine, but body override should be limited to known export/project directories.
- Overlaps `docs/AUDIT.md`, “Findings: Medium/Low (open)”, item 6 (API as write primitive); here concretized and extended with the uncapped scan.

**Fix:** For both endpoints accept only explicitly allowed `gamedata` directories (e.g. `exports/*/gamedata`, `projects/<active>/gamedata`, or fresh export staging) and disable general home/`/tmp` roots for these calls. Cap tree walks with file and depth limits and abort with `WARN`/`ERROR` on exceed. Tests with `gamedata_dir=/tmp/...` and a deep tree.

### M-6 — Quest item cloner: unchecked inputs (500), cross-project collisions, unfiltered bundling

**File/lines:** `backend/quest_item_cloner_service.py:343–469`, `:457–463`, `:491–590`; route `backend/server.py:1544–1561`.

- **Crash instead of 400:** `_sanitize_section_id(raw_sec)` expects a string (`(raw_id or "").strip()`, `:159–165`); `section_id: 123` raises `AttributeError`. Same for `template_id = (...).strip()` (`:359`) and `float(...)`/`int(...)` for `weight`, `cost`, `inv_grid_*` (`:390–395`). Invalid values like `"weight": "heavy"` or `template_id: 7` yield uncaught `ValueError`/`AttributeError` → HTTP 500 via the generic POST handler.
- **Cross-project overwrite:** `index/custom_quest_items.json` is a global store. On clone only `existing.get("section_id") == section_id` is compared (`:457–458`) without a project tag. If project B creates an item with the same `section_id` as project A, project A’s record is replaced (although `PROJECT_TAG` is set).
- **Unfiltered bundling:** `clone_quest_item_to_ltx` passes the full `items` list to `bundle_quest_items_into_gamedata` when `gamedata_dir` is set (`:469`). The function filters only when `items is None` (`:507–515`); with an explicit list all items from all projects are written into the current project’s LTX/DLTX and their meshes referenced/copied.
- The global store is already in `docs/AUDIT.md` (open item 2); missing validation and concrete overwrite/bundle behavior are additional, easily reproducible aspects.

**Fix:** Type-check and validate all payload fields before use (`str`, finite `float`, ints in sensible bounds) and return structured 400 on errors. Identify items by `(project_id, section_id)`; always use `project_scope.scoped_list(...)` when bundling, including on clone. Tests: invalid types → 400; two projects with same section ID; bundle in project B must not contain project A items.

### M-7 — Native desktop IPC bridge: POST as GET query with Base64, deprecated `unescape`, lost options

**File/lines:** `backend/native_desktop_app.py:75–100` (`NATIVE_IPC_BRIDGE_JS`), `:103–137` (`__ipc_method`/`__ipc_body_b64`), `:154–159`; `backend/studio_context.py:59` (`MAX_BODY_BYTES = 64 MiB`).

The bridge replaces every `POST` to `anomaly://studio/...` with a `GET` whose full body is Base64 in the query:

```js
const b64 = btoa(unescape(encodeURIComponent(rawBody)));
const ipcUrl = url + sep + "__ipc_method=POST&__ipc_body_b64=" + encodeURIComponent(b64);
return origFetch(ipcUrl, { method: "GET" });
```

Issues:

- **Length limits:** The server allows up to 64 MiB request body (OGF uploads, exports, spawns, LTX saves up to 16 MiB). Base64 grows the body by ~33%; several MiB in a URI query string hit practical WebKit/Soup/GLib URI limits; large requests can fail in native mode though they work in web mode.
- **Encoding:** `unescape` is deprecated. `encodeURIComponent` throws `URIError` on lone surrogates; such a string in JSON body makes `fetch` fail before the request is sent. `TextEncoder` + Base64 or a binary channel would be correct.
- **Lost options:** `origFetch(ipcUrl, { method: "GET" })` drops `headers`, `signal`, `credentials`, `cache`, etc. `AbortController` no longer works for in-flight POSTs. Non-string bodies go through `JSON.stringify`; real binary uploads (`ArrayBuffer`, `Blob`, `FormData`) are unsupported (frontend currently sends JSON strings, but the bridge is documented as a general `fetch` replacement).
- **Query parsing:** `__ipc_*` params are stripped via `parse_qs`; Base64 decode errors are only logged and processed as empty body (`:127–134`), leading to misleading validation errors.

**Fix:** Handle native requests via `WebKit2.UserContentManager` message handlers or a local loopback/domain-socket channel with real POST bodies; alternatively cap size in native mode and support chunking/streaming. At minimum `TextEncoder`/`btoa` without `unescape`, forward `signal`, and report decode errors explicitly as 400. Test with multi-MiB payload on the native IPC path.

### M-8 — Native launcher: infinite loop on `waitpid`, zombie process, orphaned Windows server

**Files/lines:** `tools/native_launcher_linux64.c:13–22`, `:82–105`; `tools/native_launcher_win64.c:17–53`.

- **Linux `waitpid` loops:** Both the signal handler (`:17–19`) and main path (`:103–105`) retry `waitpid` on **every** error. On `ECHILD` (child already reaped by another handler) or `EINVAL` the loop runs forever. Only `EINTR` should retry; other errors must exit the loop.
- **Linux `xdg-open`:** The process forked at `:93–99` is not reaped. A zombie remains until the launcher exits; with a long-running server that is unpleasant. Prefer double-fork or reap with `waitpid`.
- **Linux `execlp("python3")`:** Relies on `PATH`; documented for the release build without bundled Python but should be checked up front with a clear message instead of `perror`.
- **Windows:** The launcher starts `pythonw.exe` and exits after `Sleep(1200)` (`:36–53`) without managing the server process. The server keeps running orphaned if the user closes the browser tab; a second start collides on the port. Fixed `Sleep(1200)` is an arbitrary startup assumption; better wait on port/health or process exit. `cmdLine` buffers (`MAX_PATH * 2`) can truncate very long paths without checking truncation.
- Launcher tests (`tests/test_launcher_hardening.py`) only check for presence of certain strings and cannot catch these runtime failures.

**Fix:** `EINTR`-safe wait helpers; reap `xdg-open` child; Windows launcher with process-handle lifetime, port/health check, and clear truncation errors; at least a small native/unit check of wait logic or a launcher smoke test.

### M-9 — Release gate and release builder are inconsistent and environment-dependent

**Files/lines:** `cli/build_releases.py:37–54`, `:211`, `:142–164`, `:379–422`; `cli/release_gate_check.py:36`, `:43–45`, `:161–192`, `:317–335`.

- **Divergent deny lists:** `build_releases.py` has 8 `FORBIDDEN_SUBSTRINGS` entries including the hex-encoded eighth entry `73696c656e636533393934`; `release_gate_check.py` has only 7 and omits exactly that entry. The static gate can pass something the archive check later rejects (or vice versa depending on path). A shared source (import or shared constant) would prevent drift.
- **`git ls-files` dependency:** Both scripts assume a Git repo with `.git` (`build_releases.py:211`; `release_gate_check.py:45`). In a source tarball or exported checkout (like this working tree without `.git`) the gate fails with raw `subprocess.CalledProcessError`/`FileNotFoundError` instead of a clear message or file-tree fallback. Fine for CI with Git; fragile for local release checks.
- **`assert`-based QA:** `run_full_best_practices_qa` uses `assert` throughout (`:186–...`). With `python -O` all checks are stripped; the script can succeed without checking. Prefer explicit failures collected and exit code 1.
- **Hardcoded environment:** `/usr/bin/firefox`, `/run/user/1000`, `/run/user/1000/bus`, `~/.cache/ff_qa_profile`, `/tmp/qa_headless_verified.png` (`:321–330`) work only for one Linux install/user ID. Use `shutil.which("firefox")`, `XDG_RUNTIME_DIR`, and `tempfile`, or mark the stage cleanly as “skipped” when the environment is missing.
- Positive: archives are validated before extract (`_safe_extract_tar` / `_safe_extract_zip`), and the QA mutating stage is gated on `ANOMALY_STUDIO_QA_MUTATING=1` plus a non-default base URL. An extra `filter="data"` (Python 3.12+) would be defense in depth but is not an acute bug.

**Fix:** Centralize deny list, Git fallback or clear error message, replace `assert` with explicit checks, make QA paths configurable, and add tests for the shared deny list.

---

## Low / cleanup

- **N-1 — `ensure_vfs_level` fast path requires `level.ai`:** `backend/db0_vfs.py:1401–1406` checks `level.cform` and `level.ai` although the docstring names more files and not every level variant has `level.ai`. If missing, every call reruns the mount path. Tie fast path to actually required files or document presence explicitly.
- **N-2 — `/api/pack_db` does not catch `TimeoutExpired`:** `backend/server.py:1879` calls `subprocess.run(..., timeout=120)` without local `try/except`; on timeout the generic handler returns 500 instead of a clear 504/message. The CLI may also leave an incomplete output archive; check return path and timeout case.
- **N-3 — `/api/save_ltx` is not transactional across both targets:** `backend/server.py:1686–1690` saves the project override first then writes the mount cache. If the second write fails, the route returns 500 (“LTX save failed”) although the override is already persisted. Either define order/rollback or surface partial success explicitly in the response.
- **N-4 — OGF upload in frontend:** `frontend/studio_v010_alpha.js:2495–2503` reads the whole file into an `ArrayBuffer`, builds a binary string byte-wise, and base64-encodes it. Large files are slow and memory-heavy; there is no client-side size check (server limits JSON body to 64 MiB, ~48 MiB file size after Base64 inflation). Check `file.size` up front and encode chunked/`FileReader`-based.
- **N-5 — Reused button ID in LTX override UI:** `frontend/index.html:4953` and `:4991` both use `id="ltxOverrideUndoBtn"`. Harmless today because `setLtxOverrideStatus` (`:4755–4760`) replaces the container via `innerHTML` and only one button exists. With multiple status messages in the future the ID collides; prefer a class or `data-action` with delegated handler.
- **N-6 — Unused/duplicate imports and `print`:** `backend/play_in_engine.py:9–13` imports `re` at the top and again `:24` `re, shutil`; `backend/texture_pipeline.py` uses `print` instead of `logger` for missing Pillow. Cosmetic but clean up for logging consistency.
- **N-7 — Test gaps for findings above:** Missing targeted regression tests for (a) `..` traversal in `export_bundle._ltx_file_path`, (b) `play_in_engine` with `anomaly_path`/`mo2_path` set (test currently patches `ROOT`/`UNPACKED_DIR`, `tests/test_paket_ar_honest_pie_models.py:45–51`), (c) CRC failure in `db0_vfs.extract_db0_entry`, (d) empty paths in `validate_paths`, (e) non-dict `quest_edits` on export, (f) cleanup of old files in export staging. Launcher tests are string-only assertions (`tests/test_launcher_hardening.py`).
- **N-8 — Local test environment:** The Python 3.14 test run reports an unclosed socket (`ResourceWarning`). CI covers only Python 3.10–3.12; `pyproject.toml` allows `>=3.10`. Either close socket/server test helpers cleanly or add 3.13/3.14 to the CI matrix. Fixed port in `tests/test_api_security.py` noted in `docs/AUDIT.md` remains a known flakiness risk.

---

## Positively confirmed patterns

- `path_security.safe_join` rejects absolute paths, backslash traversal, and symlink escapes reliably; `sanitize_component`, `validate_identifier`, `escape_lua_string`, `escape_xml_*`, `sanitize_ltx_value` are used consistently at most critical generation sites.
- `atomic_io` writes via temp file + `os.replace` by default; DB archives intentionally use `.bak` instead of `.db0.bak` to avoid hitting the engine glob.
- `export_bundle.save_ltx_override`/`collect_ltx_overrides` enforce size/count limits, reject symlinks, and handle corrupt/legacy overrides honestly; `quest_logic_service.build_moddb_addon_zip` validates before opening ZIPs and writes atomically.
- The frontend escapes user-influenced output almost everywhere via `escapeHtml`/`studioBackendError`; heuristic search for unprotected `innerHTML` interpolation found no clear XSS paths.
- Test suite and CI are above average for a project this size: 933 tests, syntax checks for Python/JS/inline HTML, release gate, and compilable launcher/CForm hardening tests.

## Prioritized recommendation

1. **Immediately:** Fix C-1 (traversal + regression tests) and address H-1/H-2; these three affect security boundary, game launch, and shipped mod content.
2. **Short term:** M-1 through M-4 (export robustness, settings validation, DB0 integrity) and M-6 (cloner validation/project scope).
3. **Then:** M-5, M-7, M-8, M-9 and close test gaps N-7; N-1 through N-6 as cleanup backlog.
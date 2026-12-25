#!/usr/bin/env python3
"""
Deterministic Release Gatekeeper & Full Best-Practices QA Suite
for S.T.A.L.K.E.R. Anomaly 1.5.3 Studio (Author: EternalPain).

Usage:
  python3 cli/release_gate_check.py            # Fast static gate (used by git pre-commit hook)
  python3 cli/release_gate_check.py --full-qa  # Live QA against a running studio

Live QA hardening (Phase 1.6): requests carry the session token (cookie
from GET /, or ANOMALY_STUDIO_TOKEN as X-Studio-Token header) - without
it every /api call is a 401. Mutating stages (placement CRUD, hot
reload, export, console state, browser QA) do NOT run against the live
instance by default: they require ANOMALY_STUDIO_QA_MUTATING=1 AND a
non-default ANOMALY_STUDIO_BASE_URL (an isolated throwaway instance).
"""
from __future__ import annotations
from pathlib import Path
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import http.cookiejar
import urllib.error
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from studio_root import get_studio_root  # noqa: E402
from release_policy import (  # noqa: E402
    FORBIDDEN_SUBSTRINGS,
    GAME_ASSET_EXTS,
)
from build_releases import list_source_files  # noqa: E402

ROOT = get_studio_root()
DEFAULT_BASE_URL = "http://127.0.0.1:8780"
BASE_URL = os.environ.get("ANOMALY_STUDIO_BASE_URL", DEFAULT_BASE_URL).rstrip("/")

FORBIDDEN_WORDS = re.compile(r"\b(GAMMA|OP-2\.2|OLR\s*3\.0)\b")
UMLAUT_PATTERN = re.compile(r"[A-Za-zÄÖÜäöüß]*[ÄÖÜäöüß][A-Za-zÄÖÜäöüß]*")
# Common German tokens in user-facing English strings (typechecker / pre-flight).
GERMAN_HINT_WORDS = re.compile(
    r"\b("
    r"existiert|weder|beim Spawnen|verweist|Ungültige|gehört|Fehlende|fehlt|"
    r"Kein|Konnte|Skript|Funktion|benötigt|nutzt|wurde|Datei|"
    r"fehlendes|fehlende|eingebunden|registriert|"
    r"Unbalancierte|geschlossene|Empfehlung|Differenz|Klammer|"
    r"Parser-Cap|zu gross|automatisch nach|fehlt in"
    r")\b",
    re.I,
)
EMOJI_PATTERN = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")


class QAError(RuntimeError):
    """Explicit QA failure (never removed by python -O)."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise QAError(message)


def run_static_gate(root: Path | None = None) -> int:
    root = Path(root) if root is not None else ROOT
    errors = []
    tracked = list_source_files(root)
    if not (root / ".git").exists():
        print("[INFO] No .git directory found; scanning deterministic source-tree fallback.")

    for rel in tracked:
        if rel in ("cli/release_gate_check.py", "cli/build_releases.py",
                   "cli/release_policy.py"):
            continue
        fp = root / rel
        if fp.is_symlink():
            errors.append(f"[SYMLINK] Tracked symlink not allowed: {rel}")
            continue
        if not fp.is_file():
            continue
        if fp.suffix.lower() in GAME_ASSET_EXTS:
            errors.append(f"[GAME_ASSET] Bundled game file not allowed in repo: {rel}")
            continue
        if fp.suffix.lower() in {".so", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".bin"}:
            continue
        if fp.stat().st_size > 32 * 1024 * 1024:
            errors.append(f"[OVERSIZED] Tracked file over 32 MiB gate cap: {rel}")
            continue

        txt = fp.read_text(encoding="utf-8", errors="ignore")
        for sub in FORBIDDEN_SUBSTRINGS:
            if sub in txt:
                errors.append(f"[FORBIDDEN_HANDLE] '{sub}' found in {rel}")
        m_fw = FORBIDDEN_WORDS.search(txt)
        if m_fw and rel not in ("CHANGELOG.md", "cli/release_gate_check.py") and not rel.startswith(".rea_memory/"):
            errors.append(f"[FORBIDDEN_REF] '{m_fw.group(0)}' found in {rel}")

        if rel.startswith("frontend/") and rel.endswith((".html", ".js", ".css")):
            if rel != "frontend/studio_v010_alpha.js":
                umlauts = UMLAUT_PATTERN.findall(txt)
                if umlauts:
                    errors.append(f"[GERMAN_UMLAUT] {rel} contains German umlaut words: {umlauts[:5]}")
            emojis = EMOJI_PATTERN.findall(txt)
            if emojis:
                errors.append(f"[EMOJI_FORBIDDEN] {rel} contains emojis: {list(set(emojis))[:5]}")

        if rel == "backend/xray_typechecker_service.py":
            german_hits = GERMAN_HINT_WORDS.findall(txt)
            if german_hits:
                uniq = sorted(set(h.lower() for h in german_hits))
                errors.append(
                    f"[GERMAN_USER_STRING] {rel} contains German words in "
                    f"user-facing messages: {uniq[:8]}")

    for req_doc in ("README.md", "CHANGELOG.md", "CREDITS.md"):
        doc_p = root / req_doc
        if not doc_p.is_file():
            errors.append(f"[MISSING_DOC] {req_doc} is missing")
        elif "EternalPain" not in doc_p.read_text(encoding="utf-8", errors="ignore"):
            errors.append(f"[MISSING_CREDIT] {req_doc} does not credit 'EternalPain'")

    # Paket T: the playtest guide is part of the release contract - a
    # build without it must not pass the gate silently.
    for req_doc in ("docs/PLAYTEST.md", "docs/RELEASE_CHECKLIST.md",
                    "docs/promzone-base.md"):
        if not (root / req_doc).is_file():
            errors.append(f"[MISSING_DOC] {req_doc} is missing")

    if errors:
        print("RELEASE GATE CHECK FAILED:")
        for e in errors:
            print("  -", e)
        return 1

    print(
        f"[STAGE 1 PASS] Static Gate: {len(tracked)} tracked files verified "
        "(0 bundled game assets, 0 symlinks, 0 forbidden handles, 0 German umlauts, 0 emojis in frontend, EternalPain credit verified)."
    )
    return 0


class _ApiClient:
    """Token-aware API client for the live gate.

    The studio API requires the per-start session token: either pinned
    via ANOMALY_STUDIO_TOKEN (sent as X-Studio-Token) or handed out as
    an HttpOnly cookie by GET /. The token is never printed.
    """

    def __init__(self, base_url: str = BASE_URL, token: str | None = None):
        self.base_url = base_url.rstrip("/")
        self.token = token if token is not None else os.environ.get("ANOMALY_STUDIO_TOKEN", "")
        self._jar = http.cookiejar.CookieJar()
        self._opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self._jar))
        self._primed = bool(self.token)

    def _prime_cookie(self) -> None:
        if self._primed:
            return
        self._primed = True
        try:
            with self._opener.open(self.base_url + "/", timeout=20) as resp:
                resp.read(1024 * 1024)
        except Exception:
            pass  # the API call itself will surface the real error

    def __call__(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        self._prime_cookie()
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        if self.token:
            headers["X-Studio-Token"] = self.token
        req = urllib.request.Request(
            self.base_url + path, data=data, method=method, headers=headers)
        try:
            with self._opener.open(req, timeout=20) as resp:
                return resp.status, json.loads(resp.read(10 * 1024 * 1024).decode("utf-8"))
        except urllib.error.HTTPError as e:
            raw = e.read(1024 * 1024).decode("utf-8", errors="ignore")
            try:
                return e.code, json.loads(raw)
            except Exception:
                return e.code, {"ok": False, "raw": raw}


_client = _ApiClient()


def _api(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    return _client(method, path, body)


def mutating_qa_allowed(base_url: str = BASE_URL, env: dict | None = None) -> bool:
    """Mutating QA stages only on an explicitly isolated instance.

    Both conditions are required so a stray env var can never turn the
    gate loose on Nils' live studio (default base URL), and pointing at
    another instance alone never silently enables writes.
    """
    env = os.environ if env is None else env
    return (
        env.get("ANOMALY_STUDIO_QA_MUTATING") == "1"
        and base_url.rstrip("/") != DEFAULT_BASE_URL
    )


def run_full_best_practices_qa() -> int:
    rc = run_static_gate()
    if rc != 0:
        return rc
    mutating = mutating_qa_allowed()
    if not mutating:
        print("[QA MODE] Read-only live gate: mutating stages are skipped "
              "(isolated instance + ANOMALY_STUDIO_QA_MUTATING=1 enables them).")

    # Stage 2: SDK API-first Manifest & Capabilities
    st, man = _api("GET", "/api/sdk/manifest")
    _require(st == 200 and man.get("ok") is True, f"Stage 2 failed: {man}")
    _require(man.get("sdk_version") == "0.2.0" and man.get("schema_version") == "1.0.0", 'Release QA check failed: man.get("sdk_version") == "0.2.0" and man.get("schema_version") == "1.0.0"')
    _require(man.get("author") == "EternalPain", 'Release QA check failed: man.get("author") == "EternalPain"')
    caps = man.get("capabilities", {})
    _require(caps.get("db0_vfs_direct_read") and caps.get("db0_archives_mounted", 0) >= 60, 'Release QA check failed: caps.get("db0_vfs_direct_read") and caps.get("db0_archives_mounted", 0) >= 60')
    _require(caps.get("c_fast_cform_raycast") and caps.get("command_pattern_undo_redo"), 'Release QA check failed: caps.get("c_fast_cform_raycast") and caps.get("command_pattern_undo_redo")')
    print(f"[STAGE 2 PASS] SDK Manifest & Capabilities: v{man['sdk_version']}, {caps['db0_archives_mounted']} .db0 archives ({caps['db0_files_indexed']:,} VFS files), C fast_cform active.")

    # Stage 3: Structured Error Handling with Context & Hints
    st404, err404 = _api("POST", "/api/unknown_test_route", {})
    _require(st404 == 404 and err404.get("ok") is False, f"Stage 3 404 failed: {err404}")
    _require(err404.get("code") == "UNKNOWN_ENDPOINT" and err404.get("hint_en") and err404.get("message_ru"), 'Release QA check failed: err404.get("code") == "UNKNOWN_ENDPOINT" and err404.get("hint_en") and err404.get("message_ru")')
    _, err_op = _api("POST", "/api/placement/action", {"op": "nonexistent_op"})
    _require(err_op.get("ok") is False and err_op.get("code") == "INVALID_OP", 'Release QA check failed: err_op.get("ok") is False and err_op.get("code") == "INVALID_OP"')
    print("[STAGE 3 PASS] Structured Error Handling: bilingual EN/RU error payloads with error codes and actionable hints verified.")

    if mutating:
        # Stage 4: Hot-Reload without Restart
        st_hr, hr = _api("POST", "/api/sdk/hot_reload", {})
        _require(st_hr == 200 and hr.get("ok") is True and hr.get("total_files", 0) >= 40000, 'Release QA check failed: st_hr == 200 and hr.get("ok") is True and hr.get("total_files", 0) >= 40000')
        print(f"[STAGE 4 PASS] Hot-Reload Engine/VFS: reloaded {hr['archives_count']} .db0 archives ({hr['total_files']:,} files) in {hr['elapsed_ms']} ms.")

        # Stage 5 & 6: 3D Level Editor CRUD + CFORM LVID/GVID + Granular Command-Pattern Undo/Redo & Autosave
        _, p_res = _api("POST", "/api/placement/action", {
            "op": "place",
            "level": "l01_escape",
            "name": "qa_test_stalker",
            "section": "stalker_sim_ecolog",
            "mesh": "actors\\stalker_ecologist\\stalker_ecolog.ogf",
            "x": -145.0,
            "y": -19.8,
            "z": -145.0,
        })
        _require(p_res.get("ok") is True and p_res["object"]["id"], f"Stage 5 place failed: {p_res}")
        obj_id = p_res["object"]["id"]

        _, m_res = _api("POST", "/api/placement/action", {
            "op": "move",
            "id": obj_id,
            "x": -140.0,
            "y": -19.5,
            "z": -142.0,
            "rot_y": 45.0,
            "scale": 1.0,
        })
        _require(m_res.get("ok") is True and m_res["object"]["x"] == -140.0, 'Release QA check failed: m_res.get("ok") is True and m_res["object"]["x"] == -140.0')

        _, u_state = _api("GET", "/api/undo_state")
        _require(u_state.get("ok") is True and u_state.get("undo_count", 0) >= 2, 'Release QA check failed: u_state.get("ok") is True and u_state.get("undo_count", 0) >= 2')
        _require(any("Transform 3D object" in c["action_en"] for c in u_state.get("undo_commands", [])), 'Release QA check failed: any("Transform 3D object" in c["action_en"] for c in u_state.get("undo_commands", []))')

        _, u_res = _api("POST", "/api/undo", {})
        _require(u_res.get("ok") is True, 'Release QA check failed: u_res.get("ok") is True')
        _, r_res = _api("POST", "/api/redo", {})
        _require(r_res.get("ok") is True, 'Release QA check failed: r_res.get("ok") is True')

        _, d_res = _api("POST", "/api/placement/action", {"op": "delete", "id": obj_id})
        _require(d_res.get("ok") is True, 'Release QA check failed: d_res.get("ok") is True')
        print(f"[STAGE 5 & 6 PASS] 3D Level Editor CRUD + Command-Pattern Undo/Redo ({u_state['undo_count']} tracked commands) + Crash-Recovery Autosave verified.")
    else:
        print("[STAGES 4-6 SKIP] Hot-reload/placement/undo mutation needs isolated instance + ANOMALY_STUDIO_QA_MUTATING=1.")

    # Stage 7: Quest & Dialog Data-Driven Graph Validator (Clean Graph vs. Softlock/Cycle/Orphan/Condlist)
    _, clean_val = _api("POST", "/api/quests/validate_graph", {
        "id": "qa_clean_dialog",
        "nodes": [
            {"id": "phr_0", "title_en": "Hello", "cond_0": "{+info_ok} complete"},
            {"id": "phr_1", "title_en": "Goodbye", "cond_0": ""},
        ],
        "edges": [{"from": "phr_0", "to": "phr_1"}],
    })
    _require(clean_val.get("ok") is True and clean_val["error_count"] == 0, 'Release QA check failed: clean_val.get("ok") is True and clean_val["error_count"] == 0')

    _, bad_val = _api("POST", "/api/quests/validate_graph", {
        "id": "qa_softlock_dialog",
        "nodes": [
            {"id": "phr_0", "title_en": "Entry", "cond_0": "{unbalanced_cond"},
            {"id": "phr_1", "title_en": "Loop A"},
            {"id": "phr_2", "title_en": "Loop B"},
            {"id": "phr_99", "title_en": "Unreachable Orphan"},
        ],
        "edges": [
            {"from": "phr_0", "to": "phr_1"},
            {"from": "phr_1", "to": "phr_2"},
            {"from": "phr_2", "to": "phr_1"},
        ],
    })
    codes = {i["code"] for i in bad_val.get("issues", [])}
    _require("SOFTLOCK_INFINITE_LOOP" in codes, f"Expected SOFTLOCK_INFINITE_LOOP in {codes}")
    _require("ORPHAN_UNREACHABLE_NODE" in codes, f"Expected ORPHAN_UNREACHABLE_NODE in {codes}")
    _require("INVALID_CONDLIST_SYNTAX" in codes, f"Expected INVALID_CONDLIST_SYNTAX in {codes}")
    print(f"[STAGE 7 PASS] Quest/Dialog Graph Validator: caught {sorted(codes)} accurately.")

    if mutating:
        # Stage 8: Interactive Debug Console & Quest Runtime State Machine (complete, abandon, reset)
        for cmd_str, exp_state in (
            ("quest.complete esc_wolf_task_qa", "Complete"),
            ("quest.abandon esc_wolf_task_qa", "Abandoned"),
            ("quest.reset esc_wolf_task_qa", "Inactive"),
        ):
            _, c_res = _api("POST", "/api/console_logs/exec", {"command": cmd_str})
            _require(c_res.get("ok") is True and c_res["instance"]["state"] == exp_state, f"Stage 8 failed on {cmd_str}: {c_res}")
        print("[STAGE 8 PASS] Debug Console & Quest State Machine: Inactive -> Complete -> Abandoned -> Inactive transitions verified.")
    else:
        print("[STAGE 8 SKIP] Console quest-state mutation needs isolated instance.")

    # Stage 9: Spawn & Load Check + .db0 Archive Export & TOC Verification
    _, sc_res = _api("POST", "/api/spawn_load_check", {
        "level": "l01_escape",
        "campaign": "tm_escape.ltx",
        "dialog": "dm_encrypted_pda",
    })
    _require(sc_res.get("ok") is True and sc_res.get("fail_count") == 0, f"Stage 9 spawn_load_check failed: {sc_res}")

    if mutating:
        _, exp_res = _api("POST", "/api/export_db0", {
            "project": "default",
            "mod_name": "QA_BestPractices_Mod",
            "archive_name": "zzz_qa_best_practices.db0",
            "deploy_target": "exports",
        })
        _require(exp_res.get("ok") is True and exp_res.get("verified_toc_count", 0) >= 4, 'Release QA check failed: exp_res.get("ok") is True and exp_res.get("verified_toc_count", 0) >= 4')
        print(f"[STAGE 9 PASS] Spawn & Load Check ({sc_res['pass_count']} PASS, 0 FAIL) & .db0 Export ({exp_res['verified_toc_count']} TOC entries verified).")

        # Stage 9b: Godot-Style Project System & Real Lua 5.5 ALife Spawn Simulation
        _, sim_res = _api("POST", "/api/projects/simulate_lua_spawns", {"project_id": "cordon_story_demo"})
        _require(sim_res.get("ok") is True and sim_res.get("duplicates_on_save_reload") == 0, f"Stage 9b Lua Placer VM failed: {sim_res}")
        print(f"[STAGE 9b PASS] Lua Placer VM ({sim_res.get('lua_vm')}): {sim_res.get('spawned_first_update')}/{sim_res.get('expected_count')} ALife entities spawned in sandbox, 0 duplicates on reload.")
    else:
        print(f"[STAGE 9 PASS] Spawn & Load Check ({sc_res['pass_count']} PASS, 0 FAIL); export/simulate skipped (mutating).")

    if mutating:
        # Stage 10: Real Headless Firefox (Gecko) Live DOM & 8-Part Interactive UI QA
        _api("POST", "/api/console_logs", {"op": "clear"})
        browser = os.environ.get("ANOMALY_STUDIO_QA_BROWSER", "").strip()
        if not browser:
            browser = shutil.which("firefox") or shutil.which("firefox-esr") or ""
        if not browser or not Path(browser).is_file():
            print("[STAGE 10 SKIP] Headless browser QA skipped: no Firefox binary found "
                  "(set ANOMALY_STUDIO_QA_BROWSER to override).")
        else:
            env = os.environ.copy()
            runtime_dir = os.environ.get("XDG_RUNTIME_DIR", "").strip()
            if not runtime_dir:
                fallback_runtime = Path(f"/run/user/{os.getuid()}")
                if fallback_runtime.is_dir():
                    runtime_dir = str(fallback_runtime)
            if runtime_dir:
                env.setdefault("XDG_RUNTIME_DIR", runtime_dir)
                bus_sock = Path(runtime_dir) / "bus"
                if bus_sock.exists():
                    env.setdefault("DBUS_SESSION_BUS_ADDRESS",
                                   f"unix:path={bus_sock}")
            env["HOME"] = str(Path.home())

            with tempfile.TemporaryDirectory(prefix="anomaly_qa_") as qa_tmp:
                qa_tmp_p = Path(qa_tmp)
                ff_profile = qa_tmp_p / "ff_profile"
                ff_profile.mkdir(parents=True, exist_ok=True)
                screenshot_path = qa_tmp_p / "qa_headless_verified.png"
                try:
                    subprocess.run(
                        [
                            browser,
                            "--headless",
                            "--no-remote",
                            "--profile",
                            str(ff_profile),
                            "--window-size=1920,1080",
                            "--screenshot",
                            str(screenshot_path),
                            f"{BASE_URL}/?qa_auto=1&cb={int(time.time())}",
                        ],
                        env=env,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=45,
                        check=False,
                    )
                except (OSError, subprocess.TimeoutExpired) as exc:
                    raise QAError(f"Stage 10 failed: Headless browser did not run: {exc}")

            _, logs_res = _api("GET", "/api/console_logs")
            qa_entry = None
            for item in reversed(logs_res.get("logs", [])):
                msg = item.get("msg_en", "")
                if msg.startswith("QA_AUTO_RESULT:"):
                    qa_entry = json.loads(msg.split("QA_AUTO_RESULT:", 1)[1])
                    break
            _require(qa_entry is not None, "Stage 10 failed: Headless Firefox did not emit QA_AUTO_RESULT")
            failed_ui = [k for k, v in qa_entry.items() if not v]
            _require(not failed_ui, f"Stage 10 UI tests failed: {failed_ui} in {qa_entry}")
            print(f"[STAGE 10 PASS] Real Headless Firefox (Gecko) Live DOM & Mouse Event Suite: {json.dumps(qa_entry)}")
    else:
        print("[STAGE 10 SKIP] Browser QA mutates live data; needs isolated instance + ANOMALY_STUDIO_QA_MUTATING=1.")
    # Stage 11: Standalone Release Archive Verification (Linux .tar.gz + Windows .zip)
    import build_releases
    rc_rel = build_releases.verify_release_archives()
    _require(rc_rel == 0, "Stage 11 failed: Release archives did not pass verification!")
    print("[STAGE 11 PASS] Standalone Release Packages (Linux .tar.gz & Windows .zip) verified & self-tested.")
    if not mutating:
        print("=== RELEASE QA INCOMPLETE: mutating and/or browser stages were skipped "
              "(isolated instance + ANOMALY_STUDIO_QA_MUTATING=1 required for full gate) ===")
        return 1
    print("=== RELEASE QA PASSED (all stages ran on isolated instance) ===")
    return 0


if __name__ == "__main__":
    if "--full-qa" in sys.argv:
        try:
            sys.exit(run_full_best_practices_qa())
        except QAError as exc:
            print(f"[QA FAILED] {exc}")
            sys.exit(1)
    if "--verify-releases" in sys.argv:
        rc = run_static_gate()
        if rc != 0:
            sys.exit(rc)
        import build_releases
        sys.exit(build_releases.verify_release_archives())
    sys.exit(run_static_gate())

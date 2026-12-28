"""Export/preflight route group (M2.2).

Owns: POST /api/spawn_load_check, POST /api/export_db0, POST /api/pack_db,
      POST /api/preflight (M3.5 unified pre-flight check).
Logic delegated to export_service / v010_core_service; pack_db spawns the
anomaly_db_tool subprocess and maps timeouts to HTTP 504.
"""
from __future__ import annotations

import subprocess
import sys

from path_security import sanitize_component, safe_join
from studio_context import STUDIO_DIR, _contained
from atomic_io import atomic_write_bytes
import v010_core_service
import quest_logic_service
import export_service


def _root():
    """Lazy server.ROOT so tests patching server.ROOT apply to pack_db."""
    import server as _server  # noqa: PLC0415
    return _server.ROOT


def _unpacked_dir():
    """Lazy server.UNPACKED_DIR so tests patching server.UNPACKED_DIR apply."""
    import server as _server  # noqa: PLC0415
    return _server.UNPACKED_DIR


def handle_get(handler, path, qs) -> bool:
    return False


def handle_post(handler, path, body) -> bool:
    if path == "/api/spawn_load_check":
        res = v010_core_service.run_spawn_and_load_check(
            body, quest_logic_mod=quest_logic_service)
        # Malformed request fields: a structured 400 instead of the
        # generic 500 an unhandled TypeError/AttributeError would produce.
        if isinstance(res, dict) and res.get("code") == "INVALID_INPUT":
            handler.send_json(res, 400)
            return True
        if isinstance(res, dict) and res.get("ok") is False:
            res = dict(res)
            res.setdefault("blockers", [])
            if not res.get("blockers"):
                fail_msgs = [
                    c.get("msg_en") or c.get("code", "FAIL")
                    for c in (res.get("checks") or [])
                    if c.get("status") == "FAIL"
                ]
                if fail_msgs:
                    res["blockers"] = fail_msgs
                elif res.get("error"):
                    res["blockers"] = [str(res["error"])]
        handler.send_json(res, 200)
        return True

    if path == "/api/export_db0":
        # M3.5: run the unified pre-flight check first and only pack a
        # clean archive.  A failing pre-flight returns its combined
        # per-domain report (quests / spawns / bundle / assets) with an
        # honest 400 so no unverified .db0 is ever produced.
        pre = export_service.run_preflight_check(body)
        if not pre.get("ok"):
            handler.send_json(pre, 400)
            return True
        res = v010_core_service.export_project_to_db0(body)
        handler.send_json(
            res, 200 if res.get("ok")
            else int(res.get("http_status") or 400))
        return True

    if path == "/api/preflight":
        # M3.5 unified pre-flight: dry-run validation gate, no writes, no pack.
        res = export_service.run_preflight_check(body)
        handler.send_json(res, 200 if res.get("ok") else 400)
        return True

    if path == "/api/pack_db":
        # M3.5: same unified pre-flight gate as export_db0 / export_mod so
        # invalid trees cannot be silently packed into a .db0 archive.
        pre = export_service.run_preflight_check(body)
        if not pre.get("ok"):
            handler.send_json(pre, 400)
            return True
        src_folder = str(body.get("source_folder", "configs"))
        out_name = sanitize_component(
            body.get("output_name", "zzz_anomaly_studio_patch.db0"))
        if not out_name.lower().endswith(".db0"):
            out_name += ".db0"
        unpacked = _unpacked_dir()
        root = _root()
        src_dir = (_contained(unpacked, src_folder)
                   or _contained(root / "projects", src_folder))
        if src_dir is None or not src_dir.is_dir():
            handler.send_json(
                {"ok": False,
                 "error": "source_folder must be inside the studio "
                          "VFS/projects tree"}, 400)
            return True
        out_path = safe_join(root / "mods", out_name)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            sys.executable,
            str(STUDIO_DIR / "cli" / "anomaly_db_tool.py"),
            "pack",
            str(src_dir),
            str(out_path),
        ]
        try:
            res = subprocess.run(
                cmd, capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=120)
        except subprocess.TimeoutExpired:
            handler.send_json({
                "ok": False,
                "code": "PACK_TIMEOUT",
                "error": "DB0 packing timed out after 120 seconds",
                "output_path": str(out_path),
            }, 504)
            return True
        except OSError as exc:
            handler.send_json({
                "ok": False,
                "code": "PACK_FAILED",
                "error": f"Could not start DB0 packer: {exc}",
                "output_path": str(out_path),
            }, 500)
            return True
        handler.send_json({
            "ok": res.returncode == 0,
            "stdout": res.stdout,
            "stderr": res.stderr,
            "output_path": str(out_path),
        })
        return True

    return False

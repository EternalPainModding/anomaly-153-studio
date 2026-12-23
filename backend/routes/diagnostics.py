"""Diagnostics route group (M2.2).

Owns: SDK manifest, undo state, QA gate hold endpoints, console logs (GET/clear/append),
autosave GET, and sdk07/particles read routes.  Each handler sends its own JSON
response via the request ``handler`` and returns ``True`` when handled.
"""
from __future__ import annotations

import json
import time

from cform_service import FAST_CFORM_LIB, FAST_CFORM_SO
from studio_context import INDEX_DIR, ROOT
import project_scope
import autosave_service
import v010_core_service
import debug_console_service  # noqa: E402  (M2.1 debug console; /api/console_logs/exec delegates here)


def _gif_payload() -> bytes:
    return (
        b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!"
        b"\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00"
        b"\x00\x02\x02D\x01\x00;"
    )


def _boot_id() -> str:
    """SERVER_BOOT_ID lives in server.py; fetched lazily to avoid a circular
    import (server.py imports this package)."""
    import server  # noqa: PLC0415  (deferred until first call)

    return getattr(server, "SERVER_BOOT_ID", "")


def _index_dir():
    """INDEX_DIR is re-exported on server.py; fetched lazily so tests that patch
    ``server.INDEX_DIR`` take effect (server.py imports this package)."""
    import server as _server  # noqa: PLC0415  (deferred until first call)
    return _server.INDEX_DIR


def _qa_enabled() -> bool:
    """QA_ENABLED lives in server.py; fetched lazily so tests that patch
    ``server.QA_ENABLED`` take effect (server.py imports this package)."""
    import server as _server  # noqa: PLC0415  (deferred until first call)

    return getattr(_server, "QA_ENABLED", False)


def handle_get(handler, path, qs) -> bool:
    if path == "/api/sdk/manifest":
        handler.send_json(
            v010_core_service.get_sdk_manifest(
                has_fast_cform=(FAST_CFORM_LIB is not None or FAST_CFORM_SO.is_file())
            )
        )
        return True

    if path == "/api/undo_state":
        handler.send_json(autosave_service.get_undo_history_state())
        return True

    if path == "/api/autosave":
        proj = qs.get("project", ["default"])[0]
        st_data = autosave_service.load_autosave_state(proj)
        handler.send_json(
            {
                "ok": True,
                "state": st_data,
                "undo_count": len(autosave_service.UNDO_STACK),
                "redo_count": len(autosave_service.REDO_STACK),
            }
        )
        return True

    if path == "/api/qa_hold_until_done":
        if not _qa_enabled():
            handler._qa_gate()
            return True
        t0 = time.time()
        init_logs = v010_core_service.get_logs(since_id=0).get("logs", [])
        max_init_id = max(
            (int(it.get("id", 0)) for it in init_logs), default=0
        )
        wait_sec = handler.parse_float(qs, "wait", 35.0, min_value=0.0, max_value=60.0)
        if wait_sec is None:
            return True
        only_timer = qs.get("timer_only", ["0"])[0] == "1"
        while time.time() - t0 < wait_sec:
            if not only_timer:
                logs = v010_core_service.get_logs(
                    since_id=max_init_id
                ).get("logs", [])
                if any("QA_AUTO_" in (it.get("msg_en") or "") for it in logs):
                    time.sleep(0.5)
                    break
            time.sleep(0.15)
        gif = _gif_payload()
        handler.send_response(200)
        handler.send_header("Content-Type", "image/gif")
        handler.send_header("Content-Length", str(len(gif)))
        handler.end_headers()
        try:
            handler.wfile.write(gif)
        except (BrokenPipeError, ConnectionResetError):
            pass
        return True

    if path == "/api/qa_hold":
        if not _qa_enabled():
            handler._qa_gate()
            return True
        time.sleep(25)
        handler.send_response(204)
        handler.end_headers()
        return True

    if path == "/api/console_logs":
        since_id = handler.parse_int(qs, "since_id", 0, min_value=0)
        if since_id is None:
            return True
        level_filter = qs.get("level", ["ALL"])[0]
        logs_payload = v010_core_service.get_logs(
            since_id=since_id, level_filter=level_filter
        )
        logs_payload["boot_id"] = _boot_id()
        handler.send_json(logs_payload)
        return True

    if path in ("/api/sdk07/inspect", "/api/sdk07/validate"):
        handler._unavailable("sdk07")
        return True

    if path == "/api/sdk07/overview":
        idx_p = ROOT / "index" / "sdk07_parity_index.json"
        if idx_p.is_file():
            handler.send_json(
                json.loads(idx_p.read_text(encoding="utf-8"))
            )
        else:
            handler._unavailable("sdk07")
        return True

    if path == "/api/particles":
        handler.send_json(_particles_catalog_payload())
        return True

    return False


def handle_post(handler, path, body) -> bool:
    if path == "/api/sdk/hot_reload":
        handler.send_json(v010_core_service.perform_hot_reload())
        return True

    if path == "/api/qa_browser_report":
        if not _qa_enabled():
            handler._qa_gate()
            return True
        from pathlib import Path  # noqa: PLC0415

        Path("/tmp/studio_qa_browser_report.json").write_text(
            json.dumps(body, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        handler.send_json({"ok": True})
        return True

    if path == "/api/console_logs/exec":
        if not _qa_enabled():
            return False
        res = debug_console_service.execute_debug_console_command(
            body.get("command", "")
        )
        handler.send_json(res, 200 if res.get("ok") else 400)
        return True

    if path == "/api/console_logs/clear":
        handler.send_json(v010_core_service.clear_logs())
        return True

    if path in ("/api/console_logs/append", "/api/console/log"):
        entry = v010_core_service.append_log(
            body.get("level", "INFO"),
            body.get("msg_en", ""),
            body.get("msg_ru", ""),
            category=body.get("category") or body.get("source", "ui"),
            details=body.get("details"),
        )
        handler.send_json({"ok": True, "entry": entry})
        return True

    if path == "/api/autosave":
        import autosave_service  # noqa: PLC0415 — live M2.4 path

        res = autosave_service.save_autosave_payload(body)
        handler.send_service_json(res)
        return True

    if path == "/api/undo":
        import autosave_service  # noqa: PLC0415

        guard = autosave_service.check_payload_project_guard(
            body if isinstance(body, dict) else {})
        if guard is not None:
            handler.send_json(guard, 409)
            return True
        res = autosave_service.perform_undo()
        handler.send_json(res, 200 if res.get("ok") else 400)
        return True

    if path == "/api/redo":
        import autosave_service  # noqa: PLC0415

        guard = autosave_service.check_payload_project_guard(
            body if isinstance(body, dict) else {})
        if guard is not None:
            handler.send_json(guard, 409)
            return True
        res = autosave_service.perform_redo()
        handler.send_json(res, 200 if res.get("ok") else 400)
        return True

    if path == "/api/save_particle":
        from atomic_io import atomic_write_text  # noqa: PLC0415

        pname = body.get("name", "")
        if not isinstance(pname, str) or not pname.strip():
            handler.send_json(
                {"ok": False, "code": "BAD_REQUEST",
                 "error": "Particle 'name' is required"}, 400)
            return True
        pname = pname.strip()
        custom_p = _index_dir() / "particles_custom.json"
        import server as _server  # noqa: PLC0415

        with _server._SPAWN_WRITE_LOCK:
            try:
                ov = (
                    json.loads(custom_p.read_text(encoding="utf-8"))
                    if custom_p.is_file() else {})
            except Exception:
                handler.send_json(
                    {"ok": False, "code": "PARTICLE_STORE_CORRUPT",
                     "error": "particles_custom.json is corrupt; "
                              "refusing to overwrite it"}, 500)
                return True
            if not isinstance(ov, dict):
                handler.send_json(
                    {"ok": False, "code": "PARTICLE_STORE_CORRUPT",
                     "error": "particles_custom.json is not an object; "
                              "refusing to overwrite it"}, 500)
                return True
            active_project = project_scope.active_project_id()
            if any(isinstance(v, dict)
                   and project_scope.entry_project(v) is None
                   for v in ov.values()):
                project_scope.backup_before_migration(custom_p)
                project_scope.migrate_legacy_entries(
                    ov.values(), active_project)
            stored_particle = dict(body)
            stored_particle[project_scope.PROJECT_TAG] = active_project
            ov[pname] = stored_particle
            custom_p.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(
                custom_p, json.dumps(ov, indent=2, ensure_ascii=False),
                backup=True)
        handler.send_json({"ok": True, "name": pname})
        return True

    return False


# ---------------------------------------------------------------------------
# Shared helpers (moved out of server.py so every route group can reuse them).
# ---------------------------------------------------------------------------


def _particles_catalog_payload(index_dir=None):
    """Particle catalog + saved preview-preset overrides (moved from server.py)."""
    from pathlib import Path

    idx = Path(index_dir) if index_dir is not None else INDEX_DIR
    p_idx = idx / "particles_index.json"
    data = (
        json.loads(p_idx.read_text(encoding="utf-8"))
        if p_idx.is_file()
        else {"total": 0, "categories": [], "particles": []}
    )
    if not isinstance(data, dict) or not isinstance(data.get("particles"), list):
        raise ValueError("particles_index.json is not a catalog object")
    custom_p = idx / "particles_custom.json"
    if custom_p.is_file():
        try:
            ov = json.loads(custom_p.read_text(encoding="utf-8"))
            if not isinstance(ov, dict):
                raise ValueError("particles_custom.json is not an object")
            ov = project_scope.scoped_mapping(
                ov, project_scope.active_project_id()
            )
            for particle in data["particles"]:
                if not isinstance(particle, dict):
                    continue
                name = particle.get("name")
                if name in ov and isinstance(ov[name], dict):
                    merged = {
                        k: v
                        for k, v in ov[name].items()
                        if k != project_scope.PROJECT_TAG
                    }
                    particle.update(merged)
        except Exception as exc:
            data["custom_overrides_warning"] = (
                "Saved particle preview presets could not be loaded "
                f"({type(exc).__name__}: {exc}); showing the plain "
                "catalog without them. The preset file was not "
                "changed."
            )
    return data

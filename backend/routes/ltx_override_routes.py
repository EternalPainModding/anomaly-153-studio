"""LTX override HTTP handlers (M2.2 split).

GET/POST routes for overrides list/diff/read, save, delete/restore, and
``/api/ltx/validate``. Section validation logic lives in
``ltx_section_validation.py``.
"""
from __future__ import annotations

import logging
from urllib.parse import unquote

from path_security import PathTraversalError, safe_join
import export_bundle
import project_scope
import config_index_service

from . import ltx_section_validation as ltx_val


def _root():
    """ROOT lives in server.py (imported from studio_context); fetched lazily
    so tests that patch server.ROOT take effect (server.py imports this package)."""
    import server as _server  # noqa: PLC0415  (deferred until first call)
    return _server.ROOT


def _unpacked_dir():
    """UNPACKED_DIR lives in server.py (imported from studio_context); fetched
    lazily so tests that patch server.UNPACKED_DIR take effect."""
    import server as _server  # noqa: PLC0415  (deferred until first call)
    return _server.UNPACKED_DIR


def handle_get(handler, path, qs) -> bool:
    if path == "/api/ltx_overrides":
        active_project = project_scope.active_project_id()
        collected = export_bundle.collect_ltx_overrides(_root(), active_project)
        handler.send_json(
            {
                "ok": not collected["errors"],
                "project": active_project,
                "count": len(collected["files"]),
                "files": [
                    {k: f[k] for k in ("path", "export_path", "bytes", "has_original")}
                    for f in collected["files"]
                ],
                "errors": collected["errors"],
                "storage": export_bundle.ltx_override_storage(_root(), active_project),
            }
        )
        return True

    if path == "/api/ltx_overrides/diff":
        rel = (qs.get("path", [""])[0] or "").strip()
        if not rel:
            handler.send_json(
                {
                    "ok": False,
                    "code": "BAD_REQUEST",
                    "error": "'path' query parameter is required",
                },
                400,
            )
            return True
        active_project = project_scope.active_project_id()
        try:
            result = export_bundle.ltx_override_diff(_root(), active_project, rel)
        except export_bundle.LtxOverrideNotFound as exc:
            handler.send_json(
                {
                    "ok": False,
                    "code": "LTX_OVERRIDE_NOT_FOUND",
                    "error": str(exc),
                },
                404,
            )
            return True
        except (ValueError, PathTraversalError) as exc:
            handler.send_json(
                {
                    "ok": False,
                    "code": "INVALID_LTX_PATH",
                    "error": str(exc),
                },
                400,
            )
            return True
        result["ok"] = True
        handler.send_json(result)
        return True

    if path.startswith("/api/ltx/"):
        rel = unquote(path[len("/api/ltx/"):])
        try:
            ltx_path = safe_join(_unpacked_dir() / "configs", rel)
        except PathTraversalError:
            handler.send_json(
                {
                    "ok": False,
                    "code": "INVALID_LTX_PATH",
                    "error": f"Invalid LTX path: {rel}",
                },
                400,
            )
            return True
        active_project = project_scope.active_project_id()
        override = export_bundle.load_ltx_override(_root(), active_project, rel)
        if override is not None:
            handler.send_json(
                {
                    "path": rel,
                    "content": override.decode("cp1251", "replace"),
                    "source": "project_override",
                    "project": active_project,
                    "export_path": f"gamedata/configs/{rel}",
                }
            )
            return True
        if not ltx_path.is_file():
            handler.send_json(
                {
                    "ok": False,
                    "code": "LTX_NOT_FOUND",
                    "error": f"LTX file not found in mounted data: {rel} "
                    "(base-game file? set the Anomaly path in Settings)",
                },
                404,
            )
            return True
        content = ltx_path.read_bytes().decode("cp1251", "replace")
        handler.send_json({"path": rel, "content": content, "source": "mounted"})
        return True

    return False


def handle_post(handler, path, body) -> bool:
    if path == "/api/ltx/validate":
        body = body or {}
        rel = body.get("path", "")
        content = body.get("content", "")
        if not isinstance(rel, str) or not isinstance(content, str):
            handler.send_json(
                {
                    "ok": False,
                    "code": "BAD_REQUEST",
                    "error": "'path' and 'content' must be strings",
                },
                400,
            )
            return True
        if not rel.lower().endswith(".ltx"):
            handler.send_json(
                {
                    "ok": False,
                    "code": "INVALID_LTX_PATH",
                    "error": "Only .ltx files can be validated here",
                },
                400,
            )
            return True
        try:
            safe_join(_unpacked_dir() / "configs", rel)
        except PathTraversalError:
            handler.send_json(
                {
                    "ok": False,
                    "code": "INVALID_LTX_PATH",
                    "error": f"Invalid LTX path: {rel}",
                },
                400,
            )
            return True
        configs_dir = _unpacked_dir() / "configs"
        try:
            scan = ltx_val.scan_base_config_sections(configs_dir)
        except OSError:
            scan = ltx_val._empty_base_scan()
        base_sections = scan["sections"]
        sections = ltx_val.parse_ltx_sections(content)
        conflicts, warnings = ltx_val.validate_ltx_content(
            rel, sections, scan, text=content)
        handler.send_json(
            {
                "ok": not conflicts,
                "path": rel,
                "conflicts": conflicts,
                "warnings": warnings,
                "sections": sections,
                "base_section_count": len(base_sections),
                "base_ltx_files_scanned": scan["ltx_files_scanned"],
                "base_scan_truncated": bool(scan.get("truncated", False)),
                "base_scan_truncated_reason": scan.get("truncated_reason"),
            }
        )
        return True

    if path == "/api/save_ltx":
        rel = body.get("path", "")
        content = body.get("content", "")
        if not isinstance(rel, str) or not isinstance(content, str):
            handler.send_json(
                {
                    "ok": False,
                    "code": "BAD_REQUEST",
                    "error": "'path' and 'content' must be strings",
                },
                400,
            )
            return True
        if not rel.lower().endswith(".ltx"):
            handler.send_json(
                {
                    "ok": False,
                    "code": "INVALID_LTX_PATH",
                    "error": "Only .ltx files can be saved here",
                },
                400,
            )
            return True
        try:
            ltx_path = safe_join(_unpacked_dir() / "configs", rel)
        except PathTraversalError:
            handler.send_json(
                {
                    "ok": False,
                    "code": "INVALID_LTX_PATH",
                    "error": "Invalid path",
                },
                400,
            )
            return True
        active_project = project_scope.active_project_id()
        try:
            # Strict cp1251 encode: never substitute "?" for characters the
            # X-Ray/LTX pipeline cannot represent.  A silent replacement
            # would corrupt the user's file while still reporting success.
            data = content.encode("cp1251")
        except UnicodeEncodeError as exc:
            char = content[exc.start] if exc.start < len(content) else ""
            handler.send_json(
                {
                    "ok": False,
                    "code": "LTX_ENCODING_NOT_REPRESENTABLE",
                    "error": (
                        "LTX content is not representable in cp1251 "
                        f"(offending character U+{ord(char):04X} at "
                        f"position {exc.start}); nothing was written"
                    ),
                    "http_status": 400,
                },
                400,
            )
            return True
        import server as _server  # noqa: PLC0415  (_SPAWN_WRITE_LOCK lives in server)

        try:
            original = None
            if (
                export_bundle.load_ltx_override(_root(), active_project, rel) is None
                and ltx_path.is_file()
                and not ltx_path.is_symlink()
            ):
                original = ltx_path.read_bytes()
            saved = export_bundle.save_ltx_override(
                _root(), active_project, rel, data, original=original
            )
        except (ValueError, PathTraversalError) as exc:
            handler.send_json(
                {
                    "ok": False,
                    "code": "INVALID_LTX_PATH",
                    "error": str(exc),
                },
                400,
            )
            return True
        except OSError as exc:
            handler.send_json(
                {
                    "ok": False,
                    "code": "LTX_SAVE_FAILED",
                    "error": f"LTX save failed: {exc}",
                },
                500,
            )
            return True
        cache_synced = True
        cache_error = None
        try:
            ltx_path.parent.mkdir(parents=True, exist_ok=True)
            _server.atomic_write_bytes(ltx_path, data, backup=True)
        except OSError as exc:
            cache_synced = False
            cache_error = str(exc)
            logging.getLogger(__name__).warning(
                "LTX override saved to project, but mount cache sync "
                "failed for %s: %s",
                rel,
                exc,
            )
        config_index_service.clear_cache()
        ltx_val.invalidate_base_section_scan_cache(_unpacked_dir() / "configs")
        response = {
            "ok": True,
            "path": rel,
            "bytes": saved["bytes"],
            "project": active_project,
            "export_path": saved["export_path"],
            "stored_in_project": True,
            "cache_synced": cache_synced,
        }
        if cache_error is not None:
            response["cache_error"] = cache_error
            response["warning"] = (
                "Saved to the project override, but the mount cache "
                f"could not be updated: {cache_error}"
            )
        handler.send_json(response)
        return True

    if path in ("/api/ltx_overrides/delete", "/api/ltx_overrides/restore"):
        rel = body.get("path", "")
        if not isinstance(rel, str) or not rel.strip():
            handler.send_json(
                {
                    "ok": False,
                    "code": "BAD_REQUEST",
                    "error": "'path' is required",
                },
                400,
            )
            return True
        rel = rel.strip()
        try:
            ltx_path = safe_join(_unpacked_dir() / "configs", rel)
        except PathTraversalError:
            handler.send_json(
                {
                    "ok": False,
                    "code": "INVALID_LTX_PATH",
                    "error": "Invalid path",
                },
                400,
            )
            return True
        active_project = project_scope.active_project_id()
        import server as _server  # noqa: PLC0415

        try:
            with _server._SPAWN_WRITE_LOCK:
                if path.endswith("/delete"):
                    result = export_bundle.delete_ltx_override(
                        _root(), active_project, rel
                    )
                    original = export_bundle.load_ltx_original(
                        _root(), active_project, rel
                    )
                    if original is not None:
                        ltx_path.parent.mkdir(parents=True, exist_ok=True)
                        _server.atomic_write_bytes(
                            ltx_path, original, backup=True
                        )
                        result["cache_restored"] = True
                        result["message"] = (
                            "Override moved to project trash; "
                            "mount cache restored to the "
                            "pre-edit original. Undo restores "
                            "the override."
                        )
                    else:
                        result["cache_restored"] = False
                        result["message"] = (
                            "Override moved to project trash "
                            "and will no longer be exported. "
                            "No pre-edit snapshot exists for "
                            "this legacy override, so the mount "
                            "cache still shows the edit until "
                            "the next remount. Undo restores "
                            "the override."
                        )
                else:
                    token = body.get("trash_token", "")
                    if not isinstance(token, str):
                        handler.send_json(
                            {
                                "ok": False,
                                "code": "BAD_REQUEST",
                                "error": "'trash_token' must be a "
                                "string",
                            },
                            400,
                        )
                        return True
                    result = export_bundle.restore_ltx_override(
                        _root(), active_project, rel, token
                    )
                    content = export_bundle.load_ltx_override(
                        _root(), active_project, rel
                    )
                    if content is not None:
                        ltx_path.parent.mkdir(parents=True, exist_ok=True)
                        _server.atomic_write_bytes(
                            ltx_path, content, backup=True
                        )
                    result["cache_restored"] = content is not None
                    result["message"] = (
                        "Override restored from project trash; "
                        "it will be exported again."
                    )
        except export_bundle.LtxOverrideNotFound as exc:
            handler.send_json(
                {
                    "ok": False,
                    "code": "LTX_OVERRIDE_NOT_FOUND",
                    "error": str(exc),
                },
                404,
            )
            return True
        except export_bundle.LtxOverrideConflict as exc:
            handler.send_json(
                {
                    "ok": False,
                    "code": "LTX_OVERRIDE_CONFLICT",
                    "error": str(exc),
                },
                409,
            )
            return True
        except (ValueError, PathTraversalError) as exc:
            handler.send_json(
                {
                    "ok": False,
                    "code": "INVALID_LTX_PATH",
                    "error": str(exc),
                },
                400,
            )
            return True
        except OSError as exc:
            handler.send_json(
                {
                    "ok": False,
                    "code": "LTX_OVERRIDE_FAILED",
                    "error": f"LTX override operation failed: {exc}",
                },
                500,
            )
            return True
        config_index_service.clear_cache()
        ltx_val.invalidate_base_section_scan_cache(_unpacked_dir() / "configs")
        result["ok"] = True
        handler.send_json(result)
        return True

    return False
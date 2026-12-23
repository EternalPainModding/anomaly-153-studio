"""LTX/DLTX route group (M2.2).

Owns: LTX overrides list/diff (GET), save_ltx, and LTX override
delete/restore.  Logic delegated to ``export_bundle``; config index
cache is invalidated on any write/delete/restore (Paket X).

M3.4 slice 1: adds POST ``/api/ltx/validate`` — live LTX/DLTX section
syntax + conflict validation against the mounted base config, so a
plain duplicate of an existing base section (engine abort, the
``prom_9`` crash from docs/dltx-override-rules.md) and an override of
nothing (``![section]`` for an unknown base section) are reported
before anything is saved or exported.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from path_security import PathTraversalError, safe_join
import export_bundle
import project_scope
import config_index_service

# --- LTX section syntax (M3.4 slice 1) --------------------------------------

_SECTION_RE = re.compile(
    r"^\s*(!?)\[([^\]]+)\](?::[^\]]*)?\s*(?:;.*)?\s*$")

# Base config tree scanned for existing section names (capped walk).
_BASE_CONFIG_FILE_CAP = 2000


def parse_ltx_sections(text: str) -> List[Dict[str, Any]]:
    """Parse LTX section headers from *text*.

    Returns a list of dicts ``{"line_no": int, "section": str,
    "is_override": bool, "parent": Optional[str]}`` in file order. Only
    header lines are reported; bare keys and ``>key`` appends are
    intentionally not sections.
    """
    sections: List[Dict[str, Any]] = []
    for idx, line in enumerate(text.splitlines(), start=1):
        m = _SECTION_RE.match(line)
        if not m:
            continue
        bang, name = m.group(1), m.group(2)
        sections.append({
            "line_no": idx,
            "section": name.strip(),
            "is_override": bool(bang),
        })
    return sections


def is_mod_dltx_patch(rel: str) -> bool:
    """True for ``mod_*.ltx`` DLTX patch files (not full-file project overrides)."""
    name = Path(rel).name.lower()
    return name.startswith("mod_") and name.endswith(".ltx")


def validate_ltx_sections(
    sections: List[Dict[str, Any]],
    base_sections: List[str],
) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Return ``(conflicts, warnings)`` for edited LTX sections vs base.

    *conflicts*: plain ``[section]`` redeclaring a section that already
    exists in the mounted base config → engine abort
    ("Duplicate section ... wasn't marked as override").
    *warnings*: ``![section]`` for a section absent from the base config
    → override of nothing; use a plain ``[section]`` for a new section.
    """
    base = set(base_sections)
    conflicts: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    for s in sections:
        name = s["section"]
        if not name:
            continue
        if s["is_override"]:
            if name not in base:
                warnings.append({
                    "line_no": s["line_no"],
                    "section": name,
                    "code": "DLTX_OVERRIDE_OF_NOTHING",
                    "message": (
                        f"`![{name}]` overrides a section that does not "
                        f"exist in the mounted base config; use a plain "
                        f"`[{name}]` for a new section."
                    ),
                })
        else:
            if name in base:
                conflicts.append({
                    "line_no": s["line_no"],
                    "section": name,
                    "code": "DLTX_PLAIN_DUPLICATE_SECTION",
                    "message": (
                        f"Plain `[{name}]` redeclares a section that "
                        f"already exists in the base config. Engine "
                        f"abort: 'Duplicate section ... wasn't marked "
                        f"as override'. Use `![{name}]`."
                    ),
                })
    return conflicts, warnings


def section_names_in_mounted_ltx(
    configs_dir: Path,
    rel: str,
) -> set[str]:
    """Section headers declared in the mounted base file at *rel* (if any)."""
    try:
        fp = safe_join(configs_dir, rel)
    except PathTraversalError:
        return set()
    if fp.is_symlink() or not fp.is_file():
        return set()
    try:
        text = fp.read_text(encoding="cp1251", errors="replace")
    except OSError:
        return set()
    return {
        s["section"]
        for s in parse_ltx_sections(text)
        if s["section"]
    }


def validate_ltx_content(
    rel: str,
    sections: List[Dict[str, Any]],
    base_sections: List[str],
    *,
    configs_dir: Optional[Path] = None,
) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Validate edited LTX for save/export pre-flight.

    ``mod_*.ltx`` DLTX patches use the full merged base section list.
    Full-file project overrides exclude sections declared in the mounted
    target file so an unchanged base ``.ltx`` is not blocked as a
    duplicate of itself; cross-file plain duplicates and
    ``![section]``-of-nothing warnings still apply per
    ``docs/dltx-override-rules.md``.
    """
    if is_mod_dltx_patch(rel):
        return validate_ltx_sections(sections, base_sections)
    exclude: set[str] = set()
    if configs_dir is not None:
        exclude = section_names_in_mounted_ltx(configs_dir, rel)
    base_for_check = [s for s in base_sections if s not in exclude]
    return validate_ltx_sections(sections, base_for_check)


def scan_base_config_sections(configs_dir: Path) -> Dict[str, Any]:
    """Scan mounted ``configs`` for section names + scan metadata.

    The walk is symlink-safe and file-capped so a huge mount cannot block
    the validation endpoint.  When the cap is hit, ``truncated`` is true
    so callers can surface incomplete base knowledge to the editor.
    """
    found: set = set()
    truncated = False
    if not configs_dir.is_dir() or configs_dir.is_symlink():
        return {
            "sections": [],
            "ltx_files_scanned": 0,
            "ltx_file_cap": _BASE_CONFIG_FILE_CAP,
            "truncated": False,
        }
    count = 0
    for dirpath, dirnames, filenames in os.walk(
            configs_dir, followlinks=False):
        dirnames[:] = sorted(
            d for d in dirnames if not (Path(dirpath) / d).is_symlink())
        for name in sorted(filenames):
            if count >= _BASE_CONFIG_FILE_CAP:
                truncated = True
                break
            if not name.lower().endswith(".ltx"):
                continue
            fp = Path(dirpath) / name
            if fp.is_symlink() or not fp.is_file():
                continue
            count += 1
            try:
                text = fp.read_text(encoding="cp1251", errors="replace")
            except OSError:
                continue
            for s in parse_ltx_sections(text):
                if s["section"]:
                    found.add(s["section"])
        if truncated:
            break
    return {
        "sections": sorted(found),
        "ltx_files_scanned": count,
        "ltx_file_cap": _BASE_CONFIG_FILE_CAP,
        "truncated": truncated,
    }


def collect_base_sections(configs_dir: Path) -> List[str]:
    """Sorted unique section names from :func:`scan_base_config_sections`."""
    return scan_base_config_sections(configs_dir)["sections"]


def base_scan_truncation_warning(scan: Dict[str, Any]) -> Dict[str, Any] | None:
    """Editor warning when the base section scan hit the file cap."""
    if not scan.get("truncated"):
        return None
    cap = scan.get("ltx_file_cap", _BASE_CONFIG_FILE_CAP)
    scanned = scan.get("ltx_files_scanned", 0)
    return {
        "line_no": 0,
        "section": "",
        "code": "LTX_BASE_SCAN_TRUNCATED",
        "message": (
            f"Base config section scan stopped after {scanned} mounted "
            f".ltx files (cap {cap}). Validation may miss conflicts or "
            f"show false override-of-nothing warnings until the mount is "
            f"smaller or search is narrowed."
        ),
    }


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
        from urllib.parse import unquote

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
            scan = scan_base_config_sections(configs_dir)
        except OSError:
            scan = {
                "sections": [],
                "ltx_files_scanned": 0,
                "ltx_file_cap": _BASE_CONFIG_FILE_CAP,
                "truncated": False,
            }
        base_sections = scan["sections"]
        sections = parse_ltx_sections(content)
        conflicts, warnings = validate_ltx_content(
            rel, sections, base_sections, configs_dir=configs_dir)
        trunc_warn = base_scan_truncation_warning(scan)
        if trunc_warn is not None:
            warnings = list(warnings) + [trunc_warn]
        handler.send_json(
            {
                "ok": not conflicts,
                "path": rel,
                "conflicts": conflicts,
                "warnings": warnings,
                "sections": sections,
                "base_section_count": len(base_sections),
                "base_ltx_files_scanned": scan["ltx_files_scanned"],
                "base_ltx_file_cap": scan["ltx_file_cap"],
                "base_scan_truncated": bool(scan["truncated"]),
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
        data = content.encode("cp1251", "replace")
        import logging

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
        import logging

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
        result["ok"] = True
        handler.send_json(result)
        return True

    return False

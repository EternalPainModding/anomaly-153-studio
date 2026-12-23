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

# In-process cache: full mounted-config scan (invalidated by mtime signature).
_BASE_SECTION_SCAN_CACHE: Dict[str, Dict[str, Any]] = {}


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


def _norm_ltx_rel(rel: str) -> str:
    return rel.replace("\\", "/").lstrip("./")


def _empty_base_scan() -> Dict[str, Any]:
    return {
        "sections": [],
        "section_to_files": {},
        "plain_sections_by_file": {},
        "known_base_stems": [],
        "base_rels_by_stem": {},
        "ltx_files_scanned": 0,
        "truncated": False,
    }


def invalidate_base_section_scan_cache(configs_dir: Path | None = None) -> None:
    """Drop cached base scans (whole tree or one mount root)."""
    if configs_dir is None:
        _BASE_SECTION_SCAN_CACHE.clear()
        return
    key = str(configs_dir.resolve())
    _BASE_SECTION_SCAN_CACHE.pop(key, None)


def _ltx_scan_signature(configs_dir: Path) -> frozenset[tuple[str, int]]:
    """Per-file mtimes for every mounted ``.ltx`` under *configs_dir*."""
    entries: list[tuple[str, int]] = []
    if not configs_dir.is_dir() or configs_dir.is_symlink():
        return frozenset()
    for dirpath, dirnames, filenames in os.walk(
            configs_dir, followlinks=False):
        dirnames[:] = sorted(
            d for d in dirnames if not (Path(dirpath) / d).is_symlink())
        for name in sorted(filenames):
            if not name.lower().endswith(".ltx"):
                continue
            fp = Path(dirpath) / name
            if fp.is_symlink() or not fp.is_file():
                continue
            rel = fp.relative_to(configs_dir).as_posix()
            try:
                mtime_ns = fp.stat().st_mtime_ns
            except OSError:
                continue
            entries.append((rel, mtime_ns))
    return frozenset(entries)


def _target_stem(rel: str) -> str:
    return Path(rel).stem.lower()


def _mod_patch_inner_name(patch_rel: str) -> Optional[str]:
    name = Path(patch_rel).name.lower()
    if not (name.startswith("mod_") and name.endswith(".ltx")):
        return None
    return name[4:-4]


def _is_mod_patch_for_stem(
    patch_rel: str,
    stem: str,
    known_stems: frozenset[str],
) -> bool:
    """True when *patch_rel* is ``mod_<stem>_<slug>.ltx`` for this *stem*.

    A longer target stem (e.g. ``simulation_objects_props``) must not inherit
    patches named ``mod_simulation_objects_props_*.ltx`` when matching the
    shorter ``simulation`` stem.
    """
    inner = _mod_patch_inner_name(patch_rel)
    if inner is None:
        return False
    if inner == stem:
        return True
    prefix = f"{stem}_"
    if not inner.startswith(prefix):
        return False
    for other in known_stems:
        if other == stem:
            continue
        if not other.startswith(prefix):
            continue
        if inner == other or inner.startswith(f"{other}_"):
            return False
    return True


def _stem_for_mod_patch(
    patch_rel: str,
    known_stems: frozenset[str],
) -> Optional[str]:
    """Longest base stem targeted by a ``mod_*.ltx`` patch filename."""
    inner = _mod_patch_inner_name(patch_rel)
    if inner is None or not known_stems:
        return None
    candidates = [
        s for s in known_stems
        if inner == s or inner.startswith(f"{s}_")
    ]
    if not candidates:
        return None
    return max(candidates, key=len)


def _all_ltx_paths(section_to_files: Dict[str, Any]) -> set[str]:
    paths: set[str] = set()
    for paths_raw in section_to_files.values():
        for p in paths_raw:
            paths.add(_norm_ltx_rel(p))
    return paths


def _mod_patch_paths_for_stem(
    stem: str,
    section_to_files: Dict[str, Any],
    known_stems: frozenset[str],
) -> set[str]:
    return {
        p for p in _all_ltx_paths(section_to_files)
        if _is_mod_patch_for_stem(p, stem, known_stems)
    }


def _scan_base_config_sections_uncached(configs_dir: Path) -> Dict[str, Any]:
    """Walk every mounted ``.ltx`` and map sections → declaring files."""
    section_to_files: Dict[str, set[str]] = {}
    plain_sections_by_file: Dict[str, set[str]] = {}
    base_rels_by_stem: Dict[str, set[str]] = {}
    count = 0
    if not configs_dir.is_dir() or configs_dir.is_symlink():
        return _empty_base_scan()
    for dirpath, dirnames, filenames in os.walk(
            configs_dir, followlinks=False):
        dirnames[:] = sorted(
            d for d in dirnames if not (Path(dirpath) / d).is_symlink())
        for name in sorted(filenames):
            if not name.lower().endswith(".ltx"):
                continue
            fp = Path(dirpath) / name
            if fp.is_symlink() or not fp.is_file():
                continue
            rel = fp.relative_to(configs_dir).as_posix()
            count += 1
            if not is_mod_dltx_patch(rel):
                stem = _target_stem(rel)
                base_rels_by_stem.setdefault(stem, set()).add(rel)
            try:
                text = fp.read_text(encoding="cp1251", errors="replace")
            except OSError:
                continue
            plain_here: set[str] = set()
            for s in parse_ltx_sections(text):
                sec = s["section"]
                if not sec:
                    continue
                section_to_files.setdefault(sec, set()).add(rel)
                if not s["is_override"]:
                    plain_here.add(sec)
            if plain_here:
                plain_sections_by_file[rel] = plain_here
    serializable = {
        sec: sorted(paths) for sec, paths in section_to_files.items()
    }
    plain_serializable = {
        path: sorted(names) for path, names in plain_sections_by_file.items()
    }
    stems_serializable = {
        stem: sorted(rels) for stem, rels in base_rels_by_stem.items()
    }
    return {
        "sections": sorted(section_to_files.keys()),
        "section_to_files": serializable,
        "plain_sections_by_file": plain_serializable,
        "known_base_stems": sorted(base_rels_by_stem.keys()),
        "base_rels_by_stem": stems_serializable,
        "ltx_files_scanned": count,
        "truncated": False,
    }


def scan_base_config_sections(configs_dir: Path) -> Dict[str, Any]:
    """Full mounted-config scan with an mtime signature cache."""
    key = str(configs_dir.resolve())
    signature = _ltx_scan_signature(configs_dir)
    cached = _BASE_SECTION_SCAN_CACHE.get(key)
    if cached and cached.get("signature") == signature:
        return cached["result"]
    result = _scan_base_config_sections_uncached(configs_dir)
    _BASE_SECTION_SCAN_CACHE[key] = {"signature": signature, "result": result}
    return result


def collect_base_sections(configs_dir: Path) -> List[str]:
    """Sorted unique section names from :func:`scan_base_config_sections`."""
    return scan_base_config_sections(configs_dir)["sections"]


def _known_stems_from_scan(scan: Dict[str, Any]) -> frozenset[str]:
    return frozenset(scan.get("known_base_stems") or [])


def _base_paths_for_stem(stem: str, scan: Dict[str, Any]) -> set[str]:
    rels = (scan.get("base_rels_by_stem") or {}).get(stem) or []
    return {_norm_ltx_rel(r) for r in rels}


def _merged_sections_for_target(
    rel_n: str,
    mod_paths: set[str],
    section_to_files: Dict[str, Any],
) -> set[str]:
    contrib = {rel_n} | mod_paths
    merged: set[str] = set()
    for sec, paths_raw in section_to_files.items():
        paths = {_norm_ltx_rel(p) for p in paths_raw}
        if paths & contrib:
            merged.add(sec)
    return merged


def _section_in_mounted_base_file(
    section: str,
    rel_n: str,
    section_to_files: Dict[str, Any],
) -> bool:
    paths_raw = section_to_files.get(section) or []
    return rel_n in {_norm_ltx_rel(p) for p in paths_raw}


def validate_full_file_ltx_sections(
    rel: str,
    sections: List[Dict[str, Any]],
    scan: Dict[str, Any],
) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Validate a full-file override against that file's merged base config.

    Per ``docs/dltx-override-rules.md``, section existence is **per target
  file**: the merged base for ``misc/simulation.ltx`` is ``simulation.ltx``
    plus ``mod_simulation_*.ltx`` patches, not unrelated ``.ltx`` files that
    happen to reuse a section name (e.g. ``[logic]`` in ``system.ltx``).
    """
    section_to_files = scan.get("section_to_files") or {}
    plain_by_file = scan.get("plain_sections_by_file") or {}
    known_stems = _known_stems_from_scan(scan)
    rel_n = _norm_ltx_rel(rel)
    stem = _target_stem(rel)
    mod_paths = _mod_patch_paths_for_stem(stem, section_to_files, known_stems)
    merged_target = _merged_sections_for_target(
        rel_n, mod_paths, section_to_files)
    conflicts: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    for s in sections:
        name = s["section"]
        if not name:
            continue
        if s["is_override"]:
            if name not in merged_target:
                warnings.append({
                    "line_no": s["line_no"],
                    "section": name,
                    "code": "DLTX_OVERRIDE_OF_NOTHING",
                    "message": (
                        f"`![{name}]` overrides a section that does not "
                        f"exist in the merged base for this file "
                        f"({rel_n} + mod_{_target_stem(rel)}_*.ltx); "
                        f"use a plain `[{name}]` for a new section."
                    ),
                })
        else:
            paths_raw = section_to_files.get(name) or []
            decl_mod = {
                _norm_ltx_rel(p) for p in paths_raw
            } & mod_paths
            plain_in_mod = any(
                name in (plain_by_file.get(mod) or [])
                for mod in decl_mod
            )
            in_mod_only = bool(decl_mod) and not _section_in_mounted_base_file(
                name, rel_n, section_to_files)
            if plain_in_mod or in_mod_only:
                where_parts: list[str] = []
                if plain_in_mod:
                    where_parts.append(
                        "plain header in "
                        + ", ".join(sorted(decl_mod)[:2]))
                if in_mod_only:
                    where_parts.append(
                        "declared in target mod patch only")
                where = "; ".join(where_parts)
                conflicts.append({
                    "line_no": s["line_no"],
                    "section": name,
                    "code": "DLTX_PLAIN_DUPLICATE_SECTION",
                    "message": (
                        f"Plain `[{name}]` redeclares a section that "
                        f"already exists in this file's merged config "
                        f"({where}). Engine abort: 'Duplicate section "
                        f"... wasn't marked as override'. Use "
                        f"`![{name}]`."
                    ),
                })
    return conflicts, warnings


def validate_mod_dltx_patch_sections(
    rel: str,
    sections: List[Dict[str, Any]],
    scan: Dict[str, Any],
) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Validate a ``mod_*.ltx`` patch against its target file's merged base."""
    section_to_files = scan.get("section_to_files") or {}
    known_stems = _known_stems_from_scan(scan)
    rel_n = _norm_ltx_rel(rel)
    target_stem = _stem_for_mod_patch(rel, known_stems)
    if not target_stem:
        return validate_ltx_sections(sections, [])
    base_paths = _base_paths_for_stem(target_stem, scan)
    mod_paths = _mod_patch_paths_for_stem(
        target_stem, section_to_files, known_stems)
    other_mods = mod_paths - {rel_n}
    merged_all: set[str] = set()
    merged_without_self: set[str] = set()
    for sec, paths_raw in section_to_files.items():
        paths = {_norm_ltx_rel(p) for p in paths_raw}
        if paths & (base_paths | mod_paths):
            merged_all.add(sec)
        if paths & (base_paths | other_mods):
            merged_without_self.add(sec)
    conflicts: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    for s in sections:
        name = s["section"]
        if not name:
            continue
        if s["is_override"]:
            if name not in merged_all:
                warnings.append({
                    "line_no": s["line_no"],
                    "section": name,
                    "code": "DLTX_OVERRIDE_OF_NOTHING",
                    "message": (
                        f"`![{name}]` overrides a section that does not "
                        f"exist in the merged base for "
                        f"`{target_stem}.ltx` (+ mod_{target_stem}_*.ltx); "
                        f"use a plain `[{name}]` for a new section."
                    ),
                })
        else:
            if name in merged_without_self:
                conflicts.append({
                    "line_no": s["line_no"],
                    "section": name,
                    "code": "DLTX_PLAIN_DUPLICATE_SECTION",
                    "message": (
                        f"Plain `[{name}]` redeclares a section that "
                        f"already exists in the merged base for "
                        f"`{target_stem}.ltx`. Engine abort: 'Duplicate "
                        f"section ... wasn't marked as override'. Use "
                        f"`![{name}]`."
                    ),
                })
    return conflicts, warnings


def validate_ltx_content(
    rel: str,
    sections: List[Dict[str, Any]],
    scan: Dict[str, Any],
) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Validate edited LTX for save/export pre-flight.

    Both ``mod_*.ltx`` patches and full-file overrides use per-target-file
    merged configs (see ``docs/dltx-override-rules.md``).
    """
    if is_mod_dltx_patch(rel):
        return validate_mod_dltx_patch_sections(rel, sections, scan)
    return validate_full_file_ltx_sections(rel, sections, scan)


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
            scan = _empty_base_scan()
        base_sections = scan["sections"]
        sections = parse_ltx_sections(content)
        conflicts, warnings = validate_ltx_content(rel, sections, scan)
        handler.send_json(
            {
                "ok": not conflicts,
                "path": rel,
                "conflicts": conflicts,
                "warnings": warnings,
                "sections": sections,
                "base_section_count": len(base_sections),
                "base_ltx_files_scanned": scan["ltx_files_scanned"],
                "base_scan_truncated": False,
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
        invalidate_base_section_scan_cache(_unpacked_dir() / "configs")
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
        invalidate_base_section_scan_cache(_unpacked_dir() / "configs")
        result["ok"] = True
        handler.send_json(result)
        return True

    return False

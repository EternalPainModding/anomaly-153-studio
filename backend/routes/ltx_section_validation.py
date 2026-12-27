"""LTX/DLTX section syntax and mounted-base validation (M3.4 / M2.2 split).

Pure validation + base-config scan helpers. HTTP handlers live in
``ltx_override_routes.py``; ``ltx_dltx`` re-exports this surface for tests.
"""
from __future__ import annotations

import logging
import re
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

import ltx_syntax
import parser_caps

logger = logging.getLogger(__name__)

# --- LTX section syntax (M3.4 slice 1) --------------------------------------

_SECTION_RE = re.compile(
    r"^\s*(!?)\[([^\]]*)\](?::[^\]]*)?\s*(?:;.*)?\s*$")

# In-process cache: full mounted-config scan (invalidated by mtime/size
# signature).  The lock serializes cache lookups and scans so parallel
# /api/ltx/validate requests cannot each walk the whole config tree.
_BASE_SECTION_SCAN_CACHE: Dict[str, Dict[str, Any]] = {}
_BASE_SECTION_SCAN_LOCK = threading.RLock()


def parse_ltx_sections(text: str) -> List[Dict[str, Any]]:
    """Parse LTX section headers from *text*.

    Returns a list of dicts ``{"line_no": int, "section": str,
    "is_override": bool, "parent": Optional[str]}`` in file order. Only
    header lines are reported; bare keys and ``>key`` appends are
    intentionally not sections.
    """
    sections: List[Dict[str, Any]] = []
    text = ltx_syntax.strip_leading_bom(text)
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
        "truncated_reason": None,
        "skipped_files": 0,
    }


def invalidate_base_section_scan_cache(configs_dir: Path | None = None) -> None:
    """Drop cached base scans (whole tree or one mount root)."""
    if configs_dir is None:
        _BASE_SECTION_SCAN_CACHE.clear()
        return
    key = str(configs_dir.resolve())
    _BASE_SECTION_SCAN_CACHE.pop(key, None)


def _iter_ltx_files_capped(
    configs_dir: Path,
) -> tuple[List[tuple[Path, str]], bool, Optional[str]]:
    """Capped list of ``(path, rel)`` for mounted ``.ltx`` files.

    Uses the shared parser caps (file count, directory depth, no
    symlinks).  Without caps a hand-filled or corrupt mount could make
    every /api/ltx/validate call walk an unbounded tree.
    """
    if not configs_dir.is_dir() or configs_dir.is_symlink():
        return [], False, None
    files, truncated, reason = parser_caps.scan_tree_capped(configs_dir)
    out: List[tuple[Path, str]] = []
    for fp in files:
        if not fp.name.lower().endswith(".ltx"):
            continue
        try:
            rel = fp.relative_to(configs_dir).as_posix()
        except ValueError:
            continue
        out.append((fp, rel))
    return out, truncated, reason


def _ltx_scan_signature(
    configs_dir: Path,
) -> tuple[frozenset[tuple[str, int, int]], bool, Optional[str],
           List[tuple[Path, str]]]:
    """Per-file (rel, mtime_ns, size) signature + capped file list.

    Size is part of the signature: a replaced file that keeps its
    mtime (archive extraction with preserved timestamps, coarse
    filesystem mtime resolution) must still invalidate the scan.
    """
    files, truncated, reason = _iter_ltx_files_capped(configs_dir)
    entries: list[tuple[str, int, int]] = []
    included: List[tuple[Path, str]] = []
    for fp, rel in files:
        if fp.is_symlink() or not fp.is_file():
            continue
        try:
            st = fp.stat()
        except OSError:
            continue
        entries.append((rel, st.st_mtime_ns, st.st_size))
        included.append((fp, rel))
    return frozenset(entries), truncated, reason, included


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


def _scan_base_config_sections_uncached(
    configs_dir: Path,
    file_list: Optional[List[tuple[Path, str]]] = None,
    truncated: bool = False,
    reason: Optional[str] = None,
) -> Dict[str, Any]:
    """Walk every mounted ``.ltx`` and map sections → declaring files."""
    section_to_files: Dict[str, set[str]] = {}
    plain_sections_by_file: Dict[str, set[str]] = {}
    base_rels_by_stem: Dict[str, set[str]] = {}
    skipped = 0
    count = 0
    if not configs_dir.is_dir() or configs_dir.is_symlink():
        return _empty_base_scan()
    if file_list is None:
        file_list, truncated, reason = _iter_ltx_files_capped(configs_dir)
    for fp, rel in file_list:
        if fp.is_symlink() or not fp.is_file():
            continue
        count += 1
        if not is_mod_dltx_patch(rel):
            stem = _target_stem(rel)
            base_rels_by_stem.setdefault(stem, set()).add(rel)
        text = parser_caps.read_text_capped(
            fp, encoding="cp1251", errors="replace")
        if text is None:
            skipped += 1
            if not truncated:
                truncated = True
                reason = reason or (
                    f"skipped unreadable/oversized config file {rel}")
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
        "truncated": bool(truncated),
        "truncated_reason": reason if truncated else None,
        "skipped_files": skipped,
    }


def scan_base_config_sections(configs_dir: Path) -> Dict[str, Any]:
    """Full mounted-config scan with an mtime/size signature cache."""
    key = str(configs_dir.resolve())
    with _BASE_SECTION_SCAN_LOCK:
        signature, truncated, reason, files = _ltx_scan_signature(configs_dir)
        cached = _BASE_SECTION_SCAN_CACHE.get(key)
        if (not truncated and cached
                and cached.get("signature") == signature):
            logger.debug("Base config scan cache hit for %s", configs_dir)
            return cached["result"]
        result = _scan_base_config_sections_uncached(
            configs_dir, files, truncated, reason)
        if truncated:
            # Never cache a partial walk: the next request must retry
            # (the tree may have grown past the cap only temporarily).
            _BASE_SECTION_SCAN_CACHE.pop(key, None)
        else:
            _BASE_SECTION_SCAN_CACHE[key] = {
                "signature": signature, "result": result}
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
    # A section header repeated inside the edited file is an engine abort
    # even when the base config does not contain that section.  Empty
    # names are dropped by the parser and would hide the defect.
    conflicts: List[Dict[str, Any]] = (
        ltx_syntax.duplicate_section_conflicts(sections)
        + ltx_syntax.empty_section_conflicts(sections))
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
    # Duplicate/empty headers inside this patch are aborts/invalid even
    # if the merged base does not contain the section.
    conflicts: List[Dict[str, Any]] = (
        ltx_syntax.duplicate_section_conflicts(sections)
        + ltx_syntax.empty_section_conflicts(sections))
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
    text: Optional[str] = None,
) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Validate edited LTX for save/export pre-flight.

    Both ``mod_*.ltx`` patches and full-file overrides use per-target-file
    merged configs (see ``docs/dltx-override-rules.md``).  When *text*
    is supplied, internal syntax defects (duplicate/unclosed/empty
    headers, control characters) are added to the conflicts; callers
    that only have parsed sections still get duplicate/empty detection.
    """
    if is_mod_dltx_patch(rel):
        conflicts, warnings = validate_mod_dltx_patch_sections(rel, sections, scan)
    else:
        conflicts, warnings = validate_full_file_ltx_sections(rel, sections, scan)
    if text is not None:
        for conflict in ltx_syntax.syntax_conflicts(text, sections):
            key = (conflict["code"], int(conflict["line_no"]), conflict["section"])
            if not any(
                (c["code"], int(c["line_no"]), c["section"]) == key
                for c in conflicts
            ):
                conflicts.append(conflict)
    return conflicts, warnings
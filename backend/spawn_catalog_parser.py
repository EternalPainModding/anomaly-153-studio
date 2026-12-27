#!/usr/bin/env python3
"""Parsing helpers for the verified spawn catalog.

Reads LTX configs with include/parent resolution and XML character
profile visuals, validating every mesh path against the VFS.
"""
from __future__ import annotations

import logging
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from parser_caps import (  # noqa: E402
    MAX_INCLUDE_DEPTH,
    MAX_INCLUDE_MATCHES,
    MAX_PARENT_DEPTH,
    glob_capped,
    read_text_capped,
)
from path_security import PathTraversalError, is_within, safe_join  # noqa: E402
from spawn_catalog_defs import CONFIGS_DIR, MESHES_DIR  # noqa: E402

logger = logging.getLogger(__name__)

def normalize_mesh_rel_path(raw_visual: str) -> str:
    """Normalizes an LTX/XML visual string into a POSIX path relative to `meshes/` with `.ogf` suffix.

    Returns ``""`` for empty/NUL/non-string, drive/UNC, or traversing
    (``..``) inputs.  Delegated to :mod:`mesh_vfs_resolve` so the catalog
    helper and the runtime resolver cannot drift apart (canonicalization,
    quote/padding handling and traversal rejection must match).
    """
    import mesh_vfs_resolve
    return mesh_vfs_resolve.normalize_mesh_rel_path(raw_visual)

def verify_mesh_exists(raw_visual: str, meshes_dir: Path = MESHES_DIR) -> Tuple[str, bool]:
    """Returns `(normalized_posix_ogf_path, exists_on_disk or in VFS)`."""
    import mesh_vfs_resolve
    try:
        import db0_vfs
        vfs = db0_vfs.get_global_vfs()
    except Exception:
        vfs = None
    return mesh_vfs_resolve.mesh_exists_anywhere(
        raw_visual,
        unpacked_meshes_dir=meshes_dir,
        project_gamedata_dir=None,
        vfs=vfs,
    )

def _load_string_tables(configs_dir: Path = CONFIGS_DIR) -> Tuple[Dict[str, str], Dict[str, str]]:
    """Loads English and Russian string tables from `configs/text/{eng,rus}/*.xml`."""
    rx = re.compile(r'<string\s+id="([^"]{1,256})"\s*>\s*<text>(.{0,65536}?)</text>\s*</string>', re.S)
    tables: Dict[str, Dict[str, str]] = {"eng": {}, "rus": {}}
    for lang in ("eng", "rus"):
        st_dir = configs_dir / "text" / lang
        if not st_dir.is_dir():
            continue
        for xf in glob_capped(st_dir, "*.xml"):
            try:
                raw = read_text_capped(xf)
                if raw is None:
                    continue
                for sid, txt in rx.findall(raw):
                    tables[lang][sid.strip()] = re.sub(r"\s+", " ", txt.strip())
            except Exception:
                logger.debug(
                    "Could not read string table %s", xf, exc_info=True
                )
    return tables["eng"], tables["rus"]

def parse_all_ltx_configs(
    configs_dir: Path = CONFIGS_DIR,
    read_text=None,
    glob_files=None,
) -> Tuple[Dict[str, Dict[str, str]], Dict[str, List[str]], Dict[str, str]]:
    """
    Parses `system.ltx` and all `#include`d LTX files in `configs_dir`, resolving `[section]:parent1,parent2`
    inheritance. Returns `(resolved_sections, parents_map, source_file_map)`.
    """
    reader = read_text or read_text_capped
    globs = glob_files or glob_capped
    raw_sections: Dict[str, Dict[str, str]] = {}
    parents_map: Dict[str, List[str]] = {}
    source_map: Dict[str, str] = {}
    visited: set[Path] = set()

    configs_root = configs_dir.resolve()

    def _load_file(fpath: Path, depth: int = 0) -> None:
        if depth > MAX_INCLUDE_DEPTH:
            logger.warning(
                "Skipping LTX #include chain deeper than %d at %s",
                MAX_INCLUDE_DEPTH, fpath,
            )
            return
        try:
            resolved_path = fpath.resolve()
        except Exception:
            logger.debug("Could not resolve LTX path %s", fpath, exc_info=True)
            return
        if resolved_path in visited or not resolved_path.is_file():
            return
        if not is_within(resolved_path, configs_root):
            # #include "..\..\something.ltx" in a mod config must not
            # pull files from outside the configs tree into the catalog.
            logger.warning(
                "Skipping LTX file outside configs dir: %s", resolved_path
            )
            return
        visited.add(resolved_path)

        raw_text = reader(resolved_path)
        if raw_text is None:
            return

        try:
            rel_src = str(resolved_path.relative_to(configs_dir.resolve())).replace("\\", "/")
        except ValueError:
            rel_src = resolved_path.name

        cur_sec: Optional[str] = None
        for line in raw_text.splitlines():
            s = line.split(";")[0].strip()
            if not s:
                continue
            if s.lower().startswith("#include"):
                m = re.search(r'"([^"]+)"', s)
                if m:
                    inc_rel = m.group(1).replace("\\", "/")
                    if "\x00" in inc_rel:
                        # Corrupt/mutated config: a NUL byte makes path
                        # resolution raise ValueError. Skip, never crash.
                        logger.warning(
                            "Skipping LTX #include with NUL byte in %s",
                            resolved_path,
                        )
                    elif any(ch in inc_rel for ch in "*?["):
                        # Glob include (e.g. "items\\*.ltx"): the pattern
                        # itself must stay relative and inside configs/;
                        # _load_file re-checks every match.
                        if (
                            inc_rel.startswith("/")
                            or re.match(r"^[A-Za-z]:", inc_rel)
                            or ".." in inc_rel.split("/")
                        ):
                            # A glob must never even *scan* outside the
                            # including file's tree, let alone load from it.
                            logger.warning(
                                "Skipping escaping LTX glob #include %r in %s",
                                inc_rel, resolved_path,
                            )
                        else:
                            for g in globs(
                                resolved_path.parent, inc_rel,
                                limit=MAX_INCLUDE_MATCHES,
                            ):
                                _load_file(g, depth + 1)
                    else:
                        try:
                            inc_target = safe_join(resolved_path.parent, inc_rel)
                        except PathTraversalError:
                            # ".." that stays inside configs/ is legal in
                            # X-Ray configs; only escaping configs/ is not.
                            inc_target = (resolved_path.parent / inc_rel).resolve()
                            if not is_within(inc_target, configs_root):
                                logger.warning(
                                    "Skipping LTX #include escaping configs dir: "
                                    "%r in %s", inc_rel, resolved_path,
                                )
                                continue
                        if inc_target.is_file():
                            _load_file(inc_target, depth + 1)
                continue
            if s.startswith("[") and "]" in s:
                rb = s.index("]")
                sec_name = s[1:rb].strip()
                after = s[rb + 1 :].strip()
                p_list: List[str] = []
                if after.startswith(":"):
                    p_list = [p.strip() for p in after[1:].split(",") if p.strip()]
                cur_sec = sec_name
                raw_sections.setdefault(cur_sec, {})
                if p_list:
                    parents_map[cur_sec] = p_list
                source_map.setdefault(cur_sec, rel_src)
            elif "=" in s and cur_sec is not None:
                k, v = s.split("=", 1)
                raw_sections[cur_sec][k.strip()] = v.strip()
            elif cur_sec is not None:
                raw_sections[cur_sec][s] = ""

    # Start from system.ltx, then scan any remainingcreatures/items/weapons LTX files
    sys_ltx = configs_dir / "system.ltx"
    if sys_ltx.is_file():
        _load_file(sys_ltx)
    for extra_ltx in globs(configs_dir, "*.ltx", recursive=True):
        if extra_ltx.resolve() not in visited:
            _load_file(extra_ltx)

    resolved_memo: Dict[str, Dict[str, str]] = {}

    def _resolve_section(sec: str, stack: Optional[set[str]] = None) -> Dict[str, str]:
        if sec in resolved_memo:
            return resolved_memo[sec]
        if stack is None:
            stack = set()
        if sec in stack or len(stack) >= MAX_PARENT_DEPTH:
            return dict(raw_sections.get(sec, {}))
        stack.add(sec)
        try:
            merged: Dict[str, str] = {}
            for parent in parents_map.get(sec, []):
                merged.update(_resolve_section(parent, stack))
        finally:
            stack.discard(sec)
        merged.update(raw_sections.get(sec, {}))
        resolved_memo[sec] = merged
        return merged

    for sec_key in list(raw_sections.keys()):
        _resolve_section(sec_key)

    return resolved_memo, parents_map, source_map

def _parse_character_profile_visuals(
    configs_dir: Path = CONFIGS_DIR, meshes_dir: Path = MESHES_DIR
) -> Tuple[Dict[str, str], Dict[str, List[str]], Dict[str, str]]:
    """
    Parses `gameplay/npc_profile.xml`, `gameplay/profiles/*.xml`, and `gameplay/character_desc_*.xml`
    to map each character profile / class to its verified `.ogf` visuals.
    Returns `(profile_to_class, class_to_verified_visuals, class_to_xml_file)`.
    """
    profile_to_class: Dict[str, str] = {}
    npc_prof_path = configs_dir / "gameplay" / "npc_profile.xml"
    raw = read_text_capped(npc_prof_path) if npc_prof_path.is_file() else None
    if raw is not None:
        for m in re.finditer(r'<character\s+id="([^"]{1,256})"\s*>(.{0,262144}?)</character>', raw, re.S):
            cid = m.group(1).strip()
            body = m.group(2)
            cls_m = re.search(r"<class>\s*([^<\s]+)\s*</class>", body)
            spec_m = re.search(r"<specific_character>\s*([^<\s]+)\s*</specific_character>", body)
            if cls_m:
                profile_to_class[cid] = cls_m.group(1).strip()
            elif spec_m:
                profile_to_class[cid] = spec_m.group(1).strip()

    include_to_class: Dict[str, str] = {}
    profiles_dir = configs_dir / "gameplay" / "profiles"
    if profiles_dir.is_dir():
        for pf in glob_capped(profiles_dir, "*.xml"):
            raw = read_text_capped(pf)
            if raw is None:
                continue
            cls_m = re.search(r"<class>\s*([^<\s]+)\s*</class>", raw)
            if cls_m:
                include_to_class[pf.name] = cls_m.group(1).strip()

    class_to_visuals: Dict[str, List[str]] = {}
    class_to_xml: Dict[str, str] = {}
    gameplay_dir = configs_dir / "gameplay"
    if gameplay_dir.is_dir():
        for xf in glob_capped(gameplay_dir, "character_desc*.xml"):
            raw = read_text_capped(xf)
            if raw is None:
                continue
            rel_xml = f"gameplay/{xf.name}"
            for m in re.finditer(r'<specific_character\s+id="([^"]{1,256})"[^>]*>(.{0,262144}?)</specific_character>', raw, re.S):
                sc_id = m.group(1).strip()
                body = m.group(2)
                vis_m = re.search(r"<visual>\s*([^<\s]+)\s*</visual>", body)
                if not vis_m:
                    continue
                norm_vis, exists = verify_mesh_exists(vis_m.group(1), meshes_dir)
                if not exists:
                    continue
                cls_m = re.search(r"<class>\s*([^<\s]+)\s*</class>", body)
                cls_name = cls_m.group(1).strip() if cls_m else ""
                if not cls_name:
                    inc_m = re.search(r'#include\s+"([^"]+)"', body)
                    if inc_m:
                        inc_fname = Path(inc_m.group(1).replace("\\", "/")).name
                        cls_name = include_to_class.get(inc_fname, "")
                for key in {cls_name, sc_id}:
                    if key:
                        lst = class_to_visuals.setdefault(key, [])
                        if norm_vis not in lst:
                            lst.append(norm_vis)
                        class_to_xml.setdefault(key, rel_xml)

    return profile_to_class, class_to_visuals, class_to_xml

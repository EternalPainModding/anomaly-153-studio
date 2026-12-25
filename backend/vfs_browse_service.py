"""Lazy VFS directory browse + search for OGF/LTX asset lists (Wave 3).

Pure functions over flat rel-path lists (``OGF_FILES`` / ``LTX_FILES``).
Used by ``/api/ogf_browse`` and ``/api/ltx_browse`` so the frontend can
render folder trees without loading thousands of paths into the DOM.
"""
from __future__ import annotations

from typing import Any, Dict, List, Sequence


def _norm_prefix(prefix: str) -> str:
    p = (prefix or "").replace("\\", "/").lstrip("/")
    if p and not p.endswith("/"):
        p += "/"
    return p


def _parent_prefix(prefix: str) -> str:
    p = _norm_prefix(prefix)
    if not p:
        return ""
    inner = p[:-1]
    if "/" not in inner:
        return ""
    return inner.rsplit("/", 1)[0] + "/"


def browse_vfs_tree(
    file_list: Sequence[str],
    *,
    prefix: str = "",
    q: str = "",
    search_limit: int = 500,
    file_limit: int = 300,
) -> Dict[str, Any]:
    """Browse immediate children under ``prefix`` or search by substring ``q``."""
    catalog_total = len(file_list)
    prefix_n = _norm_prefix(prefix)
    q_stripped = (q or "").strip()
    q_lower = q_stripped.lower()

    if q_lower:
        all_matches = [f for f in file_list if q_lower in f.lower()]
        limit = max(1, min(int(search_limit), 50000))
        matches = list(all_matches[:limit])
        return {
            "ok": True,
            "mode": "search",
            "prefix": prefix_n,
            "q": q_stripped,
            "catalog_total": catalog_total,
            "total": len(all_matches),
            "matches": matches,
            "returned": len(matches),
            "limit": limit,
            "truncated": len(all_matches) > len(matches),
            "subdirs": [],
            "files": [],
        }

    subdirs: set[str] = set()
    direct_files: List[str] = []
    under_count = 0
    for rel in file_list:
        r = str(rel).replace("\\", "/")
        if prefix_n and not r.startswith(prefix_n):
            continue
        under_count += 1
        rest = r[len(prefix_n) :] if prefix_n else r
        if not rest:
            continue
        if "/" in rest:
            subdirs.add(rest.split("/", 1)[0])
        else:
            direct_files.append(r)

    subdir_rows = [
        {"name": name, "path": f"{prefix_n}{name}/"}
        for name in sorted(subdirs, key=str.lower)
    ]
    direct_files.sort(key=str.lower)
    f_limit = max(1, min(int(file_limit), 5000))
    files_out = direct_files[:f_limit]

    return {
        "ok": True,
        "mode": "browse",
        "prefix": prefix_n,
        "parent_prefix": _parent_prefix(prefix_n),
        "catalog_total": catalog_total,
        "entries_under_prefix": under_count,
        "subdir_count": len(subdir_rows),
        "file_count": len(direct_files),
        "subdirs": subdir_rows,
        "files": files_out,
        "returned_files": len(files_out),
        "file_limit": f_limit,
        "truncated": len(direct_files) > len(files_out),
        "total": under_count,
        "matches": [],
    }
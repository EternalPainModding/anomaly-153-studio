"""LTX-editor overrides (Paket U): storage, diff, soft-delete and restore.

Overrides live under ``projects/<id>/ltx_overrides/configs/<rel>.ltx``
and ship as ``gamedata/configs/<rel>.ltx``.  Pre-edit snapshots live in
``ltx_override_originals`` and trashed files in ``ltx_overrides_trash``;
nothing is unlinked, so Undo can restore the exact mount content
(Paket V) instead of leaving fake "mounted" content behind.

Caps mirror ``parser_caps.MAX_TEXT_BYTES`` (16 MiB per LTX file); the
count/total caps keep a hand-filled override tree from turning an export
into an unbounded copy job.  Exceeding them is an export error, never a
silent truncation.
"""
from __future__ import annotations

import difflib
import os
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from atomic_io import atomic_write_bytes, backup_path_for
from export_diagnostics import _error, logger
from path_security import PathTraversalError, safe_join, sanitize_component


LTX_OVERRIDE_MAX_FILE_BYTES = 16 * 1024 * 1024
LTX_OVERRIDE_MAX_FILES = 512
LTX_OVERRIDE_MAX_TOTAL_BYTES = 64 * 1024 * 1024


def ltx_override_dir(root: Path, project: str) -> Path:
    return safe_join(Path(root), "projects", sanitize_component(project),
                     "ltx_overrides", "configs")


def _ltx_project_dir(root: Path, project: str, name: str) -> Path:
    return safe_join(Path(root), "projects",
                     sanitize_component(project), name, "configs")


def ltx_original_dir(root: Path, project: str) -> Path:
    """Pre-edit mount snapshots (Paket V), outside the export tree."""
    return _ltx_project_dir(root, project, "ltx_override_originals")


def ltx_trash_dir(root: Path, project: str) -> Path:
    """Soft-deleted overrides (Paket V): moved, never unlinked."""
    return safe_join(Path(root), "projects",
                     sanitize_component(project), "ltx_overrides_trash")


def _validate_ltx_rel(rel: str) -> str:
    raw = str(rel or "")
    if "\x00" in raw:
        raise ValueError("Invalid LTX path: NUL byte")
    normalized = raw.replace("\\", "/").strip()
    if not normalized:
        raise ValueError("Invalid LTX path: empty")
    if normalized.startswith("/") or normalized.startswith("//") \
            or re.match(r"^[A-Za-z]:", normalized):
        raise ValueError(f"Absolute LTX paths are not allowed: {raw!r}")
    parts = normalized.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError(f"Invalid LTX path: {raw!r}")
    rel = "/".join(parts)
    if not rel.lower().endswith(".ltx"):
        raise ValueError("Only .ltx files can be saved here")
    if not rel[:-4] or rel.lower().endswith("/.ltx") or rel == ".ltx":
        raise ValueError(f"Invalid LTX path: {rel!r}")
    return rel


def save_ltx_override(root: Path, project: str, rel: str,
                      data: bytes,
                      original: Optional[bytes] = None) -> Dict[str, Any]:
    """Persist one LTX-editor save as a project override.

    *original* is the pre-edit mount content, passed by the server
    only when no override existed yet; the first snapshot wins and
    lets a later delete restore the mount cache exactly (Paket V)
    instead of leaving the edit behind as fake "mounted" content.

    Returns {path, export_path, bytes, project, has_original};
    raises ValueError for a bad path/oversize and
    PathTraversalError for escapes."""
    rel = _validate_ltx_rel(rel)
    if len(data) > LTX_OVERRIDE_MAX_FILE_BYTES:
        raise ValueError(
            f"LTX content exceeds {LTX_OVERRIDE_MAX_FILE_BYTES} bytes")
    if original is not None:
        if len(original) > LTX_OVERRIDE_MAX_FILE_BYTES:
            raise ValueError(
                "Original LTX content exceeds "
                f"{LTX_OVERRIDE_MAX_FILE_BYTES} bytes")
        snap = safe_join(ltx_original_dir(root, project), rel)
        if not snap.exists():
            snap.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(snap, original)
    target = safe_join(ltx_override_dir(root, project), rel)
    target.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(target, data, backup=True)
    return {"path": rel, "export_path": f"gamedata/configs/{rel}",
            "bytes": len(data), "project": project,
            "has_original": load_ltx_original(root, project, rel)
            is not None}


def load_ltx_original(root: Path, project: str,
                      rel: str) -> Optional[bytes]:
    """Pre-edit snapshot bytes for *rel*, or None if none stored."""
    try:
        rel = _validate_ltx_rel(rel)
        target = _ltx_file_path(ltx_original_dir(root, project), rel)
    except (ValueError, PathTraversalError, LtxOverrideNotFound):
        return None
    if target.is_file():
        return target.read_bytes()
    return None


def load_ltx_override(root: Path, project: str,
                      rel: str) -> Optional[bytes]:
    """Project override bytes for *rel*, or None if none saved."""
    try:
        rel = _validate_ltx_rel(rel)
        target = _ltx_file_path(ltx_override_dir(root, project), rel)
    except (ValueError, PathTraversalError, LtxOverrideNotFound):
        return None
    if target.is_file():
        return target.read_bytes()
    return None


def collect_ltx_overrides(root: Path, project: str) -> Dict[str, Any]:
    """List this project's LTX overrides (sorted, capped, honest)."""
    warnings: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    files: List[Dict[str, Any]] = []
    base = ltx_override_dir(root, project)
    if base.is_dir():
        total = 0
        for fp in sorted(base.rglob("*.ltx")):
            rel = fp.relative_to(base).as_posix()
            if fp.is_symlink() or not fp.is_file():
                errors.append(_error(
                    "LTX_OVERRIDE_NOT_REGULAR",
                    f"LTX override '{rel}' is not a regular file; "
                    "export blocked instead of following it"))
                continue
            size = fp.stat().st_size
            if size > LTX_OVERRIDE_MAX_FILE_BYTES:
                errors.append(_error(
                    "LTX_OVERRIDE_TOO_LARGE",
                    f"LTX override '{rel}' is {size} bytes "
                    f"(cap {LTX_OVERRIDE_MAX_FILE_BYTES}); "
                    "export blocked"))
                continue
            total += size
            files.append({"path": rel,
                          "export_path": f"gamedata/configs/{rel}",
                          "bytes": size, "_src": fp,
                          "has_original": load_ltx_original(
                              root, project, rel) is not None})
        if len(files) > LTX_OVERRIDE_MAX_FILES:
            errors.append(_error(
                "LTX_OVERRIDE_TOO_MANY",
                f"{len(files)} LTX overrides exceed the cap of "
                f"{LTX_OVERRIDE_MAX_FILES}; export blocked"))
        if total > LTX_OVERRIDE_MAX_TOTAL_BYTES:
            errors.append(_error(
                "LTX_OVERRIDE_TOTAL_TOO_LARGE",
                f"LTX overrides total {total} bytes (cap "
                f"{LTX_OVERRIDE_MAX_TOTAL_BYTES}); export blocked"))
    return {"files": files, "warnings": warnings, "errors": errors}


# Diff view (Paket W): unified diff of a project override against
# its pre-edit snapshot.  The output is capped so a hand-filled
# 16 MiB override cannot turn the LTX tab into an unbounded render
# job; counts stay exact for every diff we do compute, and the
# cases we refuse (no snapshot, binary content, absurd line counts)
# say so instead of faking a diff against the mount cache -- the
# cache may already contain the edit, so diffing against it would
# lie about what changed.
LTX_DIFF_MAX_LINES = 2000
LTX_DIFF_MAX_INPUT_LINES = 50000


def ltx_override_diff(root: Path, project: str,
                      rel: str) -> Dict[str, Any]:
    """Unified diff: pre-edit snapshot (original) vs. override.

    Raises ValueError for a bad path and LtxOverrideNotFound when
    no override exists.  A legacy override without a snapshot
    returns ``diff_available: False`` with the reason -- never a
    diff against the mount cache.  Text is decoded as cp1251 with
    replacement, exactly like the editor load path."""
    rel = _validate_ltx_rel(rel)
    override = load_ltx_override(root, project, rel)
    if override is None:
        raise LtxOverrideNotFound(f"No LTX override saved for {rel}")
    result: Dict[str, Any] = {
        "path": rel,
        "export_path": f"gamedata/configs/{rel}",
        "project": project,
        "override_bytes": len(override),
        "has_original": False,
        "diff_available": False,
        "identical": False,
        "added_lines": None,
        "removed_lines": None,
        "diff": "",
        "diff_truncated": False,
        "reason": "",
    }
    original = load_ltx_original(root, project, rel)
    if original is None:
        result["reason"] = (
            "No pre-edit snapshot exists for this legacy override "
            "(saved before snapshots were taken), so there is no "
            "honest original to diff against. The mount cache is "
            "not used as a substitute: it may already contain "
            "this edit.")
        return result
    result["has_original"] = True
    result["original_bytes"] = len(original)
    result["identical"] = original == override
    if b"\x00" in original or b"\x00" in override:
        result["reason"] = (
            "Original or override contains NUL bytes (not plain "
            "LTX text); no text diff is shown.")
        return result
    orig_lines = original.decode("cp1251", "replace").splitlines()
    over_lines = override.decode("cp1251", "replace").splitlines()
    result["original_lines"] = len(orig_lines)
    result["override_lines"] = len(over_lines)
    if max(len(orig_lines), len(over_lines)) > LTX_DIFF_MAX_INPUT_LINES:
        result["reason"] = (
            f"File has more than {LTX_DIFF_MAX_INPUT_LINES} lines; "
            "diff refused instead of risking a pathological "
            "comparison. Byte counts and identity above are exact.")
        return result
    added = removed = 0
    shown: List[str] = []
    truncated = False
    for line in difflib.unified_diff(
            orig_lines, over_lines,
            fromfile=f"original (pre-edit snapshot) configs/{rel}",
            tofile=f"project override configs/{rel}",
            lineterm="", n=3):
        if line.startswith("+") and not line.startswith("+++"):
            added += 1
        elif line.startswith("-") and not line.startswith("---"):
            removed += 1
        if len(shown) < LTX_DIFF_MAX_LINES:
            shown.append(line)
        else:
            truncated = True
    result.update({
        "diff_available": True,
        "added_lines": added,
        "removed_lines": removed,
        "diff": "\n".join(shown),
        "diff_truncated": truncated,
    })
    if truncated:
        result["reason"] = (
            f"Diff display truncated to the first "
            f"{LTX_DIFF_MAX_LINES} lines; the added/removed counts "
            "cover the whole file.")
    return result


def _ltx_tree_stats(base: Path, cap: int = 10000) -> Dict[str, Any]:
    """File/byte totals under *base* without following symlinks.

    Paket W: trash and originals grow without rotation by design
    (nothing is auto-deleted); making the growth visible is the
    honest half of that decision.  The scan is capped and says so
    instead of walking an unbounded hand-filled tree."""
    files = total = 0
    truncated = False
    if base.is_dir() and not base.is_symlink():
        for dirpath, dirnames, filenames in os.walk(
                base, followlinks=False):
            dirnames[:] = [d for d in dirnames
                           if not (Path(dirpath) / d).is_symlink()]
            for name in filenames:
                fp = Path(dirpath) / name
                if fp.is_symlink() or not fp.is_file():
                    continue
                if files >= cap:
                    truncated = True
                    break
                files += 1
                total += fp.stat().st_size
            if truncated:
                break
    return {"files": files, "bytes": total, "truncated": truncated}


def ltx_override_storage(root: Path, project: str) -> Dict[str, Any]:
    """Sizes of the override side trees (trash + originals)."""
    return {
        "trash": _ltx_tree_stats(ltx_trash_dir(root, project)),
        "originals": _ltx_tree_stats(
            ltx_original_dir(root, project).parent),
    }


_LTX_TRASH_TOKEN_RE = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{8}$")


class LtxOverrideNotFound(FileNotFoundError):
    """Delete/restore target does not exist (honest 404, no fake ok)."""


class LtxOverrideConflict(FileExistsError):
    """Restore would overwrite a newer override (honest 409)."""


def delete_ltx_override(root: Path, project: str,
                        rel: str) -> Dict[str, Any]:
    """Soft-delete one override: move it (and its .bak) to the
    project trash ``ltx_overrides_trash/<token>/configs/<rel>``.

    Nothing is unlinked; the returned token is the Undo handle for
    :func:`restore_ltx_override`.  Symlinks are refused instead of
    followed.  Raises LtxOverrideNotFound if there is no override."""
    rel = _validate_ltx_rel(rel)
    src = _ltx_file_path(ltx_override_dir(root, project), rel)
    if not src.is_file():
        raise LtxOverrideNotFound(f"No LTX override saved for {rel}")
    size = src.stat().st_size
    token = (datetime.now().strftime("%Y%m%d-%H%M%S")
             + "-" + uuid.uuid4().hex[:8])
    dest = safe_join(ltx_trash_dir(root, project), token, "configs", rel)
    dest.parent.mkdir(parents=True, exist_ok=True)
    os.replace(src, dest)
    bak = backup_path_for(src)
    if bak.is_file() and not bak.is_symlink():
        os.replace(bak, backup_path_for(dest))
    return {"path": rel, "export_path": f"gamedata/configs/{rel}",
            "bytes": size, "project": project, "trash_token": token,
            "has_original": load_ltx_original(root, project, rel)
            is not None}


def restore_ltx_override(root: Path, project: str, rel: str,
                         trash_token: str) -> Dict[str, Any]:
    """Undo a soft-delete: move the trashed override back.

    Refuses (LtxOverrideConflict) when a newer override for the same
    path was saved meanwhile -- Undo must never silently clobber it.
    Raises ValueError for a malformed token and
    LtxOverrideNotFound when the trash entry is gone."""
    rel = _validate_ltx_rel(rel)
    token = str(trash_token or "")
    if not _LTX_TRASH_TOKEN_RE.match(token):
        raise ValueError(f"Invalid trash token: {token!r}")
    src = _ltx_file_path(
        safe_join(ltx_trash_dir(root, project), token, "configs"), rel)
    if not src.is_file():
        raise LtxOverrideNotFound(
            f"No trashed LTX override for {rel} (token {token})")
    dest = _ltx_file_path(ltx_override_dir(root, project), rel)
    if dest.exists() or dest.is_symlink():
        raise LtxOverrideConflict(
            f"A newer LTX override for {rel} already exists; "
            "restore refused instead of overwriting it")
    dest.parent.mkdir(parents=True, exist_ok=True)
    os.replace(src, dest)
    bak = backup_path_for(src)
    if bak.is_file() and not bak.is_symlink() \
            and not backup_path_for(dest).exists():
        os.replace(bak, backup_path_for(dest))
    return {"path": rel, "export_path": f"gamedata/configs/{rel}",
            "bytes": dest.stat().st_size, "project": project,
            "trash_token": token}



def _ltx_file_path(base: Path, rel: str) -> Path:
    """*rel* under *base* without resolving a final symlink.

    ``safe_join`` resolves symlinks that stay inside the base, so a
    hand-planted ``link.ltx -> x.ltx`` would make delete/restore act
    on ``x.ltx``.  Refuse any symlink component below the base."""
    resolved_base = Path(base).resolve()
    raw = str(rel or "")
    if "\x00" in raw:
        raise PathTraversalError("LTX path contains a NUL byte")
    normalized = raw.replace("\\", "/")
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        raise PathTraversalError(
            f"Absolute LTX path not allowed: {raw!r}")
    parts = normalized.split("/")
    if not parts or any(part in ("", ".", "..") for part in parts):
        raise PathTraversalError(
            f"Unsafe or empty LTX path segment in {raw!r}")
    candidate = resolved_base
    for part in parts:
        # Reject traversal segments explicitly (defense in depth even
        # if a caller skipped _validate_ltx_rel).
        if part in ("", ".", ".."):
            raise PathTraversalError(f"Path escapes {resolved_base}: {rel}")
        candidate = candidate / part
        if candidate.is_symlink():
            raise LtxOverrideNotFound(
                f"LTX path '{rel}' contains a symlink; refused")
    # Resolve any symlink ancestors too and require the result to stay
    # inside the base.  candidate itself was checked for a symlink above.
    resolved_candidate = candidate.resolve()
    if (resolved_candidate != resolved_base
            and resolved_base not in resolved_candidate.parents):
        raise PathTraversalError(f"Path escapes {resolved_base}: {rel}")
    return candidate

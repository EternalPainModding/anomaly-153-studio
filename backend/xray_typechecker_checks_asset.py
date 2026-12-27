#!/usr/bin/env python3
"""OGF visual mesh verification and auto-bundling (stage 5)."""
from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Union

from atomic_io import atomic_copy_file
from parser_caps import glob_capped, read_text_capped
from xray_typechecker_index import (
    UNPACKED_MESHES_DIR,
    _contained,
    _resolve_gamedata_dir,
)

logger = logging.getLogger(__name__)


def ogf_visual_check(gamedata_dir: Union[str, Path], level_name: str = "l01_escape") -> Dict[str, Any]:
    gd_dir = _resolve_gamedata_dir(gamedata_dir)
    configs_dir = gd_dir / "configs"
    mod_meshes_dir = gd_dir / "meshes"

    errors: List[str] = []
    warnings: List[str] = []
    checked_visuals: List[Dict[str, Any]] = []
    auto_copied: List[str] = []

    if configs_dir.is_dir():
        rx_vis = re.compile(r"^\s*visual\s*=\s*([^\s;]+)", re.I)
        for lf in glob_capped(configs_dir, "*.ltx", recursive=True):
            raw = (read_text_capped(lf, encoding="cp1251") or "")
            rel_ltx = lf.relative_to(gd_dir)
            for lineno, line in enumerate(raw.splitlines(), start=1):
                code_part = line.split(";", 1)[0].strip()
                m = rx_vis.match(code_part)
                if not m:
                    continue
                vis_raw = m.group(1).strip().strip('"').strip("'")
                vis_norm = vis_raw.replace("\\", "/").lstrip("/")
                if not vis_norm.lower().endswith(".ogf"):
                    vis_norm += ".ogf"

                # visual = ..\..\outside.ogf must neither read from
                # outside the unpacked meshes nor write outside
                # gamedata/meshes/ during the auto-copy.
                import mesh_vfs_resolve  # noqa: E402
                try:
                    import db0_vfs  # noqa: E402
                    vfs = db0_vfs.get_global_vfs()
                except Exception:
                    vfs = None
                unp_path = _contained(UNPACKED_MESHES_DIR, vis_norm)
                mod_path = _contained(mod_meshes_dir, vis_norm)

                _, exists_any = mesh_vfs_resolve.mesh_exists_anywhere(
                    vis_norm,
                    unpacked_meshes_dir=UNPACKED_MESHES_DIR,
                    project_gamedata_dir=gd_dir,
                    vfs=vfs,
                )
                exists_unpacked = unp_path is not None and unp_path.is_file()
                exists_mod = mod_path is not None and mod_path.is_file()
                copied_now = False

                if exists_unpacked and not exists_mod and mod_path is not None:
                    try:
                        atomic_copy_file(unp_path, mod_path)
                        exists_mod = True
                        copied_now = True
                        auto_copied.append(vis_norm)
                    except Exception as exc:
                        logger.warning(
                            "Could not auto-copy mesh %s to %s",
                            unp_path, mod_path, exc_info=True,
                        )
                        warnings.append(
                            f"[ogf_visual_check] Could not auto-copy '{vis_norm}' to "
                            f"gamedata/meshes/: {exc}"
                        )

                ok = exists_any or exists_unpacked or exists_mod
                checked_visuals.append({
                    "source": f"{rel_ltx}:{lineno}",
                    "visual": vis_norm,
                    "exists_in_unpacked": exists_unpacked,
                    "exists_in_gamedata": exists_mod,
                    "exists_in_vfs": exists_any and not (exists_unpacked or exists_mod),
                    "auto_copied": copied_now,
                    "ok": ok,
                })

                if not ok:
                    errors.append(
                        f"[ogf_visual_check] {rel_ltx}:{lineno}: OGF mesh '{vis_norm}' exists in neither "
                        f"'{UNPACKED_MESHES_DIR}', 'gamedata/meshes/', nor mounted VFS -> engine crash on spawn!"
                    )

    return {
        "id": "ogf_visual_check",
        "name": "Check 5: OGF Visual Mesh Verification & Auto-Bundle into gamedata/meshes/",
        "ok": len(errors) == 0,
        "status": "passed" if not errors else "failed",
        "checked_count": len(checked_visuals),
        "auto_copied_meshes": auto_copied,
        "checked_visuals": checked_visuals,
        "errors": errors,
        "warnings": warnings,
    }


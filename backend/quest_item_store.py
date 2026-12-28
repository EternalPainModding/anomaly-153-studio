"""Persistent custom quest-item store and path constants.

Extracted from ``quest_item_cloner_service.py``.  Owns the index paths,
legacy aliases, the read-modify-write lock, load/save and the
list/delete service functions.  The monolith facade re-exports every
name here so existing callers keep working unchanged.
"""
from __future__ import annotations

import json
import logging
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from atomic_io import atomic_write_text  # noqa: E402
from studio_root import get_studio_root  # noqa: E402
from quest_item_validation import _sanitize_section_id  # noqa: E402
import project_scope  # noqa: E402


logger = logging.getLogger(__name__)

# Serializes custom_quest_items.json read-modify-write cycles.
_ITEMS_LOCK = threading.RLock()

ROOT = get_studio_root()
UNPACKED_DIR = ROOT / ".studio_cache" / "vfs_mount"
UNPACKED_MESHES_DIR = UNPACKED_DIR / "meshes"
INDEX_DIR = ROOT / "index"
# Legacy aliases: both used to point at phantom tools/_re_index trees;
# there is exactly one store now (index/custom_quest_items.json).
TOOLS_RE_INDEX_DIR = INDEX_DIR
MAIN_RE_INDEX_DIR = INDEX_DIR

CUSTOM_QUEST_ITEMS_PATH = INDEX_DIR / "custom_quest_items.json"
MIRROR_QUEST_ITEMS_PATH = CUSTOM_QUEST_ITEMS_PATH

def _load_stored_items_status():
    """(items, warning, unrecoverable).  Paket AT: a corrupt store
    read as "no custom items" (log only); the next clone/delete
    then overwrote it with just the new/remaining items and
    claimed success.  A readable mirror recovers with a warning;
    with no readable copy, writes refuse instead of overwriting."""
    seen = []
    for path in (CUSTOM_QUEST_ITEMS_PATH, MIRROR_QUEST_ITEMS_PATH):
        if path not in seen:
            seen.append(path)
    corrupt = []
    for path in seen:
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("items"), list):
                items = data["items"]
            elif isinstance(data, list):
                items = data
            else:
                raise ValueError(
                    "custom quest items file has no items list")
        except Exception as exc:
            logger.warning(
                "Stored quest items %s unreadable", path, exc_info=True
            )
            corrupt.append(f"{path.name} ({type(exc).__name__}: {exc})")
            continue
        if corrupt:
            return items, (
                "custom quest items store corrupt: "
                + "; ".join(corrupt)
                + f"; recovered {len(items)} item(s) from {path.name}"), False
        return items, None, False
    if corrupt:
        return [], (
            "custom quest items store corrupt: " + "; ".join(corrupt)
            + "; saved items are not shown and clone/delete/bundle "
            "are refused until the file is fixed or removed"), True
    return [], None, False


def _load_stored_items() -> list:
    return _load_stored_items_status()[0]


def _save_stored_items(items: list) -> str:
    TOOLS_RE_INDEX_DIR.mkdir(parents=True, exist_ok=True)
    MAIN_RE_INDEX_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "count": len(items),
        "items": items,
    }
    serialized = json.dumps(payload, indent=2, ensure_ascii=False)
    atomic_write_text(CUSTOM_QUEST_ITEMS_PATH, serialized, encoding="utf-8", backup=True)
    try:
        if MIRROR_QUEST_ITEMS_PATH != CUSTOM_QUEST_ITEMS_PATH:
            atomic_write_text(MIRROR_QUEST_ITEMS_PATH, serialized, encoding="utf-8")
    except Exception:
        logger.warning(
            "Could not mirror quest items to %s",
            MIRROR_QUEST_ITEMS_PATH, exc_info=True,
        )
    return str(CUSTOM_QUEST_ITEMS_PATH)


def list_custom_quest_items() -> dict:
    """Returns the active project's custom quest items + templates."""
    stored, store_warning, _corrupt = _load_stored_items_status()
    items = project_scope.scoped_list(
        stored, project_scope.active_project_id())
    # Imported here to avoid a cycle: quest_item_templates owns the
    # curated table and resolves the meshes dir through quest_item_store.
    from quest_item_templates import get_vanilla_quest_item_templates
    return {
        "ok": True,
        "store_warning": store_warning,
        "count": len(items),
        "index_path": str(CUSTOM_QUEST_ITEMS_PATH),
        "items": items,
        "templates": get_vanilla_quest_item_templates()["templates"],
    }


def delete_custom_quest_item(section_id: str) -> dict:
    """Deletes a custom quest item by section_id from custom_quest_items.json."""
    target = _sanitize_section_id(section_id)
    with _ITEMS_LOCK:
        items, store_warning, store_corrupt = _load_stored_items_status()
        if store_corrupt:
            return {"ok": False, "code": "CUSTOM_QUEST_ITEMS_CORRUPT",
                    "error": store_warning + "; nothing was deleted",
                    "deleted": False, "removed_count": 0,
                    "section_id": target}
        active = project_scope.active_project_id()
        filtered = [
            it for it in items
            if not (isinstance(it, dict)
                    and it.get("section_id") == target
                    and project_scope.belongs_to(it, active))
        ]
        removed = len(items) - len(filtered)
        index_path = _save_stored_items(filtered)
    return {
        "ok": True,
        "deleted": removed > 0,
        "removed_count": removed,
        "section_id": target,
        "remaining_count": len(filtered),
        "index_path": index_path,
    }

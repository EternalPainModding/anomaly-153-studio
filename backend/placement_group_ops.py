"""Group placement ops router (M2.1 split)."""
from __future__ import annotations

from typing import Any, Dict

from placement_group_clipboard import handle_group_clipboard_ops
from placement_group_core import handle_group_core_ops
from placement_group_layout import handle_group_layout_ops


def handle_group_ops(
    op: str,
    body: Dict[str, Any],
    level: str,
    find_nearest_ai_fn=None,
    get_ground_height_fn=None,
) -> Dict[str, Any] | None:
    for handler in (
        handle_group_core_ops,
        handle_group_layout_ops,
        handle_group_clipboard_ops,
    ):
        result = handler(
            op, body, level, find_nearest_ai_fn, get_ground_height_fn)
        if result is not None:
            return result
    return None

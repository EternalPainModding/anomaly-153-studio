"""Validation for a whole-graphs mapping inside an autosave payload.

The store keys every entry as ``"<kind>:<graph_id>"``.  The loader treats
a key/identity mismatch as corruption (``graph_persistence.extract_entry``
appends "stored graph identity ... does not match its key"), so a writer
must reject the same inconsistency instead of persisting an entry that
can never be loaded cleanly.  This keeps the writer's check beside the
loader's notion of identity rather than duplicating the key format.
"""
from __future__ import annotations

from typing import Any, Dict, List

import graph_persistence

MAX_PROBLEMS = 50


def validate_graphs_mapping(graphs: Any, limit: int,
                           already: int = 0) -> List[str]:
    """Return problems for a ``graphs`` mapping.

    Caps the total report at ``MAX_PROBLEMS`` entries (including
    *already* collected problems), matching the inline writer cap.  An
    empty list means the mapping is valid and ready to persist.
    """
    if not isinstance(graphs, dict):
        return ["'graphs' must be an object"]
    if len(graphs) > limit:
        return [f"'graphs' has {len(graphs)} entries (limit {limit})"]
    problems: List[str] = []
    for key, entry in graphs.items():
        if (isinstance(entry, dict)
                and graph_persistence.graph_key(
                    entry.get("kind"), entry.get("graph_id")) != key):
            problems.append(f"graphs[{key!r}]: identity does not match key")
        problems.extend(
            f"graphs[{key!r}]: {p}"
            for p in graph_persistence.validate_graph_entry(entry))
        if len(problems) + already >= MAX_PROBLEMS:
            problems.append("... further graph problems omitted")
            break
    return problems
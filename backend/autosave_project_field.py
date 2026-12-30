"""Keep an autosave's project field aligned with its directory.

The autosave JSON stores a redundant ``project`` field.  The directory is
authoritative: trusting the field would let a mismatched/corrupt state file
re-activate another project, and the next autosave would write into that
project's ``autosave/state_latest.json``.  The rest of the state is still
used; only the redundant field is normalized (with a warning), so a
metadata mismatch never quarantines valid content.
"""
from __future__ import annotations

import logging

from path_security import sanitize_component

logger = logging.getLogger("autosave_persistence")


def normalize_project_field(loaded: dict, project: str) -> dict:
    """Force *loaded*'s ``project`` to *project*'s canonical directory name."""
    canonical = sanitize_component(project)
    stored = loaded.get("project")
    if stored != canonical:
        logger.warning(
            "Autosave for project %r has project field %r; using %r",
            project, stored, canonical)
        loaded["project"] = canonical
    return loaded

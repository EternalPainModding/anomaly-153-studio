#!/usr/bin/env python3
"""Config index for quest reference validation (Paket J).

Paket H proved only ``smart_terrain``/``level`` from all.spawn; NPC
character ids, item/squad sections, dialog ids and string ids live in
configs.  This module indexes them from the *mounted* data the game
itself would load, in game priority order:

1. active project LTX-editor overrides
   ``ltx_overrides/configs/**`` (Paket X: these ship in the export
   and win over generated files, so the index must see them --
   before, an LTX edit was invisible to reference validation),
2. active studio project ``gamedata/configs/**`` (what export packs),
3. loose ``<anomaly_path>/gamedata/configs/**``,
4. packed ``.db0`` VFS entries ``configs/**``.

A higher-priority file shadows the same relative path below it (the
game never sees the shadowed copy, so neither does the index).

Indexed kinds: LTX ``section`` (all), ``npc`` (character sections +
specific_character ids), ``profile`` (character_profile values +
npc_profile character ids), ``item`` (items/weapons sections),
``squad`` (squad_descr / online_offline_group sections), ``task``
(misc/task sections), ``dialog`` (gameplay dialog ids), ``string``
(string-table ids), plus info-portion producers/consumers and
``give_task(...)`` targets found in configs/scripts.

Completeness is honest and per kind.  An addon-only mount (e.g. the
New Levels test data: no ``configs/system.ltx``, no vanilla
``character_desc_general.xml``) indexes what it contains but proves
*nothing* complete -- a missing vanilla item there is not an error.
A kind is only reported complete when the mount carries the core
vanilla anchors for that kind, every candidate file was read within
the caps, and no file had to be skipped.  Caps (file count, per-file
and total bytes, ids per kind) degrade to "incomplete with reason",
never to a silently truncated "complete".

This module is a thin facade: the pure parser/classifier,
``build_index_from_texts``/``index_summary`` and the mounted-data
collection/cache live in the three sibling modules and are re-exported
here so every historical import path keeps working.
"""
from __future__ import annotations

# Pure parser/classifier: caps, section/id regexes, _clean_id, _IndexBuilder.
from config_index_builder import (  # noqa: F401
    MAX_CONFIG_FILES,
    MAX_FILE_BYTES,
    MAX_ID_CHARS,
    MAX_IDS_PER_KIND,
    MAX_PARENTS_PER_SECTION,
    MAX_REF_IDS,
    MAX_SECTION_KEYS,
    MAX_SECTIONS,
    MAX_SKIPPED_STORED,
    MAX_TOTAL_BYTES,
    _ACTOR_DIALOG_RE,
    _CHARACTER_RE,
    _CORE_ANCHORS,
    _DIALOG_RE,
    _GIVE_INFO_RE,
    _GIVE_TASK_RE,
    _HAS_INFO_RE,
    _ID_RE,
    _INFO_TOKEN_RE,
    _ITEM_PARENT_HINTS,
    _ITEM_ROOTS,
    _KIND_ANCHORS,
    _KINDS,
    _KEY_RE,
    _NPC_ROOTS,
    _SECTION_RE,
    _SPECIFIC_RE,
    _STRING_RE,
    _SQUAD_ROOTS,
    _clean_id,
    _IndexBuilder,
)
# Pure text-corpus build/completeness and the API summary view.
from config_index_texts import build_index_from_texts, index_summary  # noqa: F401
# Mounted-data collection, process cache and cached config_index() orchestration.
from config_index_mount import (  # noqa: F401
    _BUILD_LOCK,
    _CACHE,
    _CACHE_LOCK,
    _active_project_dir,
    _collect_loose,
    _collect_vfs,
    logger,
    _note_skipped,
    _priority_vfs_config_keys,
    _project_gamedata,
    _project_ltx_overrides,
    _vfs_entries_snapshot,
    clear_cache,
    config_index,
)

# Paket X: join the central invalidation registry (B17).  Before,
# only hot reload cleared this cache, so a project switch to a
# project without gamedata/ (same cache key) or an LTX-override
# save/delete kept serving the stale index until restart.
from cache_registry import register_cache_invalidator as _reg_cache  # noqa: E402
_reg_cache("config_index", clear_cache)

import vfs_browse_service as _vfs_browse_service  # noqa: F401  # Wave 3: routes/vfs_level
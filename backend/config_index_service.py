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
"""
from __future__ import annotations

import logging
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import parser_caps
from path_security import is_within, safe_join

logger = logging.getLogger(__name__)

# Caps: generous for a full Anomaly install (a few thousand config
# files, tens of MB of text) while bounding crafted mounts.
MAX_CONFIG_FILES = 20_000
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_TOTAL_BYTES = 256 * 1024 * 1024
MAX_IDS_PER_KIND = 500_000
MAX_SECTION_KEYS = 512  # keys inspected per LTX section
# Paket N fuzz caps: crafted mounts must not grow the index
# without bound (reference sets, section tables, skipped list).
# Hitting any cap downgrades completeness with a stated reason.
MAX_SECTIONS = 500_000
MAX_REF_IDS = 500_000  # per reference set (info/dialog/squad refs)
MAX_PARENTS_PER_SECTION = 64
MAX_SKIPPED_STORED = 1_000  # stored names; the count stays exact
# Paket R audit: ids/section names had no length cap, so one
# crafted 8 MB config line became an 8 MB index id (and summary
# payload).  Real Anomaly ids are far below this.
MAX_ID_CHARS = 256

_KINDS = ("section", "npc", "profile", "item", "squad", "task",
          "dialog", "string")

# Core vanilla anchors: without these the mount is an addon/partial
# tree and cannot prove a namespace complete.  Paths are relative to
# configs/.  ``system.ltx`` + ``game.ltx`` gate everything (a real
# Anomaly install always has both, loose or packed).
_CORE_ANCHORS = ("system.ltx", "game.ltx")
_KIND_ANCHORS: Dict[str, Tuple[str, ...]] = {
    "npc": ("gameplay/character_desc_general.xml",),
    "profile": ("gameplay/npc_profiles.xml",),
    "item": ("items/items.ltx",),
    "squad": ("misc/squad_descr/squad_descr.ltx",),
    "task": ("misc/task/tm_general.ltx",),
    "dialog": ("gameplay/dialogs.xml",),
    "string": ("text/eng/st_general.xml",),
    "section": ("system.ltx",),
}

# Engine root classes (section parents that classify a child even
# when the root itself is not in the mounted configs).
_NPC_ROOTS = {"stalker", "stalker_strong", "actor", "monster",
              "mutant", "online_offline_group_member"}
_SQUAD_ROOTS = {"online_offline_group"}
_ITEM_ROOTS = {
    "tch_quest", "identity_immunities", "wpn_base", "weapon",
    "ammo_base", "outfit_base", "helmet_base", "artefact",
    "device_base", "food_base", "drug_base", "itm_base",
}
# Parent-name fragments that mark item inheritance in Anomaly LTX
# (wpn_ak74 -> wpn_ak74_base style chains stay inside weapons/).
_ITEM_PARENT_HINTS = ("wpn_", "ammo_", "outfit", "helmet",
                      "artefact", "device", "tch_")

_SECTION_RE = re.compile(
    r"^\s*\[([A-Za-z0-9_@.\-]+)\]\s*(?::([^\s;]+))?\s*(?:;.*)?$")
_KEY_RE = re.compile(r"^\s*([A-Za-z0-9_$]+)\s*=\s*([^;]*?)\s*(?:;.*)?$")
_DIALOG_RE = re.compile(r"<dialog\s+id=\"([^\"]+)\"")
_SPECIFIC_RE = re.compile(r"<specific_character\s+id=\"([^\"]+)\"")
_CHARACTER_RE = re.compile(r"<character\s+id=\"([^\"]+)\"")
_STRING_RE = re.compile(r"<string\s+id=\"([^\"]+)\"")
_ACTOR_DIALOG_RE = re.compile(r"<actor_dialog>([^<]+)</actor_dialog>")
_GIVE_INFO_RE = re.compile(r"<give_info>([^<]+)</give_info>")
_HAS_INFO_RE = re.compile(r"<(?:has_info|dont_has_info)>([^<]+)</")
_GIVE_TASK_RE = re.compile(
    r"give_task\s*\(\s*[\"']?([A-Za-z0-9_]+)[\"']?\s*\)")
_INFO_TOKEN_RE = re.compile(r"([+\-])([A-Za-z][A-Za-z0-9_]*)")
_ID_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.\-]*$")


def _clean_id(raw: str) -> Optional[str]:
    value = str(raw or "").strip().strip("\"'")
    if len(value) > MAX_ID_CHARS:
        return None
    return value if _ID_RE.match(value) else None


class _IndexBuilder:
    def __init__(self) -> None:
        self.ids: Dict[str, set] = {k: set() for k in _KINDS}
        self.section_parents: Dict[str, List[str]] = {}
        self.section_keys: Dict[str, Dict[str, str]] = {}
        self.section_files: Dict[str, List[str]] = {}
        self.info_producers: set = set()
        self.info_consumers: set = set()
        self.give_task_targets: set = set()
        self.dialog_refs: set = set()
        self.simulation_squad_refs: set = set()
        self.simulation_smarts: set = set()
        self.files_read = 0
        self.bytes_read = 0
        self.skipped: List[str] = []
        self.skipped_total = 0
        self.cap_reasons: set = set()
        self.origins: Dict[str, int] = {}

    def add(self, kind: str, raw: str) -> None:
        value = _clean_id(raw)
        if value is None:
            return
        bucket = self.ids[kind]
        if len(bucket) < MAX_IDS_PER_KIND:
            bucket.add(value)
        elif value not in bucket:
            self.cap_reasons.add(f"{kind} id cap reached")

    def add_ref(self, bucket: set, value: Any, label: str) -> None:
        if not isinstance(value, str) or not value:
            return
        if len(value) > MAX_ID_CHARS:
            self.cap_reasons.add(f"{label} reference over "
                                 f"{MAX_ID_CHARS} chars skipped")
            return
        if len(bucket) < MAX_REF_IDS:
            bucket.add(value)
        elif value not in bucket:
            self.cap_reasons.add(f"{label} reference cap reached")

    # -- LTX ---------------------------------------------------------
    def parse_ltx(self, rel: str, text: str) -> None:
        current: Optional[str] = None
        keys: Dict[str, str] = {}
        base = rel.rsplit("/", 1)[-1]
        # simulation.ltx / mod_simulation_*.ltx map smart -> squads;
        # simulation_objects* map smart -> faction availability and
        # must not be read as squad references.
        is_simulation = base.startswith(("simulation.",
                                         "mod_simulation_")) and \
            "objects" not in base

        def flush() -> None:
            if current is None:
                return
            merged = self.section_keys.setdefault(current, {})
            for key, value in keys.items():
                if len(merged) >= MAX_SECTION_KEYS \
                        and key not in merged:
                    self.cap_reasons.add("section key cap reached")
                    break
                merged[key] = value
            if is_simulation:
                # [smart] sections whose keys are squad sections.
                self.add_ref(self.simulation_smarts, current,
                             "simulation smart")
                for key in keys:
                    if key not in ("max_population", "respawn_params"):
                        ref = _clean_id(key)
                        if ref:
                            self.add_ref(
                                self.simulation_squad_refs, ref,
                                "simulation squad")

        for line in text.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith(";"):
                continue
            if stripped.startswith("!["):
                # DLTX merge header (![dialogs] >files = ...): not a
                # section definition.
                flush()
                current, keys = None, {}
                continue
            match = _SECTION_RE.match(line)
            if match:
                flush()
                current = match.group(1)
                keys = {}
                if len(current) > MAX_ID_CHARS:
                    self.cap_reasons.add(
                        f"section name over {MAX_ID_CHARS} chars "
                        "skipped")
                    current = None
                    continue
                if current not in self.section_files \
                        and len(self.section_files) >= MAX_SECTIONS:
                    self.cap_reasons.add("section cap reached")
                    current = None
                    continue
                self.add("section", current)
                files = self.section_files.setdefault(current, [])
                if rel not in files and len(files) < 64:
                    files.append(rel)
                parents = [p.strip() for p in
                           (match.group(2) or "").split(",") if p.strip()]
                if len(parents) > MAX_PARENTS_PER_SECTION:
                    self.cap_reasons.add(
                        "section parent cap reached")
                    parents = parents[:MAX_PARENTS_PER_SECTION]
                if parents:
                    self.section_parents.setdefault(current, parents)
                continue
            if current is None or len(keys) >= MAX_SECTION_KEYS:
                continue
            kmatch = _KEY_RE.match(line)
            if kmatch:
                keys[kmatch.group(1)] = kmatch.group(2)
            elif is_simulation and _ID_RE.match(stripped):
                # Bare squad name line in a simulation section.
                keys.setdefault(stripped, "")
        flush()
        self._scan_info_and_tasks(text)

    def _scan_info_and_tasks(self, text: str) -> None:
        for match in _GIVE_TASK_RE.finditer(text):
            self.add_ref(self.give_task_targets, match.group(1),
                         "give_task")
        # %+info% / %-info% action tokens and {+info} gates.  Only
        # inside %...% / {...} groups so arithmetic text cannot leak.
        for action, gate in re.findall(
                r"%([^%]*)%|\{([^}]*)\}", text):
            if action:
                # %+info% grants, %-info% disables: both prove the
                # info-portion exists in the mounted data.
                for _sign, info in _INFO_TOKEN_RE.findall(action):
                    self.add_ref(self.info_producers, info, "info producer")
            else:
                for _sign, info in _INFO_TOKEN_RE.findall(gate):
                    self.add_ref(self.info_consumers, info, "info consumer")
        # tm_*.ltx style: on_complete = %=...% +info_done -info_old
        # (bare tokens outside %...%).  Underscore required so
        # arithmetic/comparisons cannot leak in as info-portions.
        for info in re.findall(
                r"(?<![A-Za-z0-9_])[+\-]([A-Za-z][A-Za-z0-9]*"
                r"(?:_[A-Za-z0-9]+)+)(?![A-Za-z0-9_])", text):
            self.add_ref(self.info_producers, info, "info producer")

    # -- XML ---------------------------------------------------------
    def parse_xml(self, rel: str, text: str) -> None:
        text = parser_caps.strip_xml_comments(text)
        for match in _DIALOG_RE.finditer(text):
            self.add("dialog", match.group(1))
        for match in _SPECIFIC_RE.finditer(text):
            self.add("npc", match.group(1))
        if "npc_profile" in rel:
            for match in _CHARACTER_RE.finditer(text):
                self.add("profile", match.group(1))
        if "/text/" in rel or "<string_table" in text:
            for match in _STRING_RE.finditer(text):
                self.add("string", match.group(1))
        for match in _ACTOR_DIALOG_RE.finditer(text):
            ref = _clean_id(match.group(1))
            if ref:
                self.add_ref(self.dialog_refs, ref, "dialog")
        for match in _GIVE_INFO_RE.finditer(text):
            ref = _clean_id(match.group(1))
            if ref:
                self.add_ref(self.info_producers, ref, "info producer")
        for match in _HAS_INFO_RE.finditer(text):
            ref = _clean_id(match.group(1))
            if ref:
                self.add_ref(self.info_consumers, ref, "info consumer")
        self._scan_info_and_tasks(text)

    # -- classification ----------------------------------------------
    def _ancestors(self, section: str) -> set:
        seen: set = set()
        stack = list(self.section_parents.get(section, []))
        while stack and len(seen) < 256:
            parent = stack.pop()
            if parent in seen:
                continue
            seen.add(parent)
            stack.extend(self.section_parents.get(parent, []))
        return seen

    def classify(self) -> None:
        for section, rels in self.section_files.items():
            rel = rels[0]
            keys = self.section_keys.get(section, {})
            ancestors = self._ancestors(section)
            parents = self.section_parents.get(section, [])
            if "character_profile" in keys:
                self.add("profile", keys["character_profile"])
                self.add("npc", section)
            if keys.get("community") and keys.get("spec_rank"):
                self.add("npc", section)
            if ancestors & _NPC_ROOTS or \
                    any(p.startswith(("sim_default_", "stalker"))
                        for p in parents):
                self.add("npc", section)
            if ancestors & _SQUAD_ROOTS or \
                    any("/squad_descr/" in r for r in rels) or \
                    ("npc" in keys and "target_smart" in keys):
                self.add("squad", section)
            if any("/misc/task/" in r for r in rels) or \
                    rel.rsplit("/", 1)[-1].startswith("tm_") and (
                        "target_functor" in keys
                        or "status_functor" in keys
                        or "job_descr" in keys):
                self.add("task", section)
            if any(r.startswith(("items/", "weapons/")) or
                   "/items/" in r or "/weapons/" in r
                   for r in rels) or \
                    ancestors & _ITEM_ROOTS or \
                    "inv_name" in keys or \
                    str(keys.get("kind", "")).startswith("i_") or \
                    any(hint in p for p in parents
                        for hint in _ITEM_PARENT_HINTS):
                self.add("item", section)
            story_id = _clean_id(keys.get("story_id", ""))
            if story_id and section in self.ids["npc"]:
                self.add("npc", story_id)


def build_index_from_texts(
        texts: Dict[str, str],
        origins: Optional[Dict[str, str]] = None,
        skipped: Optional[List[str]] = None,
        skipped_total: Optional[int] = None) -> Dict[str, Any]:
    """Pure index build over {configs-relative path: text}.

    ``origins`` maps relpath -> project_override/project/loose/vfs;
    ``skipped`` lists candidate files that could not be read within
    caps (they downgrade completeness, honestly).
    """
    builder = _IndexBuilder()
    skipped_list = [str(x) for x in (skipped or [])]
    builder.skipped_total = (len(skipped_list)
                             if skipped_total is None
                             else max(int(skipped_total),
                                      len(skipped_list)))
    builder.skipped = skipped_list[:MAX_SKIPPED_STORED]
    if not isinstance(texts, dict):
        texts = {}
    # Only usable {str: str} entries; anything else is skipped
    # honestly instead of crashing the index build.
    usable = {}
    for rel, text in texts.items():
        if isinstance(rel, str) and isinstance(text, str):
            usable[rel] = text
        else:
            builder.skipped_total += 1
            if len(builder.skipped) < MAX_SKIPPED_STORED:
                builder.skipped.append(
                    f"{rel!r} (not a text config entry)")
    if len(usable) > MAX_CONFIG_FILES:
        builder.cap_reasons.add("config file cap reached")
        builder.skipped_total += len(usable) - MAX_CONFIG_FILES
        usable = {rel: usable[rel]
                  for rel in sorted(usable)[:MAX_CONFIG_FILES]}
    texts = usable
    present = set(texts)
    for rel in sorted(texts):
        text = texts[rel]
        builder.files_read += 1
        builder.bytes_read += len(text.encode("utf-8", "ignore"))
        origin = (origins or {}).get(rel, "loose")
        builder.origins[origin] = builder.origins.get(origin, 0) + 1
        if rel.endswith(".ltx"):
            builder.parse_ltx(rel, text)
        elif rel.endswith(".xml"):
            builder.parse_xml(rel, text)
        elif rel.endswith(".script"):
            builder._scan_info_and_tasks(text)
    builder.classify()

    core_missing = [a for a in _CORE_ANCHORS if a not in present]
    complete_kinds: List[str] = []
    incomplete: Dict[str, List[str]] = {}
    for kind in _KINDS:
        reasons: List[str] = []
        if core_missing:
            reasons.append(
                "core vanilla configs missing ("
                + ", ".join(core_missing)
                + "); mount is an addon/partial tree, not a full "
                  "installation")
        for anchor in _KIND_ANCHORS.get(kind, ()):
            if anchor not in present:
                reasons.append(f"anchor {anchor} not in mounted data")
        if builder.skipped_total:
            reasons.append(
                f"{builder.skipped_total} config file(s) skipped "
                "(unreadable or over size cap)")
        if len(builder.ids[kind]) >= MAX_IDS_PER_KIND:
            reasons.append(f"{kind} id cap reached")
        for cap_reason in sorted(builder.cap_reasons):
            if cap_reason not in reasons:
                reasons.append(cap_reason)
        if reasons:
            incomplete[kind] = reasons
        else:
            complete_kinds.append(kind)

    known = {kind: sorted(builder.ids[kind]) for kind in _KINDS}
    return {
        "ok": True,
        "available": builder.files_read > 0,
        "source": "mounted configs (LTX overrides > project > loose gamedata > .db0 VFS)",
        "files_read": builder.files_read,
        "bytes_read": builder.bytes_read,
        "origins": builder.origins,
        "skipped_files": builder.skipped[:50],
        "skipped_count": builder.skipped_total,
        "cap_reasons": sorted(builder.cap_reasons),
        "counts": {kind: len(known[kind]) for kind in _KINDS},
        "known_refs": known,
        "refs_complete_kinds": complete_kinds,
        "incomplete_kinds": incomplete,
        "core_anchors_missing": core_missing,
        "info_producers": sorted(builder.info_producers),
        "info_consumers": sorted(builder.info_consumers),
        "give_task_targets": sorted(builder.give_task_targets),
        "dialog_refs": sorted(builder.dialog_refs),
        "simulation_squad_refs": sorted(builder.simulation_squad_refs),
        "simulation_smarts": sorted(builder.simulation_smarts),
    }


def index_summary(index: Dict[str, Any]) -> Dict[str, Any]:
    """Index without the (large) id lists, for API responses."""
    drop = ("known_refs", "info_producers", "info_consumers",
            "give_task_targets", "dialog_refs",
            "simulation_squad_refs", "simulation_smarts")
    summary = {k: v for k, v in index.items() if k not in drop}
    summary["info_producer_count"] = len(index.get("info_producers", []))
    summary["give_task_target_count"] = len(
        index.get("give_task_targets", []))
    return summary


# ---------------------------------------------------------------------------
# Mounted-data collection (LTX overrides > project > loose > VFS), cached
# ---------------------------------------------------------------------------

_CACHE: Dict[str, Any] = {}
_CACHE_LOCK = threading.RLock()
# Serializes full index builds.  Two cold requests used to scan every
# config twice and race the cache publish; a build now runs once and
# waiters reuse its result.  RLock because build helpers never call
# config_index(), but keep re-entrancy safe for future callers.
_BUILD_LOCK = threading.RLock()


def clear_cache() -> None:
    with _CACHE_LOCK:
        _CACHE.clear()


def _vfs_entries_snapshot(vfs: Any) -> Dict[Any, Any]:
    """Copy of the VFS entry table without racing a concurrent rebuild.

    ``_collect_vfs`` and the cache key used to iterate the live dict
    directly; while another thread called ``vfs.build_index()`` (hot
    reload / settings save), that could raise RuntimeError/KeyError or
    index a torn table.  Prefer the VFS's own locked snapshot and fall
    back to its lock for simple test doubles.
    """
    snapshot = getattr(vfs, "entries_snapshot", None)
    if callable(snapshot):
        try:
            got = snapshot()
            if isinstance(got, dict):
                return got
        except Exception:
            logger.warning("VFS entries_snapshot failed; using raw entries",
                           exc_info=True)
    lock = getattr(vfs, "_lock", None)
    if lock is not None:
        with lock:
            entries = getattr(vfs, "entries", {}) or {}
            return dict(entries) if isinstance(entries, dict) else {}
    entries = getattr(vfs, "entries", {}) or {}
    return dict(entries) if isinstance(entries, dict) else {}


def _note_skipped(skipped: List[str], counter: List[int],
                  message: str) -> None:
    """Exact skipped count, bounded stored names (fuzz cap)."""
    counter[0] += 1
    if len(skipped) < MAX_SKIPPED_STORED:
        skipped.append(message)


def _collect_loose(root: Path, origin: str,
                   texts: Dict[str, str], origins: Dict[str, str],
                   skipped: List[str], budget: List[int],
                   skipped_counter: Optional[List[int]] = None) -> None:
    """Read configs/** (+ scripts/*.script) under a gamedata root."""
    if skipped_counter is None:
        skipped_counter = [len(skipped)]
    if not root.is_dir():
        return
    candidates: List[Tuple[str, Path]] = []
    for sub, pattern in (("configs", "*.ltx"), ("configs", "*.xml"),
                         ("scripts", "*.script")):
        base = root / sub
        if not base.is_dir():
            continue
        for path in parser_caps.glob_capped(
                base, pattern, recursive=True,
                limit=MAX_CONFIG_FILES):
            rel = path.relative_to(root).as_posix()
            if sub == "configs":
                rel = rel[len("configs/"):]
            candidates.append((rel, path))
    for rel, path in sorted(candidates):
        if rel in texts:
            continue  # shadowed by a higher-priority origin
        if len(texts) >= MAX_CONFIG_FILES or budget[0] <= 0:
            _note_skipped(skipped, skipped_counter,
                          f"{rel} (index file/byte cap)")
            continue
        if not is_within(path, root):
            _note_skipped(skipped, skipped_counter,
                          f"{rel} (escapes gamedata root)")
            continue
        text = parser_caps.read_text_capped(
            path, max_bytes=min(MAX_FILE_BYTES, budget[0]))
        if text is None:
            _note_skipped(skipped, skipped_counter, rel)
            continue
        budget[0] -= len(text.encode("utf-8", "ignore"))
        texts[rel] = text
        origins[rel] = origin


def _priority_vfs_config_keys(vfs: Any,
                              entries: Optional[Dict[Any, Any]] = None) -> List[str]:
    """Core vanilla anchors first so completeness is honest on full mounts."""
    keys: List[str] = []
    for anchor in _CORE_ANCHORS:
        keys.append(f"configs/{anchor}")
    for kind_anchors in _KIND_ANCHORS.values():
        for anchor in kind_anchors:
            keys.append(f"configs/{anchor}")
    if entries is None:
        entries = _vfs_entries_snapshot(vfs)
    present = {k for k in keys if k in entries}
    return sorted(present)


def _collect_vfs(vfs: Any, texts: Dict[str, str],
                 origins: Dict[str, str], skipped: List[str],
                 budget: List[int],
                 skipped_counter: Optional[List[int]] = None,
                 only_keys: Optional[List[str]] = None,
                 entries: Optional[Dict[Any, Any]] = None) -> None:
    if skipped_counter is None:
        skipped_counter = [len(skipped)]
    if entries is None:
        entries = _vfs_entries_snapshot(vfs)
    if not isinstance(entries, dict):
        _note_skipped(skipped, skipped_counter,
                      "VFS entry table is not an object")
        return
    if only_keys is not None:
        vfs_keys = [k for k in only_keys if k in entries]
    else:
        vfs_keys = sorted(k for k in entries if isinstance(k, str))
    for key in vfs_keys:
        if key.startswith("configs/") and \
                key.endswith((".ltx", ".xml")):
            rel = key[len("configs/"):]
        elif key.startswith("scripts/") and key.endswith(".script"):
            rel = key
        else:
            continue
        if rel in texts:
            continue
        entry = entries[key]
        try:
            size = int(getattr(entry, "size_real", 0) or 0)
        except (TypeError, ValueError):
            size = MAX_FILE_BYTES + 1  # unreadable size: skip honestly
        if size < 0:
            size = MAX_FILE_BYTES + 1
        if len(texts) >= MAX_CONFIG_FILES or budget[0] <= 0 or \
                size > MAX_FILE_BYTES or size > budget[0]:
            _note_skipped(skipped, skipped_counter,
                          f"{rel} (index file/byte cap)")
            continue
        try:
            raw = vfs.read_bytes(key)
        except Exception:
            logger.warning("config index: cannot read VFS %s", key,
                           exc_info=True)
            _note_skipped(skipped, skipped_counter, rel)
            continue
        if not isinstance(raw, (bytes, bytearray)) \
                or len(raw) > MAX_FILE_BYTES:
            _note_skipped(skipped, skipped_counter, rel)
            continue
        budget[0] -= len(raw)
        try:
            texts[rel] = raw.decode("utf-8")
        except UnicodeDecodeError:
            texts[rel] = raw.decode("cp1251", errors="replace")
        origins[rel] = "vfs"


def _active_project_dir() -> Optional[Path]:
    try:
        import settings_service
        from studio_root import get_studio_root
        active = settings_service.load_settings().get(
            "active_project") or "default"
        return safe_join(get_studio_root() / "projects", active)
    except Exception:
        logger.warning("config index: project dir unresolved",
                       exc_info=True)
        return None


def _project_gamedata() -> Optional[Path]:
    base = _active_project_dir()
    if base is None:
        return None
    root = base / "gamedata"
    return root if root.is_dir() else None


def _project_ltx_overrides() -> Optional[Path]:
    """LTX-editor overrides root (gamedata-shaped: configs/ inside).

    Paket X: highest index priority, mirroring the export bundle
    where an explicit LTX edit wins over generated/existing files.
    """
    base = _active_project_dir()
    if base is None:
        return None
    root = base / "ltx_overrides"
    return root if root.is_dir() else None


def config_index(force: bool = False,
                 include_project: bool = True) -> Dict[str, Any]:
    """Cached index over the currently mounted data.

    Cache key: anomaly path + VFS generation/entry count + loose and
    project config mtimes are *not* tracked file-by-file (that would
    be the scan itself); the cache lives for the process and is
    cleared by hot reload / clear_cache().  A changed mount path or
    VFS rescan rebuilds.
    """
    import db0_vfs
    with _BUILD_LOCK:
        vfs = db0_vfs.get_global_vfs()
        project = _project_gamedata() if include_project else None
        overrides = _project_ltx_overrides() if include_project else None
        entries = _vfs_entries_snapshot(vfs)
        key = (vfs.anomaly_path, getattr(vfs, "_generation", 0),
               len(entries),
               str(project) if project else "",
               str(overrides) if overrides else "", include_project)
        with _CACHE_LOCK:
            if not force and _CACHE.get("key") == key and \
                    _CACHE.get("index") is not None:
                return _CACHE["index"]
        t0 = time.time()
        texts: Dict[str, str] = {}
        origins: Dict[str, str] = {}
        skipped: List[str] = []
        skipped_counter = [0]
        budget = [MAX_TOTAL_BYTES]
        if overrides is not None:
            _collect_loose(overrides, "project_override", texts,
                           origins, skipped, budget, skipped_counter)
        if project is not None:
            _collect_loose(project, "project", texts, origins, skipped,
                           budget, skipped_counter)
        if vfs.anomaly_path:
            _collect_loose(Path(vfs.anomaly_path) / "gamedata", "loose",
                           texts, origins, skipped, budget,
                           skipped_counter)
        # Always read vanilla anchor configs before the bulk VFS walk so a
        # full Anomaly install is not mislabeled addon/partial when the file
        # cap is hit mid-scan.
        _collect_vfs(
            vfs, texts, origins, skipped, budget, skipped_counter,
            only_keys=_priority_vfs_config_keys(vfs, entries),
            entries=entries,
        )
        _collect_vfs(vfs, texts, origins, skipped, budget,
                     skipped_counter, entries=entries)
        index = build_index_from_texts(
            texts, origins, skipped,
            skipped_total=skipped_counter[0])
        index["anomaly_path"] = vfs.anomaly_path
        index["build_ms"] = round((time.time() - t0) * 1000.0, 1)
        with _CACHE_LOCK:
            _CACHE["key"] = key
            _CACHE["index"] = index
        return index


# Paket X: join the central invalidation registry (B17).  Before,
# only hot reload cleared this cache, so a project switch to a
# project without gamedata/ (same cache key) or an LTX-override
# save/delete kept serving the stale index until restart.
from cache_registry import register_cache_invalidator as _reg_cache  # noqa: E402
_reg_cache("config_index", clear_cache)

import vfs_browse_service as _vfs_browse_service  # noqa: F401  # Wave 3: routes/vfs_level

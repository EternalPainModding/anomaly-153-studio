#!/usr/bin/env python3
"""Typed quest-graph pins (Paket H): schema, migration, validation.

Until Paket G every quest/dialog node had exactly one untyped IN and
one untyped OUT pin, and an edge was just ``{"from": a, "to": b}``
(plus an optional ``label`` on campaign/dialog edges).  This module
introduces schema version 2 without breaking any of those graphs:

Pin types (the three signal kinds X-Ray quest logic actually has):

* ``event``     -- an info-portion signal.  ``event_out`` grants
  ``+<id>_done`` in ``on_complete``; ``event_in`` waits for
  ``{+<id>_done}`` in the target condlist.  This is exactly what the
  legacy IN/OUT wiring always compiled to, so legacy edges migrate
  to ``event``.
* ``condition`` -- a boolean condlist gate.  ``condition_out`` is the
  node's completion condition (``{=functor(...)}`` groups in
  ``cond_0``/``cond``); ``condition_in`` is a gate on the target.
  Wiring condition->condition copies the source condition groups
  into the target condlist (frontend compile step).
* ``action``    -- an effect.  ``action_out`` is the node's
  ``on_complete`` effects; wiring action->action writes
  ``%=give_task(<target>)%`` into the source ``on_complete`` (the
  same mechanism campaign ``give_task`` edges already used, so those
  migrate to ``action``).  ``action_in`` means "started by an
  effect".

Compatibility rule: only same-type pins connect.  An info-portion is
not a predicate and an effect is not a boolean, so cross-type wires
(event->condition, action->condition, condition->event, ...) are
rejected by the validator and prevented in the UI instead of
silently compiling to something the author did not mean.

Migration is lossless: every original edge key is preserved, unknown
labels are kept and flagged, and already-typed edges pass through
unchanged.  ``migrate_graph`` never mutates its input.

Paket K adds real Condition/Action *node kinds* on top of the pins:
a node may carry ``node_kind`` = ``condition`` (with a
``condition_expr`` condlist gate) or ``action`` (with an
``action_expr`` effect list).  Absent ``node_kind`` means the legacy
quest/task node, so every existing graph (campaigns, the 22-node
Promzone base) keeps its meaning unchanged.  Kind nodes are
authoring nodes, never tasks: they compile into neighbouring quest
fields (condlist groups into ``cond_0``, effects into
``on_complete``/``on_init``) instead of becoming LTX task sections
that would show up in the PDA.  ``desired_kind_compiles`` is the
single source of truth for those tokens; the frontend sync
(``studio_quest_wire.js``) writes exactly them with provenance, and
the validator flags a graph whose fields no longer contain them
(stale compile) instead of pretending the wires still mean it.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

# Focused implementation modules (each owns one cohesive group); the
# from-imports below both load them and re-export their public/private
# names, so the facade defines no logic of its own.

# Re-export the complete historical namespace: schema data tables, the
# expression grammar, the pin model, migration, edge validation, the
# kind-node validator/compile-token source and the info-portion flow
# analysis, plus the monolith's stdlib/typing imports.
# The shell defines no logic; behaviour lives in the focused modules.
from quest_pin_tables import (  # noqa: E402
    KIND_NODE_KINDS,
    NODE_KINDS,
    PIN_DEFS,
    PIN_SCHEMA_VERSION,
    PIN_TYPES,
    _LABEL_PIN_TYPE,
    _LEGACY_PINS,
    schema_document,
)
from quest_pin_expr import (  # noqa: E402
    _ACTION_TOKEN,
    _COND_TOKEN,
    action_tokens,
    condition_groups,
    normalize_action_expr,
    normalize_condition_expr,
)
from quest_pin_pins import (  # noqa: E402
    is_kind_node,
    pin_type_of,
    pins_compatible,
    pins_for_node,
    node_kind,
)
from quest_pin_migration import (  # noqa: E402
    migrate_edge,
    migrate_graph,
)
from quest_pin_validation import (  # noqa: E402
    edge_pin_type,
    validate_pin_edges,
)
from quest_pin_kind_validation import (  # noqa: E402
    _token_present,
    desired_kind_compiles,
    validate_node_kinds,
)
from quest_pin_info_flow import (  # noqa: E402
    _INFO_GROUP,
    _INFO_IN_GROUP,
    _INFO_PRODUCER,
    info_portion_flow,
)

import copy  # noqa: E402
import re  # noqa: E402
from typing import Any, Dict, List, Optional, Tuple  # noqa: E402
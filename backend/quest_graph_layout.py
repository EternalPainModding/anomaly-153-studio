"""Shared graph layout and text helpers for quest/dialog node graphs."""
from __future__ import annotations

import re


def clean_stalker_color_codes(text: str) -> str:
    if not text:
        return ""
    return re.sub(r"%c\[[^\]]+\]", "", text).strip()


def apply_hierarchical_dag_layout(nodes: list, edges: list, x_start: int = 60, y_start: int = 60, x_step: int = 340, y_step: int = 155) -> list:
    """
    Computes a true topological / BFS depth hierarchy so branching dialogs (like
    `inf_trader_buy_transitions` with 22 phrases) and quest chains align cleanly
    in left-to-right columns by depth without overlapping edges.
    """
    if not nodes:
        return nodes
    node_map = {n["id"]: n for n in nodes}
    adj = {n["id"]: [] for n in nodes}
    in_deg = {n["id"]: 0 for n in nodes}
    for e in edges:
        u, v = e.get("from"), e.get("to")
        if u in adj and v in adj and u != v:
            adj[u].append(v)
            in_deg[v] = in_deg.get(v, 0) + 1

    # Roots: phr_0 if present, or in_deg == 0, else first node
    roots = [n["id"] for n in nodes if n["id"] in ("phr_0", "0") or in_deg.get(n["id"], 0) == 0]
    if not roots:
        roots = [nodes[0]["id"]]

    depth = {}
    order_in_col = {}
    queue = []
    for r in roots:
        if r not in depth:
            depth[r] = 0
            queue.append(r)

    head = 0
    while head < len(queue):
        u = queue[head]
        head += 1
        d = depth[u]
        for v in adj.get(u, []):
            if v not in depth:
                depth[v] = d + 1
                queue.append(v)

    # Any disconnected or cycle nodes get grouped cleanly in rows of 5 per column after visited columns
    max_d = max(depth.values()) if depth else 0
    orphan_idx = 0
    for n in nodes:
        nid = n["id"]
        if nid not in depth:
            depth[nid] = max_d + 1 + (orphan_idx // 5)
            orphan_idx += 1

    # Group by depth column preserving logical order
    cols = {}
    for n in nodes:
        d = depth[n["id"]]
        cols.setdefault(d, []).append(n)

    max_rows = max((len(c) for c in cols.values()), default=1)
    total_height = max_rows * y_step

    for d, col_nodes in sorted(cols.items()):
        col_h = len(col_nodes) * y_step
        top_offset = max(y_start, y_start + (total_height - col_h) // 2)
        for row_idx, n in enumerate(col_nodes):
            n["x"] = x_start + d * x_step
            n["y"] = top_offset + row_idx * y_step
            n["depth_col"] = d
            n["col"] = d
            n["row_idx"] = row_idx
    return nodes

/**
 * frontend/modules/graph_layout.js  (M2.3 slice 4 of the frontend strangler split)
 *
 * Pure hierarchical DAG auto-layout extracted verbatim from
 * frontend/studio_pro_tabs.js (computeHierarchicalGraphLayout).  No DOM,
 * no fetch, no localStorage -- runs headless under Node and is covered by
 * real logic tests (tests/m23_graph_layout_node_test.js).
 *
 * The layout mutates each node in place (sets n.x / n.y / n.depth_col)
 * and returns nothing.  A ``snap`` callback is injected so callers can
 * supply their own grid-snapping (studio_pro_tabs.js passes its
 * checkbox-aware snapCoordToGrid); the default is a pure grid snap.
 *
 *   const gl = createStudioGraphLayout();
 *   gl.computeHierarchicalGraphLayout(nodes, edges, "serpentine");
 */

"use strict";

export const GRAPH_GRID_SIZE = 24;

/** Pure grid snap: always snaps to the grid with a minimum cell size. */
export function snapCoordToGrid(val, grid = GRAPH_GRID_SIZE) {
  return Math.max(grid, Math.round(val / grid) * grid);
}

/**
 * Grid snap honoring a live "snap enabled" flag. `isSnapOn` is evaluated
 * on every call so a UI checkbox can toggle snapping without this module
 * touching the DOM. When snapping is off, values are only rounded to
 * whole units; when on, they are snapped to `grid` (minimum `grid`).
 * Pure: no DOM, no fetch, no localStorage -- runs headless under Node.
 */
export function snapWithToggle(isSnapOn, val, grid = GRAPH_GRID_SIZE) {
  if (Boolean(isSnapOn) === false) return Math.round(val);
  return snapCoordToGrid(val, grid);
}

/**
 * Auto-layout a quest/dialog graph: splits nodes into connected chain
 * components (largest first) plus standalone nodes, lays each chain out
 * left-to-right in depth bands, and grids the standalone nodes below.
 * Mutates ``nodes`` in place (n.x / n.y / n.depth_col); returns nothing.
 */
function computeHierarchicalGraphLayout(nodes, edges, mode = "serpentine", snap = snapCoordToGrid) {
  if (!nodes || !nodes.length) return;
  const xStart = 48;
  const yStart = 48;
  const xStep = 312; // 13 * 24px grid (card width is 264px -> 48px horizontal gap)
  const yStep = 168; // 7 * 24px grid (generous vertical spacing so cards never crowd)

  const nodeById = {};
  const outAdj = {};
  const inAdj = {};
  const undirAdj = {};
  nodes.forEach((n) => {
    nodeById[n.id] = n;
    outAdj[n.id] = [];
    inAdj[n.id] = [];
    undirAdj[n.id] = new Set();
  });

  const validEdges = [];
  (edges || []).forEach((e) => {
    if (nodeById[e.from] && nodeById[e.to] && e.from !== e.to) {
      if (!outAdj[e.from].includes(e.to)) outAdj[e.from].push(e.to);
      if (!inAdj[e.to].includes(e.from)) inAdj[e.to].push(e.from);
      undirAdj[e.from].add(e.to);
      undirAdj[e.to].add(e.from);
      validEdges.push(e);
    }
  });

  // Separate nodes into:
  //  (A) Connected multi-node components (Quest Chains / Dialog Trees)
  //  (B) Standalone single nodes (unconnected side tasks)
  const visited = new Set();
  const chainComponents = [];
  const standaloneNodes = [];

  nodes.forEach((n) => {
    if (visited.has(n.id)) return;
    const comp = [];
    const q = [n.id];
    visited.add(n.id);
    while (q.length) {
      const cur = q.shift();
      comp.push(nodeById[cur]);
      undirAdj[cur].forEach((nb) => {
        if (!visited.has(nb)) {
          visited.add(nb);
          q.push(nb);
        }
      });
    }
    if (comp.length > 1) {
      chainComponents.push(comp);
    } else {
      standaloneNodes.push(comp[0]);
    }
  });

  // Sort chain components so largest / main storyline chains appear at the top
  chainComponents.sort((a, b) => b.length - a.length);

  let currentTopY = yStart;
  const maxColsPerRow = mode === "tree" ? 6 : 4;

  // Layout each connected Quest Chain / Dialog Tree cleanly from Left (Root) -> Right (Steps)
  chainComponents.forEach((comp) => {
    const compSet = new Set(comp.map((x) => x.id));
    let roots = comp.filter(
      (x) => x.id === "phr_0" || x.id === "0" || inAdj[x.id].filter((p) => compSet.has(p)).length === 0
    );
    if (!roots.length) roots = [comp[0]];

    const depth = {};
    const bfs = [];
    roots.forEach((r) => {
      depth[r.id] = 0;
      bfs.push(r.id);
    });
    let head = 0;
    while (head < bfs.length) {
      const u = bfs[head++];
      const d = depth[u];
      (outAdj[u] || []).forEach((v) => {
        if (!compSet.has(v)) return;
        if (depth[v] === undefined) {
          depth[v] = d + 1;
          bfs.push(v);
        }
      });
    }
    // Any remaining cycle nodes in this component
    comp.forEach((x) => {
      if (depth[x.id] === undefined) depth[x.id] = 0;
    });

    const cols = {};
    comp.forEach((x) => {
      const d = depth[x.id];
      x.depth_col = d;
      if (!cols[d]) cols[d] = [];
      cols[d].push(x);
    });

    const colKeys = Object.keys(cols).map(Number).sort((a, b) => a - b);
    for (let bandStart = 0; bandStart < colKeys.length; bandStart += maxColsPerRow) {
      const bandCols = colKeys.slice(bandStart, bandStart + maxColsPerRow);
      const maxRows = Math.max(1, ...bandCols.map((d) => cols[d].length));
      const bandH = maxRows * yStep;
      bandCols.forEach((d, cIdx) => {
        const colNodes = cols[d];
        const colH = colNodes.length * yStep;
        const topOff = currentTopY + Math.round((bandH - colH) / 2);
        colNodes.forEach((nodeObj, rIdx) => {
          nodeObj.x = snap(xStart + cIdx * xStep);
          nodeObj.y = snap(topOff + rIdx * yStep);
        });
      });
      currentTopY = snap(currentTopY + bandH + 48);
    }
    currentTopY = snap(currentTopY + 24);
  });

  // Layout standalone (unconnected) tasks in a clean grid below connected chains
  if (standaloneNodes.length > 0) {
    const gridCols = mode === "tree" ? 4 : 3;
    standaloneNodes.forEach((n, idx) => {
      n.depth_col = idx % gridCols;
      n.x = snap(xStart + (idx % gridCols) * xStep);
      n.y = snap(currentTopY + Math.floor(idx / gridCols) * yStep);
    });
  }
}

export { computeHierarchicalGraphLayout, createStudioGraphLayout };

const studioGraphLayout = {
  GRAPH_GRID_SIZE,
  snapCoordToGrid,
  snapWithToggle,
  computeHierarchicalGraphLayout,
};
function createStudioGraphLayout() {
  return {
    GRAPH_GRID_SIZE,
    snapCoordToGrid,
    snapWithToggle,
    computeHierarchicalGraphLayout,
  };
}
const studioGraphLayoutSingleton = createStudioGraphLayout();
if (typeof window !== "undefined") {
  window.createStudioGraphLayout = createStudioGraphLayout;
  window.studioGraphLayout = studioGraphLayoutSingleton;
  window.computeHierarchicalGraphLayout = computeHierarchicalGraphLayout;
  window.snapCoordToGrid = snapCoordToGrid;
  window.snapWithToggle = snapWithToggle;
}

/** frontend/modules/quest_graph_inspector.js (M3b thin shell)
 * Blueprint node inspection facade. Behaviour lives in the focused M3b
 * modules (kind / quest / tips / helpers); this shell re-exports the
 * public API that index.html and the other Studio modules import. The
 * window.* shim for the sub-tab reset lives next to its function in
 * quest_graph_inspector_tips.js. Load order is unchanged: store.js /
 * index_app.js first, then the quest graph modules, then this shell.
 */
"use strict";

export { renderKindNodeInspector } from "./quest_graph_inspector_kind.js";
export { selectBlueprintNode } from "./quest_graph_inspector_quest.js";
export {
  renderLoadscreenTipsList,
  inspectLoadscreenTip,
  resetQuestInspectorForSubTab,
} from "./quest_graph_inspector_tips.js";
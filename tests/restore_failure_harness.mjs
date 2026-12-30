// Executed harness for the restore-failure honesty test.
// Imports the real persistence module and drives both restore failure paths
// (network rejection and HTTP 500) with stubbed fetch/window, then prints a
// JSON summary: return value, toasts, HTTP methods used, and whether the
// current graph object was untouched.
import { restorePersistedGraph } from "../frontend/modules/quest_graph_persistence.js";
import { state } from "../frontend/modules/quest_graph_state.js";

const toasts = [];
globalThis.window = {
  showStudioToast: (msg, isError) => toasts.push([String(msg), !!isError]),
  studioBackendError: (d, status) => `HTTP ${status}`,
};
const calls = [];

async function scenario(fetchImpl) {
  toasts.length = 0;
  calls.length = 0;
  globalThis.fetch = async (url, opts = {}) => {
    calls.push({ url: String(url), method: (opts.method || "GET").toUpperCase() });
    return fetchImpl(url, opts);
  };
  const before = state.currentGraph;
  const ok = await restorePersistedGraph("quest", "q1");
  return {
    ok,
    toasts: toasts.slice(),
    calls: calls.slice(),
    graphUntouched: state.currentGraph === before &&
      JSON.stringify(state.currentGraph) === JSON.stringify(before),
  };
}

const network = await scenario(async () => { throw new Error("network down"); });
const http = await scenario(async () => ({
  ok: false, status: 500, json: async () => ({}),
}));
process.stdout.write(JSON.stringify({ network, http }) + "\n");
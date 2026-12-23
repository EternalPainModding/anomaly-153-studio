/**
 * frontend/modules/spawn_load_check.js (M2.3 slice 21)
 *
 * Spawn & Load Check: POST /api/spawn_load_check, toast the PASS/WARN/FAIL
 * summary, reveal the console panel, and write the result lines into the
 * pack-tab result log.
 *
 * Plain ES module, no DOM/fetch at load time -- all browser access goes
 * through injected getters/callbacks, so the module loads headless under
 * Node. The monolith keeps only a thin call-time delegate
 * (window.runStudioSpawnLoadCheck -> window.studioSpawnLoadCheck.run());
 * the single implementation lives here -- zero dead inline copy.
 *
 * Exposed: window.createStudioSpawnLoadCheck (factory) +
 * window.studioSpawnLoadCheck (singleton built at module load; its injected
 * getters close over window/document and resolve at call time).
 */

export function createStudioSpawnLoadCheck(opts = {}) {
  const {
    // Where the level / campaign / dialog come from is the caller's
    // business; defaults match the old v010 behaviour.
    getLevel = () => window.currentLevel || "l01_escape",
    getCampaign = () => document.getElementById("qCampaignSelect")?.value || "tm_escape.ltx",
    getDialog = () => window.currentDialogId || "inf_trader_buy_transitions",

    fetchJson = (input, init) => window.fetch(input, init),
    showToast = window.showStudioToast,
    studioBackendError = window.studioBackendError,
    pollConsoleLogs = () => window.pollConsoleLogs?.(),

    // Reveal the bottom console panel (only when collapsed).
    setConsoleExpanded = () => {
      const panel = document.getElementById("studioConsolePanel");
      if (panel && window.studioConsolePanel?.isCollapsed()) {
        window.setStudioConsoleCollapsed(false);
      }
    },

    // Write the result text into the pack tab's result log.
    setPackLog = (text) => {
      const el = document.getElementById("packResultLog");
      if (el) el.textContent = text;
    },
  } = opts;

  async function run() {
    const level = getLevel();
    const campaign = getCampaign();
    const dialog = getDialog();
    try {
      const r = await fetchJson("/api/spawn_load_check", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ level, campaign, dialog }),
      });
      const res = await r.json().catch(() => null);
      // Paket AM: an ok:false body used to toast "complete:
      // undefined PASS, undefined WARN, undefined FAIL" as a
      // success (fail_count undefined is not > 0). Guard on
      // pass_count being a real number instead.
      if (!r.ok || !res || res.ok === false || typeof res.pass_count !== "number") {
        throw new Error(studioBackendError(res, r.status));
      }
      await pollConsoleLogs();
      setConsoleExpanded();
      const msg =
        `Spawn & Load Check complete: ${res.pass_count} PASS, ${res.warn_count} WARN, ${res.fail_count} FAIL`;
      showToast?.(msg, res.fail_count > 0);
      // Paket S QA-06: the pack tab's own result log must show the
      // outcome too, not stay on "Ready..." after its button ran.
      const lines = (res.checks || []).map(
        (c) => `[${c.status}] (${c.code || ""}) ${c.msg_en || ""}`.trim());
      setPackLog([msg, ...lines].join("\n"));
      return res;
    } catch (e) {
      setPackLog(
        `Spawn & Load Check failed: ${(e && e.message) || e}. No result -- this is not a PASS.`);
      showToast?.("Spawn & Load Check error: " + ((e && e.message) || e), true);
    }
  }

  return { run };
}

// Browser wiring: factory on window for the classic-script monoliths, plus a
// lazy singleton whose injected getters resolve at call time (the deferred
// module loads before the classic scripts; the DOM/level state may not exist
// at module load time).
if (typeof window !== "undefined" && !window.createStudioSpawnLoadCheck) {
  window.createStudioSpawnLoadCheck = createStudioSpawnLoadCheck;
}
if (typeof window !== "undefined" && !window.studioSpawnLoadCheck) {
  window.studioSpawnLoadCheck = createStudioSpawnLoadCheck();
}

/**
 * frontend/modules/db0_packer_tab.js — compatibility shim (M2.3 slice 28).
 *
 * The Tab 5 (.db0 Export & Spawn Check) implementation lives in
 * export_workflow.js so this legacy entry point stays a thin loader and the
 * UI logic remains modular. The named exports below preserve the contract
 * used by studio_segment_nav_pack.js and by the Node logic tests; the window
 * aliases keep the inline onclick handlers and project_actions.js working.
 */
import * as workflow from "./export_workflow.js";

export function createStub() { return {}; }

export const {
  buildDbArchive,
  runUnifiedPreFlight,
  buildMo2Zip,
  renderPreflightReport,
  renderExportDb0Failure,
  formatPreflightReportLines,
  setPackSummary,
  setPackLog,
} = workflow;

if (typeof window !== "undefined") {
  window.buildDbArchive = buildDbArchive;
  window.runUnifiedPreFlight = runUnifiedPreFlight;
  window.buildMo2Zip = buildMo2Zip;
  window.renderPreflightReport = renderPreflightReport;
  window.renderExportDb0Failure = renderExportDb0Failure;
}
"use strict";

import { postJson } from "./api.js";
import { setStatus } from "./state.js";

export async function exportMod() {
  const result = await postJson("/api/export_mod", {
    mod_name: "Anomaly_Studio_Mod",
    version: "0.2.0"
  });
  if (!result || result.ok === false) {
    setStatus((result && result.message) || "Export failed");
    return result;
  }
  setStatus("Exported " + result.zip_filename + " (" + result.quest_count + " quests, " + result.spawn_count + " spawns)");
  if (result.download_url) {
    const link = document.createElement("a");
    link.href = result.download_url;
    link.download = result.zip_filename || "mod.zip";
    document.body.appendChild(link);
    link.click();
    link.remove();
  }
  return result;
}

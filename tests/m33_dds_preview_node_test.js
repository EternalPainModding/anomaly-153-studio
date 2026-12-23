/* Node logic tests for frontend/modules/ogf_viewer_tab.js (M3.3 slice 2: .dds previewing).
 *
 * ogf_viewer_tab.js is a plain ES module with no DOM/fetch at load time, so its
 * texture-preview URL building and row rendering run for real under Node.
 * Run directly: `node tests/m33_dds_preview_node_test.js`
 * Exits non-zero on any failed assertion. */
"use strict";
const assert = require("assert");

(async () => {
  const mod = await import("../frontend/modules/ogf_viewer_tab.js");
  const { ogfTextureUrl, renderOgfTextureRow, ogfTextureMissing } = mod;

  let passed = 0;
  let failed = 0;
  function check(name, fn) {
    try {
      fn();
      passed += 1;
      console.log(`ok - ${name}`);
    } catch (err) {
      failed += 1;
      console.error(`FAIL - ${name}: ${err && err.stack ? err.stack : String(err)}`);
    }
  }

  // ---- ogfTextureUrl: builds the /api/texture/<rel> image URL ----

  check("texture url includes level query", () => {
    const url = ogfTextureUrl("act/wpn_ak74.dds", "l01_escape");
    assert.strictEqual(url, "/api/texture/act%2Fwpn_ak74.dds?level=l01_escape");
  });

  check("texture url without level has no query", () => {
    const url = ogfTextureUrl("act/wpn_ak74.dds", null);
    assert.strictEqual(url, "/api/texture/act%2Fwpn_ak74.dds");
  });

  check("texture url encodes backslashes and spaces", () => {
    const url = ogfTextureUrl("actors\\stalker\\stalker.dds", "l01_escape");
    assert.strictEqual(url, "/api/texture/actors%5Cstalker%5Cstalker.dds?level=l01_escape");
  });

  check("empty texture returns empty string", () => {
    assert.strictEqual(ogfTextureUrl("", "l01_escape"), "");
    assert.strictEqual(ogfTextureUrl(undefined, "l01_escape"), "");
  });

  // ---- renderOgfTextureRow: real .dds image swatch + name/shader ----

  check("texture row renders img src + texture name + shader", () => {
    const html = renderOgfTextureRow({ texture: "act/wpn_ak74.dds", shader: "shaders/wpn" }, "l01_escape");
    assert.ok(html.includes('<img src="/api/texture/act%2Fwpn_ak74.dds?level=l01_escape"'), "img src missing");
    assert.ok(html.includes('onerror="window.ogfTextureMissing?.(this)"'), "onerror fallback missing");
    assert.ok(html.includes("<code>act/wpn_ak74.dds</code>"), "texture name missing");
    assert.ok(html.includes("[shaders/wpn]"), "shader missing");
  });

  check("texture row escapes unsafe texture/shader text", () => {
    const html = renderOgfTextureRow({ texture: 'act"<x>.dds', shader: "shaders<b>" }, "l01_escape");
    assert.ok(html.includes("<code>act&quot;&lt;x&gt;.dds</code>"), "escaped texture missing");
    assert.ok(html.includes("[shaders&lt;b&gt;]"), "escaped shader missing");
    assert.ok(!html.includes("<b>")); // shader not injected as HTML
  });

  check("missing texture/shader degrade gracefully", () => {
    const html = renderOgfTextureRow({}, "l01_escape");
    assert.ok(html.includes("<img"), "img tag present even for missing texture");
    assert.ok(html.includes('src=""'), "empty texture yields empty src (no crash)");
    assert.ok(html.includes("<code></code>"), "empty texture name missing");
    assert.ok(html.includes("[]"), "empty shader missing");
  });

  // ---- ogfTextureMissing: honest grey-box fallback on load failure ----

  check("ogfTextureMissing replaces broken image with grey box", () => {
    const img = { onerror: () => {}, parentElement: { innerHTML: "" } };
    assert.doesNotThrow(() => ogfTextureMissing(img));
    assert.strictEqual(img.onerror, null);
    assert.ok(img.parentElement.innerHTML.includes("width:34px;height:34px"), "grey box width/height missing");
    assert.ok(img.parentElement.innerHTML.includes("border:1px dashed #555"), "grey box border missing");
  });

  if (failed === 0) {
    console.log(`DDS_PREVIEW_NODE_TESTS_PASS ${passed}`);
  } else {
    console.error(`DDS_PREVIEW_NODE_TESTS_FAILED ${failed}/${passed + failed}`);
    process.exit(1);
  }
})();

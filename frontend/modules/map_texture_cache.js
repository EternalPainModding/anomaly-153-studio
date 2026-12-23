/**
 * frontend/modules/map_texture_cache.js (M2.3 slice: texture & OGF cache)
 *
 * Bounded LRU caches for level textures (.dds) and OGF fetch promises,
 * plus GPU-object disposal for removed 3D subtrees. Extracted verbatim
 * (behaviour-wise) from frontend/modules/map_viewport.js.
 *
 * Browser / Three.js access is resolved via `globalThis` at call time
 * (`globalThis` is `window` in browsers), so the module loads headless
 * under Node with a fake globalThis + THREE stub. Its helpers are
 * assigned to `globalThis` (== `window` in browsers) for classic-script
 * consumers (placement_3d_workspace.js, ogf_viewer_tab.js,
 * studio_segment_nav.js) and exported for the ES-module import graph.
 */
"use strict";

function _resolveCreateLruCache() {
  if (typeof globalThis !== "undefined" && typeof globalThis.createLruCache === "function") {
    return globalThis.createLruCache;
  }
  if (typeof window !== "undefined" && typeof window.createLruCache === "function") {
    return window.createLruCache;
  }
  return undefined;
}

const createLruCache = _resolveCreateLruCache();

// Bounded texture cache: evicted textures are disposed so GPU memory does
// not grow for the whole session (Phase 1.6 performance).
const loadedTexCache = createLruCache
  ? createLruCache(256, (key, tex) => {
      if (tex && typeof tex.dispose === "function") tex.dispose();
    })
  : null;

// Bounded OGF fetch-promise cache: failed fetches are evicted so they can
// be retried instead of being permanently cached as errors.
const loadedOgfPromiseCache = createLruCache ? createLruCache(128) : null;

let texLoader = null;
function _texLoader() {
  if (!texLoader && typeof globalThis !== "undefined" && globalThis.THREE) {
    texLoader = new globalThis.THREE.TextureLoader();
  }
  return texLoader;
}

// Dispose GPU resources of a removed subtree. Shared geometries/materials
// (flagged userData.shared) and cached textures are NOT disposed - they are
// still in use elsewhere. Pass disposeTextures for per-level textures that
// nobody else references.
function disposeStudioObject3D(root, disposeTextures = false) {
  if (!root || typeof root.traverse !== "function") return;
  root.traverse((node) => {
    if (node.geometry && !node.geometry.userData?.shared) node.geometry.dispose();
    const mats = Array.isArray(node.material)
      ? node.material
      : node.material
        ? [node.material]
        : [];
    mats.forEach((mat) => {
      if (mat.userData?.shared) return;
      if (disposeTextures && mat.map && typeof mat.map.dispose === "function") {
        mat.map.dispose();
      }
      mat.dispose();
    });
  });
}

function getThreeTexture(texPath, levelName) {
  const THREE = typeof globalThis !== "undefined" ? globalThis.THREE : undefined;
  if (!texPath) return null;
  const key = (levelName || "") + ":" + texPath;
  const cachedTex = loadedTexCache ? loadedTexCache.get(key) : undefined;
  if (cachedTex) return cachedTex;
  const loader = _texLoader();
  const url = `/api/texture/${encodeURIComponent(texPath)}` + (levelName ? `?level=${encodeURIComponent(levelName)}` : "");
  const tex = loader.load(
    url,
    () => {
      const img = tex.image;
      const isPOT = img && (img.width & (img.width - 1)) === 0 && (img.height & (img.height - 1)) === 0;
      const webgl2 =
        typeof globalThis !== "undefined" &&
        globalThis.mapRenderer &&
        globalThis.mapRenderer.capabilities &&
        globalThis.mapRenderer.capabilities.isWebGL2;
      if (!isPOT && !webgl2) {
        tex.wrapS = THREE.ClampToEdgeWrapping;
        tex.wrapT = THREE.ClampToEdgeWrapping;
        tex.generateMipmaps = false;
        tex.minFilter = THREE.LinearFilter;
        tex.needsUpdate = true;
      }
      if (
        typeof globalThis !== "undefined" &&
        globalThis.ogfRenderer &&
        globalThis.ogfScene &&
        globalThis.ogfCamera
      ) {
        globalThis.ogfRenderer.render(globalThis.ogfScene, globalThis.ogfCamera);
      }
    },
    undefined,
    () => {
      console.warn("Texture failed to load, using placeholder:", texPath);
      if (typeof globalThis !== "undefined" && !globalThis._texPlaceholderToastShown) {
        globalThis._texPlaceholderToastShown = true;
        globalThis.showStudioToast?.(
          "Some model textures failed to load -- affected models "
            + "show a grey checker placeholder. See console.",
          true,
        );
      }
      if (loadedTexCache) loadedTexCache.delete(key);
      const c = globalThis.document.createElement("canvas");
      c.width = c.height = 64;
      const g = c.getContext("2d");
      g.fillStyle = "#777873";
      g.fillRect(0, 0, 64, 64);
      g.fillStyle = "#777873";
      g.fillRect(0, 0, 32, 32);
      g.fillRect(32, 32, 32, 32);
      tex.image = c;
      tex.needsUpdate = true;
    },
  );
  tex.encoding = THREE.sRGBEncoding;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.flipY = false;
  tex.anisotropy = 8;
  if (loadedTexCache) loadedTexCache.set(key, tex);
  return tex;
}

if (typeof globalThis !== "undefined") {
  globalThis.disposeStudioObject3D = disposeStudioObject3D;
  globalThis.getThreeTexture = getThreeTexture;
}

export { disposeStudioObject3D, getThreeTexture, loadedTexCache, loadedOgfPromiseCache };

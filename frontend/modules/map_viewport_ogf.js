/** frontend/modules/map_viewport_ogf.js  (M2.3: map_viewport.js split)
 * OGF model loading for the World map tab: cached OGF fetch and Three.js
 * object construction from decoded OGF data. Browser texture access goes
 * through window.getThreeTexture so the module loads headless under Node.
 */
"use strict";

import { loadedOgfPromiseCache } from "./map_texture_cache.js";

async function fetchOgfCached(ogfPath, levelName) {
  const key = (levelName || '') + ':' + ogfPath;
  if (!loadedOgfPromiseCache.has(key)) {
    const url = `/api/ogf/${encodeURIComponent(ogfPath)}` + (levelName ? `?level=${encodeURIComponent(levelName)}` : '');
    const promise = fetch(url)
      .then(async (r) => {
        const data = await r.json().catch(() => null);
        if (!r.ok || !data || data.error) {
          throw new Error((data && data.error) || `HTTP ${r.status}`);
        }
        return data;
      })
      .catch(() => {
        if (loadedOgfPromiseCache.get(key) === promise) loadedOgfPromiseCache.delete(key);
        return null;
      });
    loadedOgfPromiseCache.set(key, promise);
  }
  return loadedOgfPromiseCache.get(key);
}

function createThreeObjectFromOgfData(data, levelName, useTextures = true, wireframe = false) {
  const group = new THREE.Group();
  const children = (data.children && data.children.length > 0) ? data.children : [{
    positions: data.positions,
    normals: data.normals,
    uvs: data.uvs,
    indices: data.indices,
    texture: (data.textures && data.textures[0]) ? data.textures[0].texture : ''
  }];
  const visibleChildren = children.filter(ch =>
    ch.positions && ch.positions.length && ch.indices && ch.indices.length);
  group.userData.invisibleVisual = visibleChildren.length > 0
    && visibleChildren.every(ch => /^glow\/glow_ghost$/i.test(ch.texture || ''));
  children.forEach(ch => {
    if (!ch.positions || !ch.positions.length || !ch.indices || !ch.indices.length) return;
    const geom = new THREE.BufferGeometry();
    geom.setAttribute('position', new THREE.Float32BufferAttribute(ch.positions, 3));
    if (ch.normals && ch.normals.length === ch.positions.length) {
      geom.setAttribute('normal', new THREE.Float32BufferAttribute(ch.normals, 3));
    } else {
      geom.computeVertexNormals();
    }
    if (ch.uvs && ch.uvs.length === (ch.positions.length / 3) * 2) {
      geom.setAttribute('uv', new THREE.Float32BufferAttribute(ch.uvs, 2));
    }
    geom.setIndex(ch.indices);
    let tex = null;
    if (useTextures && ch.texture) {
      tex = window.getThreeTexture?.(ch.texture, levelName);
    }
    const mat = group.userData.invisibleVisual
      ? new THREE.MeshBasicMaterial({
          color: 0xc58a3a, wireframe: true, transparent: true, opacity: 0.85 })
      : new THREE.MeshStandardMaterial({
          color: tex ? 0xffffff : 0xbdbcb2,
          map: tex || null,
          roughness: 0.85,
          metalness: 0.0,
          wireframe: wireframe,
          side: THREE.DoubleSide,
          alphaTest: /aref/i.test(ch.shader || '') ? 0.5 : 0
        });
    group.add(new THREE.Mesh(geom, mat));
  });
  return group;
}

export {
  fetchOgfCached,
  createThreeObjectFromOgfData
};

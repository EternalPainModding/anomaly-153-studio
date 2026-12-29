/** frontend/modules/map_viewport_level_meshes.js
 * World-tab level mesh builder: CFORM/geom decoding, geom-atlas page loading,
 * terrain winding/UVs and the six category meshes.  Consumes the texture
 * pipeline from map_viewport_level_progress.js and mutates the live C-form
 * mesh array exposed by map_viewport_state.js.
 */
"use strict";

import { toggleMapLayers, studioPlainTexturesActive } from "./map_viewport_view.js";
import { getCformTriMats, getCformTriSectors, getLevelLoadToken } from "./map_viewport_state.js";

export function buildLevelMeshes({
  levelName,
  loadToken,
  meshes,
  cformBuf,
  geomBuf,
  geomState,
  splatPromise,
  terrainShaderPromise,
  tracker,
}) {
    let minX = -200, minY = -20, minZ = -200, maxX = 200, maxY = 50, maxZ = 200;
    let totalVertices = 0, totalTriangles = 0;
    let catCounts = [0, 0, 0, 0, 0, 0];
    let _geomEarly = null;
    let _atlasEarly = null;

    // Parse the multi-layer binary CFORM payload.
    if (cformBuf && cformBuf.byteLength > 60) {
      const _decodeT0 = performance.now();
      const cform = window.StudioPayload.decodeCform(cformBuf);
      totalVertices = cform.verts;
      totalTriangles = cform.faces;
      minX = cform.bbox.minX; minY = cform.bbox.minY; minZ = cform.bbox.minZ;
      maxX = cform.bbox.maxX; maxY = cform.bbox.maxY; maxZ = cform.bbox.maxZ;
      catCounts = cform.catCounts;
      const rawPositions = cform.positions;
      const posAttr = new THREE.BufferAttribute(rawPositions, 3);
      const colAttr = new THREE.BufferAttribute(cform.colors, 3, cform.colorsNormalised);
      window.__payloadDecodeMs = Object.assign(window.__payloadDecodeMs || {}, {
        cform: Math.round(performance.now() - _decodeT0),
        cformPacked: cform.packed, cformBytes: cformBuf.byteLength,
        cformPosPacked: cform.posPacked, cformPosRawBlocks: cform.posRawBlocks,
        cformIndexPacked: cform.indexPacked, cformIndexBytes: cform.indexBytes,
      });

      if (geomBuf && geomBuf.byteLength > 16) {
        try {
          const _gT0 = performance.now();
          _geomEarly = window.StudioPayload.decodeGeom(geomBuf);
          window.__payloadDecodeMs = Object.assign(window.__payloadDecodeMs || {}, {
            geom: Math.round(performance.now() - _gT0),
            geomPacked: _geomEarly.packed, geomBytes: geomBuf.byteLength,
            geomPosPacked: _geomEarly.posPacked, geomPosRawBlocks: _geomEarly.posRawBlocks,
            geomIndexPacked: _geomEarly.indexPacked, geomIndexBytes: _geomEarly.indexBytes,
            geomTileFromMeta: _geomEarly.tileFromMeta,
          });
        } catch (e) {
          console.error('Level geometry payload rejected:', e.message);
          geomState = { status: 'error', detail: `corrupt payload (${e.message})` };
          window.showStudioToast?.('Level geometry payload is corrupt; showing plain CFORM buildings.', true);
        }
      }
      if (_geomEarly && _geomEarly.hasTile && Array.isArray(_geomEarly.groupsMeta)) {
        const pageRanges = [];
        let maxAtlasPage = 0;
        for (const g of _geomEarly.groupsMeta) {
          const page = (typeof g.page === 'number') ? g.page
            : Math.floor(((typeof g.tile_idx === 'number') ? g.tile_idx : 0) / 256);
          if (page > maxAtlasPage) maxAtlasPage = page;
          if (!pageRanges[page]) pageRanges[page] = { start: g.start, count: 0 };
          pageRanges[page].count += g.count;
        }
        if (pageRanges.length > 0) {
          const matArray = Array.from(
            { length: maxAtlasPage + 1 },
            () => new THREE.MeshLambertMaterial({
              color: 0xbdbcb2, side: THREE.DoubleSide
            }),
          );
          _atlasEarly = { pageRanges, matArray };
          window._currentLevelGeomAtlasPages = [];
          window._currentLevelGeomAtlasPageCount = maxAtlasPage + 1;
          for (let page = 0; page <= maxAtlasPage; page++) {
            const range = pageRanges[page];
            if (!range) continue;
            tracker.increment();
            window.__pendingLevelTextures = tracker.pending;
            fetch(`/api/texture/level_geom_atlas?level=${encodeURIComponent(levelName)}&page=${page}&v=16`)
              .then(res => {
                const hdr = res.headers.get('X-Studio-Atlas') || '';
                const mm = hdr.match(/missing=(\d+);built=(\d+)/);
                if (mm && Number(mm[1]) > 0 && !window._atlasMissingToastShown) {
                  window._atlasMissingToastShown = true;
                  window.showStudioToast?.(
                    `${mm[1]} of ${mm[2]} level textures are missing in the mounted data `
                    + '(amber checker tiles). Connect a full Anomaly installation to fix.', true);
                }
                if (!res.ok) throw new Error(`atlas HTTP ${res.status}`);
                return res.blob();
              })
              .then(blob => new Promise((resolve, reject) => {
                new THREE.TextureLoader().load(URL.createObjectURL(blob), resolve, undefined, reject);
              }))
              .then(atlasTex => {
                tracker.textureDone();
                if (loadToken !== getLevelLoadToken() || window.currentLevel !== levelName) return;
                atlasTex.wrapS = THREE.ClampToEdgeWrapping;
                atlasTex.wrapT = THREE.ClampToEdgeWrapping;
                atlasTex.encoding = THREE.sRGBEncoding;
                atlasTex.flipY = true;
                atlasTex.anisotropy = 8;
                atlasTex.generateMipmaps = true;
                atlasTex.minFilter = THREE.LinearMipmapLinearFilter;
                atlasTex.magFilter = THREE.LinearFilter;
                const mat = new THREE.MeshLambertMaterial({
                  map: atlasTex,
                  color: 0xffffff,
                  emissive: 0x141810,
                  side: THREE.DoubleSide,
                  alphaTest: 0.35
                });
                mat.extensions = { derivatives: true };
                mat.onBeforeCompile = (shader) => {
                  const uvRescale = _geomEarly.packed
                    ? '\n#ifdef USE_MAP\n vUv = uv * 0.001953125;\n#endif'
                    : '';
                  shader.vertexShader = 'attribute vec2 aTile;\nvarying vec2 vTile;\n'
                    + shader.vertexShader.replace(
                      '#include <uv_vertex>',
                      '#include <uv_vertex>\n vTile = aTile;' + uvRescale);
                  shader.fragmentShader = 'varying vec2 vTile;\n'
                    + shader.fragmentShader.replace(
                      '#include <map_fragment>', [
                        '#ifdef USE_MAP',
                        ' vec2 tileUv = clamp(fract(vUv), vec2(0.001953125), vec2(0.998046875));',
                        ' vec2 atlasUv = (vTile + tileUv) * 0.0625;',
                        ' vec2 gradX = dFdx(vUv) * 0.0625;',
                        ' vec2 gradY = dFdy(vUv) * 0.0625;',
                        ' float gradLen = max(length(gradX), length(gradY));',
                        ' if (gradLen > 0.015625) { float gs = 0.015625 / gradLen; gradX *= gs; gradY *= gs; }',
                        '#if __VERSION__ >= 300',
                        ' vec4 sampledDiffuseColor = textureGrad(map, atlasUv, gradX, gradY);',
                        '#else',
                        ' vec4 sampledDiffuseColor = texture2D(map, atlasUv);',
                        '#endif',
                        ' diffuseColor *= mapTexelToLinear(sampledDiffuseColor);',
                        '#endif'
                      ].join('\n'));
                };
                mat.customProgramCacheKey = () => _geomEarly.packed ? 'level-geom-atlas-v2-packed' : 'level-geom-atlas-v1';
                matArray[page] = mat;
                window._currentLevelGeomAtlasPages[page] = atlasTex;
                if (page === 0) window._currentLevelGeomAtlas = atlasTex;
                const c0 = meshes[1];
                if (c0 && c0.material === matArray) {
                  toggleMapLayers();
                }
              })
              .catch(() => {
                tracker.textureDone();
                tracker.textureFailed(`Level geom atlas page ${page}`);
              });
          }
        }
      }

      // Ensure all terrain triangles (catCounts[0]) have consistent upward-facing winding.
      const allIndices = cform.indices;
      const terrainTriCount = catCounts[0] || 0;
      for (let t = 0; t < terrainTriCount; t++) {
        const base = t * 3;
        const i0 = allIndices[base], i1 = allIndices[base + 1], i2 = allIndices[base + 2];
        const ax = rawPositions[i0 * 3], az = rawPositions[i0 * 3 + 2];
        const bx = rawPositions[i1 * 3], bz = rawPositions[i1 * 3 + 2];
        const cx = rawPositions[i2 * 3], cz = rawPositions[i2 * 3 + 2];
        const ny = (bz - az) * (cx - ax) - (bx - ax) * (cz - az);
        if (ny < 0) {
          allIndices[base + 1] = i2;
          allIndices[base + 2] = i1;
        }
      }
      const fullGeom = new THREE.BufferGeometry();
      fullGeom.setAttribute('position', posAttr);
      fullGeom.setIndex(new THREE.BufferAttribute(allIndices, 1));
      fullGeom.computeVertexNormals();
      const normAttr = fullGeom.getAttribute('normal');

      let triOffset = 0;
      for (let c = 0; c < 6; c++) {
        const cnt = catCounts[c];
        getCformTriMats()[c] = null;
        getCformTriSectors()[c] = null;
        if (cnt > 0) {
          const subGeom = new THREE.BufferGeometry();
          subGeom.setAttribute('position', posAttr);
          subGeom.setAttribute('color', colAttr);
          subGeom.setAttribute('normal', normAttr);
          if (!window._cformTiledUVAttr || window._cformTiledUVCount !== totalVertices || window._cformTiledUVLevel !== levelName) {
            const uvTiled = new Float32Array(totalVertices * 2);
            const uvSplat = new Float32Array(totalVertices * 2);
            const uvBldg = new Float32Array(totalVertices * 2);
            const nArr = normAttr ? normAttr.array : null;
            const spanX = Math.max(1.0, maxX - minX);
            const spanZ = Math.max(1.0, maxZ - minZ);
            for (let vi = 0; vi < totalVertices; vi++) {
              const vx = rawPositions[vi * 3];
              const vy = rawPositions[vi * 3 + 1];
              const vz = rawPositions[vi * 3 + 2];
              const anx = nArr ? Math.abs(nArr[vi * 3]) : 0.0;
              const any = nArr ? Math.abs(nArr[vi * 3 + 1]) : 1.0;
              const anz = nArr ? Math.abs(nArr[vi * 3 + 2]) : 0.0;
              uvTiled[vi * 2]     = (vx + vy * 0.35) * 0.16;
              uvTiled[vi * 2 + 1] = (vz + vy * 0.35) * 0.16;
              uvSplat[vi * 2]     = (vx - minX) / spanX;
              uvSplat[vi * 2 + 1] = (vz - minZ) / spanZ;
              if (any > 0.62) {
                uvBldg[vi * 2]     = vx * 0.28;
                uvBldg[vi * 2 + 1] = vz * 0.28;
              } else if (anx > anz) {
                uvBldg[vi * 2]     = vz * 0.32;
                uvBldg[vi * 2 + 1] = vy * 0.32;
              } else {
                uvBldg[vi * 2]     = vx * 0.32;
                uvBldg[vi * 2 + 1] = vy * 0.32;
              }
            }
            window._cformTiledUVAttr = new THREE.BufferAttribute(uvTiled, 2);
            window._cformSplatUVAttr = new THREE.BufferAttribute(uvSplat, 2);
            window._cformBldgUVAttr  = new THREE.BufferAttribute(uvBldg, 2);
            window._cformTiledUVCount = totalVertices;
            window._cformTiledUVLevel = levelName;
          }
          subGeom.setAttribute('uv', (c === 0) ? window._cformSplatUVAttr : ((c === 1) ? window._cformBldgUVAttr : window._cformTiledUVAttr));
          const subIdx = allIndices.subarray(triOffset * 3, (triOffset + cnt) * 3);
          getCformTriMats()[c] = cform.triMats.subarray(triOffset, triOffset + cnt);
          getCformTriSectors()[c] = cform.triSectors.subarray(triOffset, triOffset + cnt);

          if (c === 0) {
            subGeom.setIndex(new THREE.BufferAttribute(subIdx, 1));
            const terrMat = new THREE.MeshLambertMaterial({
              color: 0xffffff,
              vertexColors: true,
              side: THREE.DoubleSide,
              polygonOffset: true,
              polygonOffsetFactor: 2,
              polygonOffsetUnits: 2
            });
            meshes[c] = new THREE.Mesh(subGeom, terrMat);
            terrainShaderPromise.then(shaderMat => {
              if (!shaderMat) return;
              if (loadToken !== getLevelLoadToken() || window.currentLevel !== levelName) return;
              if (meshes[0] && window._satelliteViewEnabled !== false) {
                shaderMat.uniforms.detailRepeat.value.set(
                  Math.max(4, (maxX - minX) / 14), Math.max(4, (maxZ - minZ) / 14));
                meshes[0].userData.texturedMaterial = shaderMat;
                if (!studioPlainTexturesActive()) {
                  meshes[0].material = shaderMat;
                }
                window._currentTerrainShader = shaderMat;
                toggleMapLayers();
              }
            });
            splatPromise.then(splatTex => {
              if (!splatTex) return;
              if (window._currentTerrainShader) return;
              if (loadToken !== getLevelLoadToken() || window.currentLevel !== levelName) return;
              splatTex.encoding = THREE.sRGBEncoding;
              splatTex.wrapS = THREE.ClampToEdgeWrapping;
              splatTex.wrapT = THREE.ClampToEdgeWrapping;
              splatTex.minFilter = THREE.LinearMipmapLinearFilter;
              splatTex.magFilter = THREE.LinearFilter;
              window._currentTerrainSplatTex = splatTex;
              if (meshes[0] && window._satelliteViewEnabled !== false) {
                meshes[0].material.map = splatTex;
                meshes[0].material.vertexColors = false;
                meshes[0].material.needsUpdate = true;
                toggleMapLayers();
              }
            });
          } else if (c === 1 && geomBuf && geomBuf.byteLength > 16) {
            const geom = _geomEarly;
            if (geom) {
              const hasTileAttr = geom.hasTile;
              const groupsMeta = geom.groupsMeta;
              const realGeom = new THREE.BufferGeometry();
              realGeom.setAttribute('position', new THREE.BufferAttribute(geom.positions, 3));
              realGeom.setAttribute('normal',   new THREE.BufferAttribute(geom.normals, 3, geom.normalsNormalised));
              realGeom.setAttribute('uv',       new THREE.BufferAttribute(geom.uvs, 2));
              if (hasTileAttr) {
                realGeom.setAttribute('aTile',  new THREE.BufferAttribute(geom.tiles, 2));
              }
              realGeom.setIndex(new THREE.BufferAttribute(geom.index, 1));
              window._currentLevelGeomGroups = groupsMeta;
              meshes[c] = new THREE.Mesh(realGeom, new THREE.MeshLambertMaterial({
                color: 0xbdbcb2, side: THREE.DoubleSide
              }));
              if (_atlasEarly) {
                realGeom.clearGroups();
                _atlasEarly.pageRanges.forEach((range, page) => {
                  if (range) realGeom.addGroup(range.start, range.count, page);
                });
                meshes[1].material = _atlasEarly.matArray;
              }
            } else {
              subGeom.setIndex(new THREE.BufferAttribute(subIdx, 1));
              meshes[c] = new THREE.Mesh(subGeom, new THREE.MeshLambertMaterial({ vertexColors: true, side: THREE.DoubleSide }));
            }
          } else {
            subGeom.setIndex(new THREE.BufferAttribute(subIdx, 1));
            const isWater = (c === 2);
            const isFoliageOrBorder = (c >= 3);
            const mat = new THREE.MeshLambertMaterial({
              vertexColors: true,
              side: THREE.DoubleSide,
              transparent: isWater || isFoliageOrBorder,
              depthWrite: !(isWater || isFoliageOrBorder),
              polygonOffset: true,
              polygonOffsetFactor: -1,
              polygonOffsetUnits: -1,
              opacity: isWater ? 0.78 : ((c === 3 || c === 4) ? 0.45 : (c === 5 ? 0.35 : 1.0))
            });
            meshes[c] = new THREE.Mesh(subGeom, mat);
          }
          const layerChkIds = ['chkTerrain', 'chkBuildings', 'chkWater', 'chkTrees', 'chkBushes', 'chkBorders'];
          meshes[c].visible = document.getElementById(layerChkIds[c]) ? document.getElementById(layerChkIds[c]).checked : (c < 3);
          meshes[c].userData = { cformCategory: c };
          window.mapScene.add(meshes[c]);
        }
        triOffset += cnt;
      }
    }

  return {
    geomState,
    geomEarly: _geomEarly,
    atlasEarly: _atlasEarly,
    catCounts,
    totalVertices,
    totalTriangles,
    bounds: { minX, minY, minZ, maxX, maxY, maxZ },
  };
}

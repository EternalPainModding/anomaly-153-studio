/** frontend/modules/map_viewport_level_progress.js
 * Progress + texture pipeline for World-tab level loads.
 *
 * Owns the honest load ticker, the pending-texture counter and the one-toast
 * texture-failure gate, plus the cold-start splat/terrain-shader fetches that
 * must start before the main CFORM/geom/AI/spawn payloads.  The mesh builder
 * and the entity/finalization stage consume the promises and the tracker.
 */
"use strict";

export const TERRAIN_FALLBACK_COLORS = ['#6f7a52', '#777873', '#7d6a4f', '#5d4f3d'];

export function createLevelProgress({ levelName, loadToken, metaEl, loadT0, isCurrent }) {
  let pending = 0;
  let failures = 0;
  let finalMeta = null;
  let timer = null;
  const basePhase = 'level data (CFORM, geometry, AI, spawns)';
  const elapsed = () => (performance.now() - loadT0) / 1000;

  const showPhase = (phase) => {
    if (!isCurrent()) return;
    metaEl.textContent = `Loading ${levelName}: ${phase} (${elapsed().toFixed(1)}s`
      + (pending > 0 ? `, ${pending} texture(s) pending` : '')
      + ')...';
  };
  const textureDone = () => {
    pending = Math.max(0, pending - 1);
    if (!isCurrent()) return;
    window.__pendingLevelTextures = pending;
    if (finalMeta !== null) {
      metaEl.textContent = finalMeta
        + (pending > 0
          ? ` · loading textures (${pending} pending, ${elapsed().toFixed(1)}s)...`
          : '');
    }
  };
  const textureFailed = (what) => {
    failures++;
    console.warn(what, 'failed to load for', levelName);
    if (failures === 1 && isCurrent()) {
      window.showStudioToast?.(
        `Some level textures failed to load (${levelName}) -- `
        + 'affected geometry stays plain/grey. See console.', true);
    }
  };
  const increment = () => {
    pending++;
    window.__pendingLevelTextures = pending;
  };
  const start = () => {
    window.__pendingLevelTextures = 0;
    pending = 0;
    if (timer) clearInterval(timer);
    window.__levelLoadTimer = timer = setInterval(() => {
      if (!isCurrent() || finalMeta !== null) {
        clearInterval(window.__levelLoadTimer);
        window.__levelLoadTimer = null;
        timer = null;
        return;
      }
      showPhase(window.__levelLoadPhase || basePhase);
    }, 500);
    window.__levelLoadPhase = basePhase;
    showPhase(basePhase);
  };
  const setFinalMeta = (text) => {
    finalMeta = text;
    if (timer) {
      clearInterval(timer);
      window.__levelLoadTimer = null;
      timer = null;
    }
    metaEl.textContent = text
      + (pending > 0
        ? ` · loading textures (${pending} pending, ${elapsed().toFixed(1)}s)...`
        : '');
  };
  const finalize = () => {
    if (timer) {
      clearInterval(timer);
      window.__levelLoadTimer = null;
      timer = null;
    }
  };
  return {
    get pending() { return pending; },
    get failures() { return failures; },
    increment, textureDone, textureFailed, showPhase, start, setFinalMeta, finalize,
  };
}

export function createLevelTextures({ levelName, tracker }) {
  const lvlEnc = encodeURIComponent(levelName);
  tracker.increment();
  const splatPromise = new Promise((resolve) => {
    new THREE.TextureLoader().load(
      `/api/texture/terrain_splat?level=${lvlEnc}`,
      (tex) => resolve(tex),
      undefined,
      () => { tracker.textureFailed('Terrain splat texture'); resolve(null); });
  });
  splatPromise.then(() => tracker.textureDone());

  const loadTerrainTex = (rel, srgb, repeat, fallbackColor) => new Promise((resolve) => {
    new THREE.TextureLoader().load(
      `/api/texture/${encodeURIComponent(rel)}?level=${lvlEnc}`,
      (tex) => {
        if (srgb) tex.encoding = THREE.sRGBEncoding;
        tex.wrapS = tex.wrapT = repeat ? THREE.RepeatWrapping : THREE.ClampToEdgeWrapping;
        tex.anisotropy = 8;
        resolve(tex);
      },
      undefined,
      () => {
        if (!fallbackColor) { resolve(null); return; }
        const c = document.createElement('canvas');
        c.width = c.height = 4;
        const g = c.getContext('2d');
        g.fillStyle = fallbackColor; g.fillRect(0, 0, 4, 4);
        const tex = new THREE.CanvasTexture(c);
        tex.encoding = THREE.sRGBEncoding;
        tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
        resolve(tex);
      });
  });

  tracker.increment();
  const terrainShaderPromise = fetch(`/api/terrain_textures/${lvlEnc}`)
    .then(res => { if (!res.ok) throw new Error(`terrain set HTTP ${res.status}`); return res.json(); })
    .then(async (set) => {
      const [baseTex, maskTex, ...detailTex] = await Promise.all([
        loadTerrainTex(set.base, true, false, null),
        loadTerrainTex(set.mask, false, false, null),
        ...set.details.map((d, i) =>
          loadTerrainTex(d.texture, true, true, TERRAIN_FALLBACK_COLORS[i])),
      ]);
      if (!baseTex || !maskTex) return null;
      const mat = new THREE.ShaderMaterial({
        fog: true,
        side: THREE.DoubleSide,
        polygonOffset: true,
        polygonOffsetFactor: 2,
        polygonOffsetUnits: 2,
        uniforms: Object.assign(
          THREE.UniformsUtils.clone(THREE.UniformsLib.fog),
          {
            baseMap: { value: baseTex },
            maskMap: { value: maskTex },
            detailR: { value: detailTex[0] },
            detailG: { value: detailTex[1] },
            detailB: { value: detailTex[2] },
            detailA: { value: detailTex[3] },
            detailRepeat: { value: new THREE.Vector2(40, 40) },
          }),
        vertexShader: [
          'varying vec2 vUvT;',
          '#include <fog_pars_vertex>',
          'void main() {',
          '  vUvT = uv;',
          '  vec4 mvPosition = modelViewMatrix * vec4(position, 1.0);',
          '  gl_Position = projectionMatrix * mvPosition;',
          '  #include <fog_vertex>',
          '}',
        ].join('\n'),
        fragmentShader: [
          'uniform sampler2D baseMap;',
          'uniform sampler2D maskMap;',
          'uniform sampler2D detailR;',
          'uniform sampler2D detailG;',
          'uniform sampler2D detailB;',
          'uniform sampler2D detailA;',
          'uniform vec2 detailRepeat;',
          'varying vec2 vUvT;',
          '#include <fog_pars_fragment>',
          'void main() {',
          '  vec4 base = texture2D(baseMap, vUvT);',
          '  vec4 mask = texture2D(maskMap, vUvT);',
          '  float wSum = mask.r + mask.g + mask.b + mask.a;',
          '  vec4 w = wSum > 0.001 ? mask / wSum : vec4(1.0, 0.0, 0.0, 0.0);',
          '  vec2 duv = vUvT * detailRepeat;',
          '  vec3 detail = texture2D(detailR, duv).rgb * w.r',
          '    + texture2D(detailG, duv).rgb * w.g',
          '    + texture2D(detailB, duv).rgb * w.b',
          '    + texture2D(detailA, duv).rgb * w.a;',
          '  vec3 col = base.rgb * detail * 1.5;',
          '  gl_FragColor = vec4(col, 1.0);',
          '  #include <tonemapping_fragment>',
          '  #include <encodings_fragment>',
          '  #include <fog_fragment>',
          '}',
        ].join('\n'),
      });
      mat.userData.isTerrainShader = true;
      return mat;
    })
    .catch(() => null);
  terrainShaderPromise.then(() => tracker.textureDone());

  return { splatPromise, terrainShaderPromise, terrainFallbackColors: TERRAIN_FALLBACK_COLORS };
}
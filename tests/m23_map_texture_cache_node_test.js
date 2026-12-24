/** Node suite for frontend/modules/map_texture_cache.js (M2.3 slice).
 * The module resolves browser/Three.js access at call time, so it loads
 * headless under Node with a fake window + THREE stub. Its texture cache,
 * OGF promise cache, and GPU-object disposal are executed for real, not
 * string-matched.
 */
(function () {
  'use strict';
  const path = require('path');

  var passed = 0;
  var failed = 0;
  function check(name, cond) {
    if (cond) { passed++; console.log('PASS ' + name); }
    else { failed++; console.error('FAIL ' + name); }
  }

  // Provide createLruCache on globalThis so map_texture_cache.js resolves it
  // headless (mirrors frontend/studio_utils.js setting global.createLruCache).
  globalThis.createLruCache = function (maxEntries, onEvict) {
    var map = new Map();
    return {
      get: function (k) { return map.has(k) ? map.get(k) : undefined; },
      has: function (k) { return map.has(k); },
      set: function (k, v) { map.set(k, v); },
      delete: function (k) { return map.delete(k); },
      get size() { return map.size; },
    };
  };

  var createStudioTextureCache = null;
  var mod = null;
  var window = globalThis;

  (async function main() {
    mod = await import(path.join(__dirname, '..', 'frontend/modules/map_texture_cache.js'));

    // 1. Module loads headless under Node and exports the expected helpers.
    check('module loads headless under Node', mod !== null);
    check('exports disposeStudioObject3D', typeof mod.disposeStudioObject3D === 'function');
    check('exports getThreeTexture', typeof mod.getThreeTexture === 'function');
    check('exports loadedOgfPromiseCache', typeof mod.loadedOgfPromiseCache === 'object' && mod.loadedOgfPromiseCache !== null);
    check('exports loadedTexCache', typeof mod.loadedTexCache === 'object' && mod.loadedTexCache !== null);

    // 2. loadedOgfPromiseCache is a bounded LRU: set/get/has/delete/size work.
    var cache = mod.loadedOgfPromiseCache;
    cache.set('a:b.ogf', { promise: 1 });
    check('ogf cache get/set/has/size', cache.has('a:b.ogf') && cache.get('a:b.ogf').promise === 1 && cache.size === 1);
    check('ogf cache delete', cache.delete('a:b.ogf') === true && cache.has('a:b.ogf') === false && cache.size === 0);
    check('ogf cache missing get returns undefined', cache.get('missing') === undefined);

    // 3. disposeStudioObject3D disposes geometry and materials of a subtree,
    //    skipping shared resources.
    var disposedGeom = false;
    var disposedMat = 0;
    var sharedMatSkipped = false;
    var fakeRoot = {
      traverse: function (fn) {
        fn({ geometry: { userData: {}, dispose: function () { disposedGeom = true; } }, material: { userData: {}, dispose: function () { disposedMat++; } } });
        fn({ geometry: { userData: { shared: true }, dispose: function () { throw new Error('shared geom must not be disposed'); } }, material: { userData: { shared: true }, dispose: function () { sharedMatSkipped = true; } } });
      }
    };
    mod.disposeStudioObject3D(fakeRoot);
    check('disposeStudioObject3D disposes unshared geometry', disposedGeom === true);
    check('disposeStudioObject3D disposes unshared material', disposedMat === 1);
    check('disposeStudioObject3D skips shared resources', sharedMatSkipped === false);

    // 4. getThreeTexture with a stubbed THREE.TextureLoader: loads, applies
    //    texture settings, caches by key, and returns the same texture on hit.
    var loadedCalls = [];
    var tex = { image: { width: 2, height: 2 }, encoding: null, wrapS: null, wrapT: null, flipY: null, anisotropy: null, needsUpdate: false };
    window.THREE = {
      TextureLoader: function () {
        return {
          load: function (url, onLoad) {
            loadedCalls.push(url);
            // Real Three.js loads asynchronously: schedule the onLoad on the
            // microtask queue so `tex` is initialized before the callback runs.
            Promise.resolve().then(function () { onLoad(tex); });
            return tex;
          },
        };
      },
      ClampToEdgeWrapping: 1,
      RepeatWrapping: 1,
      LinearFilter: 1,
      sRGBEncoding: 1,
    };
    window.mapRenderer = { capabilities: { isWebGL2: true } };
    window._texPlaceholderToastShown = true; // suppress toast path
    window.showStudioToast = function () {};
    window.document = { createElement: function () { return { width: 0, height: 0, getContext: function () { return {}; } }; } };

    var t1 = mod.getThreeTexture('textures/wall.dds', 'l01_escape');
    check('getThreeTexture returns texture', t1 === tex);
    // Let the async onLoad run so texture settings + cache population happen.
    await new Promise(function (res) { setTimeout(res, 0); });
    check('getThreeTexture sets encoding/wrap', tex.encoding === 1 && tex.wrapS === 1 && tex.wrapT === 1 && tex.flipY === false && tex.anisotropy === 8);
    check('getThreeTexture caches by key', mod.loadedTexCache.get('l01_escape:textures/wall.dds') === tex);
    check('getThreeTexture loader called once per key', loadedCalls.length === 1 && loadedCalls[0].indexOf('wall.dds') >= 0);

    var t2 = mod.getThreeTexture('textures/wall.dds', 'l01_escape');
    check('getThreeTexture cache hit returns same texture', t2 === tex);
    check('getThreeTexture cache hit does not reload', loadedCalls.length === 1);

    console.log('MAP_TEXTURE_CACHE_NODE_TESTS_PASS ' + passed + '/' + (passed + failed));
    process.exit(failed === 0 ? 0 : 1);
  })().catch(function (err) {
    console.error('SUITE ERROR', err && err.stack || err);
    process.exit(1);
  });
})();

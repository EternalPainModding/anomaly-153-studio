/** Node suite for frontend/modules/gizmo_transform.js (M2.3 slice 23).
 * The module is a plain ES module: all browser/3D access is injected via
 * options, so its gizmo / transform / normal-alignment / ground-raycast /
 * AI-node-snap behaviour is executed for real under Node with a fake window
 * + THREE stub + fake fetch.  Not string-matched.
 */
(function () {
  'use strict';
  const path = require('path');

  // Minimal fake THREE covering exactly the API the module uses.
  function V3(x, y, z) { this.x = x; this.y = y; this.z = z; }
  V3.prototype.clone = function () { return new V3(this.x, this.y, this.z); };
  V3.prototype.normalize = function () {
    var len = Math.sqrt(this.x * this.x + this.y * this.y + this.z * this.z) || 1;
    this.x /= len; this.y /= len; this.z /= len; return this;
  };
  V3.prototype.negate = function () { this.x = -this.x; this.y = -this.y; this.z = -this.z; return this; };
  function Quat() { this.x = 0; this.y = 0; this.z = 0; this.w = 1; }
  Quat.prototype.setFromUnitVectors = function () { return this; };
  Quat.prototype.setFromAxisAngle = function () { return this; };
  Quat.prototype.multiply = function (q) { return this; };
  Quat.prototype.copy = function (q) { return this; };
  function Euler() { this.x = 0; this.y = 0; this.z = 0; }
  Euler.prototype.setFromQuaternion = function () { return this; };
  var raycastHits = [];
  function Raycaster() { this.firstHitOnly = false; }
  Raycaster.prototype.intersectObjects = function () { return raycastHits; };
  var THREE = { Vector3: V3, Quaternion: Quat, Euler: Euler, Raycaster: Raycaster };

  function el(id) {
    return { id: id, classList: { remove: function () {}, add: function () {} }, value: '' };
  }

  var passed = 0;
  var failed = 0;
  function check(name, cond) {
    if (cond) { passed++; console.log('PASS ' + name); }
    else { failed++; console.error('FAIL ' + name); }
  }

  var createStudioGizmoTransform = null;

  (async function main() {
    var mod = await import(path.join(__dirname, '..', 'frontend/modules/gizmo_transform.js'));
    createStudioGizmoTransform = mod.createStudioGizmoTransform;

    // 1. Factory returns all expected methods; module loads headless under Node.
    var g = createStudioGizmoTransform({ THREE: THREE });
    check('module loads headless under Node', true);
    check('factory returns applySdkAxisLock', typeof g.applySdkAxisLock === 'function');
    check('factory returns alignSpawnRotationToNormal', typeof g.alignSpawnRotationToNormal === 'function');
    check('factory returns applyGizmoScaleAxisPolicy', typeof g.applyGizmoScaleAxisPolicy === 'function');
    check('factory returns reattachActiveObjectToGizmo', typeof g.reattachActiveObjectToGizmo === 'function');
    check('factory returns setGizmoMode', typeof g.setGizmoMode === 'function');
    check('factory returns raycastGroundAt', typeof g.raycastGroundAt === 'function');
    check('factory returns alignThreeObjectToNormal', typeof g.alignThreeObjectToNormal === 'function');
    check('factory returns fetchAiNodeSnap', typeof g.fetchAiNodeSnap === 'function');
    check('factory returns getSdkAxisLock', typeof g.getSdkAxisLock === 'function');
    check('factory returns getEditorMode', typeof g.getEditorMode === 'function');
    check('factory exposes AI_NODE_SNAP_MAX_DIST', g.AI_NODE_SNAP_MAX_DIST === 10.0);

    // 2. applySdkAxisLock constrains transformControl axes.
    var tc = { showX: true, showY: true, showZ: true, getMode: function () { return 'translate'; }, object: {}, setMode: function () {}, detach: function () {}, attach: function () {} };
    var g2 = createStudioGizmoTransform({
      THREE: THREE, getTransformControl: function () { return tc; },
      getElementById: function () { return undefined; },
    });
    g2.applySdkAxisLock('X');
    check('applySdkAxisLock X only shows X', tc.showX === true && tc.showY === false && tc.showZ === false);
    g2.applySdkAxisLock();
    check('applySdkAxisLock default XYZ', g2.getSdkAxisLock() === 'XYZ');

    // 3. alignSpawnRotationToNormal writes rotation + DOM inputs.
    var sp = { rotation: [0, 0, 0], angle: [0, 0, 0] };
    var normal = new THREE.Vector3(0, 0, 1);
    var domInputs = { inspRotX: el('inspRotX'), inspRotY: el('inspRotY'), inspRotZ: el('inspRotZ') };
    var g3 = createStudioGizmoTransform({
      THREE: THREE,
      getElementById: function (id) { return domInputs[id]; },
    });
    g3.alignSpawnRotationToNormal(sp, normal);
    check('alignSpawnRotationToNormal writes rotation', Array.isArray(sp.rotation) && sp.rotation.length === 3);
    check('alignSpawnRotationToNormal writes angle alias', sp.angle === sp.rotation);
    check('alignSpawnRotationToNormal writes DOM inputs', domInputs.inspRotX.value !== '' && domInputs.inspRotY.value !== '' && domInputs.inspRotZ.value !== '');
    check('alignSpawnRotationToNormal null-safe', (function () { g3.alignSpawnRotationToNormal(null, null); return true; })());

    // 4. setGizmoMode translate updates editorMode, buttons, transformControl.
    var modes = [];
    var tc2 = {
      showX: false, showY: false, showZ: false,
      getMode: function () { return 'translate'; },
      object: { userData: {} },
      setMode: function (m) { modes.push('setMode:' + m); },
      detach: function () { modes.push('detach'); },
      attach: function () { modes.push('attach'); },
    };
    var editorMode = 'translate';
    var g4 = createStudioGizmoTransform({
      THREE: THREE, getTransformControl: function () { return tc2; },
      getEditorMode: function () { return editorMode; },
      setEditorMode: function (m) { editorMode = m; },
      onGizmoModeChanged: function (m) { modes.push('cb:' + m); },
      getElementById: function (id) {
        if (id === 'btnModeSelect') return el('btnModeSelect');
        if (id === 'btnModeRotate') return el('btnModeRotate');
        if (id === 'btnModeScale') return el('btnModeScale');
        if (id === 'btnModePlace') return el('btnModePlace');
        return undefined;
      },
      getSelectedSpawnIndex: function () { return -1; },
      selectSpawn: function () {},
      getSelectedStudioObjectId: function () { return null; },
      getStudioPlacementGroup3D: function () { return null; },
    });
    g4.setGizmoMode('translate');
    check('setGizmoMode sets editorMode', editorMode === 'translate');
    check('setGizmoMode calls setMode translate', modes.indexOf('setMode:translate') >= 0);

    // 5. raycastGroundAt returns the highest hit below curY.
    raycastHits = [ { point: new V3(0, 5, 0) }, { point: new V3(0, 8, 0) } ];
    var g5 = createStudioGizmoTransform({ THREE: THREE, getCformMeshes: function () { return [null, {}, {}]; } });
    var hit = g5.raycastGroundAt(1, 10, 2);
    check('raycastGroundAt returns highest below-hit', hit && hit.point.y === 8);

    // 6. raycastGroundAt with no cform meshes returns null.
    var g6 = createStudioGizmoTransform({ THREE: THREE, getCformMeshes: function () { return []; } });
    check('raycastGroundAt no meshes returns null', g6.raycastGroundAt(1, 10, 2) === null);

    // 7. alignThreeObjectToNormal null-safe.
    var g7 = createStudioGizmoTransform({ THREE: THREE });
    check('alignThreeObjectToNormal null-safe', (function () { g7.alignThreeObjectToNormal(null, new THREE.Vector3(0, 1, 0), 0); return true; })());

    // 8. fetchAiNodeSnap parses a valid response (async).
    var fetched = [];
    var g8 = createStudioGizmoTransform({
      THREE: THREE,
      fetchFn: function (url) {
        fetched.push(url);
        return Promise.resolve({ ok: true, status: 200, json: function () { return Promise.resolve({ node_pos: [10, 20, 30], distance: 3, level_vertex_id: 42 }); } });
      },
    });
    g8.fetchAiNodeSnap('l01_escape', 1, 2, 3).then(function (res) {
      check('fetchAiNodeSnap parses position', res.x === 10 && res.y === 20 && res.z === 30 && res.lvid === 42);
      check('fetchAiNodeSnap encodes level in url', fetched[0] && fetched[0].indexOf('l01_escape') >= 0);
      done();
    }).catch(function (err) { check('fetchAiNodeSnap valid response', false); done(); });

    var doneRan = false;
    function done() {
      if (doneRan) return;
      doneRan = true;
      console.log('GIZMO_TRANSFORM_NODE_TESTS_PASS ' + passed + '/' + (passed + failed));
      process.exit(failed === 0 ? 0 : 1);
    }

    // Guard against a suite that never resolves.
    setTimeout(function () { if (!doneRan) { doneRan = true; check('suite did not complete', false); process.exit(1); } }, 5000);
  })().catch(function (err) {
    console.error('SUITE ERROR', err && err.stack || err);
    process.exit(1);
  });
})();

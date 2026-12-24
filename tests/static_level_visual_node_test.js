/** Node suite for frontend/modules/static_level_visual.js (M2.3 slice: static level visual selection).
 * All browser/3D/DOM access is injected via options, so the real behaviour is
 * executed under Node with fake getters.  Not string-matched.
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

  // Minimal fake THREE covering what the module instantiates.
  function BoxGeometry() {}
  function MeshBasicMaterial() {}
  function Mesh(geo, mat) { this.geometry = geo; this.material = mat; this.renderOrder = 0; this.position = { set: function () {} }; this.userData = {}; this.add = function () {}; }
  function Group() { this.position = { set: function () {} }; this.userData = {}; this.children = []; this.add = function (c) { this.children.push(c); }; this.remove = function () {}; }
  Mesh.prototype.add = function (c) { this.children = this.children || []; this.children.push(c); };
  var THREE = { Mesh: Mesh, BoxGeometry: BoxGeometry, MeshBasicMaterial: MeshBasicMaterial, Group: Group };

  // Attribute stub for geometry attributes.
  function Attr(values) { this._values = values; }
  Attr.prototype.getX = function (i) { return this._values[i * 3]; };
  Attr.prototype.getY = function (i) { return this._values[i * 3 + 1]; };
  Attr.prototype.getZ = function (i) { return this._values[i * 3 + 2]; };

  (async function () {
    var mod = await import(path.join(__dirname, '..', 'frontend/modules/static_level_visual.js'));
    var createStudioStaticLevelVisual = mod.createStudioStaticLevelVisual;

    // 1. Module loads headless and exposes the factory.
    check('module loads headless under Node', typeof createStudioStaticLevelVisual === 'function');

    // 2. Factory returns the expected API surface.
    var api = createStudioStaticLevelVisual({ THREE: THREE });
    check('factory returns selectStaticLevelVisualFromHit', typeof api.selectStaticLevelVisualFromHit === 'function');
    check('factory returns clearSelectedStaticVisual', typeof api.clearSelectedStaticVisual === 'function');
    check('factory returns getSelectedStaticVisual', typeof api.getSelectedStaticVisual === 'function');
    check('factory returns applyInspectorTransformFieldsReadOnly', typeof api.applyInspectorTransformFieldsReadOnly === 'function');

    // 3. Initial state: nothing selected.
    check('getSelectedStaticVisual null initially', api.getSelectedStaticVisual() === null);

    // 4. selectStaticLevelVisualFromHit rejects invalid hits.
    check('rejects null hit', api.selectStaticLevelVisualFromHit(null) === false);
    check('rejects hit without object', api.selectStaticLevelVisualFromHit({}) === false);
    check('rejects hit without faceIndex', api.selectStaticLevelVisualFromHit({ object: {} }) === false);
    check('rejects non-array geom groups', api.selectStaticLevelVisualFromHit({ object: { geometry: {} }, faceIndex: 0 }) === false);
    check('rejects geometry without index', api.selectStaticLevelVisualFromHit({ object: { geometry: { index: null } }, faceIndex: 0, groups: [] }) === false);

    // 5. Valid single-triangle hit selects a static level visual.
    var posAttr = new Attr([0, 0, 0, 1, 0, 0, 0, 1, 0]);
    var normAttr = new Attr([0, 1, 0, 0, 1, 0, 0, 1, 0]);
    var uvAttr = new Attr([0, 0, 1, 0, 0, 1]);
    var geom = {
      index: { array: [0, 1, 2] },
      getAttribute: function (name) {
        if (name === 'position') return posAttr;
        if (name === 'normal') return normAttr;
        if (name === 'uv') return uvAttr;
        return null;
      },
    };
    var groupsMeta = [{ start: 0, count: 3, tex: 'wall_brick', draws: [] }];
    var hit = { object: { geometry: geom }, faceIndex: 0, point: { x: 0, y: 0, z: 0 } };

    var elReadOnly = {};
    var setInspectorCalls = [];
    var statusSet = null;
    var pickCardCalls = [];

    var api2 = createStudioStaticLevelVisual({
      THREE: THREE,
      getGeomGroups: function () { return groupsMeta; },
      getTransformControl: function () { return { object: null, detach: function () {} }; },
      getMapScene: function () { return { add: function () {}, remove: function () {} }; },
      disposeObject3D: function () {},
      getSelectedStudioObjectId: function () { return null; },
      setSelectedStudioObjectId: function () {},
      setSelectedStudioObjectIds: function () {},
      renderPlacedList: function () {},
      renderPlaced3DObjectsOnMap: function () {},
      setSelectedSpawnIndex: function () {},
      setInspectorField: function (id, value) { setInspectorCalls.push([id, value]); },
      getSaveSpawnStatusEl: function () {
        statusSet = null;
        return { style: {}, textContent: '', set textContent (v) { statusSet = v; } };
      },
      getSelectionRingMesh: function () { return { position: { set: function () {} }, visible: false }; },
      updateUniversalPickCard: function () { pickCardCalls.push(Array.prototype.slice.call(arguments)); },
      getEl: function (id) { return elReadOnly; },
    });

    var result = api2.selectStaticLevelVisualFromHit(hit);
    check('valid hit returns true', result === true);
    check('state populated after hit', api2.getSelectedStaticVisual() !== null);
    check('state has proxyGroup', api2.getSelectedStaticVisual().proxyGroup !== undefined);
    check('inspector fields set', setInspectorCalls.some(function (c) { return c[0] === 'inspName' && c[1] === 'level_visual_wall_brick_0'; }));
    check('read-only applied', elReadOnly.readOnly === true);
    check('pick card reported', pickCardCalls.length === 1 && pickCardCalls[0][0] === 'STATIC LEVEL GEOMETRY (read-only)');

    // 6. clearSelectedStaticVisual clears state and resets read-only.
    api2.applyInspectorTransformFieldsReadOnly(false);
    check('read-only reset', elReadOnly.readOnly === false);
    api2.clearSelectedStaticVisual();
    check('clearSelectedStaticVisual clears state', api2.getSelectedStaticVisual() === null);

    // 7. applyInspectorTransformFieldsReadOnly toggles read-only on injected elements.
    api2.applyInspectorTransformFieldsReadOnly(true);
    check('read-only true applied', elReadOnly.readOnly === true);

    console.log('STATIC_LEVEL_VISUAL_NODE_TESTS_PASS ' + passed + '/' + (passed + failed));
    process.exit(failed === 0 ? 0 : 1);
  })().catch(function (err) {
    console.error('SUITE ERROR', err && err.stack || err);
    process.exit(1);
  });
})();

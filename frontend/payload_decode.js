'use strict';
/*
 * Binary level payload decoding (Paket F).
 *
 * Two generations of each payload exist and both are decoded here by
 * magic, so a new frontend works with an old backend (and an old
 * fast_cform.dll that cannot pack) and vice versa:
 *
 *   GEO2 (legacy): 16-byte header (magic, verts, indices, json_len),
 *     groups JSON, positions/normals/UVs/aTile float32, global
 *     uint32 indices.  GEO2-without-aTile (GEOM, 0x4D4F4547) is the
 *     even older layout the previous decoder also accepted.
 *   GEO3 (packed): 20-byte header (magic, verts, indices, json_len,
 *     flags), groups JSON, positions float32x3, UVs int16x2 at scale
 *     512, normals int8x3 normalised, aTile uint8x2, zero padding to
 *     4 bytes, indices: per-draw local uint16 when flags&1 (expanded
 *     to global uint32 here using the draw metadata), else global
 *     uint32.  Promzone: 239.5 MB -> 124.6 MB.
 *   CFRM (legacy): 60-byte header, positions float32x3, colours
 *     float32x3, indices uint32x3, tri materials/sectors uint16.
 *   CFR2 (packed): same header, colours uint8x3 normalised, zero
 *     padding to 4 bytes, then indices/materials/sectors as CFRM.
 *     Promzone: 111.3 MB -> 92.0 MB.
 *
 * Every length is validated against the header before any typed-array
 * view is created; a truncated or inconsistent payload throws an
 * Error with a plain message instead of rendering garbage.  The
 * backend encoder lives in backend/level_geometry.py /
 * backend/cform_service.py; keep the layouts in sync.
 */
(function (global) {
  var GEOM_MAGIC_V2 = 0x324f4547; // "GEO2"
  var GEOM_MAGIC_V1 = 0x4d4f4547; // "GEOM", no aTile section
  var GEOM_MAGIC_V3 = 0x334f4547; // "GEO3"
  var GEOM_FLAG_U16_LOCAL_INDICES = 1;
  var GEOM_UV_SCALE = 512;
  var CFORM_MAGIC_V1 = 0x4d524643; // "CFRM"
  var CFORM_MAGIC_V2 = 0x32524643; // "CFR2"
  // Sanity caps mirroring the backend (MAX_GEOM_TOTAL_VERTICES etc.):
  // a corrupt header must not turn into a giant allocation attempt.
  var MAX_GEOM_VERTS = 8000000;
  var MAX_GEOM_INDICES = 24000000;
  var MAX_CFORM_VERTS = 4000000;
  var MAX_CFORM_FACES = 8000000;

  function fail(msg) { throw new Error(msg); }

  function decodeGeom(buf) {
    if (!buf || buf.byteLength < 16) fail('level geometry payload is empty or truncated');
    var dv = new DataView(buf);
    var magic = dv.getUint32(0, true);
    var verts = dv.getUint32(4, true);
    var indices = dv.getUint32(8, true);
    var jsonLen = dv.getUint32(12, true);
    if (verts <= 0 || verts > MAX_GEOM_VERTS) fail('level geometry vertex count is implausible: ' + verts);
    if (indices <= 0 || indices > MAX_GEOM_INDICES) fail('level geometry index count is implausible: ' + indices);
    if (jsonLen <= 0 || 16 + jsonLen > buf.byteLength) fail('level geometry groups JSON overruns the payload');

    var packed = (magic === GEOM_MAGIC_V3);
    var hasTile = packed || magic === GEOM_MAGIC_V2;
    if (!packed && magic !== GEOM_MAGIC_V2 && magic !== GEOM_MAGIC_V1) {
      fail('unknown level geometry magic 0x' + magic.toString(16));
    }
    var headerLen = packed ? 20 : 16;
    var flags = packed ? dv.getUint32(16, true) : 0;
    if (headerLen + jsonLen > buf.byteLength) fail('level geometry header overruns the payload');
    var groupsMeta;
    try {
      groupsMeta = JSON.parse(new TextDecoder('utf-8')
        .decode(new Uint8Array(buf, headerLen, jsonLen)).trim());
    } catch (e) {
      fail('level geometry groups JSON is not parseable');
    }
    if (!Array.isArray(groupsMeta)) fail('level geometry groups metadata is not a list');

    var off = headerLen + jsonLen;
    var normals, uvs, tiles, index;
    if (!packed) {
      var expected = off + verts * 12 + verts * 12 + verts * 8
        + (hasTile ? verts * 8 : 0) + indices * 4;
      if (buf.byteLength < expected) fail('level geometry payload is truncated');
      var positions = new Float32Array(buf, off, verts * 3); off += verts * 12;
      normals = new Float32Array(buf, off, verts * 3); off += verts * 12;
      uvs = new Float32Array(buf, off, verts * 2); off += verts * 8;
      tiles = hasTile ? new Float32Array(buf, off, verts * 2) : null;
      if (hasTile) off += verts * 8;
      index = new Uint32Array(buf, off, indices);
      return {
        packed: false, hasTile: hasTile, verts: verts, indices: indices,
        groupsMeta: groupsMeta, positions: positions, normals: normals,
        normalsNormalised: false, uvs: uvs, uvScale: 1, tiles: tiles,
        index: index,
      };
    }

    // GEO3 sections: uv int16x2, normal int8x3, aTile uint8x2, pad, index.
    var posOff = off; off += verts * 12;
    var uvOff = off; off += verts * 4;
    var normOff = off; off += verts * 3;
    var tileOff = off; off += verts * 2;
    off += (4 - (off & 3)) & 3; // zero padding to a 4-byte boundary
    var u16Local = (flags & GEOM_FLAG_U16_LOCAL_INDICES) !== 0;
    var expectedPacked = off + indices * (u16Local ? 2 : 4);
    if (buf.byteLength < expectedPacked) fail('packed level geometry payload is truncated');
    var positions = new Float32Array(buf, posOff, verts * 3);
    uvs = new Int16Array(buf, uvOff, verts * 2);
    normals = new Int8Array(buf, normOff, verts * 3);
    tiles = new Uint8Array(buf, tileOff, verts * 2);
    if (!u16Local) {
      index = new Uint32Array(buf, off, indices);
    } else {
      // Expand per-draw local indices to global ones.  The draw
      // metadata partitions both the vertex range (draw[3] vertices
      // each, in order) and the index range (draw[1] indices each);
      // both sums must match the header or the payload is corrupt.
      var local = new Uint16Array(buf, off, indices);
      index = new Uint32Array(indices);
      var vBase = 0, iPos = 0;
      for (var g = 0; g < groupsMeta.length; g++) {
        var draws = groupsMeta[g].draws || [];
        for (var d = 0; d < draws.length; d++) {
          var drawCount = draws[d][1], drawVerts = draws[d][3];
          if (!(drawCount >= 0) || !(drawVerts >= 0) || drawVerts > 65536
              || iPos + drawCount > indices || vBase + drawVerts > verts) {
            fail('packed level geometry draw metadata does not match the header');
          }
          for (var k = 0; k < drawCount; k++) {
            var li = local[iPos + k];
            if (li >= drawVerts) fail('packed level geometry local index out of range');
            index[iPos + k] = vBase + li;
          }
          iPos += drawCount;
          vBase += drawVerts;
        }
      }
      if (iPos !== indices || vBase !== verts) {
        fail('packed level geometry draw metadata does not cover the payload');
      }
    }
    return {
      packed: true, hasTile: true, verts: verts, indices: indices,
      groupsMeta: groupsMeta, positions: positions, normals: normals,
      normalsNormalised: true, uvs: uvs, uvScale: GEOM_UV_SCALE,
      tiles: tiles, index: index,
    };
  }

  function decodeCform(buf) {
    if (!buf || buf.byteLength <= 60) fail('CFORM response is empty or truncated');
    var dv = new DataView(buf);
    var magic = dv.getUint32(0, true);
    if (magic !== CFORM_MAGIC_V1 && magic !== CFORM_MAGIC_V2) {
      fail('unknown CFORM magic 0x' + magic.toString(16));
    }
    var verts = dv.getUint32(4, true);
    var faces = dv.getUint32(8, true);
    if (verts <= 0 || verts > MAX_CFORM_VERTS) fail('CFORM vertex count is implausible: ' + verts);
    if (faces <= 0 || faces > MAX_CFORM_FACES) fail('CFORM face count is implausible: ' + faces);
    var bbox = {
      minX: dv.getFloat32(12, true), minY: dv.getFloat32(16, true),
      minZ: dv.getFloat32(20, true), maxX: dv.getFloat32(24, true),
      maxY: dv.getFloat32(28, true), maxZ: dv.getFloat32(32, true),
    };
    var catCounts = [];
    var catSum = 0;
    for (var c = 0; c < 6; c++) {
      catCounts[c] = dv.getUint32(36 + c * 4, true);
      catSum += catCounts[c];
    }
    if (catSum !== faces) fail('CFORM category counts do not add up to the face count');
    var packed = (magic === CFORM_MAGIC_V2);
    var colorsOff = 60 + verts * 12;
    var indicesOff;
    if (packed) {
      indicesOff = colorsOff + verts * 3;
      indicesOff += (4 - (indicesOff & 3)) & 3;
    } else {
      indicesOff = colorsOff + verts * 12;
    }
    var expected = indicesOff + faces * 12 + faces * 2 + faces * 2;
    if (buf.byteLength < expected) fail('CFORM payload is truncated');
    var positions = new Float32Array(buf, 60, verts * 3);
    var colors = packed
      ? new Uint8Array(buf, colorsOff, verts * 3)
      : new Float32Array(buf, colorsOff, verts * 3);
    var indices = new Uint32Array(buf, indicesOff, faces * 3);
    var matsOff = indicesOff + faces * 12;
    return {
      packed: packed, verts: verts, faces: faces, bbox: bbox,
      catCounts: catCounts, positions: positions, colors: colors,
      colorsNormalised: packed, indices: indices,
      triMats: new Uint16Array(buf, matsOff, faces),
      triSectors: new Uint16Array(buf, matsOff + faces * 2, faces),
    };
  }

  var api = {
    decodeGeom: decodeGeom,
    decodeCform: decodeCform,
    GEOM_UV_SCALE: GEOM_UV_SCALE,
  };
  global.StudioPayload = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : globalThis);

'use strict';
/*
 * Binary level payload decoding (Paket F + O + P + Q).
 *
 * Several generations of each payload exist and all are decoded here
 * by magic, so a new frontend works with an old backend (and an old
 * fast_cform.dll that cannot pack) and vice versa:
 *
 *   GEO2 (legacy): 16-byte header (magic, verts, indices, json_len),
 *     groups JSON, positions/normals/UVs/aTile float32, global
 *     uint32 indices.  GEO2-without-aTile (GEOM, 0x4D4F4547) is the
 *     even older layout the previous decoder also accepted.
 *   GEO3 (Paket F): 20-byte header (magic, verts, indices, json_len,
 *     flags), groups JSON, positions float32x3, UVs int16x2 at scale
 *     512, normals int8x3 normalised, aTile uint8x2, zero padding to
 *     4 bytes, indices: per-draw local uint16 when flags&1 (expanded
 *     to global uint32 here using the draw metadata), else global
 *     uint32.  Promzone: 239.5 MB -> 124.6 MB.
 *   GEO4 (Paket O): as GEO3, but positions are block-quantised
 *     (flags&2): a parameter table (float32x6 origin/scale per
 *     64-vertex block), then block data -- uint16x3 per vertex, or
 *     raw float32x3 for blocks whose step would exceed 2 mm or that
 *     contain a non-finite coordinate (scale -1,-1,-1 marker).
 *     Decoded here to float32 with error <= 1 mm per axis, so
 *     picking / terrain snap / placement see the same surfaces as
 *     GEO3 within that bound.  Promzone: 124.6 MB -> ~100.6 MB.
 *   GEO5 (Paket Q): as GEO4, but no per-vertex aTile section and
 *     delta/varint indices (uint32 section length, then per draw:
 *     zigzag LEB128 deltas d0 = i0 - prev_i0, d1 = i1 - i0,
 *     d2 = i2 - i0, predictor reset per draw).  aTile is constant
 *     per draw, so it is rebuilt exactly from groupsMeta
 *     (tile_idx & 255 -> col, 15-row); the encoder byte-verifies
 *     that identity before dropping the section.  Both changes are
 *     lossless.  Promzone: 100.6 MB -> ~79.3 MB (aTile 9.0 MB
 *     dropped, indices 29.3 MB local uint16 -> ~16.9 MB varint)
 *     for ~127 ms index-stream decode (Node bench, validation
 *     included; GEO4 full decode measured 131-202 ms).
 *   CFRM (legacy): 60-byte header, positions float32x3, colours
 *     float32x3, indices uint32x3, tri materials/sectors uint16.
 *   CFR2 (Paket F): same header, colours uint8x3 normalised, zero
 *     padding to 4 bytes, then indices/materials/sectors as CFRM.
 *     Promzone: 111.3 MB -> 92.0 MB.
 *   CFR3 (Paket O): as CFR2, but positions block-quantised as in
 *     GEO4 (table + block data right after the header).
 *     Promzone: 92.0 MB -> ~80.9 MB.
 *   CFR4 (Paket P): as CFR3, but indices are delta/varint coded
 *     (uint32 section length, then per category: zigzag LEB128
 *     deltas d0 = i0 - prev_i0, d1 = i1 - i0, d2 = i2 - i0, then
 *     padding to a 2-byte boundary before materials/sectors).
 *     Lossless -- decoded back to the exact uint32 indices, every
 *     index range-validated.  Promzone: 80.9 MB -> ~49.7 MB
 *     (indices 44.8 MB -> ~13.5 MB) for ~104 ms decode (Node bench
 *     on the real stream, validation included).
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
  var GEOM_MAGIC_V4 = 0x344f4547; // "GEO4"
  var GEOM_MAGIC_V5 = 0x354f4547; // "GEO5"
  var GEOM_FLAG_U16_LOCAL_INDICES = 1;
  var GEOM_FLAG_POS_U16_BLOCKS = 2;
  var GEOM_FLAG_VARINT_INDICES = 4;
  var GEOM_UV_SCALE = 512;
  var CFORM_MAGIC_V1 = 0x4d524643; // "CFRM"
  var CFORM_MAGIC_V2 = 0x32524643; // "CFR2"
  var CFORM_MAGIC_V3 = 0x33524643; // "CFR3"
  var CFORM_MAGIC_V4 = 0x34524643; // "CFR4"
  // Paket O position blocks: must match POS_BLOCK_VERTS /
  // POS_MAX_STEP_M in backend/cform_service.py.  The decoder accepts
  // steps up to POS_STEP_SANITY_M (encoder cap is 2 mm) so a future
  // cap change does not need a new magic, but rejects absurd scales
  // from corrupt payloads.
  var POS_BLOCK_VERTS = 64;
  var POS_STEP_SANITY_M = 0.1;
  // Sanity caps mirroring the backend (MAX_GEOM_TOTAL_VERTICES etc.):
  // a corrupt header must not turn into a giant allocation attempt.
  var MAX_GEOM_VERTS = 12000000;
  var MAX_GEOM_INDICES = 36000000;
  var MAX_CFORM_VERTS = 12000000;
  var MAX_CFORM_FACES = 24000000;

  function fail(msg) { throw new Error(msg); }

  // Decode a Paket-O position section starting at tableOff:
  // parameter table (float32x6 per block), then block data in order.
  // Returns { positions: Float32Array, endOff, rawBlocks, maxStep }.
  function decodePosBlocks(buf, tableOff, verts, label) {
    var blocks = Math.ceil(verts / POS_BLOCK_VERTS);
    var tableBytes = blocks * 24;
    if (tableOff + tableBytes > buf.byteLength) {
      fail(label + ' position block table overruns the payload');
    }
    var params = new Float32Array(buf, tableOff, blocks * 6);
    // First pass: validate every block and compute the data length,
    // so a corrupt table cannot make us read past the payload.
    var dataLen = 0;
    var rawBlocks = 0;
    var maxStep = 0;
    for (var b = 0; b < blocks; b++) {
      var count = Math.min(POS_BLOCK_VERTS, verts - b * POS_BLOCK_VERTS);
      var sx = params[b * 6 + 3], sy = params[b * 6 + 4], sz = params[b * 6 + 5];
      if (sx === -1 && sy === -1 && sz === -1) {
        rawBlocks++;
        dataLen += count * 12;
      } else {
        if (!(sx >= 0 && sx <= POS_STEP_SANITY_M)
            || !(sy >= 0 && sy <= POS_STEP_SANITY_M)
            || !(sz >= 0 && sz <= POS_STEP_SANITY_M)
            || !isFinite(params[b * 6]) || !isFinite(params[b * 6 + 1])
            || !isFinite(params[b * 6 + 2])) {
          fail(label + ' position block ' + b + ' has implausible origin/scale');
        }
        if (sx > maxStep) maxStep = sx;
        if (sy > maxStep) maxStep = sy;
        if (sz > maxStep) maxStep = sz;
        dataLen += count * 6;
      }
    }
    var dataOff = tableOff + tableBytes;
    if (dataOff + dataLen > buf.byteLength) {
      fail(label + ' position block data overruns the payload');
    }
    var positions = new Float32Array(verts * 3);
    var off = dataOff;
    for (var b2 = 0; b2 < blocks; b2++) {
      var start = b2 * POS_BLOCK_VERTS;
      var count2 = Math.min(POS_BLOCK_VERTS, verts - start);
      var p = b2 * 6;
      if (params[p + 3] === -1) {
        positions.set(new Float32Array(buf, off, count2 * 3), start * 3);
        off += count2 * 12;
      } else {
        var q = new Uint16Array(buf, off, count2 * 3);
        var ox = params[p], oy = params[p + 1], oz = params[p + 2];
        var qx = params[p + 3], qy = params[p + 4], qz = params[p + 5];
        var dst = start * 3;
        for (var k = 0; k < count2; k++) {
          positions[dst] = ox + q[k * 3] * qx;
          positions[dst + 1] = oy + q[k * 3 + 1] * qy;
          positions[dst + 2] = oz + q[k * 3 + 2] * qz;
          dst += 3;
        }
        off += count2 * 6;
      }
    }
    return {
      positions: positions, endOff: dataOff + dataLen,
      rawBlocks: rawBlocks, blocks: blocks, maxStep: maxStep,
    };
  }

  // Decode a Paket-Q GEO5 index section and rebuild aTile.
  // Layout at off: uint32 section length, then the per-draw
  // delta/varint stream (predictor reset per draw, global indices).
  // The draw metadata must partition both the vertex range
  // (draw[3] vertices each, in order) and the index range
  // (draw[1] indices each, a multiple of 3); every decoded index
  // must lie inside its own draw's vertex range -- stricter than
  // the global [0, verts) check, and exactly what the encoder
  // guarantees.  aTile is rebuilt from each group's tile_idx
  // (page-local col, 15-row), the identity the encoder verified.
  // Returns { index, tiles, indexBytes }.
  function decodeGeomVarintIndices(buf, off, groupsMeta, verts, indices) {
    if (off + 4 > buf.byteLength) fail('GEO5 varint index section is truncated');
    var dv = new DataView(buf);
    var sectionLen = dv.getUint32(off, true);
    // 1..5 bytes per index (encoder emits at most 4 under the
    // backend vertex cap; 5 keeps a future cap raise decodable).
    if (sectionLen < indices || sectionLen > indices * 5) {
      fail('GEO5 varint index section length is implausible: ' + sectionLen);
    }
    var start = off + 4;
    var end = start + sectionLen;
    if (end > buf.byteLength) fail('GEO5 varint index section overruns the payload');
    var bytes = new Uint8Array(buf, start, sectionLen);
    var index = new Uint32Array(indices);
    var tiles = new Uint8Array(verts * 2);
    var tiles16 = new Uint16Array(tiles.buffer);
    var p = 0, pos = 0, vBase = 0;
    function readDelta() {
      var z = 0, mult = 1, b, n = 0;
      do {
        if (p >= sectionLen || ++n > 5) fail('GEO5 varint index stream is corrupt');
        b = bytes[p++];
        z += (b & 127) * mult;
        mult *= 128;
      } while (b & 128);
      // Arithmetic zigzag (bitwise would overflow past 2^31).
      return (z % 2 === 1) ? -((z + 1) / 2) : z / 2;
    }
    for (var g = 0; g < groupsMeta.length; g++) {
      var tileIdx = groupsMeta[g].tile_idx;
      if (!(typeof tileIdx === 'number' && tileIdx >= 0
            && Math.floor(tileIdx) === tileIdx)) {
        fail('GEO5 groups metadata has no usable tile_idx');
      }
      var pageTile = tileIdx & 255;
      var tileWord = (pageTile & 15) | ((15 - (pageTile >> 4)) << 8);
      var draws = groupsMeta[g].draws || [];
      for (var d = 0; d < draws.length; d++) {
        var drawCount = draws[d][1], drawVerts = draws[d][3];
        if (!(drawCount >= 0) || drawCount % 3 !== 0
            || !(drawVerts >= 0)
            || pos + drawCount > indices || vBase + drawVerts > verts) {
          fail('GEO5 draw metadata does not match the header');
        }
        tiles16.fill(tileWord, vBase, vBase + drawVerts);
        var prevI0 = 0;
        var vEnd = vBase + drawVerts;
        for (var t = 0; t < drawCount; t += 3) {
          var i0 = prevI0 + readDelta();
          var i1 = i0 + readDelta();
          var i2 = i0 + readDelta();
          prevI0 = i0;
          if (i0 < vBase || i0 >= vEnd || i1 < vBase || i1 >= vEnd
              || i2 < vBase || i2 >= vEnd) {
            fail('GEO5 varint index out of its draw range');
          }
          index[pos++] = i0;
          index[pos++] = i1;
          index[pos++] = i2;
        }
        vBase = vEnd;
      }
    }
    if (pos !== indices || vBase !== verts) {
      fail('GEO5 draw metadata does not cover the payload');
    }
    if (p !== sectionLen) fail('GEO5 varint index stream has trailing bytes');
    return { index: index, tiles: tiles, indexBytes: sectionLen };
  }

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

    var packed = (magic === GEOM_MAGIC_V3 || magic === GEOM_MAGIC_V4
      || magic === GEOM_MAGIC_V5);
    var posBlocks = (magic === GEOM_MAGIC_V4 || magic === GEOM_MAGIC_V5);
    var varintIndices = (magic === GEOM_MAGIC_V5);
    var hasTile = packed || magic === GEOM_MAGIC_V2;
    if (!packed && magic !== GEOM_MAGIC_V2 && magic !== GEOM_MAGIC_V1) {
      fail('unknown level geometry magic 0x' + magic.toString(16));
    }
    var headerLen = packed ? 20 : 16;
    var flags = packed ? dv.getUint32(16, true) : 0;
    // Strict per-generation flag sets: a flag this generation does
    // not define means the layout below would be misread.
    if (magic === GEOM_MAGIC_V3
        && (flags & ~GEOM_FLAG_U16_LOCAL_INDICES) !== 0) {
      fail('GEO3 payload with flags it does not define: ' + flags);
    }
    if (magic === GEOM_MAGIC_V4
        && (flags & ~(GEOM_FLAG_U16_LOCAL_INDICES
                      | GEOM_FLAG_POS_U16_BLOCKS)) !== 0) {
      fail('GEO4 payload with flags it does not define: ' + flags);
    }
    if (posBlocks && (flags & GEOM_FLAG_POS_U16_BLOCKS) === 0) {
      fail('GEO4/GEO5 payload without the position-block flag');
    }
    if (varintIndices
        && flags !== (GEOM_FLAG_POS_U16_BLOCKS
                      | GEOM_FLAG_VARINT_INDICES)) {
      fail('GEO5 payload with unexpected flags: ' + flags);
    }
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
        packed: false, posPacked: false, hasTile: hasTile, verts: verts,
        indices: indices, groupsMeta: groupsMeta, positions: positions,
        normals: normals, normalsNormalised: false, uvs: uvs, uvScale: 1,
        tiles: tiles, index: index,
      };
    }

    // GEO3/GEO4 sections: positions (float32 or block-quantised),
    // uv int16x2, normal int8x3, aTile uint8x2, pad, index.
    // GEO5: positions (block-quantised), uv, normal, pad, varint
    // index section; aTile is rebuilt from groupsMeta.
    var posInfo = null;
    var positionsPacked;
    if (posBlocks) {
      posInfo = decodePosBlocks(buf, off, verts, 'level geometry');
      positionsPacked = posInfo.positions;
      off = posInfo.endOff;
    } else {
      if (off + verts * 12 > buf.byteLength) fail('packed level geometry payload is truncated');
      positionsPacked = new Float32Array(buf, off, verts * 3);
      off += verts * 12;
    }
    var uvOff = off; off += verts * 4;
    var normOff = off; off += verts * 3;
    var tileOff = off; off += varintIndices ? 0 : verts * 2;
    off += (4 - (off & 3)) & 3; // zero padding to a 4-byte boundary
    if (off > buf.byteLength) fail('packed level geometry payload is truncated');
    uvs = new Int16Array(buf, uvOff, verts * 2);
    normals = new Int8Array(buf, normOff, verts * 3);
    if (varintIndices) {
      var decoded5 = decodeGeomVarintIndices(
        buf, off, groupsMeta, verts, indices);
      return {
        packed: true, posPacked: true,
        posRawBlocks: posInfo ? posInfo.rawBlocks : 0,
        posMaxStep: posInfo ? posInfo.maxStep : 0,
        indexPacked: true, indexBytes: decoded5.indexBytes,
        tileFromMeta: true,
        hasTile: true, verts: verts, indices: indices,
        groupsMeta: groupsMeta, positions: positionsPacked,
        normals: normals, normalsNormalised: true, uvs: uvs,
        uvScale: GEOM_UV_SCALE, tiles: decoded5.tiles,
        index: decoded5.index,
      };
    }
    var u16Local = (flags & GEOM_FLAG_U16_LOCAL_INDICES) !== 0;
    var expectedPacked = off + indices * (u16Local ? 2 : 4);
    if (buf.byteLength < expectedPacked) fail('packed level geometry payload is truncated');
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
      packed: true, posPacked: posBlocks,
      posRawBlocks: posInfo ? posInfo.rawBlocks : 0,
      posMaxStep: posInfo ? posInfo.maxStep : 0,
      indexPacked: false, indexBytes: indices * (u16Local ? 2 : 4),
      tileFromMeta: false,
      hasTile: true, verts: verts, indices: indices,
      groupsMeta: groupsMeta, positions: positionsPacked,
      normals: normals, normalsNormalised: true, uvs: uvs,
      uvScale: GEOM_UV_SCALE, tiles: tiles, index: index,
    };
  }

  // Decode a Paket-P CFR4 index section: uint32 byte length, then
  // per category zigzag-LEB128 deltas (d0 = i0 - prev_i0,
  // d1 = i1 - i0, d2 = i2 - i0; predictor resets per category).
  // Every varint is length-capped, every decoded index must be in
  // [0, verts), and the stream must end exactly at the declared
  // section length -- a corrupt payload throws instead of handing
  // out-of-range indices to the renderer/picking.  Returns
  // { indices, endOff } with endOff past the 2-byte padding.
  function decodeVarintIndices(buf, off, faces, catCounts, verts) {
    if (off + 4 > buf.byteLength) fail('CFORM varint index section is truncated');
    var dv = new DataView(buf);
    var sectionLen = dv.getUint32(off, true);
    // 1..5 bytes per index (encoder emits at most 4 under the
    // backend vertex cap; 5 keeps a future cap raise decodable).
    if (sectionLen < faces * 3 || sectionLen > faces * 15) {
      fail('CFORM varint index section length is implausible: ' + sectionLen);
    }
    var start = off + 4;
    var end = start + sectionLen;
    if (end > buf.byteLength) fail('CFORM varint index section overruns the payload');
    var bytes = new Uint8Array(buf, start, sectionLen);
    var indices = new Uint32Array(faces * 3);
    var p = 0;
    var pos = 0;
    function readDelta() {
      var z = 0, mult = 1, b, n = 0;
      do {
        if (p >= sectionLen || ++n > 5) fail('CFORM varint index stream is corrupt');
        b = bytes[p++];
        z += (b & 127) * mult;
        mult *= 128;
      } while (b & 128);
      // Arithmetic zigzag (bitwise would overflow past 2^31).
      return (z % 2 === 1) ? -((z + 1) / 2) : z / 2;
    }
    for (var c = 0; c < catCounts.length; c++) {
      var prevI0 = 0;
      for (var t = 0; t < catCounts[c]; t++) {
        var i0 = prevI0 + readDelta();
        var i1 = i0 + readDelta();
        var i2 = i0 + readDelta();
        prevI0 = i0;
        if (i0 < 0 || i0 >= verts || i1 < 0 || i1 >= verts
            || i2 < 0 || i2 >= verts) {
          fail('CFORM varint index out of range');
        }
        indices[pos++] = i0;
        indices[pos++] = i1;
        indices[pos++] = i2;
      }
    }
    if (p !== sectionLen) fail('CFORM varint index stream has trailing bytes');
    return {
      indices: indices, indexBytes: sectionLen,
      endOff: end + (sectionLen & 1),
    };
  }

  function decodeCform(buf) {
    if (!buf || buf.byteLength <= 60) fail('CFORM response is empty or truncated');
    var dv = new DataView(buf);
    var magic = dv.getUint32(0, true);
    if (magic !== CFORM_MAGIC_V1 && magic !== CFORM_MAGIC_V2
        && magic !== CFORM_MAGIC_V3 && magic !== CFORM_MAGIC_V4) {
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
    var packed = (magic === CFORM_MAGIC_V2 || magic === CFORM_MAGIC_V3
      || magic === CFORM_MAGIC_V4);
    var posBlocks = (magic === CFORM_MAGIC_V3 || magic === CFORM_MAGIC_V4);
    var varintIndices = (magic === CFORM_MAGIC_V4);
    var posInfo = null;
    var positions;
    var colorsOff;
    if (posBlocks) {
      posInfo = decodePosBlocks(buf, 60, verts, 'CFORM');
      positions = posInfo.positions;
      colorsOff = posInfo.endOff;
    } else {
      positions = null; // view created after the length check below
      colorsOff = 60 + verts * 12;
    }
    var indicesOff;
    if (packed) {
      indicesOff = colorsOff + verts * 3;
      indicesOff += (4 - (indicesOff & 3)) & 3;
    } else {
      indicesOff = colorsOff + verts * 12;
    }
    var indices, matsOff, indexBytes = faces * 12;
    if (varintIndices) {
      var decoded = decodeVarintIndices(buf, indicesOff, faces,
                                        catCounts, verts);
      indices = decoded.indices;
      indexBytes = decoded.indexBytes;
      matsOff = decoded.endOff;
    } else {
      matsOff = indicesOff + faces * 12;
    }
    var expected = matsOff + faces * 2 + faces * 2;
    if (buf.byteLength < expected) fail('CFORM payload is truncated');
    if (!posBlocks) positions = new Float32Array(buf, 60, verts * 3);
    var colors = packed
      ? new Uint8Array(buf, colorsOff, verts * 3)
      : new Float32Array(buf, colorsOff, verts * 3);
    if (!varintIndices) indices = new Uint32Array(buf, indicesOff, faces * 3);
    return {
      packed: packed, posPacked: posBlocks,
      posRawBlocks: posInfo ? posInfo.rawBlocks : 0,
      posMaxStep: posInfo ? posInfo.maxStep : 0,
      indexPacked: varintIndices, indexBytes: indexBytes,
      verts: verts, faces: faces, bbox: bbox,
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
    POS_BLOCK_VERTS: POS_BLOCK_VERTS,
  };
  global.StudioPayload = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : globalThis);

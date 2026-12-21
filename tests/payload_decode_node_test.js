/* Node tests for frontend/payload_decode.js (Paket F + O + P + Q).
 * Payloads are encoded by the real Python backend encoders and
 * handed over as files by tests/test_paket_f_payload.py (GEO3/CFR2
 * + legacy), tests/test_paket_o_positions.py (also GEO4/CFR3),
 * tests/test_paket_p_cform_varint_coldstart.py (CFR4) or
 * tests/test_paket_q_geom_batch_checkpoint.py (GEO5):
 *   node tests/payload_decode_node_test.js <dir>
 * <dir> contains geom3.bin, geom2.bin, cfr2.bin, cfrm.bin and
 * expected.json with the source values; geom4.bin/cfr3.bin plus
 * expected.positions_o, cfr4.bin plus expected.cform_p and
 * geom5.bin plus expected.geom_q are checked when present.
 * Exits non-zero on failure. */
"use strict";
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const { decodeGeom, decodeCform } = require("../frontend/payload_decode.js");

const dir = process.argv[2];
const expected = JSON.parse(fs.readFileSync(path.join(dir, "expected.json"), "utf8"));
function buf(name) {
  const b = fs.readFileSync(path.join(dir, name));
  return b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength);
}
function close(actual, want, tol, label) {
  assert.ok(Math.abs(actual - want) <= tol,
    `${label}: ${actual} vs ${want} (tol ${tol})`);
}

// --- GEO3 packed roundtrip ---
const g3 = decodeGeom(buf("geom3.bin"));
assert.strictEqual(g3.packed, true);
assert.strictEqual(g3.verts, expected.geom.verts);
assert.strictEqual(g3.indices, expected.geom.indices);
assert.deepStrictEqual(Array.from(g3.index), expected.geom.index);
assert.strictEqual(g3.groupsMeta.length, expected.geom.groups);
for (let i = 0; i < expected.geom.positions.length; i++) {
  assert.strictEqual(g3.positions[i], Math.fround(expected.geom.positions[i]));
}
for (let i = 0; i < expected.geom.normals.length; i++) {
  close(g3.normals[i] / 127, expected.geom.normals[i], 1 / 254 + 1e-9, "normal");
}
for (let i = 0; i < expected.geom.uvs.length; i++) {
  close(g3.uvs[i] / g3.uvScale, expected.geom.uvs[i], 1 / 1024 + 1e-9, "uv");
}
assert.deepStrictEqual(Array.from(g3.tiles), expected.geom.tiles);
console.log("ok - GEO3 packed roundtrip");

// --- GEO2 legacy roundtrip (old backend / old .dll) ---
const g2 = decodeGeom(buf("geom2.bin"));
assert.strictEqual(g2.packed, false);
assert.strictEqual(g2.hasTile, true);
assert.deepStrictEqual(Array.from(g2.index), expected.geom.index);
for (let i = 0; i < expected.geom.uvs.length; i++) {
  assert.strictEqual(g2.uvs[i], Math.fround(expected.geom.uvs[i]));
}
assert.deepStrictEqual(Array.from(g2.tiles),
  expected.geom.tiles.map((v) => Math.fround(v)));
console.log("ok - GEO2 legacy roundtrip");

// --- CFR2 packed roundtrip ---
const c2 = decodeCform(buf("cfr2.bin"));
assert.strictEqual(c2.packed, true);
assert.strictEqual(c2.verts, expected.cform.verts);
assert.strictEqual(c2.faces, expected.cform.faces);
assert.deepStrictEqual(c2.catCounts, expected.cform.catCounts);
assert.deepStrictEqual(Array.from(c2.indices), expected.cform.indices);
assert.deepStrictEqual(Array.from(c2.triMats), expected.cform.triMats);
assert.deepStrictEqual(Array.from(c2.triSectors), expected.cform.triSectors);
for (let i = 0; i < expected.cform.colors.length; i++) {
  close(c2.colors[i] / 255, expected.cform.colors[i], 1 / 510 + 1e-9, "color");
}
console.log("ok - CFR2 packed roundtrip");

// --- CFRM legacy roundtrip ---
const c1 = decodeCform(buf("cfrm.bin"));
assert.strictEqual(c1.packed, false);
assert.deepStrictEqual(Array.from(c1.indices), expected.cform.indices);
for (let i = 0; i < expected.cform.colors.length; i++) {
  assert.strictEqual(c1.colors[i], Math.fround(expected.cform.colors[i]));
}
console.log("ok - CFRM legacy roundtrip");

// --- Corrupt payloads must throw, never decode garbage ---
function corrupt(name, mutate, decode) {
  const b = Buffer.from(fs.readFileSync(path.join(dir, name)));
  mutate(b);
  const ab = b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength);
  assert.throws(() => decode(ab), Error, name);
}
corrupt("geom3.bin", (b) => { b.writeUInt32LE(0xdeadbeef, 0); }, decodeGeom);
corrupt("geom3.bin", (b) => { b.writeUInt32LE(99999999, 4); }, decodeGeom);
corrupt("cfr2.bin", (b) => { b.writeUInt32LE(0xdeadbeef, 0); }, decodeCform);
corrupt("cfr2.bin", (b) => { b.writeUInt32LE(12345, 36); }, decodeCform); // cat sum
for (const [name, decode] of [["geom3.bin", decodeGeom], ["geom2.bin", decodeGeom],
                              ["cfr2.bin", decodeCform], ["cfrm.bin", decodeCform]]) {
  const b = fs.readFileSync(path.join(dir, name));
  const truncated = b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength - 3);
  assert.throws(() => decode(truncated), Error, name + " truncated");
  assert.throws(() => decode(new ArrayBuffer(8)), Error, name + " tiny");
}
console.log("ok - corrupt payloads rejected");

// --- GEO4/CFR3 block-quantised positions (Paket O, when present) ---
if (fs.existsSync(path.join(dir, "geom4.bin"))) {
  const src = expected.positions_o; // null marks a NaN coordinate
  const tol = 0.001 + 1e-6; // <= 1 mm per axis + float32 slack
  const g4 = decodeGeom(buf("geom4.bin"));
  assert.strictEqual(g4.packed, true);
  assert.strictEqual(g4.posPacked, true);
  assert.ok(g4.posRawBlocks >= 2, "wide + NaN blocks stored raw");
  assert.ok(g4.posMaxStep <= 0.002, "step cap respected: " + g4.posMaxStep);
  assert.strictEqual(g4.positions.length, src.length);
  for (let i = 0; i < src.length; i++) {
    if (src[i] === null) assert.ok(Number.isNaN(g4.positions[i]), "NaN kept exact");
    else close(g4.positions[i], src[i], tol, "geo4 position");
  }
  console.log("ok - GEO4 block positions roundtrip (err <= 1mm)");
  const c3 = decodeCform(buf("cfr3.bin"));
  assert.strictEqual(c3.packed, true);
  assert.strictEqual(c3.posPacked, true);
  assert.ok(c3.posRawBlocks >= 2, "wide + NaN blocks stored raw");
  assert.ok(c3.posMaxStep <= 0.002, "step cap respected: " + c3.posMaxStep);
  for (let i = 0; i < src.length; i++) {
    if (src[i] === null) assert.ok(Number.isNaN(c3.positions[i]), "NaN kept exact");
    else close(c3.positions[i], src[i], tol, "cfr3 position");
  }
  console.log("ok - CFR3 block positions roundtrip (err <= 1mm)");
  // Corrupt block table: absurd scale must throw, not decode.
  corrupt("geom4.bin", (b) => {
    const jlen = b.readUInt32LE(12);
    b.writeFloatLE(5.0, 20 + jlen + 12); // first block scale x
  }, decodeGeom);
  corrupt("cfr3.bin", (b) => { b.writeFloatLE(5.0, 60 + 12); }, decodeCform);
  // GEO4 without the position-block flag must throw.
  corrupt("geom4.bin", (b) => {
    b.writeUInt32LE(b.readUInt32LE(16) & ~2, 16);
  }, decodeGeom);
  for (const [name, decode] of [["geom4.bin", decodeGeom], ["cfr3.bin", decodeCform]]) {
    const b = fs.readFileSync(path.join(dir, name));
    const truncated = b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength - 3);
    assert.throws(() => decode(truncated), Error, name + " truncated");
  }
  console.log("ok - corrupt GEO4/CFR3 payloads rejected");
}
// --- CFR4 delta/varint indices (Paket P, when present) ---
if (fs.existsSync(path.join(dir, "cfr4.bin"))) {
  const exp = expected.cform_p;
  const c4 = decodeCform(buf("cfr4.bin"));
  assert.strictEqual(c4.packed, true);
  assert.strictEqual(c4.posPacked, true);
  assert.strictEqual(c4.indexPacked, true);
  assert.strictEqual(c4.indexBytes, exp.section_len);
  assert.strictEqual(c4.verts, exp.verts);
  assert.strictEqual(c4.faces, exp.faces);
  assert.deepStrictEqual(c4.catCounts, exp.catCounts);
  // Lossless: indices/materials/sectors exactly as encoded.
  assert.deepStrictEqual(Array.from(c4.indices), exp.indices);
  assert.deepStrictEqual(Array.from(c4.triMats), exp.triMats);
  assert.deepStrictEqual(Array.from(c4.triSectors), exp.triSectors);
  console.log("ok - CFR4 varint indices roundtrip (lossless)");
  const off = exp.varint_off;
  // Absurd section length, trailing byte, out-of-range delta and
  // an overlong (6-byte) varint must all throw, never decode.
  corrupt("cfr4.bin", (b) => { b.writeUInt32LE(99999999, off); }, decodeCform);
  corrupt("cfr4.bin", (b) => { b.writeUInt32LE(1, off); }, decodeCform);
  corrupt("cfr4.bin", (b) => {
    b.writeUInt32LE(exp.section_len + 1, off);
  }, decodeCform);
  corrupt("cfr4.bin", (b) => {
    b.set([0xff, 0xff, 0xff, 0xff, 0x7f], off + 4); // huge i0 delta
  }, decodeCform);
  corrupt("cfr4.bin", (b) => {
    b.set([0x80, 0x80, 0x80, 0x80, 0x80, 0x01], off + 4);
  }, decodeCform);
  const b4 = fs.readFileSync(path.join(dir, "cfr4.bin"));
  const truncated4 = b4.buffer.slice(b4.byteOffset, b4.byteOffset + b4.byteLength - 3);
  assert.throws(() => decodeCform(truncated4), Error, "cfr4 truncated");
  console.log("ok - corrupt CFR4 payloads rejected");
}
// --- GEO5 varint indices + aTile from metadata (Paket Q, when present) ---
if (fs.existsSync(path.join(dir, "geom5.bin"))) {
  const exp = expected.geom_q;
  const g5 = decodeGeom(buf("geom5.bin"));
  assert.strictEqual(g5.packed, true);
  assert.strictEqual(g5.posPacked, true);
  assert.strictEqual(g5.indexPacked, true);
  assert.strictEqual(g5.tileFromMeta, true);
  assert.strictEqual(g5.indexBytes, exp.section_len);
  assert.strictEqual(g5.verts, exp.verts);
  assert.strictEqual(g5.indices, exp.indices);
  // Lossless: indices and the rebuilt aTile exactly as encoded.
  assert.deepStrictEqual(Array.from(g5.index), exp.index);
  assert.deepStrictEqual(Array.from(g5.tiles), exp.tiles);
  console.log("ok - GEO5 varint indices + aTile-from-meta roundtrip (lossless)");
  const off = exp.varint_off;
  // Absurd section length, trailing byte, out-of-draw-range delta,
  // an overlong (6-byte) varint, wrong flags and a renamed
  // tile_idx (same-length JSON edit) must all throw, never decode.
  corrupt("geom5.bin", (b) => { b.writeUInt32LE(99999999, off); }, decodeGeom);
  corrupt("geom5.bin", (b) => { b.writeUInt32LE(1, off); }, decodeGeom);
  corrupt("geom5.bin", (b) => {
    b.writeUInt32LE(exp.section_len + 1, off);
  }, decodeGeom);
  corrupt("geom5.bin", (b) => {
    b.set([0xff, 0xff, 0xff, 0xff, 0x7f], off + 4); // huge i0 delta
  }, decodeGeom);
  corrupt("geom5.bin", (b) => {
    b.set([0x80, 0x80, 0x80, 0x80, 0x80, 0x01], off + 4);
  }, decodeGeom);
  corrupt("geom5.bin", (b) => { b.writeUInt32LE(2, 16); }, decodeGeom);
  corrupt("geom5.bin", (b) => { b.writeUInt32LE(7, 16); }, decodeGeom);
  corrupt("geom5.bin", (b) => {
    const at = b.indexOf("tile_idx");
    assert.ok(at > 0);
    b.write("tile_idy", at, "ascii");
  }, decodeGeom);
  const b5 = fs.readFileSync(path.join(dir, "geom5.bin"));
  const truncated5 = b5.buffer.slice(b5.byteOffset, b5.byteOffset + b5.byteLength - 3);
  assert.throws(() => decodeGeom(truncated5), Error, "geom5 truncated");
  console.log("ok - corrupt GEO5 payloads rejected");
}
console.log("payload_decode_node_test: all checks passed");

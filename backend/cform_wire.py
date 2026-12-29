"""Wire-format constants, payload limits and the native draw spec.

Shared by the cform packer/encoder/loader and by level_geometry /
extract_level_geom_draws.  The generation magics below are the
little-endian FourCCs the frontend decodes; the optional bits select
which packed sections are present.  MAX_CFORM_* bound untrusted
level.cform input (the native C helper handles its own NULL/NaN
cases; Python-side guards prevent absurd allocations).  Vanilla
Anomaly 1.5.3 large outdoor levels (jupiter, k00_marsh, zaton)
exceed the old 4M/8M caps (~5M verts / ~8.8M faces); the bounds stay
well above real maps but below runaway allocation.
"""
from __future__ import annotations

import ctypes

MAX_CFORM_FILE_BYTES = 768 * 1024 * 1024
MAX_CFORM_VERTICES = 12_000_000
MAX_CFORM_FACES = 24_000_000

# Geo/geocache payload magics (little-endian FourCCs).  GEO2/CFRM are
# the legacy all-float layouts; GEO3/CFR2 are the packed Paket-F
# layouts, GEO4/CFR3 add Paket-O block-quantised positions, CFR4 adds
# Paket-P delta/varint indices and GEO5 (Paket Q) drops the per-vertex
# aTile section (rebuilt from groupsMeta) and delta/varint-codes the
# geometry indices per draw; all are documented in docs/AUDIT.md and
# frontend/payload_decode.js.
GEOM_MAGIC_V2 = 0x324F4547  # "GEO2"
GEOM_MAGIC_V3 = 0x334F4547  # "GEO3"
GEOM_MAGIC_V4 = 0x344F4547  # "GEO4"
GEOM_MAGIC_V5 = 0x354F4547  # "GEO5"
GEOM_FLAG_U16_LOCAL_INDICES = 1
GEOM_FLAG_POS_U16_BLOCKS = 2
GEOM_FLAG_VARINT_INDICES = 4
CFORM_MAGIC_V1 = 0x4D524643  # "CFRM"
CFORM_MAGIC_V2 = 0x32524643  # "CFR2"
CFORM_MAGIC_V3 = 0x33524643  # "CFR3"
CFORM_MAGIC_V4 = 0x34524643  # "CFR4"

# GEO3 UVs are int16 at this scale: source UVs are SHORT2/1024 (trees
# /2048) in [-32, 33], so scale 512 covers [-64, 64] with a worst-case
# decode error of 1/1024 (0.125 px in a 128px atlas tile).
GEOM_UV_SCALE = 512.0

# Paket O positions: uint16 per 64-vertex block against the block
# origin/scale (24-byte parameter table entry per block).  A block
# whose quantisation step would exceed POS_MAX_STEP_M, or that
# contains a non-finite coordinate, is stored raw float32, so the
# decode error is <= POS_MAX_STEP_M / 2 = 1 mm per axis for every
# vertex (measured on all five New-Levels levels; a whole-level
# uint16 grid would step ~1.8 cm instead).  Picking, terrain snap
# and placement read the dequantised float32 positions, so their
# surfaces move by at most that 1 mm.
POS_BLOCK_VERTS = 64
POS_MAX_STEP_M = 0.002


class _GeomDrawSpec(ctypes.Structure):
    """Draw spec shared with level_geometry / extract_level_geom_draws.

    Defined unconditionally at module level: previously it only
    existed when the native lib loaded, so level_geometry died with
    a swallowed NameError whenever the lib was present but this
    module's load path differed.
    """

    _fields_ = [
        ("vb_id", ctypes.c_uint32),
        ("vb_off", ctypes.c_uint32),
        ("vb_cnt", ctypes.c_uint32),
        ("ib_id", ctypes.c_uint32),
        ("ib_off", ctypes.c_uint32),
        ("ib_cnt", ctypes.c_uint32),
        ("tile_idx", ctypes.c_uint32),
        ("has_xform", ctypes.c_uint32),
        ("xform", ctypes.c_float * 16),
    ]
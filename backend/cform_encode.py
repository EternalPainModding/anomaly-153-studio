"""CFORM payload serialisation (Paket F + O + P, legacy fallbacks).

Builds the CFR4 (all packers), CFR3 (no varint packer or indices
rejected), CFR2 (Paket-F packers only) and CFRM (legacy all-float)
layouts documented in docs/AUDIT.md and frontend/payload_decode.js.
The packers live in :mod:`cform_packers`; this module owns header
assembly, padding and the capacity fallbacks.
"""
from __future__ import annotations

import logging
import struct

from cform_packers import (
    _count_backed,
    pack_floats,
    pack_indices_varint,
    pack_positions_blocks,
)
from cform_wire import (
    CFORM_MAGIC_V1,
    CFORM_MAGIC_V2,
    CFORM_MAGIC_V3,
    CFORM_MAGIC_V4,
)

logger = logging.getLogger(__name__)


def encode_cform_payload(vertcount, facecount, bbox, cat_counts,
                         verts, colors, indices, tri_mats, tri_sectors, *,
                         fast_cform_lib=None,
                         packers_available=None,
                         pos_packer_available=None,
                         varint_packer_available=None):
    """Serialise a CFORM payload (Paket F + O + P).

    CFR4 (current, all packer generations available): 60-byte
    header (magic, verts, faces, bbox 6f, category counts 6I),
    position parameter table + block data (Paket O: uint16x3 per
    64-vertex block, raw float32 blocks where the step would exceed
    2 mm; decode error <= 1 mm per axis), colours uint8x3
    (normalised; measured Promzone range 0.10-0.94, decode error
    <= 1/510), zero padding to a 4-byte boundary, uint32 varint
    section length, delta/varint indices (Paket P: per-triangle
    zigzag LEB128 deltas, predictor reset per category; lossless,
    Promzone 44.8 -> ~13.5 MB, payload 80.9 -> ~49.7 MB), zero
    padding to a 2-byte boundary, tri materials uint16, tri
    sectors uint16.

    CFR3 (no varint packer, or it rejected the indices): as CFR4
    but indices uint32x3 with no length prefix/padding.
    CFR2 (Paket-F packers only): positions float32x3, rest as CFR3.
    CFRM (legacy fallback): same header, colours float32x3, no
    padding.  The frontend decodes all four by magic."""
    # Paket U: counts must be backed by the buffers (see
    # _count_backed); otherwise even the legacy fallback would emit
    # a header promising more data than the payload holds.
    for label, array, needed in (
            ("verts", verts, vertcount * 3),
            ("colors", colors, vertcount * 3),
            ("indices", indices, facecount * 3),
            ("tri_mats", tri_mats, facecount),
            ("tri_sectors", tri_sectors, facecount)):
        if vertcount < 0 or facecount < 0 or not _count_backed(array, needed):
            raise ValueError(
                f"encode_cform_payload: {label} buffer does not back "
                f"vertcount={vertcount} facecount={facecount}")
    packed_colors = pack_floats(
        "u8", colors, vertcount * 3, 255.0,
        fast_cform_lib=fast_cform_lib,
        packers_available=packers_available)
    if packed_colors is None:
        # Legacy layout (also when packing failed despite the
        # symbols being present).
        header = struct.pack(
            "<IIIffffffIIIIII", CFORM_MAGIC_V1,
            vertcount, facecount, *bbox, *cat_counts,
        )
        return (
            header
            + bytes(verts)[: vertcount * 12]
            + bytes(colors)[: vertcount * 12]
            + bytes(indices)[: facecount * 12]
            + bytes(tri_mats)[: facecount * 2]
            + bytes(tri_sectors)[: facecount * 2]
        )
    color_bytes, clamped = packed_colors
    if clamped:
        logger.warning(
            "CFORM colours clamped for %d of %d values (outside 0..1)",
            clamped, vertcount * 3,
        )
    packed_pos = pack_positions_blocks(
        verts, vertcount,
        fast_cform_lib=fast_cform_lib,
        pos_packer_available=pos_packer_available)
    if packed_pos is not None:
        magic = CFORM_MAGIC_V3
        pos_section = packed_pos[0] + packed_pos[1]
    else:
        magic = CFORM_MAGIC_V2
        pos_section = bytes(verts)[: vertcount * 12]
    pad = (4 - ((60 + len(pos_section) + vertcount * 3) & 3)) & 3
    # CFR4 only on top of CFR3 positions: a library generation with
    # the varint packer but without the position packer does not
    # exist (symbols were added F -> O -> P), and keeping one index
    # layout per magic keeps the decoder's generation table simple.
    varint_bytes = None
    if packed_pos is not None:
        varint_bytes = pack_indices_varint(
            indices, facecount, cat_counts, vertcount,
            fast_cform_lib=fast_cform_lib,
            varint_packer_available=varint_packer_available)
        if varint_bytes is None and varint_packer_available:
            logger.warning(
                "CFORM index varint packing rejected (faces=%d "
                "verts=%d cats=%r); serving CFR3 raw indices",
                facecount, vertcount, list(cat_counts),
            )
    if varint_bytes is not None:
        magic = CFORM_MAGIC_V4
        index_section = (
            struct.pack("<I", len(varint_bytes))
            + varint_bytes
            + b"\x00" * (len(varint_bytes) & 1)
        )
    else:
        index_section = bytes(indices)[: facecount * 12]
    header = struct.pack(
        "<IIIffffffIIIIII", magic,
        vertcount, facecount, *bbox, *cat_counts,
    )
    return (
        header
        + pos_section
        + color_bytes
        + b"\x00" * pad
        + index_section
        + bytes(tri_mats)[: facecount * 2]
        + bytes(tri_sectors)[: facecount * 2]
    )
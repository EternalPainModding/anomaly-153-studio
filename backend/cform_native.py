"""Native fast_cform library loading and optional packer capabilities.

Loads libfast_cform.so / fast_cform.dll, configures the ctypes
signatures and reports which optional Paket packer generations the
loaded library implements.  Missing or older libraries are non-fatal:
the payload builders fall back to the legacy GEO2/CFRM (or
GEO3/CFR2) layouts, and the frontend decodes all generations.
"""
from __future__ import annotations

import ctypes
import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cform_wire import _GeomDrawSpec  # noqa: E402
from studio_context import ROOT  # noqa: E402

logger = logging.getLogger(__name__)

FAST_CFORM_LIB = None
_CFORM_NAME = "fast_cform.dll" if os.name == "nt" else "libfast_cform.so"
FAST_CFORM_SO = (
    (ROOT / "backend" / _CFORM_NAME)
    if (ROOT / "backend" / _CFORM_NAME).is_file()
    else (Path(__file__).resolve().parent / _CFORM_NAME)
)
if FAST_CFORM_SO.is_file():
    try:
        FAST_CFORM_LIB = ctypes.CDLL(str(FAST_CFORM_SO))
        FAST_CFORM_LIB.build_cform_multilayer.argtypes = [
            ctypes.POINTER(ctypes.c_float),
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint8),
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint8),
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_float, ctypes.c_float, ctypes.c_float,
            ctypes.c_float, ctypes.c_float, ctypes.c_float,
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.POINTER(ctypes.c_uint16),
            ctypes.POINTER(ctypes.c_uint16),
            ctypes.POINTER(ctypes.c_uint32),
        ]
        FAST_CFORM_LIB.build_cform_multilayer.restype = ctypes.c_uint32
        FAST_CFORM_LIB.find_nearest_ai_node.argtypes = [
            ctypes.c_char_p,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_float),
        ]
        FAST_CFORM_LIB.find_nearest_ai_node.restype = ctypes.c_uint32

        FAST_CFORM_LIB.extract_level_geom_draws.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.c_void_p,
            ctypes.POINTER(_GeomDrawSpec),
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.POINTER(ctypes.c_uint32),
        ]
        FAST_CFORM_LIB.extract_level_geom_draws.restype = ctypes.c_uint32
    except Exception:
        logger.warning("Could not load %s", _CFORM_NAME, exc_info=True)
        FAST_CFORM_LIB = None

# Paket F payload packing: optional new symbols in fast_cform.  An
# older .dll/.so without them still loads and serves the legacy
# GEO2/CFRM payloads; the frontend decodes both generations, so the
# wire format can evolve without breaking existing installs.
PACKERS_AVAILABLE = False
if FAST_CFORM_LIB is not None:
    try:
        for _name, _out in (
            ("pack_f32_s8", ctypes.c_int8),
            ("pack_f32_u8", ctypes.c_uint8),
            ("pack_f32_s16", ctypes.c_int16),
        ):
            _fn = getattr(FAST_CFORM_LIB, _name)
            _fn.argtypes = [
                ctypes.POINTER(ctypes.c_float),
                ctypes.c_uint32,
                ctypes.c_float,
                ctypes.POINTER(_out),
            ]
            _fn.restype = ctypes.c_uint32
        FAST_CFORM_LIB.pack_indices_local_u16.argtypes = [
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint16),
        ]
        FAST_CFORM_LIB.pack_indices_local_u16.restype = ctypes.c_uint32
        PACKERS_AVAILABLE = True
    except AttributeError:
        logger.info(
            "%s has no Paket-F packers; serving legacy GEO2/CFRM payloads",
            _CFORM_NAME,
        )

# Paket O position block packer: a separate optional symbol, so a
# library with the Paket-F packers but without this one still serves
# GEO3/CFR2 (positions float32) instead of dropping to GEO2/CFRM.
POS_PACKER_AVAILABLE = False
if FAST_CFORM_LIB is not None:
    try:
        FAST_CFORM_LIB.pack_positions_u16_blocks.argtypes = [
            ctypes.POINTER(ctypes.c_float),
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_float,
            ctypes.POINTER(ctypes.c_float),
            ctypes.POINTER(ctypes.c_uint8),
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.POINTER(ctypes.c_uint32),
        ]
        FAST_CFORM_LIB.pack_positions_u16_blocks.restype = ctypes.c_uint32
        POS_PACKER_AVAILABLE = True
    except AttributeError:
        logger.info(
            "%s has no Paket-O position packer; serving GEO3/CFR2 "
            "payloads with float32 positions",
            _CFORM_NAME,
        )

# Paket P index varint packer: again a separate optional symbol, so
# a library with the Paket-F/O packers but without this one still
# serves CFR3 (raw uint32 indices) / GEO4 (local uint16 indices)
# instead of dropping a generation.  Paket Q reuses the same symbol
# for GEO5 geometry indices (categories = draws), so no new native
# symbol -- and no new Windows-DLL requirement -- is added.
VARINT_PACKER_AVAILABLE = False
if FAST_CFORM_LIB is not None:
    try:
        FAST_CFORM_LIB.pack_indices_delta_varint.argtypes = [
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint8),
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint32),
        ]
        FAST_CFORM_LIB.pack_indices_delta_varint.restype = ctypes.c_uint32
        VARINT_PACKER_AVAILABLE = True
    except AttributeError:
        logger.info(
            "%s has no Paket-P index varint packer; serving CFR3/GEO4 "
            "payloads with raw/local indices",
            _CFORM_NAME,
        )
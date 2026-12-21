#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <math.h>

typedef struct {
    uint32_t i0, i1, i2, flags;
} xrTri;

/* NULL/NaN hardening (Phase 1.6): every exported entry point validates
 * its pointers and sanitises non-finite floats instead of relying on
 * the Python caller. (uint32_t)(NaN) is undefined behaviour, calloc(0)
 * may return NULL, and NaN vertex data must not poison whole buffers. */
static inline float finite_or(float v, float fallback) {
    return isfinite(v) ? v : fallback;
}

/*
 * Fast on-the-fly pixel sampler from DDS / Pillow RGBA buffer
 * Supports raw RGBA bytes (fourcc == 0, hdr 0 or 128) as well as DXT1/DXT3/DXT5 blocks.
 */
static inline void sample_dds_pixel(
    const uint8_t* dds_data, uint32_t dds_len, uint32_t w, uint32_t h, uint32_t fourcc,
    float u, float v, float* r_out, float* g_out, float* b_out
) {
    if (!r_out || !g_out || !b_out) return;
    *r_out = 0.35f; *g_out = 0.44f; *b_out = 0.28f;
    if (!dds_data || dds_len == 0 || w == 0 || h == 0) return;
    u = finite_or(u, 0.0f);
    v = finite_or(v, 0.0f);
    if (u < 0.0f) u = 0.0f; else if (u > 1.0f) u = 1.0f;
    if (v < 0.0f) v = 0.0f; else if (v > 1.0f) v = 1.0f;
    uint32_t ix = (uint32_t)(u * (float)(w - 1));
    uint32_t iy = (uint32_t)(v * (float)(h - 1));

    if (fourcc == 0) {
        size_t hdr = (dds_len >= 128 + (size_t)w * h * 4) ? 128 : 0;
        size_t off = hdr + ((size_t)iy * w + ix) * 4;
        if (off + 4 <= dds_len) {
            *r_out = dds_data[off + 0] / 255.0f;
            *g_out = dds_data[off + 1] / 255.0f;
            *b_out = dds_data[off + 2] / 255.0f;
            return;
        }
    } else {
        uint32_t bx = ix >> 2;
        uint32_t by = iy >> 2;
        uint32_t bw = (w + 3) >> 2;
        uint32_t block_size = (fourcc == 0x31545844U) ? 8 : 16;
        uint32_t color_off = (fourcc == 0x31545844U) ? 0 : 8;
        size_t off = 128 + ((size_t)by * bw + bx) * block_size + color_off;
        if (off + 8 <= dds_len) {
            uint16_t c0, c1;
            uint32_t bits;
            memcpy(&c0, dds_data + off, sizeof(c0));
            memcpy(&c1, dds_data + off + 2, sizeof(c1));
            memcpy(&bits, dds_data + off + 4, sizeof(bits));
            uint32_t px_idx = ((iy & 3) * 4 + (ix & 3)) * 2;
            uint32_t code = (bits >> px_idx) & 3;

            float r0 = ((c0 >> 11) & 31) / 31.0f;
            float g0 = ((c0 >> 5) & 63) / 63.0f;
            float b0 = (c0 & 31) / 31.0f;
            float r1 = ((c1 >> 11) & 31) / 31.0f;
            float g1 = ((c1 >> 5) & 63) / 63.0f;
            float b1 = (c1 & 31) / 31.0f;

            if (code == 0) { *r_out = r0; *g_out = g0; *b_out = b0; return; }
            if (code == 1) { *r_out = r1; *g_out = g1; *b_out = b1; return; }
            if (code == 2) { *r_out = (2.0f*r0 + r1)/3.0f; *g_out = (2.0f*g0 + g1)/3.0f; *b_out = (2.0f*b0 + b1)/3.0f; return; }
            *r_out = (r0 + 2.0f*r1)/3.0f; *g_out = (g0 + 2.0f*g1)/3.0f; *b_out = (b0 + 2.0f*b1)/3.0f;
            return;
        }
    }
}

static inline uint8_t classify_material(uint32_t mat_id) {
    switch (mat_id) {
        case 39:
            return 3; /* Trees (trunks & branches) */
        case 37:
        case 95:
            return 4; /* Bush collision cones */
        case 11:
        case 96:
            return 2; /* Water */
        case 0:
        case 80:
        case 82:
        case 88:
        case 97:
        case 98:
        case 99:
            return 5; /* Fake walls / borders / invisible blockers */
        case 4:  /* asphalt */
        case 7:  /* earth */
        case 8:  /* gravel */
        case 10: /* dirt */
        case 15: /* grass */
        case 16: /* sand */
        case 93: /* earth_death */
        case 94: /* earth_slide */
            return 0; /* Terrain & Roads */
        default:
            if (mat_id == 1 || mat_id == 58 || mat_id == 63 || mat_id == 64 ||
                mat_id == 84 || mat_id == 85 || mat_id == 90 || mat_id == 91 || mat_id == 92) {
                return 5;
            }
            return 1; /* Buildings, Walls, Roofs & Props */
    }
}

static inline void get_material_rgb(
    uint32_t mat_id, float vx, float vy, float vz, float slope,
    const uint8_t* sat_dds, uint32_t sat_len, uint32_t sat_w, uint32_t sat_h, uint32_t sat_fourcc,
    float min_x, float max_x, float min_z, float max_z, float t_height,
    float* r_out, float* g_out, float* b_out
) {
    if (!r_out || !g_out || !b_out) return;
    float detail = 1.0f;
    float biome = 0.5f;
    slope = finite_or(slope, 1.0f);
    t_height = finite_or(t_height, 0.0f);
    vx = finite_or(vx, min_x);
    vz = finite_or(vz, min_z);

    if ((mat_id == 7 || mat_id == 8 || mat_id == 10 || mat_id == 15 || mat_id == 16 || mat_id == 4 || mat_id == 93 || mat_id == 94) &&
        sat_dds != NULL && sat_w > 0 && sat_h > 0) {
        float span_x = max_x - min_x;
        float span_z = max_z - min_z;
        float u = (isfinite(span_x) && span_x > 0.0f) ? (vx - min_x) / span_x : 0.0f;
        float v = (isfinite(span_z) && span_z > 0.0f) ? (max_z - vz) / span_z : 0.0f;
        float sr, sg, sb;
        sample_dds_pixel(sat_dds, sat_len, sat_w, sat_h, sat_fourcc, u, v, &sr, &sg, &sb);

        /* sat_dds is already pre-composited from terrain_*.dds (Hemi/AO) + terrain_*_mask.dds (4-channel splat).
           Only apply smooth, gentle topographic modulation (no harsh brown step on slopes!) */
        if (mat_id == 4) {
            /* Asphalt roads: distinct road surface */
            float lum = 0.299f * sr + 0.587f * sg + 0.114f * sb;
            sr = 0.22f + lum * 0.32f;
            sg = 0.23f + lum * 0.33f;
            sb = 0.25f + lum * 0.35f;
        } else if (mat_id == 8) {
            /* Railway gravel / ballast embankment */
            float lum = 0.299f * sr + 0.587f * sg + 0.114f * sb;
            sr = 0.34f + lum * 0.35f;
            sg = 0.32f + lum * 0.33f;
            sb = 0.28f + lum * 0.30f;
        } else {
            /* Preserve authentic X-Ray shaders.xr splat color from sat_dds with only subtle cliff rock blend */
            float cliff_rock = (slope < 0.48f) ? ((0.48f - slope) * 0.65f) : 0.0f;
            if (cliff_rock > 0.28f) cliff_rock = 0.28f;
            sr = sr * (1.0f - cliff_rock) + 0.44f * cliff_rock;
            sg = sg * (1.0f - cliff_rock) + 0.41f * cliff_rock;
            sb = sb * (1.0f - cliff_rock) + 0.36f * cliff_rock;
        }

        if (sr < 0.06f) sr = 0.06f; else if (sr > 1.0f) sr = 1.0f;
        if (sg < 0.08f) sg = 0.08f; else if (sg > 1.0f) sg = 1.0f;
        if (sb < 0.05f) sb = 0.05f; else if (sb > 1.0f) sb = 1.0f;
        *r_out = sr * detail;
        *g_out = sg * detail;
        *b_out = sb * detail;
        return;
    }

    switch (mat_id) {
        case 4:  *r_out = 0.26f * detail; *g_out = 0.27f * detail; *b_out = 0.29f * detail; break;
        case 7:  *r_out = (0.34f + 0.08f * biome) * detail; *g_out = (0.45f + 0.07f * slope) * detail; *b_out = 0.25f * detail; break;
        case 8:  *r_out = 0.45f * detail; *g_out = 0.43f * detail; *b_out = 0.37f * detail; break;
        case 10:
        case 93:
        case 94: *r_out = 0.46f * detail; *g_out = 0.37f * detail; *b_out = 0.25f * detail; break;
        case 15: *r_out = 0.29f * detail; *g_out = 0.49f * detail; *b_out = 0.23f * detail; break;
        case 16: *r_out = 0.54f * detail; *g_out = 0.47f * detail; *b_out = 0.33f * detail; break;
        case 18: *r_out = 0.94f * detail; *g_out = 0.88f * detail; *b_out = 0.85f * detail; break; /* Bricks (briks_br2) */
        case 2:
        case 19:
        case 76: *r_out = 0.93f * detail; *g_out = 0.90f * detail; *b_out = 0.84f * detail; break; /* Wood walls/planks (wood_walls8) */
        case 3:
        case 53:
        case 12:
        case 78: *r_out = 0.92f * detail; *g_out = 0.91f * detail; *b_out = 0.89f * detail; break; /* Concrete & Stucco (crete_beton_lom) */
        case 49: *r_out = 0.90f * detail; *g_out = 0.91f * detail; *b_out = 0.93f * detail; break; /* Slate Roofs (roof_schiffer_01) */
        case 5:
        case 13:
        case 34:
        case 60:
        case 61:
        case 71:
        case 72: *r_out = 0.90f * detail; *g_out = 0.89f * detail; *b_out = 0.88f * detail; break; /* Metal roofs/plates (mtl_rja_01) */
        case 48: *r_out = 0.88f * detail; *g_out = 0.89f * detail; *b_out = 0.87f * detail; break;
        case 6:
        case 86: *r_out = 0.55f; *g_out = 0.72f; *b_out = 0.78f; break;
        case 11:
        case 96: *r_out = 0.18f; *g_out = 0.44f; *b_out = 0.62f; break;
        case 39:
            /* Trees: forest green canopy & warm bark brown */
            if (slope > 0.35f) {
                *r_out = 0.25f * detail; *g_out = 0.44f * detail; *b_out = 0.22f * detail;
            } else {
                *r_out = 0.38f * detail; *g_out = 0.31f * detail; *b_out = 0.22f * detail;
            }
            break;
        case 37:
        case 95: *r_out = 0.26f * detail; *g_out = 0.46f * detail; *b_out = 0.24f * detail; break;
        case 81: *r_out = 0.49f * detail; *g_out = 0.47f * detail; *b_out = 0.38f * detail; break;
        case 0:
        case 80:
        case 82:
        case 97: *r_out = 0.35f * detail; *g_out = 0.41f * detail; *b_out = 0.45f * detail; break;
        default:
            *r_out = (0.30f + t_height * 0.28f) * detail;
            *g_out = (0.40f + t_height * 0.28f) * detail;
            *b_out = (0.25f + t_height * 0.20f) * detail;
            break;
    }
}

uint32_t build_cform_multilayer(
    const float* verts_in,
    uint32_t vertcount,
    const uint8_t* faces_in,
    uint32_t facecount,
    const uint8_t* sat_dds,
    uint32_t sat_len,
    uint32_t sat_w,
    uint32_t sat_h,
    uint32_t sat_fourcc,
    float min_x, float min_y, float min_z,
    float max_x, float max_y, float max_z,
    float* verts_out,
    float* colors_out,
    uint32_t* tris_out,
    uint16_t* tri_mats_out,
    uint16_t* tri_sectors_out,
    uint32_t* cat_counts_out
) {
    if (!verts_in || !faces_in || !verts_out || !colors_out || !tris_out ||
        !cat_counts_out || vertcount == 0 || facecount == 0) {
        if (cat_counts_out) memset(cat_counts_out, 0, 6 * sizeof(uint32_t));
        return 0;
    }
    const xrTri* tris = (const xrTri*)faces_in;
    float* nx = (float*)calloc(vertcount, sizeof(float));
    float* ny = (float*)calloc(vertcount, sizeof(float));
    float* nz = (float*)calloc(vertcount, sizeof(float));
    uint16_t* v_mat = (uint16_t*)calloc(vertcount, sizeof(uint16_t));
    uint8_t* v_cat = (uint8_t*)malloc(vertcount);
    uint8_t* f_cat = (uint8_t*)malloc(facecount);
    if (!nx || !ny || !nz || !v_mat || !v_cat || !f_cat) {
        free(nx); free(ny); free(nz); free(v_mat); free(v_cat); free(f_cat);
        memset(cat_counts_out, 0, 6 * sizeof(uint32_t));
        return 0;
    }
    memset(v_cat, 255, vertcount);

    uint32_t counts[6] = {0, 0, 0, 0, 0, 0};

    for (uint32_t i = 0; i < facecount; ++i) {
        uint32_t i0 = tris[i].i0;
        uint32_t i1 = tris[i].i1;
        uint32_t i2 = tris[i].i2;
        if (i0 >= vertcount || i1 >= vertcount || i2 >= vertcount) {
            f_cat[i] = 255;
            continue;
        }
        uint32_t mat = tris[i].flags & 0x3FFFU;

        float x0 = verts_in[i0 * 3 + 0], y0 = verts_in[i0 * 3 + 1], z0 = verts_in[i0 * 3 + 2];
        float x1 = verts_in[i1 * 3 + 0], y1 = verts_in[i1 * 3 + 1], z1 = verts_in[i1 * 3 + 2];
        float x2 = verts_in[i2 * 3 + 0], y2 = verts_in[i2 * 3 + 1], z2 = verts_in[i2 * 3 + 2];

        if (!isfinite(x0) || !isfinite(y0) || !isfinite(z0) ||
            !isfinite(x1) || !isfinite(y1) || !isfinite(z1) ||
            !isfinite(x2) || !isfinite(y2) || !isfinite(z2)) {
            f_cat[i] = 255;
            continue;
        }
        float ux = x1 - x0, uy = y1 - y0, uz = z1 - z0;
        float vx = x2 - x0, vy = y2 - y0, vz = z2 - z0;
        float fnx = uy * vz - uz * vy;
        float fny = uz * vx - ux * vz;
        float fnz = ux * vy - uy * vx;

        uint8_t cat = classify_material(mat);
        f_cat[i] = cat;
        counts[cat]++;

        /* Priority assignment: Buildings (cat=1) take priority over Terrain (cat=0) at wall foundations
           so green grass vertex color never bleeds up onto house walls! */
        uint8_t prio = (cat == 1) ? 0 : ((cat == 0) ? 1 : cat);
        if (prio < v_cat[i0] || (prio == 0 && v_cat[i0] == 0 && (mat == 18 || mat == 49 || mat == 19))) { v_cat[i0] = prio; v_mat[i0] = (uint16_t)mat; }
        if (prio < v_cat[i1] || (prio == 0 && v_cat[i1] == 0 && (mat == 18 || mat == 49 || mat == 19))) { v_cat[i1] = prio; v_mat[i1] = (uint16_t)mat; }
        if (prio < v_cat[i2] || (prio == 0 && v_cat[i2] == 0 && (mat == 18 || mat == 49 || mat == 19))) { v_cat[i2] = prio; v_mat[i2] = (uint16_t)mat; }

        if (cat <= 3) {
            nx[i0] += fnx; ny[i0] += fny; nz[i0] += fnz;
            nx[i1] += fnx; ny[i1] += fny; nz[i1] += fnz;
            nx[i2] += fnx; ny[i2] += fny; nz[i2] += fnz;
        }
    }

    uint32_t offsets[6];
    uint32_t tri_idx_offsets[6];
    uint32_t running = 0;
    for (int c = 0; c < 6; ++c) {
        cat_counts_out[c] = counts[c];
        offsets[c] = running * 3;
        tri_idx_offsets[c] = running;
        running += counts[c];
    }

    for (uint32_t i = 0; i < facecount; ++i) {
        uint8_t cat = f_cat[i];
        if (cat >= 6) continue;
        uint32_t pos = offsets[cat];
        uint32_t tpos = tri_idx_offsets[cat];
        tris_out[pos + 0] = tris[i].i0;
        tris_out[pos + 1] = tris[i].i1;
        tris_out[pos + 2] = tris[i].i2;
        if (tri_mats_out) tri_mats_out[tpos] = (uint16_t)(tris[i].flags & 0x3FFFU);
        if (tri_sectors_out) tri_sectors_out[tpos] = (uint16_t)(tris[i].flags >> 16);
        offsets[cat] += 3;
        tri_idx_offsets[cat] += 1;
    }

    min_x = finite_or(min_x, 0.0f); max_x = finite_or(max_x, min_x + 1.0f);
    min_y = finite_or(min_y, 0.0f); max_y = finite_or(max_y, min_y + 1.0f);
    min_z = finite_or(min_z, 0.0f); max_z = finite_or(max_z, min_z + 1.0f);
    float span_y = (max_y - min_y > 1.0f) ? (max_y - min_y) : 1.0f;
    const float lx = 0.42f, ly = 0.82f, lz = 0.38f;

    for (uint32_t v = 0; v < vertcount; ++v) {
        float vx = finite_or(verts_in[v * 3 + 0], 0.0f);
        float vy = finite_or(verts_in[v * 3 + 1], 0.0f);
        float vz_orig = finite_or(verts_in[v * 3 + 2], 0.0f);
        float vz = vz_orig;
        verts_out[v * 3 + 0] = vx;
        verts_out[v * 3 + 1] = vy;
        verts_out[v * 3 + 2] = vz;

        float vnx = nx[v], vny = ny[v], vnz = nz[v];
        float len = sqrtf(vnx * vnx + vny * vny + vnz * vnz);
        float shade = 0.78f;
        float slope = 1.0f;
        if (len > 1e-6f) {
            vnx /= len; vny /= len; vnz /= len;
            float dot = fabsf(vnx * lx + vny * ly + vnz * lz);
            shade = 0.46f + 0.54f * dot;
            slope = fabsf(vny);
        }

        float t = (vy - min_y) / span_y;
        if (t < 0.0f) t = 0.0f; else if (t > 1.0f) t = 1.0f;

        float r, g, b;
        get_material_rgb(
            v_mat[v], vx, vy, vz_orig, slope,
            sat_dds, sat_len, sat_w, sat_h, sat_fourcc,
            min_x, max_x, min_z, max_z, t,
            &r, &g, &b
        );

        colors_out[v * 3 + 0] = finite_or(r * shade, 0.0f);
        colors_out[v * 3 + 1] = finite_or(g * shade, 0.0f);
        colors_out[v * 3 + 2] = finite_or(b * shade, 0.0f);
    }

    free(nx);
    free(ny);
    free(nz);
    free(v_mat);
    free(v_cat);
    free(f_cat);
    return running;
}

uint32_t find_nearest_ai_node(
    const uint8_t* nodes_raw,
    uint32_t vertex_count,
    uint32_t rec_size,
    uint32_t row_length,
    float cell_size,
    float factor_y,
    float min_x,
    float min_y,
    float min_z,
    float qx,
    float qy,
    float qz,
    float* out_pos,
    float* out_dist
) {
    if (!nodes_raw || vertex_count == 0 || rec_size < 21 || row_length == 0 ||
        !isfinite(cell_size) || cell_size <= 0.0f ||
        !isfinite(factor_y) || !isfinite(min_x) || !isfinite(min_y) ||
        !isfinite(min_z) || !isfinite(qx) || !isfinite(qy) || !isfinite(qz)) {
        if (out_dist) *out_dist = -1.0f;
        return 0;
    }
    uint32_t pxz_off = (rec_size == 25) ? 19 : (rec_size - 5);
    uint32_t best_id = 0;
    int found = 0;
    float best_d2 = 1e30f;
    float best_x = min_x, best_y = min_y, best_z = min_z;
    const float inv_65535 = factor_y / 65535.0f;

    for (uint32_t i = 0; i < vertex_count; ++i) {
        const uint8_t* p = nodes_raw + (size_t)i * rec_size + pxz_off;
        uint32_t packed_xz;
        uint16_t packed_y;
        if (rec_size == 25) {
            packed_xz = (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
            packed_y = (uint16_t)p[4] | ((uint16_t)p[5] << 8);
        } else {
            packed_xz = (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16);
            packed_y = (uint16_t)p[3] | ((uint16_t)p[4] << 8);
        }
        uint32_t row = packed_xz / row_length;
        uint32_t col = packed_xz % row_length;
        float nx = min_x + (float)row * cell_size;
        float nz = min_z + (float)col * cell_size;
        float dx = nx - qx;
        float dz = nz - qz;
        float d2_xz = dx * dx + dz * dz;
        if (d2_xz >= best_d2) continue;

        float ny = min_y + (float)packed_y * inv_65535;
        float dy = ny - qy;
        float d2 = d2_xz + dy * dy;
        if (isfinite(d2) && d2 < best_d2) {
            best_d2 = d2;
            found = 1;
            best_id = i;
            best_x = nx;
            best_y = ny;
            best_z = nz;
        }
    }

    if (!found) {
        if (out_dist) *out_dist = -1.0f;
        return 0;
    }
    if (out_pos) {
        out_pos[0] = best_x;
        out_pos[1] = best_y;
        out_pos[2] = best_z;
    }
    if (out_dist) {
        *out_dist = sqrtf(best_d2);
    }
    return best_id;
}

typedef struct {
    uint32_t vb_id;
    uint32_t vb_off;
    uint32_t vb_cnt;
    uint32_t ib_id;
    uint32_t ib_off;
    uint32_t ib_cnt;
    uint32_t tile_idx;
    uint32_t has_xform;
    float xform[16];
} GeomDrawSpec;

uint32_t extract_level_geom_draws(
    const uint8_t** vb_ptrs,
    const uint32_t* vb_uv_offs,
    const uint16_t** ib_ptrs,
    const GeomDrawSpec* draws,
    uint32_t draw_count,
    float* out_pos,
    float* out_norm,
    float* out_uv,
    float* out_tile,
    uint32_t* out_idx,
    uint32_t* out_vert_total,
    uint32_t* out_idx_total
) {
    if (!vb_ptrs || !vb_uv_offs || !ib_ptrs || !draws ||
        !out_pos || !out_norm || !out_uv || !out_idx) {
        if (out_vert_total) *out_vert_total = 0;
        if (out_idx_total) *out_idx_total = 0;
        return 0;
    }
    uint32_t v_cur = 0;
    uint32_t i_cur = 0;
    const float inv_1024 = 1.0f / 1024.0f;
    const float inv_127  = 1.0f / 127.5f;

    for (uint32_t d = 0; d < draw_count; ++d) {
        uint32_t vb_id  = draws[d].vb_id;
        uint32_t vb_off = draws[d].vb_off;
        uint32_t vb_cnt = draws[d].vb_cnt;
        uint32_t ib_id  = draws[d].ib_id;
        uint32_t ib_off = draws[d].ib_off;
        uint32_t ib_cnt = draws[d].ib_cnt;

        const uint8_t* vb = vb_ptrs[vb_id];
        uint32_t uv_off   = vb_uv_offs[vb_id];
        const uint16_t* ib = ib_ptrs[ib_id];
        /* uv_off+4 must stay inside the 32-byte vertex stride. */
        if (!vb || !ib || uv_off > 28) continue;

        uint32_t has_xf = draws[d].has_xform;
        const float* xf = draws[d].xform;
        for (uint32_t v = 0; v < vb_cnt; ++v) {
            const uint8_t* vp = vb + (size_t)(vb_off + v) * 32;
            float pf[3];
            memcpy(pf, vp, sizeof(pf)); /* stride reads may be unaligned */
            uint32_t dst_v = v_cur + v;
            float lx = finite_or(pf[0], 0.0f);
            float ly = finite_or(pf[1], 0.0f);
            float lz = finite_or(pf[2], 0.0f);
            if (has_xf) {
                out_pos[dst_v * 3 + 0] = lx * xf[0] + ly * xf[4] + lz * xf[8]  + xf[12];
                out_pos[dst_v * 3 + 1] = lx * xf[1] + ly * xf[5] + lz * xf[9]  + xf[13];
                out_pos[dst_v * 3 + 2] = lx * xf[2] + ly * xf[6] + lz * xf[10] + xf[14];
            } else {
                out_pos[dst_v * 3 + 0] = lx;
                out_pos[dst_v * 3 + 1] = ly;
                out_pos[dst_v * 3 + 2] = lz;
            }

            out_norm[dst_v * 3 + 0] = 0.0f;
            out_norm[dst_v * 3 + 1] = 0.35f;
            out_norm[dst_v * 3 + 2] = 0.0f;

            int16_t uvs_buf[2];
            memcpy(uvs_buf, vp + uv_off, sizeof(uvs_buf));
            const int16_t* uvs = uvs_buf;
            float u, vt;
            if (has_xf) {
                u  = (float)uvs[0] * (1.0f / 2048.0f);
                vt = (float)uvs[1] * (1.0f / 2048.0f);
            } else {
                /* Exact X-Ray unpack_tc_base(I.tc, I.T.w, I.B.w) from shaders/r3/common_functions.h */
                float du = (float)vp[19] / 255.0f;
                float dv = (float)vp[23] / 255.0f;
                u  = ((float)uvs[0] + du) * inv_1024;
                vt = ((float)uvs[1] + dv) * inv_1024;
            }
            uint32_t t_idx = draws[d].tile_idx & 255U;
            uint32_t t_col = t_idx & 15U;
            uint32_t t_row = t_idx >> 4;
            out_uv[dst_v * 2 + 0] = u;
            out_uv[dst_v * 2 + 1] = 1.0f - vt;
            if (out_tile) {
                out_tile[dst_v * 2 + 0] = (float)t_col;
                out_tile[dst_v * 2 + 1] = (float)(15U - t_row);
            }
        }

        const uint16_t* ip = ib + ib_off;
        uint32_t valid_i = 0;
        for (uint32_t k = 0; k + 2 < ib_cnt; k += 3) {
            uint32_t r0 = (uint32_t)ip[k + 0];
            uint32_t r1 = (uint32_t)ip[k + 1];
            uint32_t r2 = (uint32_t)ip[k + 2];
            if (r0 >= vb_cnt || r1 >= vb_cnt || r2 >= vb_cnt) continue;
            uint32_t i0 = v_cur + r0;
            uint32_t i1 = v_cur + r1;
            uint32_t i2 = v_cur + r2;
            out_idx[i_cur + valid_i + 0] = i0;
            out_idx[i_cur + valid_i + 1] = i1;
            out_idx[i_cur + valid_i + 2] = i2;
            valid_i += 3;

            float ux = out_pos[i1 * 3 + 0] - out_pos[i0 * 3 + 0];
            float uy = out_pos[i1 * 3 + 1] - out_pos[i0 * 3 + 1];
            float uz = out_pos[i1 * 3 + 2] - out_pos[i0 * 3 + 2];
            float vx = out_pos[i2 * 3 + 0] - out_pos[i0 * 3 + 0];
            float vy = out_pos[i2 * 3 + 1] - out_pos[i0 * 3 + 1];
            float vz = out_pos[i2 * 3 + 2] - out_pos[i0 * 3 + 2];
            float fnx = uy * vz - uz * vy;
            float fny = uz * vx - ux * vz;
            float fnz = ux * vy - uy * vx;
            /* Keep vertical component gently upward-biased so walls/roofs receive clean sun + sky light */
            if (fny < 0.0f) fny = -fny * 0.65f;
            out_norm[i0 * 3 + 0] += fnx; out_norm[i0 * 3 + 1] += fny; out_norm[i0 * 3 + 2] += fnz;
            out_norm[i1 * 3 + 0] += fnx; out_norm[i1 * 3 + 1] += fny; out_norm[i1 * 3 + 2] += fnz;
            out_norm[i2 * 3 + 0] += fnx; out_norm[i2 * 3 + 1] += fny; out_norm[i2 * 3 + 2] += fnz;
        }
        for (uint32_t v = 0; v < vb_cnt; ++v) {
            uint32_t dst_v = v_cur + v;
            float nx = out_norm[dst_v * 3 + 0];
            float ny = out_norm[dst_v * 3 + 1];
            float nz = out_norm[dst_v * 3 + 2];
            float len = sqrtf(nx * nx + ny * ny + nz * nz);
            if (len > 1e-6f) {
                out_norm[dst_v * 3 + 0] = nx / len;
                out_norm[dst_v * 3 + 1] = ny / len;
                out_norm[dst_v * 3 + 2] = nz / len;
            } else {
                out_norm[dst_v * 3 + 0] = 0.0f;
                out_norm[dst_v * 3 + 1] = 1.0f;
                out_norm[dst_v * 3 + 2] = 0.0f;
            }
        }

        v_cur += vb_cnt;
        i_cur += valid_i;
    }

    if (out_vert_total) *out_vert_total = v_cur;
    if (out_idx_total)  *out_idx_total  = i_cur;
    return i_cur / 3;
}

/*
 * Payload packing (Paket F): quantise float attribute arrays into the
 * compact GEO3 / CFR2 wire formats.  Pure-Python packing of ~50M
 * values would add many seconds to a cold level build and the backend
 * is stdlib-only, so packing lives here next to the extractor.  These
 * are NEW symbols: an older fast_cform.dll/.so without them keeps
 * serving the legacy GEO2/CFRM payloads (the frontend decodes both),
 * so no existing install breaks.
 *
 * Each packer returns the number of values that had to be clamped
 * (non-finite inputs become 0 and also count as clamped), or
 * UINT32_MAX on a NULL argument.  Rounding is round-half-away-from-
 * zero via lroundf after clamping into the target range, so the
 * decode error is at most half a quantisation step.
 */
uint32_t pack_f32_s8(const float* in, uint32_t n, float scale, int8_t* out) {
    if (!in || !out || !isfinite(scale) || scale <= 0.0f) return UINT32_MAX;
    uint32_t clamped = 0;
    for (uint32_t k = 0; k < n; ++k) {
        float v = in[k];
        if (!isfinite(v)) { v = 0.0f; clamped++; }
        float q = v * scale;
        if (q > 127.0f) { q = 127.0f; clamped++; }
        else if (q < -127.0f) { q = -127.0f; clamped++; }
        out[k] = (int8_t)lroundf(q);
    }
    return clamped;
}

uint32_t pack_f32_u8(const float* in, uint32_t n, float scale, uint8_t* out) {
    if (!in || !out || !isfinite(scale) || scale <= 0.0f) return UINT32_MAX;
    uint32_t clamped = 0;
    for (uint32_t k = 0; k < n; ++k) {
        float v = in[k];
        if (!isfinite(v)) { v = 0.0f; clamped++; }
        float q = v * scale;
        if (q > 255.0f) { q = 255.0f; clamped++; }
        else if (q < 0.0f) { q = 0.0f; clamped++; }
        out[k] = (uint8_t)lroundf(q);
    }
    return clamped;
}

uint32_t pack_f32_s16(const float* in, uint32_t n, float scale, int16_t* out) {
    if (!in || !out || !isfinite(scale) || scale <= 0.0f) return UINT32_MAX;
    uint32_t clamped = 0;
    for (uint32_t k = 0; k < n; ++k) {
        float v = in[k];
        if (!isfinite(v)) { v = 0.0f; clamped++; }
        float q = v * scale;
        if (q > 32767.0f) { q = 32767.0f; clamped++; }
        else if (q < -32768.0f) { q = -32768.0f; clamped++; }
        out[k] = (int16_t)lroundf(q);
    }
    return clamped;
}

/*
 * Convert global geometry indices to per-draw local uint16 indices.
 * Draws partition the vertex range in order (draw d owns
 * [draw_bases[d], draw_bases[d] + draw_vcounts[d])) and the extractor
 * emits indices draw by draw, so a single advancing pointer finds the
 * owning draw.  Returns 0 on success, 1 if any index falls outside
 * its draw's vertex range or a draw owns more than 65536 vertices
 * (caller then falls back to global uint32 indices).
 */
uint32_t pack_indices_local_u16(
    const uint32_t* in, uint32_t total,
    const uint32_t* draw_bases, const uint32_t* draw_vcounts,
    uint32_t draw_count, uint16_t* out
) {
    if (!in || !out || !draw_bases || !draw_vcounts || draw_count == 0) return 1;
    uint32_t d = 0;
    for (uint32_t k = 0; k < total; ++k) {
        uint32_t idx = in[k];
        while (d + 1 < draw_count && idx >= draw_bases[d] + draw_vcounts[d]) d++;
        if (draw_vcounts[d] > 65536U) return 1;
        if (idx < draw_bases[d] || idx >= draw_bases[d] + draw_vcounts[d]) return 1;
        out[k] = (uint16_t)(idx - draw_bases[d]);
    }
    return 0;
}

/*
 * Position block quantisation (Paket O): GEO4 / CFR3 positions.
 *
 * A single uint16 grid over a whole level would step ~1.8 cm
 * (Promzone BBox 1200 m / 65535) and move picking / terrain-snap
 * surfaces by up to ~9 mm per axis.  Vertex order is not spatially
 * coherent at large block sizes either (geometry is grouped by
 * texture), but measured on all five New-Levels levels, blocks of
 * 64 consecutive vertices are local enough that almost every block
 * spans <= 131 m.  So positions are quantised per 64-vertex block
 * against the block's own origin/scale:
 *
 *   out_params[block] = origin xyz, scale xyz (float32 x6)
 *   scale = extent / 65535 per axis, q = round((x - origin) / scale)
 *
 * Blocks whose step would exceed max_step (2 mm => decode error
 * <= 1 mm per axis), and blocks containing a non-finite coordinate,
 * are stored raw float32 instead (scale = -1,-1,-1 marker), so the
 * error bound holds for every vertex and corrupt input keeps its
 * exact previous bytes.  Measured Promzone: geometry positions
 * 54.1 MB -> ~30 MB, CFORM 25.8 MB -> ~15 MB, max error < 1 mm.
 *
 * out_data capacity must be verts*12 (all-raw worst case); the
 * actual length is returned via out_len.  Returns 0 on success,
 * 1 on NULL/invalid arguments or insufficient capacity.  This is a
 * NEW symbol like the Paket-F packers: an older .dll/.so without it
 * keeps serving GEO3/CFR2, which the frontend also decodes.
 */
uint32_t pack_positions_u16_blocks(
    const float* in, uint32_t verts, uint32_t block_verts,
    float max_step, float* out_params, uint8_t* out_data,
    uint32_t out_capacity, uint32_t* out_len, uint32_t* out_raw_blocks
) {
    if (!in || !out_params || !out_data || !out_len || !out_raw_blocks)
        return 1;
    if (verts == 0 || block_verts == 0 || !isfinite(max_step)
        || max_step <= 0.0f)
        return 1;
    uint32_t blocks = (verts + block_verts - 1) / block_verts;
    uint32_t written = 0;
    uint32_t raw_blocks = 0;
    for (uint32_t b = 0; b < blocks; ++b) {
        uint32_t start = b * block_verts;
        uint32_t count = verts - start;
        if (count > block_verts) count = block_verts;
        const float* src = in + (size_t)start * 3;
        float mn[3] = { src[0], src[1], src[2] };
        float mx[3] = { src[0], src[1], src[2] };
        int finite = 1;
        for (uint32_t k = 0; k < count * 3; ++k) {
            float v = src[k];
            if (!isfinite(v)) { finite = 0; break; }
            uint32_t axis = k % 3;
            if (v < mn[axis]) mn[axis] = v;
            if (v > mx[axis]) mx[axis] = v;
        }
        float scale[3];
        int raw = !finite;
        for (int axis = 0; axis < 3; ++axis) {
            double extent = (double)mx[axis] - (double)mn[axis];
            scale[axis] = (float)(extent / 65535.0);
            if (finite && scale[axis] > max_step) raw = 1;
        }
        float* params = out_params + (size_t)b * 6;
        if (raw) {
            uint32_t need = count * 12;
            if (written + need > out_capacity) return 1;
            params[0] = params[1] = params[2] = 0.0f;
            params[3] = params[4] = params[5] = -1.0f;
            memcpy(out_data + written, src, need);
            written += need;
            raw_blocks++;
            continue;
        }
        uint32_t need = count * 6;
        if (written + need > out_capacity) return 1;
        params[0] = mn[0]; params[1] = mn[1]; params[2] = mn[2];
        params[3] = scale[0]; params[4] = scale[1]; params[5] = scale[2];
        uint8_t* dst = out_data + written;
        for (uint32_t k = 0; k < count; ++k) {
            for (int axis = 0; axis < 3; ++axis) {
                float s = scale[axis];
                long q = 0;
                if (s > 0.0f) {
                    double v = ((double)src[k * 3 + axis] - (double)mn[axis])
                               / (double)s;
                    q = lround(v);
                    if (q < 0) q = 0;
                    if (q > 65535) q = 65535;
                }
                uint16_t qv = (uint16_t)q;
                memcpy(dst + (k * 3 + axis) * 2, &qv, sizeof(qv));
            }
        }
        written += need;
    }
    *out_len = written;
    *out_raw_blocks = raw_blocks;
    return 0;
}

/*
 * CFORM index delta/varint packing (Paket P): CFR4 indices.
 *
 * CFORM indices were the last full-width section: Promzone
 * 3,735,968 faces = 44.8 MB of uint32 (CFR3 payload 80.9 MB).
 * Measured on all five New-Levels levels, a per-triangle delta
 * scheme needs ~13.5 MB for Promzone (-31 MB, payload -> ~49.7 MB;
 * all five levels' CFORM cache footprint 248 MB -> ~152 MB):
 *
 *   per category (predictor resets at each of the 6 category
 *   boundaries, so a corrupt stream cannot desync across them):
 *     d0 = i0 - prev_i0, d1 = i1 - i0, d2 = i2 - i0
 *   each zigzag-encoded (0,-1,1,-2,2 -> 0,1,2,3,4) as unsigned
 *   LEB128 varint.  Triangle vertices are index-local, so most
 *   deltas fit 1-2 bytes.
 *
 * The encoding is lossless: the frontend decodes back to the exact
 * uint32 indices (Node bench on the real Promzone stream: ~104 ms
 * including per-index range validation, vs a zero-copy view before;
 * the 31 MB smaller transfer/cache is the trade).  A plain stream
 * delta measured slightly larger (13.7 MB) and slower to decode
 * with validation (~127 ms); block-local uint16 measured 23.8 MB.
 *
 * Returns 0 on success, 1 on NULL/invalid arguments, a category
 * sum that does not match faces, any index >= verts (corrupt
 * level.cform -- caller falls back to the CFR3 raw-index layout
 * instead of serving a stream the decoder would reject), or
 * insufficient capacity.  Capacity faces*12 always suffices when
 * verts <= 4,000,000 (the Python cap): |delta| < verts, so the
 * zigzag value is < 8,000,000 < 2^23, at most 4 varint bytes.
 * NEW symbol like the Paket-F/O packers: an older .dll/.so without
 * it keeps serving CFR3, which the frontend also decodes.
 */
static int emit_zigzag_varint(int64_t delta, uint8_t* out,
                              uint32_t capacity, uint32_t* written) {
    uint32_t z = delta >= 0 ? (uint32_t)(delta * 2)
                            : (uint32_t)(-delta * 2 - 1);
    for (;;) {
        if (*written >= capacity) return 1;
        uint8_t b = (uint8_t)(z & 0x7Fu);
        z >>= 7;
        if (z) out[(*written)++] = (uint8_t)(b | 0x80u);
        else { out[(*written)++] = b; return 0; }
    }
}

uint32_t pack_indices_delta_varint(
    const uint32_t* in, uint32_t faces,
    const uint32_t* cat_counts, uint32_t cat_count,
    uint32_t verts, uint8_t* out, uint32_t out_capacity,
    uint32_t* out_len
) {
    if (!in || !cat_counts || !out || !out_len) return 1;
    if (faces == 0 || cat_count == 0 || verts == 0) return 1;
    uint64_t cat_sum = 0;
    for (uint32_t c = 0; c < cat_count; ++c) cat_sum += cat_counts[c];
    if (cat_sum != faces) return 1;
    uint32_t written = 0;
    uint32_t pos = 0;
    for (uint32_t c = 0; c < cat_count; ++c) {
        int64_t prev_i0 = 0;
        for (uint32_t t = 0; t < cat_counts[c]; ++t) {
            uint32_t i0 = in[pos], i1 = in[pos + 1], i2 = in[pos + 2];
            pos += 3;
            if (i0 >= verts || i1 >= verts || i2 >= verts) return 1;
            if (emit_zigzag_varint((int64_t)i0 - prev_i0, out,
                                   out_capacity, &written)) return 1;
            if (emit_zigzag_varint((int64_t)i1 - (int64_t)i0, out,
                                   out_capacity, &written)) return 1;
            if (emit_zigzag_varint((int64_t)i2 - (int64_t)i0, out,
                                   out_capacity, &written)) return 1;
            prev_i0 = i0;
        }
    }
    *out_len = written;
    return 0;
}

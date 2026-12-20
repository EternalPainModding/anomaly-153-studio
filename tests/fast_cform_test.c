/* NULL/NaN guard tests for backend/fast_cform.c (Phase 1.6).
 * Built and run by tests/test_fast_cform_guards.py with ASan/UBSan
 * where available. Exits non-zero on the first failed check. */
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

uint32_t build_cform_multilayer(
    const float *, uint32_t, const uint8_t *, uint32_t,
    const uint8_t *, uint32_t, uint32_t, uint32_t, uint32_t,
    float, float, float, float, float, float,
    float *, float *, uint32_t *, uint16_t *, uint16_t *, uint32_t *);
uint32_t find_nearest_ai_node(
    const uint8_t *, uint32_t, uint32_t, uint32_t,
    float, float, float, float, float, float, float, float,
    float *, float *);

typedef struct { uint32_t vb_id, vb_off, vb_cnt, ib_id, ib_off, ib_cnt, tile_idx, has_xform; float xform[16]; } GeomDrawSpec;
uint32_t extract_level_geom_draws(
    const uint8_t **, const uint32_t *, const uint16_t **, const GeomDrawSpec *, uint32_t,
    float *, float *, float *, float *, uint32_t *, uint32_t *, uint32_t *);
uint32_t pack_positions_u16_blocks(
    const float *, uint32_t, uint32_t, float, float *, uint8_t *,
    uint32_t, uint32_t *, uint32_t *);
uint32_t pack_indices_delta_varint(
    const uint32_t *, uint32_t, const uint32_t *, uint32_t, uint32_t,
    uint8_t *, uint32_t, uint32_t *);

static int failures = 0;
#define CHECK(cond, name) do { \
    if (!(cond)) { printf("FAIL %s\n", name); failures++; } \
    else { printf("ok %s\n", name); } \
} while (0)

int main(void) {
    float verts[9] = {0,0,0, 1,0,0, 0,0,1};
    uint32_t face[4] = {0, 1, 2, 7}; /* mat 7 = earth */
    float vout[9], colors[9];
    uint32_t tris[3], counts[6];
    uint16_t mats[1], sectors[1];

    /* Valid input still works. */
    uint32_t n = build_cform_multilayer(
        verts, 3, (const uint8_t *)face, 1, NULL, 0, 0, 0, 0,
        0, 0, 0, 1, 1, 1, vout, colors, tris, mats, sectors, counts);
    CHECK(n == 1 && counts[0] == 1, "valid cform builds one terrain tri");
    CHECK(isfinite(colors[0]) && isfinite(vout[0]), "valid output finite");

    /* NULL / zero inputs return 0, zero the counts, never crash. */
    counts[0] = 99;
    CHECK(build_cform_multilayer(NULL, 3, (const uint8_t *)face, 1, NULL, 0,0,0,0,
          0,0,0,1,1,1, vout, colors, tris, mats, sectors, counts) == 0
          && counts[0] == 0, "NULL verts_in");
    CHECK(build_cform_multilayer(verts, 0, (const uint8_t *)face, 1, NULL, 0,0,0,0,
          0,0,0,1,1,1, vout, colors, tris, mats, sectors, counts) == 0,
          "zero vertcount");
    CHECK(build_cform_multilayer(verts, 3, NULL, 1, NULL, 0,0,0,0,
          0,0,0,1,1,1, vout, colors, tris, NULL, NULL, counts) == 0,
          "NULL faces_in (optional outs NULL ok)");

    /* NaN vertex: face skipped, outputs stay finite. */
    float nan_verts[9] = {NAN,0,0, 1,0,0, 0,0,1};
    n = build_cform_multilayer(
        nan_verts, 3, (const uint8_t *)face, 1, NULL, 0, 0, 0, 0,
        NAN, NAN, NAN, NAN, NAN, NAN, vout, colors, tris, mats, sectors, counts);
    CHECK(n == 0, "NaN face skipped");
    int all_finite = 1;
    for (int i = 0; i < 9; i++) if (!isfinite(vout[i]) || !isfinite(colors[i])) all_finite = 0;
    CHECK(all_finite, "NaN input produces finite buffers");

    /* find_nearest_ai_node guards. */
    uint8_t nodes[25] = {0};
    /* packed_xz at offset 19: row=2,col=3 with row_length 10 -> 23 */
    nodes[19] = 23;
    float pos[3], dist = 0;
    uint32_t id = find_nearest_ai_node(nodes, 1, 25, 10, 0.7f, 10.0f,
                                       0, 0, 0, 1.4f, 0, 2.1f, pos, &dist);
    CHECK(id == 0 && dist >= 0 && dist < 0.01f, "valid ai node found");
    dist = 0;
    CHECK(find_nearest_ai_node(NULL, 1, 25, 10, 0.7f, 10, 0,0,0, 0,0,0, pos, &dist) == 0
          && dist == -1.0f, "NULL nodes");
    CHECK(find_nearest_ai_node(nodes, 1, 25, 10, NAN, 10, 0,0,0, 0,0,0, pos, &dist) == 0
          && dist == -1.0f, "NaN cell_size");
    CHECK(find_nearest_ai_node(nodes, 1, 25, 10, 0.7f, 10, 0,0,0, NAN,0,0, pos, &dist) == 0
          && dist == -1.0f, "NaN query");

    /* extract_level_geom_draws guards. */
    uint8_t vb[32 * 3] = {0};
    float *pf = (float *)vb;
    pf[0] = NAN; pf[1] = 2.0f; pf[2] = 3.0f;
    uint16_t ib[3] = {0, 1, 2};
    const uint8_t *vbs[1] = {vb};
    const uint16_t *ibs[1] = {ib};
    uint32_t uv_offs[1] = {24};
    GeomDrawSpec draw = {0, 0, 3, 0, 0, 3, 0, 0, {0}};
    float opos[9], onorm[9], ouv[6], otile[6];
    uint32_t oidx[3], vtot = 0, itot = 0;
    uint32_t tris_n = extract_level_geom_draws(
        vbs, uv_offs, ibs, &draw, 1, opos, onorm, ouv, otile, oidx, &vtot, &itot);
    CHECK(tris_n == 1 && vtot == 3 && isfinite(opos[0]), "geom NaN vertex sanitised");
    CHECK(extract_level_geom_draws(NULL, uv_offs, ibs, &draw, 1,
          opos, onorm, ouv, otile, oidx, &vtot, &itot) == 0 && vtot == 0,
          "geom NULL vb_ptrs");
    uv_offs[0] = 1000; /* would read past the 32-byte stride */
    CHECK(extract_level_geom_draws(vbs, uv_offs, ibs, &draw, 1,
          opos, onorm, ouv, otile, oidx, &vtot, &itot) == 0,
          "geom uv_off out of stride skipped");

    /* pack_positions_u16_blocks guards (Paket O). */
    {
        float pos[6] = {0,0,0, 1,2,3};
        float params[6];
        uint8_t data[24];
        uint32_t len = 0, raw = 99;
        CHECK(pack_positions_u16_blocks(pos, 2, 64, 0.002f, params, data,
              sizeof(data), &len, &raw) == 0 && len == 12 && raw == 0,
              "pos blocks quantised");
        CHECK(pack_positions_u16_blocks(NULL, 2, 64, 0.002f, params, data,
              sizeof(data), &len, &raw) == 1, "pos blocks NULL in");
        CHECK(pack_positions_u16_blocks(pos, 0, 64, 0.002f, params, data,
              sizeof(data), &len, &raw) == 1, "pos blocks zero verts");
        CHECK(pack_positions_u16_blocks(pos, 2, 64, NAN, params, data,
              sizeof(data), &len, &raw) == 1, "pos blocks NaN max_step");
        CHECK(pack_positions_u16_blocks(pos, 2, 64, 0.002f, params, data,
              4, &len, &raw) == 1, "pos blocks capacity");
        float wide[6] = {0,0,0, 500,0,0};
        CHECK(pack_positions_u16_blocks(wide, 2, 64, 0.002f, params, data,
              sizeof(data), &len, &raw) == 0 && len == 24 && raw == 1
              && params[3] == -1.0f, "pos blocks wide raw");
        float nanpos[6] = {0,NAN,0, 1,2,3};
        CHECK(pack_positions_u16_blocks(nanpos, 2, 64, 0.002f, params, data,
              sizeof(data), &len, &raw) == 0 && raw == 1
              && params[3] == -1.0f, "pos blocks NaN raw");
    }

    /* pack_indices_delta_varint guards (Paket P). */
    {
        uint32_t idx[6] = {0, 1, 2, 299, 298, 297};
        uint32_t cats[6] = {1, 1, 0, 0, 0, 0};
        uint8_t data[72];
        uint32_t len = 0;
        CHECK(pack_indices_delta_varint(idx, 2, cats, 6, 300, data,
              sizeof(data), &len) == 0 && len > 0 && len < 24,
              "varint indices pack");
        /* Category reset: second tri i0=299 from prev 0, zigzag 598
         * = 0xD6 0x04 LEB128; first tri is 00 02 04. */
        CHECK(data[0] == 0 && data[1] == 2 && data[2] == 4
              && data[3] == 0xD6 && data[4] == 0x04,
              "varint zigzag bytes + category reset");
        CHECK(pack_indices_delta_varint(NULL, 2, cats, 6, 300, data,
              sizeof(data), &len) == 1, "varint NULL in");
        CHECK(pack_indices_delta_varint(idx, 2, NULL, 6, 300, data,
              sizeof(data), &len) == 1, "varint NULL cats");
        CHECK(pack_indices_delta_varint(idx, 0, cats, 6, 300, data,
              sizeof(data), &len) == 1, "varint zero faces");
        CHECK(pack_indices_delta_varint(idx, 2, cats, 6, 0, data,
              sizeof(data), &len) == 1, "varint zero verts");
        uint32_t bad_cats[6] = {1, 0, 0, 0, 0, 0};
        CHECK(pack_indices_delta_varint(idx, 2, bad_cats, 6, 300, data,
              sizeof(data), &len) == 1, "varint cat sum mismatch");
        uint32_t oob[3] = {0, 1, 300};
        uint32_t one_cat[6] = {1, 0, 0, 0, 0, 0};
        CHECK(pack_indices_delta_varint(oob, 1, one_cat, 6, 300, data,
              sizeof(data), &len) == 1, "varint index out of range");
        CHECK(pack_indices_delta_varint(idx, 2, cats, 6, 300, data,
              2, &len) == 1, "varint capacity");
    }

    printf(failures ? "FAST_CFORM_TESTS_FAIL %d\n" : "FAST_CFORM_TESTS_PASS\n", failures);
    return failures ? 1 : 0;
}

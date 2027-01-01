/* SPDX-License-Identifier: GPL-2.0-only */
/* The gain map of the R6.4 library, for replay_gain.py: its cells, its encoder and its table for a film. */
#include <stdlib.h>
#include <string.h>
#include "sensor64.h"
#include "gray63.h"
#include "internal.h"
#include "gfx_shoulder.h"

/* Cells of the whole frame. Returns gm_reason. */
int host_cells(const uint16_t *plane, const uint32_t *lens, const uint32_t *black, uint32_t dr, uint32_t scale, uint32_t tier, uint16_t *out) {
    const size_t n = gfx_sensor_bytes(tier), cells = 2u * (GM_MAX_W / tier) * (GM_MAX_H / tier);
    void *arena = aligned_alloc(64, (n + 63) & ~(size_t)63);
    gfx_sensor s = { .plane = plane, .bytes = GFX_SENSOR_BYTES, .frame = 7, .stride = GFX_SENSOR_STRIDE, .rows = GFX_SENSOR_ROWS,
                     .alignment = scale, .actual_dr = dr, .confirmed_800 = dr == 800 };
    memset(arena, 0, n);
    memcpy(s.radial_q16, lens, sizeof s.radial_q16);
    memcpy(s.black16, black, sizeof s.black16);
    int why = gfx_sensor_capture(arena, n, 7, tier, 300, &s, NULL);
    const uint32_t *words = (const uint32_t *)arena;
    if (!why) why = (int)words[8];                          /* job.first: why it has no cells */
    memcpy(out, (const uint8_t *)arena + 64, cells);
    free(arena);
    return why;
}
void host_table(uint32_t ev, uint8_t *lut) { gfx_shoulder(lut, ev); }

typedef struct { const uint8_t *codes; unsigned w; } Plane;
static unsigned rows(void *ctx, uint32_t y, unsigned n, unsigned w, uint8_t *to) {
    const Plane *p = ctx;
    memcpy(to, p->codes + (size_t)y * w, (size_t)n * w);
    return GM_OK;
}
/* The JPEG of finished codes. 0: too big. */
uint32_t host_jpeg(const uint8_t *codes, uint32_t w, uint32_t h, uint8_t *out, uint32_t cap) {
    uint8_t *strip = malloc(8u * w);
    Plane p = { codes, w };
    uint32_t n = 0;
    const int why = gfx_gray63(out, cap, strip, 8u * w, w, h, 1, rows, &p, 7, NULL, &n);
    free(strip);
    return why ? 0 : n;
}

/* SPDX-License-Identifier: GPL-2.0-only */
/* Optional V3.1 texture, applied on the still pipeline's G B / R G plane
 * after halation and before the date. No saved RAW, no extra image buffer.
 *
 * Each 2 x 2 cell shares one density change. A second component uses
 * separable 1:2:1 weights on the same field. Its SD is six times the
 * unfiltered SD. Radius, film width, exposure and development control
 * the mixture. Two other variates supply small, independent dye changes
 * only on colour stocks. Three adjacent rows have independent streams
 * that continue across every strip. No short noise tile or grid seam.
 */
typedef struct {
    uint16_t gain[90];                   /* 0..45568 net, 512 samples per interval */
    uint32_t spread, dye, black, red, blue, back, activity;
} GrainScale;
typedef struct {
    uint32_t u, v, w;
    int32_t left, here, core;
    uint32_t rgb;
} GrainLine;

static void grain_prepare(const Photo *p, const R31Grain *g, uint32_t format, uint32_t process, GrainScale *t) {
    /* Relative response at codes 0,32,64,128,192,224 and white, aligned
     * with the print model in tests/host64/reference/grain.c. */
    static const uint8_t response[5][7] = {
        {0,75,98,100,72,41,0}, {0,41,75,100,83,51,0},
        {0,58,86,100,89,59,0}, {0,49,82,100,86,56,0},
        {0,90,111,100,57,28,0}
    };
    static const uint8_t knots[7] = {0,2,4,8,12,14,16};
    static const uint16_t slope[7] = {36,48,54,105,196,384,600}; /* estimated sensor units / rendered code */
    static const uint8_t width[9] = {36,36,56,56,65,75,84,112,168};
    static const uint8_t strength[4] = {100,72,123,146};
    static const uint8_t size[4] = {100,84,112,124};
    const uint32_t along = p->w > p->h ? p->w : p->h;
    const uint32_t scale = min(256u, (along * 36u * 256u / 11648u) / width[format < 9u ? format : 0u]);
    const uint32_t a = (g->code * strength[process & 3u] * (64u + 3u * scale / 4u) + 12800u) / 25600u;
    /* Keep the base kernel exactly as it was and add a fractional
     * clump-size correction. Rounding the adjusted radius to one of 17
     * weights either erased the trim or jumped a whole interval. */
    const uint32_t original = g->radius > g->rise ? (uint32_t)g->radius - g->rise : 1u;
    const uint32_t whole = min(16u, (original * size[process & 3u] * scale + 409600u) / 819200u);
    t->spread = min(4096u, (whole * g->radius * 256u + original / 2u) / original);
    t->activity = g->activity;
    t->dye = g->chroma;
    t->black = p->black; t->red = p->to_r; t->blue = p->to_b; t->back = p->back;
    const uint8_t *v = response[g->family - 1u];
    uint32_t z[7];
    for (uint32_t i = 0; i < 7u; ++i) {
        /* About 10,000 units SD before Q16 gain. Suppress the extremes,
         * compensate the sensor curve and honour DR/ISO gain. */
        uint32_t x = (slope[i] * v[i] * a * 9u + 5000u) / 10000u;
        z[i] = min(16000u, (x * p->unit + 2048u) >> 12);
    }
    uint32_t k = 0;
    for (uint32_t i = 0; i < 90u; ++i) {
        uint32_t x = min(i << 9, k_net[16]);
        while (k < 5u && x > k_net[knots[k + 1u]]) ++k;
        uint32_t l = k_net[knots[k]], r = k_net[knots[k + 1u]];
        t->gain[i] = (uint16_t)(((r - x) * z[k] + (x - l) * z[k + 1u] + (r - l) / 2u) / (r - l));
    }
}
static uint32_t grain_salt(uint32_t s) {
    s ^= s >> 16; s *= 0x7feb352du; s ^= s >> 15; s *= 0x846ca68bu;
    return (s ^ (s >> 16)) | 1u;
}
static int32_t grain_next(uint32_t *s) {
    uint32_t a = *s;
    a ^= a << 13; a ^= a >> 17; a ^= a << 5;
    *s = a;
    return (int32_t)((a >> 24) + (a >> 16 & 255u)) - 255;
}
/* Advance a column. Return the old centre and its neighbours. */
static int32_t grain_advance(GrainLine *l) {
    const int32_t u = grain_next(&l->u), v = grain_next(&l->v), w = grain_next(&l->w);
    const int32_t next = u + 2 * v + w, sum = l->left + 2 * l->here + next;
    l->left = l->here; l->here = next; l->core = v; l->rgb = l->v;
    return sum;
}
static void grain_begin(GrainLine *l, uint32_t seed, uint32_t y) {
    l->u = grain_salt(seed + (y - 1u) * 0x9e3779b9u);
    l->v = grain_salt(seed + y * 0x9e3779b9u);
    l->w = grain_salt(seed + (y + 1u) * 0x9e3779b9u);
    l->left = l->here = 0;
    (void)grain_advance(l);
    (void)grain_advance(l);
}
static uint16_t grain_add(uint16_t old, int32_t change, uint32_t black) {
    if (old <= black || old == 65535u) return old;
    int32_t value = old + change;
    if (value < (int32_t)black) return (uint16_t)black;
    return value > 65535 ? 65535u : (uint16_t)value;
}
static void grain_cell(const GrainScale *t, GrainLine *l, uint16_t *a, uint16_t *b) {
    int32_t core = l->core;
    uint32_t rgb = l->rgb;
    int32_t clump = grain_advance(l);
    uint32_t mean = (a[0] + (uint32_t)b[1] + 1u) >> 1;
    if (mean <= t->black) return;
    uint32_t light = (mean - t->black) * t->back;
    if (light >= 16u * k_net[16]) return;
    uint32_t i = light >> 13, x = light & 8191u;
    int32_t gain = (int32_t)((t->gain[i] * (8192u-x) + t->gain[i+1u] * x + 4096u) >> 13);
    int32_t blend = (int32_t)t->spread;
    int32_t density = ((4096-blend) * 6 * core + blend * clump + 128) >> 8;
    /* Adjust the population of just-visible grains without lifting the
     * large impulses, moving black, or adding correlated colour noise.
     * This odd transfer is continuous at both joins. +/-65280 at most. */
    const uint32_t mag = (uint32_t)(density < 0 ? -density : density);
    const uint32_t weak = min(mag,16384u - min(mag,16384u));
    const int32_t lift = (int32_t)((weak * t->activity + 512u) >> 10);
    density += density < 0 ? -lift : lift;
    int32_t red = density + (((int32_t)(rgb & 255u) * 2 - 255) * (int32_t)t->dye * 11 >> 4);
    int32_t blue = density + (((int32_t)(rgb >> 8 & 255u) * 2 - 255) * (int32_t)t->dye * 11 >> 4);
    int32_t green = (density * gain + 32768) >> 16;
    red = (((red * gain + 32768) >> 16) * (int32_t)t->red + 2048) >> 12;
    blue = (((blue * gain + 32768) >> 16) * (int32_t)t->blue + 2048) >> 12;
    a[0] = grain_add(a[0], green, t->black);
    a[1] = grain_add(a[1], blue, t->black);
    b[0] = grain_add(b[0], red, t->black);
    b[1] = grain_add(b[1], green, t->black);
}

#ifndef R31_GRAIN_RENDER
/* Two strips of at most 2048 samples, 8 KiB together. Each call hands back
 * precisely the samples it touched. The same holds when a row is lost. */
__attribute__((noinline))
static uint32_t grain_strip(const GrainScale *t, GrainLine *line, uint32_t y, uint32_t first, uint32_t n) {
    uint16_t *a = pro_mf_row(y), *b = pro_mf_row(y + 1u);
    if (!a || !b) return 0u;
    uint32_t i = 0u;
    for (; i < n; i += 2u) {
        if (!(i & 7u) && !pro_mf_mark_owned()) break;
        grain_cell(t, line, a + first + i, b + first + i);
    }
    pro_mf_row_done(a + first, i);
    pro_mf_row_done(b + first, i);
    return i == n && pro_mf_mark_owned();
}
static uint32_t grain_with(const uint8_t *job, const Photo *p, const R31Grain *g,
                           uint32_t format, uint32_t process, uint32_t seed) {
    if (!p->w || !p->h || p->w > 11648u || p->h > 8736u || p->black > 65535u ||
        !g || g->family - 1u >= 5u || g->code > 400u || g->chroma > 40u || g->radius > 800u ||
        g->rise > 31u || g->activity > 64u || (g->rise && g->rise >= g->radius)) return 0u;
    const uint32_t width = min((p->w + p->w / 50u + 3u) & ~3u, 11648u);
    const uint32_t height = min((p->h + p->h / 50u + 3u) & ~3u, 8736u);
    const uint32_t left = CX - width / 2u, top = CY - height / 2u;
    GrainScale scale;
    grain_prepare(p, g, format, process, &scale);
    const uint32_t direct = !word(job + 0x38);
    struct LiveHold hold;
    if (direct) {
        for (uint32_t i = 0u; i < sizeof hold / 4u; ++i) ((volatile uint32_t *)&hold)[i] = 0u;
        live_row(&hold, job + 0x2C, 0x1Bu, 1u, word(job + 0x48));
    }
    for (uint32_t row = 0u; row < height; row += 2u) {
        GrainLine line;
        grain_begin(&line, seed, row / 2u);
        for (uint32_t x = 0u; x < width; x += 2048u) {
            if (direct && live_take(&hold)) return 0u;
            uint32_t ok = grain_strip(&scale, &line, row + top, left + x, min(2048u, width - x));
            if (direct) live_put(0, 0u);
            if (!ok) return 0u;
        }
    }
    return 1u;
}
#endif /* R31_GRAIN_RENDER */

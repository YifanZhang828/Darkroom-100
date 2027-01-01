/* SPDX-License-Identifier: GPL-2.0-only */
/* Light that film and its camera add to a photo, for GFX100S 2.13: density texture, date and red halos on CineStill stocks.
 *
 * It goes into the RAW picture of the photo right before stock makes the JPEG of it (pro_multiframe.c, the call at 0x02304658),
 * and only when no RAW file is kept. Render halos, then grain and finally the imprint. Refusal before rendering preserves
 * the photo. A lost buffer during rendering stops subsequent writes, but cannot undo earlier ones.
 * Glyphs, glow and their numbers are those of dateback.c and halation.c in host64, which change a finished 8-bit picture.
 * r64_light.inc turns their codes into RAW values. That table is an estimate, so the colours on a camera can differ a little. */
#include "r64.h"
#include "r64_hold.h"
#include "r64_light.inc"
#ifndef R64_MARKS_HOST
#include "pro_multiframe.h"
#define TICKS (*(const volatile uint32_t *)0x0005C104u)     /* 10 ms */
#endif

enum { CX = 8 + 5824, CY = 6 + 4368 };                      /* the picture's centre in the 11808 x 8749 plane */
volatile R64Marks g_r64_marks;                              /* what happened to the last photo, for a look from outside */

static uint32_t min(uint32_t a, uint32_t b) { return a < b ? a : b; }
static uint32_t word(const uint8_t *p) { return p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24; }
static uint32_t half(const uint8_t *p) { return p[0] | (uint32_t)p[1] << 8; }
static void add(uint16_t *p, uint32_t v) { v += *p; *p = (uint16_t)(v > 65535u ? 65535u : v); }

/* The light that makes code c, in 1/16. */
static uint32_t net(uint32_t c) {
    const uint32_t i = c >> 8;
    return i >= 16u ? k_net[16] : k_net[i] + ((uint32_t)(k_net[i + 1u] - k_net[i]) * (c & 255u) >> 8);
}

typedef struct {
    uint32_t w, h;                                          /* the part of the sensor that the JPEG shows */
    uint32_t unit;                                          /* RAW value of a light of 1, 1/4096. There is less exposure for DR200, */
    uint32_t back;                                          /* 400 and 800. At the highest ISO stock multiplies after us. And 1/16 back */
    uint32_t to_r, to_b;                                    /* white balanced light to R and B samples, 1/4096 */
    uint32_t of_r, of_b;                                    /* and back */
    uint32_t black;
} Photo;

static void shown(const uint8_t *job, Photo *p) {
    static const uint16_t k_shape[7][2] = { { 11648, 8736 }, { 11648, 7768 }, { 11648, 6552 }, { 8736, 8736 },
        { 11648, 4304 }, { 10928, 8736 }, { 10192, 8736 } };
    const uint32_t shape = job[0x8DA] < 7u ? job[0x8DA] : 0u, window = gfx_r64_window(job);
    const uint32_t cut = gfx_r64_wide_height(job, 0);
    p->w = k_shape[shape][0];
    p->h = cut ? (job[0x8D8] ? 4992u : cut) : k_shape[shape][1];
    if (window) { p->w = p->w * window / 11648u; p->h = p->h * window / 11648u; }
}
static void look(const uint8_t *job, const uint32_t black[4], Photo *p) {
    const uint32_t dr = job[0xE1C];
    shown(job, p);
    const uint32_t stops = dr == 2u ? 1u : dr == 3u ? 2u : dr == 4u && job[0x401D] == 4u ? 3u : 0u;     /* as in pro_uhdr_live.inc */
    uint32_t more = word(job + 0x4150);                     /* in percent */
    if (more - 100u > 12700u) more = 100u;
    p->unit = (409600u >> stops) / more; p->back = (more << stops) * 16u / 100u;
    /* The white balance of this photo, G, R and B, that 2.13 also writes into a RAF (tag 0xF00D). Its later result (0xF00E) comes
     * with the JPEG. In the sample behind r64_light.inc the two are 1.6 % apart. */
    uint32_t g = half(job + 0x1B3E), r = half(job + 0x1B40), b = half(job + 0x1B42);
    if (g - 64u > 4032u || r < g / 2u || b < g / 2u || r > 8u * g || b > 8u * g) { g = 302u; r = 516u; b = 574u; }
    p->to_r = (4096u * g + r / 2u) / r; p->to_b = (4096u * g + b / 2u) / b;
    p->of_r = (4096u * r + g / 2u) / g; p->of_b = (4096u * b + g / 2u) / g;
    p->black = (black[0] + black[1] + black[2] + black[3] + 2u) / 4u;
}

#include "r31_grain.inc"

/* ---- Date ---- */
static uint32_t two(const uint8_t *p) {
    const uint32_t a = p[0] - (uint32_t)'0', b = p[1] - (uint32_t)'0';
    return a < 10u && b < 10u ? a * 10u + b : 1000u;
}
#include "r64_clock.inc"
static uint32_t date_label(const uint8_t *job, uint32_t zone, char out[DATE_CHARS]) {
    return clock_text(job + 0x3384, job + 0x5E36, zone, out);
}

/* Squared distance to the strokes of a glyph, in 1/160 of its height. */
static int32_t squared(int32_t x) { return x * x; }
static int32_t outside(int32_t v, int32_t a, int32_t b) { return v < a ? a - v : v > b ? v - b : 0; }
static int32_t closer(int32_t a, int32_t b) { return a < b ? a : b; }
static int32_t hor(int32_t x, int32_t y, int32_t x1, int32_t x2, int32_t y1) {
    return squared(outside(x, x1, x2)) + squared(outside(y, y1 - 5, y1 + 5));
}
static int32_t vert(int32_t x, int32_t y, int32_t x1, int32_t y1, int32_t y2) {
    return squared(outside(x, x1 - 5, x1 + 5)) + squared(outside(y, y1, y2));
}
static int32_t diagonal(int32_t x, int32_t y) {             /* the two short ones of the M */
    const int32_t dot = (x - 13) * 35 + (y - 16) * 61;
    if (dot < 0) return squared(x - 13) + squared(y - 16);
    if (dot > 4946) return squared(x - 48) + squared(y - 77);
    return squared((x - 13) * 61 - (y - 16) * 35) / 4946;
}
#include "r64_letters.inc"
static int32_t distance(char ch, int32_t x, int32_t y) {
    static const uint8_t k_seven[10] = { 63, 6, 91, 79, 102, 109, 125, 7, 127, 111 };
    int32_t d = 3000;
    if (x < -36 || x > 132 || y < -36 || y > 196) return d;
    if (ch == '.') return squared(outside(x, 21, 26)) + squared(outside(y, 143, 148));
    if (ch == ':') return squared(outside(x, 21, 26)) + squared(closer(outside(y, 45, 50), outside(y, 110, 115)));
    if (ch == '-') return hor(x, y, 13, 83, 80);
    if (ch == '/') return squared(outside(3*x + y, 208, 240)) / 10 + squared(outside(y, 8, 152));
    if (ch == 'G') {
        d = closer(hor(x, y, 14, 80, 13), hor(x, y, 14, 83, 147));
        d = closer(d, vert(x, y, 13, 14, 146));
        d = closer(d, vert(x, y, 83, 86, 146));
        return closer(d, hor(x, y, 53, 84, 86));
    }
    if (ch == 'M') {
        d = closer(vert(x, y, 13, 12, 148), vert(x, y, 83, 12, 148));
        return closer(d, closer(diagonal(x, y), diagonal(96 - x, y)) * 3 / 5);
    }
    if (ch == 'T') return closer(hor(x, y, 5, 91, 13), vert(x, y, 48, 17, 148));
    if (ch < '0' || ch > '9') return ch >= 'A' && ch <= 'Z' ? city_stroke(ch,x,y) : d;
    const uint32_t on = k_seven[(uint32_t)(ch - '0')];
    if (on & 1u) d = hor(x, y, 10, 84, 13);
    if (on & 2u) d = closer(d, vert(x, y, 83, 10, 76));
    if (on & 4u) d = closer(d, vert(x, y, 83, 84, 149));
    if (on & 8u) d = closer(d, hor(x, y, 10, 84, 147));
    if (on & 16u) d = closer(d, vert(x, y, 13, 84, 149));
    if (on & 32u) d = closer(d, vert(x, y, 13, 10, 76));
    if (on & 64u) d = closer(d, hor(x, y, 13, 83, 80));
    if (ch == '7') d = closer(d, vert(x, y, 13, 9, 74));    /* its small flag is there on a print, not on the display */
    return d;
}
/* Code of the light at that distance on black: a core and its spill. */
static uint32_t shine(int32_t d, int32_t aa, uint32_t mono) {
    const int32_t inner = squared(8 - aa), outer = squared(8 + aa);
    const uint32_t t = d <= inner ? 256u : d >= outer ? 0u : (uint32_t)((outer - d) * 256 / (outer - inner));
    const uint32_t core = (t * t * (768u - 2u * t) + 32768u) >> 16, halo = 41000u / ((uint32_t)d + 330u) - 21u;
    const uint32_t spill = mono ? 245u * (halo / 2u) : 255u * halo;
    return (((spill + 128u) >> 8) * (256u - core) + (mono ? 250u : 255u) * core + 128u) >> 8;
}

/* ---- Lens ---- */
/* Stock's table: two scales, always the same, with 4096 for 1, what other corrections need, and 31 factors in 16.16, even in the
 * squared radius. */
static struct { uint16_t scale[8]; uint32_t other, step[31]; } s_table;
_Static_assert(sizeof s_table == 0x90, "stock's");
#ifndef R64_MARKS_HOST
/* Stock asks for it when it scales the picture, and so do we, in the same way (0x0229D458 and 0x022AD700). The photo's record has
 * room for the factors too, but until then they are all 1. */
static uint32_t ask_stock(const uint8_t *job) {
    static uint32_t s_zones[0x28C / 4];
    const uint32_t lens = word(job + 0xE14), adapter = job[0x5D68] ? 7u - job[0x5D69] : 0u;
    if (!((uint32_t (*)(const uint8_t *, uint32_t))0x022AD974u)(job, 0u)) return 0u;
    for (uint32_t i = 0u; i < sizeof s_zones / 4u; ++i) ((volatile uint32_t *)s_zones)[i] = 0u;
    ((void (*)(uint32_t, uint32_t, uint32_t, int32_t, int32_t, int32_t, void *, void *))0x021D22DCu)(
        adapter - 1u < 6u ? adapter : 0u, 0u, lens, (int16_t)half(job + 0x4024), ((int32_t (*)(uint32_t))0x013334ECu)(lens),
        ((int32_t (*)(uint32_t))0x01333558u)(lens), s_zones, &s_table);
    return 1u;
}
#endif
R64Lens gfx_r64_lens(const uint8_t *job) {
    R64Lens l = { 0, 0u };
    if (!ask_stock(job)) return l;
    uint32_t same = s_table.scale[0] == 4096u, odd = s_table.scale[0] - 3482u > 1228u;      /* 0.85 to 1.15 */
    for (uint32_t i = 0u; i < 31u; ++i) {
        same &= s_table.step[i] == 65536u;
        odd |= s_table.step[i] - 55706u > 19660u;
    }
    if (same) return l;
    l.step = s_table.step;
    l.scale = odd ? 0u : s_table.scale[0];
    return l;
}
int32_t gfx_r64_stretch(const R64Lens *l, int32_t x, int32_t y) {
    if (!l->scale) return 65536;
    const uint32_t t = (uint32_t)((uint64_t)((uint32_t)(x * x + y * y) >> 4) * 31119u >> 16), i = min(t >> 16, 29u);
    const int32_t a = (int32_t)l->step[i], b = (int32_t)l->step[i + 1u];
    return (a + ((b - a) * (int32_t)(min(t - (i << 16), 65535u) >> 2) >> 14)) * (int32_t)l->scale >> 12;
}
static int32_t shrink(const R64Lens *l, int32_t x, int32_t y) {                 /* the other way, for a place in the picture here */
    int32_t k = 65536;
    for (uint32_t i = 0u; l->scale && i < 3u; ++i) k = (int32_t)(0xFFFFFFFFu / (uint32_t)gfx_r64_stretch(l, x * k >> 16, y * k >> 16));
    return k;
}

/* Low in the right corner with the camera held level, as a date back prints: 8 % from the edges, 0.5 mm high on 35 mm film. It stays
 * there when the camera is turned. Returns its height, x and y are its first corner from the centre of the JPEG. */
enum { ADVANCE = 2834 };                 /* Original 20-character reference used by the desktop preview. */
#ifdef ACTIVE_DIAL
static const uint16_t k_start[] = {
    0, 155, 310, 465, 620, 728, 883, 1038, 1146, 1301, 1456, 1578, 1733, 1888, 1996, 2151, 2306, 2428, 2583, 2738, 2893
};
_Static_assert(sizeof k_start / sizeof k_start[0] == DATE_CHARS, "one position per character");
#endif
static uint32_t date_place(const Photo *p, const char *label, int32_t *x, int32_t *y, int32_t *wide,
                           uint16_t *start) {
    /* Every imprint ends in a digit or a letter. Exclude its 59-unit
     * trailing space. The gain mask and the print use exactly this width. */
    uint32_t advance = 0u;
    for (uint32_t i = 0u; i < DATE_CHARS; ++i) {
        const char c = label[i];
        if (start) start[i] = (uint16_t)advance;
        if (c) advance += c == ' ' ? 122u : (c == '.' || c == ':') ? 108u : 155u;
    }
    const uint32_t size = (min(p->w, p->h) + 24u) / 48u;
    if (!size || !advance) return 0u;
    const uint32_t extent = ((advance - 59u) * size + 159u) / 160u;
    *wide = (int32_t)extent;
    *x = (int32_t)(p->w - p->w * 8u / 100u - extent) - (int32_t)(p->w / 2u);
    *y = (int32_t)(p->h - p->h * 8u / 100u - size) - (int32_t)(p->h / 2u);
    return size;
}
uint32_t gfx_r64_date_box(const uint8_t *job, int32_t box[4]) {
    const R64Shot *s = gfx_r64_shot(job);
    Photo p;
    int32_t wide;
    char label[DATE_CHARS];
    if (!s || !(s->done & R64_MARK_DATE) || !date_label(job, (uint32_t)s->style << 8 | s->zone, label)) return 0u;
    shown(job, &p);
    const int32_t size = (int32_t)date_place(&p, label, &box[0], &box[1], &wide, 0), edge = size / 4 + 2;
    if (!size) return 0u;
    box[2] = box[0] + wide + edge; box[3] = box[1] + size + edge;
    box[0] -= edge; box[1] -= edge;
    return 1u;
}
/* 1: all of it is there. */
static uint32_t print_date(const uint8_t *job, const Photo *p, const char *label, uint32_t mono) {
    int32_t x, y, wide, lo[2] = { 1 << 20, 1 << 20 }, hi[2] = { 0, 0 };
    uint16_t start[DATE_CHARS];
    const int32_t size = (int32_t)date_place(p, label, &x, &y, &wide, start);
    if (!size) return 0u;
    const int32_t edge = size / 4 + 2, unit = (160 << 16) / size;
    const R64Lens l = gfx_r64_lens(job);
    const int32_t aa = closer(8, 3 + 64 / size);
    for (uint32_t i = 0u; i < 4u; ++i) {                    /* the corners in the picture here */
        const int32_t a = i & 1u ? x + wide + edge : x - edge, b = i & 2u ? y + size + edge : y - edge, m = gfx_r64_stretch(&l, a, b);
        const int32_t at[2] = { CX + (a * m >> 16), CY + (b * m >> 16) };
        for (uint32_t j = 0u; j < 2u; ++j) {
            lo[j] = closer(lo[j], at[j]);
            if (at[j] > hi[j]) hi[j] = at[j];
        }
    }
    if (lo[0] < 0 || lo[1] < 0 || hi[0] > 11656 || hi[1] > 8744 || hi[0] - (lo[0] & ~1) >= 8192) return 0u;
    /* The directly addressed RAW can be returned to the pool. Guard the pair of date strips as one short write.
     * In a mapped window pro_mf_row checks the mapping itself. It needs no extra stock allocation or lock. */
    const uint32_t direct = !word(job + 0x38);
    struct LiveHold hold;
    if (direct) {
        for (uint32_t i = 0u; i < sizeof hold / 4u; ++i) ((volatile uint32_t *)&hold)[i] = 0u;
        live_row(&hold, job + 0x2C, 0x1Bu, 1u, word(job + 0x48));
    }
    enum { STEP = 64 };
    for (int32_t v = lo[1] & ~1; v <= hi[1]; v += 2) {
        if (direct && live_take(&hold)) return 0u;
        uint16_t *a = pro_mf_row((uint32_t)v), *b = pro_mf_row((uint32_t)v + 1u);       /* G B G B, R G R G */
        if (!a || !b) { if (direct) live_put(0, 0u); return 0u; }
        const int32_t down = v + 1 - CY;
        uint32_t k = 0u;
        int32_t here = 0, next = shrink(&l, (lo[0] & ~1) + 1 - CX, down);
        const int32_t from = lo[0] & ~1;
        int32_t u = from;
        for (int32_t n = 0; u <= hi[0]; u += 2, ++n) {
            if (!(n % (STEP / 2))) { here = next; next = shrink(&l, u + STEP + 1 - CX, down); }
            const int32_t f = here + (next - here) * (n % (STEP / 2)) / (STEP / 2);
            const int32_t gx = (((u + 1 - CX) * f >> 13) - x * 8) * unit >> 19, gy = ((down * f >> 13) - y * 8) * unit >> 19;
            while (k + 1u < DATE_CHARS && gx > start[k] + 132) ++k;
            int32_t dist = distance(label[k], gx - start[k], gy);
            if (k + 1u < DATE_CHARS && gx >= start[k + 1u] - 36) dist = closer(dist, distance(label[k + 1u], gx - start[k + 1u], gy));
            if (dist >= 1600) continue;
            /* The matrices of the films, which come later, take green off. With 17/64 all of them show orange. */
            const uint32_t light = net(shine(dist, aa, mono) << 4) * p->unit >> 12, green = mono ? light : light * 17u >> 6;
            if (!pro_mf_mark_owned()) break;
            add(b + u, light * p->to_r >> 12);
            add(a + u, green);
            add(b + u + 1, green);
            if (mono) add(a + u + 1, light * p->to_b >> 12);
        }
        pro_mf_row_done(a + from, (uint32_t)(u - from));
        pro_mf_row_done(b + from, (uint32_t)(u - from));
        const uint32_t ok = u > hi[0] && pro_mf_mark_owned();
        if (direct) live_put(0, 0u);
        if (!ok) return 0u;
    }
    return 1u;
}

/* ---- Glow of 800T ---- */
/* Light goes through this film without its dark layer, comes back from behind and mostly meets the red layer. Cells of 8 x 8
 * samples say how bright a source each is. That is spread with a near kernel, and with a far one over cells twice as wide,
 * minus what is there anyway, so an even field and the inside of a lamp stay as they are. */
enum { CELL = 8, COLS = 1456, ROWS = 1092, PAD = 16,        /* cells beyond each edge that repeat the last one. More than any radius */
       HEAD = 64, WIDE = HEAD + 2 * (COLS + PAD), HALF = 1600, AREA = WIDE * (ROWS + 2 * PAD), SMALL = HALF * (ROWS / 2 + 2 * PAD),
       WORK = 3 * AREA + 2 * SMALL, KIND = 0x2B, SUB = 0x5F, OWNER = 0x13 };    /* the block of pro_uhdr_live.inc, given back before */
_Static_assert(HEAD + COLS + 2 * PAD <= HALF && !(WIDE % 64) && !(HALF % 64) && WORK <= 0x1000000, "work area");
/* A map of light, 64 for each code. Every row begins with its first and last cell in use. */
typedef struct { uint8_t *at; uint32_t pitch, cols, rows; } Map;
typedef struct { uint32_t lo, hi; } Span;
static uint16_t *row_of(const Map *m, uint32_t y) { return (uint16_t *)(void *)(m->at + (PAD + y) * m->pitch); }
static uint16_t *cells(const Map *m, uint32_t y) { return row_of(m, y) + HEAD / 2; }
static Span span_of(const Map *m, uint32_t y, uint32_t r) { /* of row y and the r above and below. lo > hi: nothing there */
    Span s = { COLS, 0u };
    for (uint32_t i = y - min(y, r), end = min(y + r, m->rows - 1u); i <= end; ++i) {
        const uint16_t *h = row_of(m, i);
        if (h[0] > h[1] || h[1] >= m->cols) continue;
        s.lo = min(s.lo, h[0]);
        if (h[1] > s.hi) s.hi = h[1];
    }
    return s;
}
static Span wider(Span s, uint32_t r, uint32_t cols) {
    if (s.lo <= s.hi) { s.lo -= min(s.lo, r); s.hi = min(s.hi + r, cols - 1u); }
    return s;
}
/* The end of a row: nothing outside its span, its edges and its head. */
static void close_row(const Map *m, uint32_t y, Span s) {
    uint16_t *c = cells(m, y);
    for (uint32_t x = 0u; x < m->cols; ++x) if (x < s.lo || x > s.hi) c[x] = 0u;
    for (uint32_t x = 1u; x <= PAD; ++x) { c[-(int32_t)x] = c[0]; c[m->cols - 1u + x] = c[m->cols - 1u]; }
    row_of(m, y)[0] = (uint16_t)s.lo; row_of(m, y)[1] = (uint16_t)s.hi;
    live_put((const uint8_t *)row_of(m, y), m->pitch);
}

/* 0 to 255 between two codes, smooth at both ends. scale: 65536 / their distance */
static uint32_t bright(uint32_t v, uint32_t start, uint32_t scale) {
    if (v <= start) return 0u;
    const uint32_t f = (v - start) * scale >> 8;
    return f >= 256u ? 255u : f * f * (768u - 2u * f) * 255u >> 24;
}
/* A blue sky alone is no source. Tungsten and strong red or green light are, a little. */
static uint32_t source(uint32_t r, uint32_t g, uint32_t b) {
    uint32_t t = bright((54u * r + 183u * g + 19u * b + 128u) >> 8, 208u, 1490u);
    const uint32_t tungsten = bright((r * 5u + g * 3u + 4u) >> 3, 216u, 1772u);
    if (tungsten > t) t = tungsten;
    const uint32_t neon = (bright(r, 229u, 2521u) * 81u + bright(g, 239u, 4096u) * 36u + 128u) >> 8;
    return neon > t ? neon : t;
}
static uint32_t code(uint32_t raw, const Photo *p, uint32_t gain) {
    raw = raw > p->black ? raw - p->black : 0u;
    return k_code[min((min(raw * gain >> 12, 65535u) * p->back >> 4) >> 9, 127u)];
}

/* The next four words of a row, all in one. */
static uint32_t next_four(const uint32_t **row) {
    const uint32_t *p = *row;
    uint32_t all;
#ifdef __arm__
    __asm__("ldmia %1!, {r4-r7}\n\torr %0, r4, r5\n\torr r6, r6, r7\n\torr %0, %0, r6"
            : "=&r"(all), "+r"(p) : "m"(*(const uint32_t (*)[4])p) : "r4", "r5", "r6", "r7");
#else
    all = p[0] | p[1] | p[2] | p[3];
    p += 4;
#endif
    *row = p;
    return all;
}
/* 1: no light in the picture, 0: gone, 2: there is some. */
static uint32_t find_lights(const Photo *p, const Map *m, uint32_t left, uint32_t top, struct LiveHold *hold) {
    /* Below the first two no sample reaches the thresholds of source(), whatever B is: codes 190 and 216. From the others on, 253,
     * it is a full source. */
    const uint32_t dim_g = (16384u * p->unit >> 12) + p->black, dim_r = ((22016u * p->unit >> 12) * p->to_r >> 12) + p->black,
                   full_g = (44000u * p->unit >> 12) + p->black, full_r = ((44000u * p->unit >> 12) * p->to_r >> 12) + p->black;
    uint32_t mask = 0x8000u, any = 0u;
    while (mask > min(dim_g, dim_r)) mask >>= 1;
    mask = 0x10000u - mask;                                 /* the bits of a sample that is not below that power of two */
    for (uint32_t i = 0u; i < m->rows; ++i) {
        const uint32_t *line[4];                            /* rows 0, 1, 4 and 5 of the eight: G B, R G. Two samples a word */
        for (uint32_t j = 0u; j < 4u; ++j) {
            const uint16_t *at = pro_mf_row(top + i * CELL + (j & 1u) + (j >> 1) * 4u);
            if (!at) return 0u;
            line[j] = (const uint32_t *)(const void *)(at + left);
        }
        uint16_t *out = cells(m, i);
        Span s = { COLS, 0u };
        if (live_take(hold)) return 0u;
        for (uint32_t c = 0u; c < m->cols; ++c) {
            uint32_t sum = 0u, peak = 0u;
            out[c] = 0u;
            if (!((next_four(&line[0]) | next_four(&line[1]) | next_four(&line[2]) | next_four(&line[3])) & mask)) continue;
            for (uint32_t j = 0u; j < 8u; ++j) {
                const uint32_t *at = line[j >> 2 << 1] - 4, *below = line[(j >> 2 << 1) + 1u] - 4;
                const uint32_t a = at[j & 3u], b = below[j & 3u], g = a & 65535u, r = b & 65535u;
                if (g < dim_g && r < dim_r) continue;
                const uint32_t v = g >= full_g && r >= full_r ? 255u : source(code(r, p, p->of_r), code((g + (b >> 16)) / 2u, p, 4096u), code(a >> 16, p, p->of_b));
                sum += v;
                if (v > peak) peak = v;
            }
            uint32_t v = (sum + 4u) >> 3;
            v = min(255u, v + min((peak - min(peak, v) + 4u) / 8u, v / 2u));    /* a small lamp counts a bit more */
            if (!v) continue;
            out[c] = (uint16_t)(v * 64u);
            s.lo = min(s.lo, c); s.hi = c;
        }
        any |= s.lo <= s.hi;
        close_row(m, i, s);
    }
    return 1u + any;
}
static uint32_t halve(const Map *from, const Map *to, struct LiveHold *hold) {
    for (uint32_t y = 0u; y < to->rows; ++y) {
        const uint16_t *a = cells(from, 2u * y), *b = cells(from, 2u * y + 1u);
        uint16_t *out = cells(to, y);
        if (live_take(hold)) return 0u;
        Span s = span_of(from, 2u * y, 1u);
        if (s.lo <= s.hi) { s.lo /= 2u; s.hi /= 2u; }
        for (uint32_t x = s.lo; x <= s.hi; ++x) out[x] = (uint16_t)(((uint32_t)a[2u * x] + a[2u * x + 1u] + b[2u * x] + b[2u * x + 1u] + 2u) >> 2);
        close_row(to, y, s);
    }
    return 1u;
}
/* One direction of a kernel with radius r over a map. */
static uint32_t blur(const Map *from, const Map *to, uint32_t down, const uint16_t *w, uint32_t r, struct LiveHold *hold) {
    const uint32_t step = down ? from->pitch / 2u : 1u;
    if (down) for (uint32_t i = 1u; i <= r; ++i) {          /* the first and the last row count for all beyond them */
        const uint32_t *a = (const uint32_t *)(const void *)row_of(from, 0u), *b = (const uint32_t *)(const void *)row_of(from, from->rows - 1u);
        uint32_t *up = (uint32_t *)(void *)row_of(from, 0u - i), *low = (uint32_t *)(void *)row_of(from, from->rows - 1u + i);
        if (live_take(hold)) return 0u;
        for (uint32_t x = 0u; x < from->pitch / 4u; ++x) ((volatile uint32_t *)up)[x] = a[x];
        live_put((const uint8_t *)up, from->pitch);
        if (live_take(hold)) return 0u;
        for (uint32_t x = 0u; x < from->pitch / 4u; ++x) ((volatile uint32_t *)low)[x] = b[x];
        live_put((const uint8_t *)low, from->pitch);
    }
    for (uint32_t y = 0u; y < to->rows; ++y) {
        if (live_take(hold)) return 0u;
        const Span s = down ? span_of(from, y, r) : wider(span_of(from, y, 0u), r, from->cols);
        const uint16_t *in = cells(from, y) + s.lo;
        uint16_t *out = cells(to, y);
        for (uint32_t x = s.lo; x <= s.hi; ++x, ++in) {
            const uint16_t *a = in, *b = in, *k = w;
            uint32_t v = *in * (uint32_t)*k + 8192u;
            for (uint32_t i = r; i; --i) { a -= step; b += step; v += ((uint32_t)*a + *b) * *++k; }
            out[x] = (uint16_t)(v >> 14);
        }
        close_row(to, y, s);
    }
    return 1u;
}
/* near becomes the light that is added, in RAW values. */
static uint32_t mix(const Photo *p, const Map *lights, const Map *near, const Map *far, uint32_t amount, struct LiveHold *hold) {
    for (uint32_t y = 0u; y < near->rows; ++y) {
        const uint32_t i = y / 2u, other = y & 1u ? min(i + 1u, far->rows - 1u) : i - min(i, 1u);
        const uint16_t *here = cells(lights, y), *f = cells(far, i), *g = cells(far, other);
        uint16_t *out = cells(near, y);
        if (live_take(hold)) return 0u;
        Span s = span_of(near, y, 0u), t = span_of(far, i, 1u), n = { COLS, 0u };
        if (t.lo <= t.hi) {
            t.lo -= min(t.lo, 1u);
            s.lo = min(s.lo, 2u * t.lo);
            if (2u * t.hi + 3u > s.hi) s.hi = min(2u * t.hi + 3u, near->cols - 1u);
        }
        for (uint32_t x = s.lo; x <= s.hi; ++x) {
            const int32_t j = (int32_t)(x / 2u), k = x & 1u ? j + 1 : j - 1;
            const uint32_t own = here[x], a = out[x], b = (9u * f[j] + 3u * ((uint32_t)g[j] + f[k]) + g[k] + 8u) >> 4;
            const uint32_t light = ((a > own ? a - own : 0u) * 61u + (b > own ? b - own : 0u) * 39u + 50u) / 100u;
            out[x] = 0u;
            if (!light) continue;
            const uint32_t v = net((amount * 16u * light + (light + 4352u) / 2u) / (light + 4352u)) * p->unit >> 12;
            out[x] = (uint16_t)v;
            if (v) { n.lo = min(n.lo, x); n.hi = x; }
        }
        close_row(near, y, n);
    }
    return 1u;
}
/* Two samples at once, and never past white. */
static uint32_t add_two(uint32_t a, uint32_t b) {
#ifdef __arm__
    __asm__("uqadd16 %0, %0, %1" : "+r"(a) : "r"(b));
    return a;
#else
    const uint32_t lo = (a & 65535u) + (b & 65535u), hi = (a >> 16) + (b >> 16);
    return min(lo, 65535u) | min(hi, 65535u) << 16;
#endif
}
/* Keep the list lock for at most 512 cells (two 4096-sample strips, 16 KiB together). The two rows
 * share an interpolation. Only the range actually visited is handed back, even on a mid-strip stop. */
static uint32_t glow_strip(const Photo *p, const Map *m, uint32_t left, uint32_t y, uint32_t at, uint32_t down, Span s) {
    uint16_t *ra = pro_mf_row(y), *rb = pro_mf_row(y + 1u);
    if (!ra || !rb) return 0u;
    const uint16_t *a = cells(m, at) + s.lo, *b = down ? cells(m, at + 1u) + s.lo : a;
    uint32_t *q = (uint32_t *)(void *)(ra + left + s.lo * CELL), *r = (uint32_t *)(void *)(rb + left + s.lo * CELL);
    uint32_t v0 = a[-1] * (8u - down) + b[-1] * down, v1 = a[0] * (8u - down) + b[0] * down;
    uint32_t c = s.lo;
    for (; c <= s.hi; ++c, q += 4, r += 4) {
        ++a; ++b;
        const uint32_t v2 = *a * (8u - down) + *b * down;
        if (v0 | v1 | v2) {
            if (!pro_mf_mark_owned()) break;
            const uint32_t light[4] = { (3u * v0 + 5u * v1) >> 6, (v0 + 7u * v1) >> 6, (7u * v1 + v2) >> 6, (5u * v1 + 3u * v2) >> 6 };
            for (uint32_t k = 0u; k < 4u; ++k) {
                /* The matrix of film 12 comes later. It takes green off and adds blue. This comes out red with it, not pink. */
                const uint32_t green = light[k] * 737u >> 12;
                q[k] = add_two(q[k], green);
                r[k] = add_two(r[k], (light[k] * p->to_r >> 12) | green << 16);
            }
        }
        v0 = v1; v1 = v2;
    }
    const uint32_t first = left + s.lo * CELL, count = (c - s.lo) * CELL;
    pro_mf_row_done(ra + first, count);
    pro_mf_row_done(rb + first, count);
    return c > s.hi && pro_mf_mark_owned();
}
static uint32_t add_glow(const Photo *p, const Map *m, uint32_t left, uint32_t top, struct LiveHold *hold) {
    for (uint32_t i = 0u; i < m->rows * CELL / 2u; ++i) {
        const uint32_t t = 2u * i + 1u < CELL / 2u ? 0u : 2u * i + 1u - CELL / 2u, at = t / CELL, down = at + 1u < m->rows ? t % CELL : 0u;
        if (live_take(hold)) return 0u;
        Span s = span_of(m, at, 0u);
        if (down) {
            const Span n = span_of(m, at + 1u, 0u);
            if (n.lo <= n.hi) { s.lo = min(s.lo, n.lo); if (n.hi > s.hi) s.hi = n.hi; }
        }
        if (s.lo > s.hi) { live_put(0, 0u); continue; }
        s = wider(s, 1u, m->cols);
        const uint32_t last = s.hi;
        for (;;) {
            s.hi = min(s.lo + 511u, last);
            const uint32_t ok = glow_strip(p, m, left, top + 2u * i, at, down, s);
            live_put(0, 0u);
            if (!ok) return 0u;
            if (s.hi == last) break;
            s.lo = s.hi + 1u;
            if (live_take(hold)) return 0u;
        }
    }
    return 1u;
}

static uint32_t glow_with(const uint8_t *job, const Photo *p, uint8_t *work, struct LiveHold *hold) {
    /* Width of the long side on film: 36 mm for a single photo and for 135, then 645, 66, 67, 68 and 69, in 1/100 um of 8 samples */
    static const uint32_t k_film[9] = { 28800000u, 28800000u, 44800000u, 44800000u, 52266400u, 59733600u, 67200000u, 89600000u, 134400000u };
    const uint32_t format = r64_roll() && !job[0x935] ? r64_roll_format() : 0u, along = p->w > p->h ? p->w : p->h;
    const uint32_t pitch = k_film[format < 9u ? format : 0u] / along;
    /* Two percent more on each side: distortion moves light into the picture. */
    const uint32_t cols = min((p->w + p->w / 50u + 30u) / (2u * CELL) * 2u, COLS), rows = min((p->h + p->h / 50u + 30u) / (2u * CELL) * 2u, ROWS);
    const uint32_t left = (CX - cols * CELL / 2u) & ~1u, top = (CY - rows * CELL / 2u) & ~1u;
    const Map lights = { work, WIDE, cols, rows }, half_done = { work + AREA, WIDE, cols, rows }, near = { work + 2 * AREA, WIDE, cols, rows },
              small = { work + 3 * AREA, HALF, cols / 2u, rows / 2u }, small_done = { work + AREA, HALF, cols / 2u, rows / 2u },
              far = { work + 3 * AREA + SMALL, HALF, cols / 2u, rows / 2u };
    uint32_t t = 0u;
    while (t + 1u < sizeof k_glow / sizeof k_glow[0] && k_glow[t].pitch + (uint32_t)k_glow[t + 1u].pitch < 2u * pitch) ++t;
    const uint32_t r = k_glow[t].near, s = k_glow[t].far;
    const uint16_t *w = k_weight + k_glow[t].at, *v = w + r + 1u;
    const uint32_t film = gfx_r64_film(job);
    const uint32_t amount = r31_halation(film); /* 50D, 400D, 800T */
    const uint32_t found = find_lights(p, &lights, left, top, hold);
    if (found < 2u) return found;
    return blur(&lights, &half_done, 0u, w, r, hold) && blur(&half_done, &near, 1u, w, r, hold) && halve(&lights, &small, hold) &&
           blur(&small, &small_done, 0u, v, s, hold) && blur(&small_done, &far, 1u, v, s, hold) &&
           mix(p, &lights, &near, &far, format < R64_645 ? amount : (amount * 159u + 128u) >> 8, hold) && add_glow(p, &near, left, top, hold);
}
#ifndef R64_MARKS_HOST
static uint32_t glow(const uint8_t *job, const Photo *p) {
    const uint8_t *tag = job + 0x2C;
    const uint32_t raw = word(job + 0x48);
    uint32_t done = 0u;
    ProMemBlock b;
    ProMemWindow w;
    if (!pro_mem_shot_take(PRO_MEM_UHDR, tag, SUB, &b)) return 0u;
    /* As in live_produce: with a RAW below 0x86000000 we open no window of our own. */
    if ((word(job + 0x4C) || raw >= 0x86000000u || b.pa < 0x86000000u) && pro_mem_open(PRO_MEM_UHDR, &b, WORK, OWNER, &w)) {
        struct LiveHold hold;
        for (uint32_t i = 0u; i < sizeof hold / 4u; ++i) ((volatile uint32_t *)&hold)[i] = 0u;
        live_row(&hold, tag, KIND, SUB, b.pa);
        if (!word(job + 0x38)) live_row(&hold, tag, 0x1Bu, 1u, raw);
        done = glow_with(job, p, (uint8_t *)(uintptr_t)w.va, &hold);
        pro_mem_close(PRO_MEM_UHDR, &b, WORK, &w);
    }
    pro_mem_shot_give(PRO_MEM_UHDR, tag, SUB);
    return done;
}

/* ---- One photo ---- */
uint32_t gfx_r64_marks(const uint8_t *job) {
    const R64Shot *s = job[0x935] || job[0x906] ? 0 : gfx_r64_shot(job);        /* converted in Playback, or with a RAW file */
    return s ? s->marks & R31_MARKS : 0u;
}
uint32_t gfx_r64_unmarked(const uint8_t *job) {
    const R64Shot *s = gfx_r64_shot(job);
    return s ? gfx_r64_marks(job) & ~(uint32_t)s->done : 0u;
}

/* CLARITY can have a second JPEG made of the same picture. Then everything is in it already. */
void gfx_r64_expose(const uint8_t *job, const uint32_t *d, const uint32_t *stack, uint32_t lr) {
    const uint32_t want = gfx_r64_marks(job);
    uint32_t black[4], done = 0u;
    if (!want) return;
    R64Shot *s = gfx_r64_shot(job);
    if (!s || s->lit == d[2]) return;
    g_r64_marks.want = want;
    g_r64_marks.start = TICKS;
    const uint32_t why = pro_mf_begin(job, d, stack, lr, black);
    if (!why) {
        Photo p;
        look(job, black, &p);
        s->done = 0u;
        s->lit = d[2];
        if (want & R64_MARK_GLOW && glow(job, &p)) done = R64_MARK_GLOW;
        g_r64_marks.glow = TICKS;
        if (want & R31_MARK_GRAIN) {
            R31Grain grain;
            const uint32_t seed = word(job + 0x2C) ^ word(job + 0x3384 + 15) ^ (g_r64_marks.photos * 0x85ebca77u);
            const uint32_t format = s->flags & R64_SHOT_ROLL ? r64_roll_format() : 0u;
            if (gfx_r31_grain_model(s->film, &grain) && grain_with(job, &p, &grain, format, r31_look(s), seed))
                done |= R31_MARK_GRAIN;
        }
        char label[DATE_CHARS];
        if (want & R64_MARK_DATE && date_label(job, (uint32_t)s->style << 8 | s->zone, label) &&
            print_date(job, &p, label, r31_bw(s->film))) done |= R64_MARK_DATE;
        s->done = (uint8_t)done;
        pro_mf_end();
    }
    g_r64_marks.stop = TICKS;
    g_r64_marks.why = why;
    g_r64_marks.done = done;
    ++g_r64_marks.photos;
}
#endif

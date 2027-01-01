/* SPDX-License-Identifier: GPL-2.0-only */
/* HDR gain map at a quarter of the photo's width and height, for GFX100S 2.13.
 *
 * R6.3 has one at an eighth, always of the whole frame. The one here covers the part of the sensor that the JPEG shows, so it also
 * fits a digital crop and the 35 mm frame of a 135 roll. Samples, codes and the help for weak light are those of sensor64.c in
 * the R6.4 library: eight green samples of 4 x 4 make a cell, and its two bytes are 1 plus the light and the code of the gain.
 *
 * A single photo of size L or M gets a quarter. Series stay with R6.3 and an eighth, so they are saved as fast as before, and as
 * before only those with a RAW file have a map at all. An eighth is for size S too: it is more than a third of that file. From a
 * crop of 2 x on, an eighth has a cell for each 4 samples, and more would show nothing more.
 * A map that doesn't fit behind the photo gets smaller: four cells become one, down to a 64th of the width. A photo that finds no
 * memory in stock's pool gets its map at an eighth or less, in memory of our own, and where the file has no room for that one, the
 * means of its blocks. Only a photo that can't have any map at all becomes an ordinary JPEG, and the screen says so.
 * The memory rules are in pro_uhdr_live.inc. */
#include "r64.h"
#include "r64_gain.h"
#include "pro_hdr_heif_neon.h"

enum { PITCH = 23616, FULL = 11648, CX = 8 + 5824, CY = 6 + 4368 };             /* the 11808 x 8749 plane and its centre */
#define STOCK_WIDTH(size, shape)  (((uint32_t (*)(uint32_t, uint32_t))0x012DAED4u)(size, shape))
#define STOCK_HEIGHT(size, shape) (((uint32_t (*)(uint32_t, uint32_t))0x012DB044u)(size, shape))
typedef uint32_t __attribute__((may_alias)) Word;

static uint32_t min(uint32_t a, uint32_t b) { return a < b ? a : b; }
static uint32_t max(uint32_t a, uint32_t b) { return a > b ? a : b; }
static uint32_t word(const uint8_t *p) { return *(const Word *)(const void *)p; }

uint32_t gfx_r64_cells(const uint8_t *job) {
    const R64Shot *s = gfx_r64_shot(job);
    const uint32_t window = gfx_r64_window(job);
    if (s && (s->flags & R64_SHOT_SINGLE) && job[0x906] != 1u && job[0x8D8] < 2u && (!window || window > FULL / 2)) return R64_CELLS;     /* 1: RAW only */
    return window || gfx_r64_wide_height(job, 0) ? R64_CELLS / 2 : 0u;
}
uint32_t gfx_r64_ev(const uint8_t *job) {
    const uint32_t film = gfx_r64_film(job);
    const R64Shot *shot = gfx_r64_shot(job);
    const uint32_t ev = gfx_r31_ev(film, shot ? r31_look(shot) : gfx_r31_process(film));
    return ev ? ev : 300u;
}

/* ---- Step 1: from the RAW picture to cells ---- */
/* As live_code in pro_uhdr_live.inc: 85 codes for each stop above the start, less for DR200 to 800. */
static uint32_t code(uint32_t net, const R64Level *v) {
    const uint32_t q = net * 4096u / v->white8;
    if (q <= 4096u) return 0u;
    const uint32_t e = 31u - (uint32_t)__builtin_clz(q), f = ((q << (31u - e)) >> 16) - 32768u;
    const uint32_t log = ((e - 12u) << 15) + f + ((f * (32768u - f) >> 15) * 11240u >> 15);
    return min((log * v->slope128 + (1u << 21)) >> 22, 255u);
}
/* n cells next to each other. x: centre of the first one from the middle of the row, in 16.16. */
static void cells(const uint8_t *row, int32_t x, int32_t dx, uint32_t n, uint16_t *out, R64Level *v) {
    const uint32_t shift = v->shift, from = v->black - (1u << (shift - 1u)), floor = v->floor;
    uint32_t highest = v->highest, total = v->total;
    for (; n; --n, x += dx) {
        const Word *a = (const Word *)(const void *)(row + ((x + 65536) >> 17) * 4);                 /* G B G B */
        const Word *b = a + PITCH / 4, *c = b + PITCH / 4, *d = c + PITCH / 4;                        /* R G R G */
        const uint32_t sum = (a[0] & 65535u) + (a[1] & 65535u) + (b[0] >> 16) + (b[1] >> 16) + (c[0] & 65535u) + (c[1] & 65535u) +
                             (d[0] >> 16) + (d[1] >> 16);
        uint32_t light = 192u, gain = 0u;
        if (sum > floor) {
            gain = code(sum - v->black, v);
            v->lit += gain != 0u;
        } else light = (sum > from ? sum - from : 0u) >> shift;
        if (sum > highest) highest = sum;
        total += light;
        *out++ = (uint16_t)((light + 1u) << 8 | gain);
    }
    v->highest = highest;
    v->total = total;
}
/* The numbers of n finished cells */
static void tally(const uint16_t *p, uint32_t n, R64Map *m) {
    while (n--) {
        const uint32_t v = *p++, light = (v >> 8) - 1u, gain = v & 255u;
        m->total += light;
        m->lit += gain != 0u;
        if (light > m->top) m->top = light;
        if (gain > m->peak) m->peak = gain;
    }
}

static int32_t times(int32_t a, int32_t m) { return (int32_t)((int64_t)a * m >> 16); }
static int32_t within(int32_t v, int32_t lo, int32_t hi) { return v < lo ? lo : v > hi ? hi : v; }

/* The part of the frame that the JPEG shows, in cells. Stock scales the whole 4:3 frame, or the crop of it, to L, M or S and cuts it
 * to the shape after that. */
typedef struct {
    const uint8_t *raw; R64Level *v; R64Map *map; R64Lens lens;
    uint32_t px, py, gw, gh, flat, first, last, left, right;
    int32_t down;
} Field;
/* even: both counts are a multiple of this. Returns 0, or why there are no cells. */
static uint32_t field_of(const uint8_t *job, const uint8_t *raw, uint32_t cols, uint32_t even, R64Level *v, R64Map *map, Field *f) {
    static const uint16_t k_full[3] = { FULL, 8256, 4000 };
    const uint32_t size = job[0x8D8], full = k_full[min(size, 2u)], window = gfx_r64_window(job), step = FULL / cols * even;
    int32_t down = 0;                                       /* 21:9 is cut out of the JPEG, a little off the middle */
    const uint32_t cut = gfx_r64_wide_height(job, &down), w = STOCK_WIDTH(size, job[0x8DA]), h = cut ? cut : STOCK_HEIGHT(size, job[0x8DA]);
    if (size > 2u || w - 1u >= full || h - 1u >= full * 3u / 4u) return UHDR_GEOMETRY;
    const uint32_t gw = ((w * FULL + full / 2u) / full + step / 2u) / step * even, gh = ((h * FULL + full / 2u) / full + step / 2u) / step * even;
    /* Sensor samples from cell to cell, in 16.16. The width is hidden from the compiler: shifted, it looks like an address. */
    uint32_t across = window ? window : FULL;
    __asm__("" : "+r"(across));
    const uint32_t scale = (across << 16) / full, px = scale * w / gw, py = scale * h / gh;
    f->raw = raw; f->v = v; f->map = map; f->px = px; f->py = py; f->gw = gw; f->gh = gh; f->down = down * (int32_t)scale;
    f->lens = gfx_r64_lens(job);
    f->first = f->last = f->left = f->right = 0u;
    f->flat = !f->lens.scale;
    int32_t box[4];
    if (gfx_r64_date_box(job, box)) {                       /* a printed date gets no gain */
        f->left = (uint32_t)(box[0] * 65536 + (int32_t)(gw / 2u * px)) / px - 1u;
        f->right = min((uint32_t)(box[2] * 65536 + (int32_t)(gw / 2u * px)) / px + 2u, gw);
        f->first = (uint32_t)(box[1] * 65536 + (int32_t)(gh / 2u * py)) / py - 1u;
        f->last = min((uint32_t)(box[3] * 65536 + (int32_t)(gh / 2u * py)) / py + 2u, gh);
    }
    for (uint32_t i = 0u; i < sizeof *map / 4u; ++i) ((volatile uint32_t *)map)[i] = 0u;
    map->cells = gw << 16 | gh;
    map->size = w << 16 | h;
    return 0u;
}
/* Row j. The numbers of a row with a date go to the map, those of all others to the level. */
static void row_of(const Field *f, uint32_t j, uint16_t *out) {
    R64Level *v = f->v;
    const uint32_t gw = f->gw, px = f->px, flat = f->flat;
    const int32_t y = (((int32_t)(2u * j + 1u) - (int32_t)f->gh) * (int32_t)f->py >> 1) + f->down;
    int32_t x = (1 - (int32_t)gw) * (int32_t)px >> 1, m = flat ? 65536 : gfx_r64_stretch(&f->lens, x >> 16, y >> 16);
    int32_t sx = within(times(x, m), -(5828 << 16), 5828 << 16), sy = times(y, m);
    const uint32_t dated = j >= f->first && j < f->last, highest = v->highest, total = v->total, lit = v->lit;
    for (uint32_t i = 0u; i < gw; i += 8u) {
        x += (int32_t)(8u * px);
        if (!flat) m = gfx_r64_stretch(&f->lens, x >> 16, y >> 16);
        const int32_t nx = within(times(x, m), -(5828 << 16), 5828 << 16), ny = times(y, m);
        const uint8_t *row = f->raw + within((((sy >> 1) + (ny >> 1) + 65536) >> 17) * 2 + CY - 2, 0, 8744) * PITCH + (CX - 2) * 2;
        __builtin_prefetch(row + (sx >> 16) * 2 + 192);
        __builtin_prefetch(row + (sx >> 16) * 2 + 192 + PITCH);
        __builtin_prefetch(row + (sx >> 16) * 2 + 192 + 2 * PITCH);
        __builtin_prefetch(row + (sx >> 16) * 2 + 192 + 3 * PITCH);
        cells(row, sx, (nx - sx) >> 3, min(gw - i, 8u), out + i, v);
        sx = nx; sy = ny;
    }
    if (dated) {
        for (uint32_t i = f->left; i < f->right; ++i) ((volatile uint16_t *)out)[i] = 0x100u;
        v->highest = highest; v->total = total; v->lit = lit;
        tally(out, gw, f->map);
    }
}

uint32_t gfx_r64_grid(const uint8_t *job, const uint8_t *raw, uint8_t *grid, uint32_t cols, R64Level *v, struct LiveHold *hold, R64Map *map) {
    Field f;
    const uint32_t no = field_of(job, raw, cols, 2u, v, map, &f);
    if (no) return no;
    uint16_t *out = (uint16_t *)(void *)grid;
    for (uint32_t j = 0u; j < f.gh; ++j, out += f.gw) {
        if (live_take(hold)) return hold->why;
        row_of(&f, j, out);
        live_put((const uint8_t *)out, 2u * f.gw);
    }
    const uint32_t net = v->highest > v->black ? v->highest - v->black : 0u, over = net > v->white8;
    const uint32_t peak = over ? code(net, v) : 0u, top = over ? 192u : (net + (1u << (v->shift - 1u))) >> v->shift;
    if (peak > map->peak) map->peak = peak;
    if (top > map->top) map->top = top;
    map->total += v->total;
    map->lit += v->lit;
    return v->highest ? 0u : UHDR_BLACK;
}

/* ---- Step 2: from cells to a JPEG ---- */
/* The highlights of a film end where its headroom does, and weak light keeps its gain (gfx_shoulder.h in the library). */
typedef struct { uint8_t fill[256], code[256]; } Tables;
static Tables s_tables;                                     /* for the saving task alone */
static void shoulder(Tables *t, uint32_t ev) {
    for (uint32_t i = 0u; i < 256u; ++i) {
        const uint32_t den = 255u * ev + (300u - ev) * i, q = (300u * i * 255u + den / 2u) / den;
        t->code[i] = (uint8_t)(i <= 34u && q * ev > 34u * 300u ? 34u * 300u / ev : q);
    }
}
/* A frame without real highlights gets up to 0.4 EV for what is brighter than its mean, as in R6.3. */
static void lift(Tables *t, const R64Map *map) {
    uint32_t knee = 192u, slope = 0u;
    const uint32_t n = (map->cells >> 16) * (map->cells & 65535u), top = map->top;
    if (map->peak < 34u && top > 2u) {
        knee = (map->total + n / 2u) / n;
        if (knee < top / 3u) knee = top / 3u;
        if (knee < 2u) knee = 2u;
        if (top > knee) {
            uint32_t width = top - knee;
            if (width < top / 3u) width = top / 3u;
            if (width < 12u) width = 12u;
            slope = (min(34u - map->peak, top - 2u) << 12) / width;
        }
    }
    for (uint32_t i = 0u; i < 256u; ++i) {
        const uint32_t light = i - 1u;
        t->fill[i] = light > 192u ? 255u : light > knee ? (uint8_t)(((light - knee) * slope + 2048u) >> 12) : 0u;
    }
}
uint32_t gfx_r64_tone(uint8_t *codes, uint32_t n, uint32_t ev, struct LiveHold *hold) {
    if (ev == 300u) return 0u;
    shoulder(&s_tables, ev);
    while (n) {
        const uint32_t piece = min(n, 0x8000u);
        if (live_take(hold)) return hold->why;
        for (uint32_t i = 0u; i < piece; ++i) codes[i] = s_tables.code[codes[i]];
        live_put(codes, piece);
        codes += piece;
        n -= piece;
    }
    return 0u;
}

typedef struct { const uint16_t *grid; uint8_t *strip; struct LiveHold *hold; uint32_t w, h, bad; } Shade;
/* Eight rows for the encoder. The last one of the map repeats. */
static uint32_t shade(void *with, uint32_t y) {
    Shade *s = with;
    uint8_t *out = s->strip;
    uint32_t bad = 0u;
    if (live_take(s->hold)) return 0u;
    for (uint32_t end = y + 8u; y < end; ++y) {
        const uint16_t *in = s->grid + min(y, s->h - 1u) * s->w;
        for (uint32_t i = s->w; i; --i) {
            const uint32_t v = *in++, more = s_tables.fill[v >> 8];
            bad |= more;
            *out++ = s_tables.code[(v + more) & 255u];
        }
    }
    live_put(s->strip, 8u * s->w);
    s->bad |= bad >> 7;
    return !(bad >> 7);
}
/* Four cells to one, in place. */
static uint32_t halve(uint16_t *grid, R64Map *map, struct LiveHold *hold, uint32_t *why) {
    const uint32_t w = map->cells >> 16, h = map->cells & 65535u;
    uint16_t *out = grid;
    map->peak = map->top = map->total = map->lit = 0u;
    for (uint32_t j = 0u; j < h; j += 2u, out += w / 2u) {
        if (live_take(hold)) return 0u;
        const uint16_t *a = grid + j * w, *b = a + w;
        uint32_t bad = 0u;
        for (uint32_t i = 0u; i < 2u * w; ++i) bad |= ((a[i] >> 8) - 1u) | (193u - (a[i] >> 8));
        for (uint32_t i = 0u; i < w; i += 2u) {
            const uint32_t v[4] = { a[i], a[i + 1u], b[i], b[i + 1u] };
            const uint32_t light = (v[0] >> 8) + (v[1] >> 8) + (v[2] >> 8) + (v[3] >> 8), gain = (v[0] & 255u) + (v[1] & 255u) + (v[2] & 255u) + (v[3] & 255u);
            out[i / 2u] = (uint16_t)((light + 2u) >> 2 << 8 | (gain + 2u) >> 2);
        }
        tally(out, w / 2u, map);
        live_put((const uint8_t *)out, w);
        if (bad >> 31) { *why = UHDR_LATE_HEAD; return 0u; }
    }
    map->cells = (w / 2u) << 16 | h / 2u;
    return 1u;
}
/* Half as many codes across and down, in place. Each one is the mean of the area that it stands for, so nothing moves when a count is
 * odd. What is written always lies before what is still to be read. Returns the cells, or 0. */
static uint32_t smaller(uint8_t *codes, uint32_t w, uint32_t h, struct LiveHold *hold) {
    const uint32_t nw = (w + 1u) / 2u, nh = (h + 1u) / 2u, all = w * h;
    uint8_t *out = codes;
    for (uint32_t j = 0u; j < nh; ++j, out += nw) {
        const uint32_t top = j * h, bottom = top + h;       /* in parts of a row, nh to each */
        if (live_take(hold)) return 0u;
        for (uint32_t i = 0u; i < nw; ++i) {
            const uint32_t left = i * w, right = left + w;
            uint32_t sum = all / 2u;
            for (uint32_t y = top / nh; y * nh < bottom; ++y) {
                const uint32_t high = min(bottom, (y + 1u) * nh) - max(top, y * nh);
                for (uint32_t x = left / nw; x * nw < right; ++x)
                    sum += high * (min(right, (x + 1u) * nw) - max(left, x * nw)) * codes[y * w + x];
            }
            out[i] = (uint8_t)(sum / all);
        }
        live_put(out, nw);
    }
    return nw << 16 | nh;
}
uint32_t gfx_r64_fit(uint8_t *codes, uint32_t *cells, uint8_t *out, uint32_t cap, struct LiveHold *hold) {
    for (;;) {
        const uint32_t w = *cells >> 16, h = *cells & 65535u, len = uhdr_encode_gray(codes, (int)w, (int)h, out, cap, 1, hold, 0, 0);
        if (len || hold->why || w <= R64_LEAST) return len;
        const uint32_t less = smaller(codes, w, h, hold);
        if (!less) return 0u;
        *cells = less;
    }
}
uint32_t gfx_r64_gain(uint8_t *work, R64Map *map, uint32_t cap, struct LiveHold *hold, uint32_t *why) {
    uint8_t *grid = work + R64_GRID, *out = work + R64_GAIN;
    cap = min(cap, R64_SAVED - R64_GAIN);
    shoulder(&s_tables, map->ev);
    for (;;) {
        Shade s = { (const uint16_t *)(const void *)grid, work + R64_STRIP, hold, map->cells >> 16, map->cells & 65535u, 0u };
        lift(&s_tables, map);
        const uint32_t len = uhdr_encode_gray(s.strip, (int)s.w, (int)s.h, out, cap, 1, hold, shade, &s);
        if (len || hold->why) return len;
        if (s.bad) { *why = UHDR_LATE_HEAD; return 0u; }
        if (s.w > R64_CELLS / 2u) {
            if (!halve((uint16_t *)(void *)grid, map, hold, why)) return 0u;
            continue;
        }
        /* Below an eighth: all codes in place of their cells, and those get fewer. */
        for (uint32_t y = 0u; y < s.h; y += 8u) {
            s.strip = grid + y * s.w;
            if (!shade(&s, y)) {
                if (s.bad) *why = UHDR_LATE_HEAD;
                return 0u;
            }
        }
        return gfx_r64_fit(grid, &map->cells, out, cap, hold);
    }
}

/* ---- Without a 16 MB block ---- */
/* Stock's pool can be empty while photos wait for the card. A map can do without storing its cells: once through the RAW picture for the
 * numbers, and once more for the codes, eight rows at a time, straight into the encoder. The little that this needs has a place where the
 * other copy of this code lies: three maps in its slot, and one in its room with the tools. Only a developer's USB tool ever changes to
 * that copy, and it writes the whole of it before.
 * One task makes the maps and another one saves them. */
enum { KEEPS = R64_WAITING, KEEP_EACH = 0x29000, MOST = R64_CELLS / 2 };
typedef struct {
    uint8_t map[KEEP_EACH];
    uint16_t line[MOST], row[MOST];                         /* these for the task that makes the maps */
    uint32_t sums[MOST];
    uint8_t strip[8 * MOST];
    Tables tables;
    uint8_t head[0x11000];                                  /* and this for the one that saves them */
} Room;
_Static_assert((KEEPS - 1) * KEEP_EACH <= 0x80000 && sizeof(Room) <= 0x40000, "the slot and the room of the other copy");
enum { FREE, MAKING, SAVING, READY };                       /* READY and above: the higher, the newer */
static R64Kept s_kept[KEEPS];
static uint32_t s_newest;
static uint32_t in_slot_b(void) { return (uint32_t)(uintptr_t)s_kept >> 20 & 1u; }
static Room *room(void) { return (Room *)(uintptr_t)(in_slot_b() ? 0x00DA0000u : 0x00DE0000u); }
uint8_t *gfx_r64_kept_head(void) { return room()->head; }

typedef struct { Field f; struct LiveHold *hold; uint32_t bits; } Fresh;
/* Row j of a map whose cells are the means of 1, 2 x 2, 4 x 4 or 8 x 8 cells at an eighth */
static uint32_t fresh_row(const Fresh *a, uint32_t j, uint16_t *out) {
    const uint32_t bits = a->bits, w = a->f.gw >> bits, half = 1u << 2u * bits >> 1;
    uint16_t *line = room()->line;
    uint32_t *sums = room()->sums;
    if (a->hold->n) {                                       /* a RAW below 0x86000000 can go at any time */
        if (live_take(a->hold)) return 0u;
        live_put(0, 0u);
    }
    if (!bits) { row_of(&a->f, j, out); return 1u; }
    for (uint32_t i = 0u; i < w; ++i) ((volatile uint32_t *)sums)[i] = half << 16 | half;
    for (uint32_t n = 0u; n < 1u << bits; ++n) {
        row_of(&a->f, (j << bits) + n, line);
        for (uint32_t i = 0u; i < a->f.gw; ++i) sums[i >> bits] += (uint32_t)(line[i] >> 8) << 16 | (line[i] & 255u);
    }
    for (uint32_t i = 0u; i < w; ++i) out[i] = (uint16_t)(sums[i] >> 16 >> 2u * bits << 8 | (sums[i] & 65535u) >> 2u * bits);
    return 1u;
}
static uint32_t fresh(void *with, uint32_t y) {
    const Fresh *a = with;
    Room *r = room();
    const Tables *t = &r->tables;
    const uint32_t w = a->f.gw >> a->bits, h = a->f.gh >> a->bits;
    const uint16_t *row = r->row;
    uint8_t *out = r->strip;
    for (uint32_t end = y + 8u; y < end; ++y) {
        if (y < h && !fresh_row(a, y, r->row)) return 0u;
        for (uint32_t i = 0u; i < w; ++i) *out++ = t->code[(row[i] + t->fill[row[i] >> 8]) & 255u];
    }
    return 1u;
}

static uint32_t state_of(const R64Kept *k) { return __atomic_load_n(&k->state, __ATOMIC_ACQUIRE); }
static uint32_t claim(R64Kept *k, uint32_t was, uint32_t now) {
    return __atomic_compare_exchange_n(&k->state, &was, now, 0, __ATOMIC_ACQ_REL, __ATOMIC_RELAXED);
}
/* All single photos have the same tag, and most of them the same job. Then the place of the RAW and the time tell them apart. */
static uint32_t name_of(const uint8_t *job, uint32_t i) {
    static const uint16_t k_at[4] = { 0x2C, 0x40, 0x3384 + 10, 0x3384 + 15 };           /* tag, RAW, " hh:", "m:ss" */
    return i < 4u ? word(job + k_at[i]) : (uint32_t)(uintptr_t)job;
}
static uint32_t is_of(const R64Kept *k, const uint8_t *job, uint32_t from, uint32_t to) {
    uint32_t same = 1u;
    for (; from < to; ++from) same &= k->photo[from] == name_of(job, from);
    return same;
}

uint32_t gfx_r64_keep(const uint8_t *job, const uint8_t *raw, const R64Level *level, struct LiveHold *hold, uint32_t *lit) {
    /* A place that is free, or was left behind while a map was made, or has the oldest map. */
    R64Kept *k = 0;
    uint32_t was = 0u;
    for (uint32_t i = 0u; i < KEEPS; ++i) {
        const uint32_t state = state_of(&s_kept[i]);
        if (state != SAVING && (!k || state < was)) { k = &s_kept[i]; was = state; }
    }
    if (!k || !claim(k, was, MAKING)) return UHDR_NO_BLOCK;
    Room *r = room();
    const uint32_t i = (uint32_t)(k - s_kept);
    k->at = i == KEEPS - 1u ? (uint32_t)(uintptr_t)r->map : (in_slot_b() ? 0x00E80000u : 0x00F80000u) + i * KEEP_EACH;
    R64Map *map = &k->map, dated;
    Fresh a;
    a.hold = hold;
    for (a.bits = 0u; a.bits < 4u; ++a.bits) {
        R64Level v;
        for (uint32_t i = 0u; i < sizeof v / 4u; ++i) ((volatile uint32_t *)&v)[i] = ((const uint32_t *)level)[i];
        const uint32_t no = field_of(job, raw, MOST, 2u << a.bits, &v, &dated, &a.f);
        if (no) return no;
        const uint32_t w = a.f.gw >> a.bits, h = a.f.gh >> a.bits;
        map->peak = map->top = map->total = map->lit = 0u;
        map->cells = w << 16 | h;
        map->size = dated.size;
        map->ev = gfx_r64_ev(job);
        for (uint32_t j = 0u; j < h; ++j) {
            if (!fresh_row(&a, j, r->row)) return hold->why;
            tally(r->row, w, map);
        }
        if (!v.highest) return UHDR_BLACK;
        lift(&r->tables, map);
        shoulder(&r->tables, map->ev);
        k->len = uhdr_encode_gray(r->strip, (int)w, (int)h, (uint8_t *)(uintptr_t)k->at, KEEP_EACH, 1, 0, fresh, &a);
        if (hold->why) return hold->why;
        if (k->len) {
            for (uint32_t i = 0u; i < 5u; ++i) k->photo[i] = name_of(job, i);
            *lit = map->lit;
            s_newest = max(s_newest, READY - 1u) + 1u;
            __atomic_store_n(&k->state, s_newest, __ATOMIC_RELEASE);
            return 0u;
        }
    }
    return UHDR_NO_BLOCK;
}
/* The RAW picture is gone when a finished map turns out to be too long. But the file has the mean of each 8 x 8 block as a difference to
 * the one before, and those are the codes of the next map. The tables of the encoder stand at the start of its file. */
enum { DC_TABLE = 89, AC_TABLE = 122, SCAN = 310 };
typedef struct { const uint8_t *at, *end; uint32_t bits, have; } Reader;
static uint32_t next(Reader *r, uint32_t n) {               /* n bits, at most 15 */
    while (r->have < n) {
        uint32_t byte = 0u;
        if (r->at < r->end) {
            byte = *r->at++;
            if (byte == 255u) ++r->at;                      /* and the 0 behind it */
        }
        r->bits = r->bits << 8 | byte;
        r->have += 8u;
    }
    r->have -= n;
    return r->bits >> r->have & ((1u << n) - 1u);
}
static uint32_t symbol(Reader *r, const uint8_t *table) {   /* how many codes have 1 to 16 bits, and what they stand for */
    const uint8_t *value = table + 16;
    uint32_t code = 0u;
    for (uint32_t i = 0u; i < 16u; ++i) {
        code = code << 1 | next(r, 1u);
        if (code < table[i]) return value[code];
        code -= table[i];
        value += table[i];
    }
    return 0u;
}
uint32_t gfx_r64_means(uint8_t *map, uint32_t len, uint32_t *cells, uint8_t *codes, uint32_t cap, struct LiveHold *hold) {
    const uint32_t w = ((*cells >> 16) + 7u) / 8u, h = ((*cells & 65535u) + 7u) / 8u;
    Reader r = { map + SCAN, map + len, 0u, 0u };
    uint32_t mean = 128u;
    for (uint32_t i = 0u; i < w * h; ++i) {
        const uint32_t n = symbol(&r, map + DC_TABLE), more = next(&r, n);
        mean += n && !(more >> (n - 1u)) ? more + 1u - (1u << n) : more;
        codes[i] = (uint8_t)mean;
        for (uint32_t k = 1u, s; k < 64u && (s = symbol(&r, map + AC_TABLE)) != 0u; k += (s >> 4) + 1u) (void)next(&r, s & 15u);
    }
    *cells = w << 16 | h;
    return gfx_r64_fit(codes, cells, map, min(cap, KEEP_EACH), hold);
}
const R64Kept *gfx_r64_kept(const uint8_t *job) {
    R64Kept *k = 0;
    uint32_t newest = READY - 1u;
    for (uint32_t i = 0u; i < KEEPS; ++i) {
        const uint32_t state = state_of(&s_kept[i]);
        if (state == SAVING) gfx_r64_drop(&s_kept[i]);      /* left behind: this task saves one photo at a time */
        /* Not by the RAW's place: when stock compresses a RAF, it puts that one's into the record. */
        else if (state > newest && is_of(&s_kept[i], job, 0u, 1u) && is_of(&s_kept[i], job, 2u, 5u)) { k = &s_kept[i]; newest = state; }
    }
    return k && claim(k, newest, SAVING) ? k : 0;
}
void gfx_r64_forget(const uint8_t *job) {
    for (uint32_t i = 0u; i < KEEPS; ++i) {
        const uint32_t state = state_of(&s_kept[i]);
        if (state >= READY && is_of(&s_kept[i], job, 0u, 1u) && is_of(&s_kept[i], job, 4u, 5u)) (void)claim(&s_kept[i], state, FREE);
    }
}
void gfx_r64_drop(const R64Kept *k) {
    if (k) __atomic_store_n(&((R64Kept *)(uintptr_t)k)->state, FREE, __ATOMIC_RELEASE);
}

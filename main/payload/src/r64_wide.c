/* SPDX-License-Identifier: GPL-2.0-only */
/* Cinema and panoramic 120 stills for GFX100S 2.13.
 *
 * Stock takes, scales and compresses a 16:9 photo. A picture whose height is not in stock's own lists stops the camera
 * (0x042F4E2C, 0x042F5090), so no step of stock ever hears of 21:9. Before the JPEG goes to the card, the rows above and below it
 * are taken out of the finished file. Stock's encoder starts afresh every four blocks (0x0229CF1C, DRI 4), so whole rows of blocks
 * can go without decoding anything, and what stays keeps every bit.
 * On both displays stock hides what a 16:9 photo loses behind black: Live View and the review have the whole 4:3 frame, and a window
 * or painted bars. Here those become as narrow as the photo will be. Playback goes by the size of the file and needs nothing.
 * Everything is checked before the first byte changes. A JPEG that looks different in any way stays the 16:9 photo that stock
 * made, and the screen says so. The RAW file is whole as always and says 16:9. The small pictures in both files show 16:9. */
#include "r64.h"
#include "r64_hold.h"
#include "pro_hdr_heif_neon.h"

enum { KIND = 0x2B, SUB = 0x22, OWNER = 0x13, UNIT = 0x1000000, SOURCE = 0x41B0, PART = 0x270,        /* as in pro_uhdr_live.inc */
       SHAPE_16_9 = 2, PIECE = 0x8000 };
#define STOCK_ROOM(size, quality, shape) (((uint32_t (*)(uint32_t, uint32_t, uint32_t))0x012DCA44u)(size, quality, shape))
#define FN(at, ...) ((uint32_t (*)(__VA_ARGS__))(uintptr_t)(at))
#define R8(a) (*(volatile const uint8_t *)(uintptr_t)(a))
#define R32(a) (*(volatile const uint32_t *)(uintptr_t)(a))
#define STOCK_ROW(tag, kind, sub) (((const uint8_t *(*)(const uint8_t *, uint32_t, uint32_t))0x02291B7Cu)(tag, kind, sub))
typedef uint32_t __attribute__((may_alias)) Word;

/* L, M and S: stock's 16:9, and the rows of blocks that stay, 8 lines each. The marks between the blocks count from 0 to 7 all the
 * time, so what goes at the top has a multiple of eight of them, and no mark needs another number. That puts the middle of the
 * photo 12 lines above the middle of the frame for L and S, and 20 below it for M. */
static const struct { uint16_t width, height, from, rows; } k_cut[5] = {
    { 11648, 6552, 96, 624 }, { 8256, 4640, 72, 441 }, { 4000, 2248, 32, 214 },
    /* Panoramic 120 film gates, 112:56 and 168:56, rounded to 8 lines. */
    { 11648, 6552, 44, 728 }, { 11648, 6552, 168, 485 } };

static uint32_t gate(const uint8_t *job) {
    const R64Shot *s = gfx_r64_shot(job);
    uint32_t k = s ? s->flags >> R31_PANO_AT & 3u : 0u;
    if (k) return k <= 2u && !job[0x8D8] ? 2u + k : 5u;
    return job[0x8D8] < 3u ? job[0x8D8] : 5u;
}

/* ---- The settings in use and the view ---- */
static volatile uint32_t s_use;                             /* the next photo is 21:9 */
void gfx_r64_wide_use(uint32_t on) { s_use = on <= 3u ? on : 0u; }
uint32_t gfx_r64_wide_used(void) { return s_use; }

/* For a picture that is w wide on the screen: how far the photo goes above and below the middle of it. */
static void reach(uint32_t size, int32_t w, int32_t *up, int32_t *down) {
    const int32_t all = k_cut[size].width, middle = k_cut[size].height / 2, top = 8 * k_cut[size].from;
    *up = ((middle - top) * w + all / 2) / all;
    *down = ((top + 8 * k_cut[size].rows - middle) * w + all / 2) / all;
}
void gfx_r64_wide_view(int32_t w, int32_t *up, int32_t *down) {
    const uint32_t size = R8(0x01C97F23u);                  /* $INPUT eaPixel */
    const uint32_t use = s_use;
    reach(use >= 2u ? use+1u : size < 3u ? size : 0u, w, up, down);
}
/* Stock's 16:9 window, made narrower. Stock has only even heights in its lists. */
static void narrow(int32_t w, int32_t *y, int32_t *h) {
    int32_t up, down;
    gfx_r64_wide_view(w, &up, &down);
    *y += *h / 2 - up;
    *h = up + down;
    if (*h & 1) { ++*y; --*h; }
}

/* ---- The two displays ---- */
/* Live View. Replaces the call of 0x0132AA50 at 0x025126C8, where every frame gets its window from the table 0x0176C980: on the rear
 * display, in the finder at both sizes, next to the enlarged part in manual focus, and with that a copy on HDMI. Stock itself then
 * begins further down in the picture, and no menu or list on the screen takes the black away.
 * out: 3 the picture's height, 5 its place, 6 and 7 hidden above and below, 10 and 11 the window, 13 its place. Layer 1 has the
 * enlarged part in the modes 3 and 4. This runs in an interrupt. */
void gfx_r64_wide_window(uint32_t layer, uint32_t display, uint32_t mode, const uint16_t *shape, uint32_t kind, uint32_t movie, int32_t *out) {
    (void)FN(0x0132AA50u, uint32_t, uint32_t, uint32_t, const uint16_t *, uint32_t, uint32_t, int32_t *)(layer, display, mode, shape, kind, movie, out);
    if (!s_use || movie || R8(0x032BD3CDu) || shape[0] != 9u || shape[1] != 16u || (layer == 1u && (mode == 3u || mode == 4u))) return;
    int32_t y = out[6], h = out[11];
    narrow(out[10], &y, &h);
    out[6] = y;
    out[7] = out[3] - y - h;
    out[11] = h;
    out[13] = out[5] + y;
}

/* The picture that comes with the photo from the ISP: IMAGE DISPLAY 0.5 and 1.5 seconds, and between the photos of a series.
 * Replaces the calls of 0x022908D4 at 0x0226F224 and 0x0226F480. win: x, y, width, height, on the caller's stack. */
void gfx_r64_wide_shot(uint32_t layer, int16_t *win) {
    if (s_use && win[3] * 16 == win[2] * 9) {
        int32_t y = win[1], h = win[3];
        narrow(win[2], &y, &h);
        win[1] = (int16_t)y;
        win[3] = (int16_t)h;
    }
    (void)FN(0x022908D4u, uint32_t, int16_t *)(layer, win);
}

/* The picture made from the finished photo: CONTINUOUS, any review with CLARITY, enlarged too, and the last photo on the rear display
 * when the eye leaves the finder. Stock paints its bars into the picture. b: its work at 0x038E9AE0. bar: above, below, left, right.
 * The last two stay: for odd ones the painter (0x022F0F88) never ends. */
static volatile uint32_t s_last;                            /* the photo kept for the rear display is 21:9 */
__attribute__((used)) void r64_review_last(const uint8_t *job) { s_last = gfx_r64_wide_height(job, 0) ? gate(job)+1u : 0u; }
__attribute__((used)) void r64_review_bars(const uint8_t *b, uint32_t *bar) {
    const uint8_t *job = *(const uint8_t *const *)(const void *)(b + 0x660), *kept = *(const uint8_t *const *)(const void *)(b + 0x6E4);
    const uint32_t size = job ? job[0x8D8] : kept[0x5E8];
    const uint32_t last = s_last;
    if (size > 2u || !(job ? gfx_r64_wide_height(job, 0) != 0u : last && kept[0x5EA] == SHAPE_16_9)) return;
    const uint32_t k = job ? gate(job) : last - 1u;
    if (k >= 5u) return;
    /* Stock's right bar goes to the end of the line in memory, which can be longer than the display is wide (0x022F1910). */
    const uint32_t line = R32((uintptr_t)b + 0x6B4u), shown = R32((uintptr_t)b + 0x6B8u), w = (line > shown ? line : shown) / 2u,
                   h = R32((uintptr_t)b + 0x6BCu);
    if (!R8(0x02A32DE8u)) {                                 /* the whole photo */
        int32_t up, down;
        if (!bar[0] || bar[0] != bar[1]) return;
        reach(k, (int32_t)(w - bar[2] - bar[3]), &up, &down);
        if ((uint32_t)up > h / 2u || (uint32_t)down > h / 2u) return;       /* its painter would not stop */
        bar[0] = h / 2u - (uint32_t)up;
        bar[1] = h / 2u - (uint32_t)down;
        return;
    }
    /* Enlarged: the photo's lines from .. to - 1 fill the display. They are counted in the size of the JPEG, and without one in that of
     * the picture in the RAW file: the whole frame, 4000 x 3000 for every size. */
    uint32_t (*const lines)(uint32_t, uint32_t) = FN(0x012DB044u, uint32_t, uint32_t);
    const uint32_t code = job ? job[0xD46] : kept[0x5E9], tall = lines(code, SHAPE_16_9);
    uint32_t first = 8u * k_cut[k].from, all = k_cut[k].height;
    if (code == 0x16u) { first += (lines(size, 0u) - all) / 2u; all = lines(size, 0u); }
    const uint32_t end = (first + 8u * k_cut[k].rows) * tall / all;
    first = first * tall / all;
    const uint32_t from = R32(0x02A32DFCu), to = R32(0x02A32E00u) + 1u;
    if (to <= from || to > tall) return;
    uint32_t above = from < first ? (first - from) * h / (to - from) : 0u, below = to > end ? (to - end) * h / (to - from) : 0u;
    if (above > h) above = h;                               /* all of it lies in what is cut away */
    if (below > h - above) below = h - above;
    /* In a picture like this one stock paints 4 lines at least (0x0229B438), and the painter waits for the end without a limit. */
    bar[0] = above < 4u ? 0u : above;
    bar[1] = below < 4u ? 0u : below;
}
#ifndef PRO_HOST_TEST
/* 0x022F1AE8, r4 = b: stock is about to ask whether there are bars */
__attribute__((naked)) void gfx_r64_tramp_review_bars(void) {
    __asm__ volatile(
        "push {r0-r3, r12, lr}\n"
        "mov r0, r4\n"
        "sub r1, r11, #0xf4\n"
        "bl r64_review_bars\n"
        "pop {r0-r3, r12, lr}\n"
        "ldr r3, [r11, #-0xf4]\n"
        "ldr pc, [pc, #-4]\n"
        ".word 0x022F1AEC\n");
}
/* 0x022EC0A8, r5 = job: stock notes the photo for the rear display */
__attribute__((naked)) void gfx_r64_tramp_review_last(void) {
    __asm__ volatile(
        "push {r0-r3, r12, lr}\n"
        "mov r0, r5\n"
        "bl r64_review_last\n"
        "pop {r0-r3, r12, lr}\n"
        "ldrb r3, [r5, #0x8da]\n"
        "ldr pc, [pc, #-4]\n"
        ".word 0x022EC0AC\n");
}
#endif

/* ---- Playback ---- */
/* Stock shows a file of any size in its own shape. But only for the sizes in its list it turns a portrait photo upright, and lets a
 * RAW be converted that has such a JPEG beside it. */
__attribute__((used)) uint32_t r64_play_ours(uint32_t w, uint32_t h) {
    if (w == 5824u && h == 4368u) return 1u;
    for (uint32_t i = 0u; i < 5u; ++i) if (w == k_cut[i].width && h == 8u * k_cut[i].rows) return 1u;
    return 0u;
}
__attribute__((used)) uint32_t r64_play_raw(void) {
    const volatile uint8_t *photo = (const volatile uint8_t *)0x01B19D78u;
    const uint32_t w = *(const volatile uint16_t *)(photo + 0x418), h = *(const volatile uint16_t *)(photo + 0x41A);
    return photo[1] ? photo[1] : r64_play_ours(w, h) | r64_play_ours(h, w);
}
#ifndef PRO_HOST_TEST
/* 0x04338AC8, r0 = 0 for a size that is not in the list. [r11, #-0x25] is 1 for a file of this camera model. Two words are replaced. */
__attribute__((naked)) void gfx_r64_tramp_play_turn(void) {
    __asm__ volatile(
        "cmp r0, #0\n"
        "bne 1f\n"
        "ldrb r3, [r11, #-0x25]\n"
        "cmp r3, #1\n"
        "bne 1f\n"
        "ldr r0, [r4, #0x2c]\n"
        "ldr r1, [r4, #0x30]\n"
        "bl r64_play_ours\n"
        "cmp r0, #0\n"
        "beq 1f\n"
        "mov r3, #0\n"
        "strb r3, [r11, #-0x25]\n"
        "ldr pc, 2f\n"
        "1: cmp r0, #0\n"
        "moveq r3, #0\n"
        "ldr pc, 3f\n"
        "2: .word 0x04338B04\n"
        "3: .word 0x04338AD0\n");
}
/* 0x02175E2C and 0x021104D4: ldrb r3, [r3, #1] */
__attribute__((naked)) void gfx_r64_tramp_play_raw(void) {
    __asm__ volatile(
        "push {r3, lr}\n"
        "bl r64_play_raw\n"
        "mov r3, r0\n"
        "pop {r1, pc}\n");
}
#endif

/* ---- One photo ---- */
/* The height of its JPEG, and how far below the middle of the frame its middle is. 0: it is not 21:9. */
uint32_t gfx_r64_wide_height(const uint8_t *job, int32_t *down) {
    const R64Shot *s = gfx_r64_shot(job);
    const uint32_t size = gate(job);
    if (!s || !s->wide || job[0x935] || job[0x8DA] != SHAPE_16_9 || size >= 5u) return 0u;
    if (down) *down = 8 * k_cut[size].from + 4 * k_cut[size].rows - k_cut[size].height / 2;
    return 8u * k_cut[size].rows;
}
uint32_t gfx_r64_uncut(const uint8_t *job) {
    const R64Shot *s = gfx_r64_shot(job);
    return gfx_r64_wide_height(job, 0) && s->wide == 1u;
}

static uint32_t word(const uint8_t *p) { return p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24; }
static uint32_t half(const uint8_t *p) { return p[0] | (uint32_t)p[1] << 8; }
static uint32_t be(const uint8_t *p) { return (uint32_t)p[0] << 8 | p[1]; }

/* Where the data begins, or 0. sof: where the height is. across: blocks in a row. A black-and-white file may have one colour. */
static uint32_t header(const uint8_t *j, uint32_t len, uint32_t width, uint32_t height, uint32_t *sof, uint32_t *across) {
    uint32_t at = 2u, seen = 0u;
    if (len < 32u || be(j) != 0xFFD8u) return 0u;
    while (at < 0x80000u && at + 32u < len && j[at] == 0xFFu) {
        const uint32_t mark = j[at + 1u], n = be(j + at + 2u);
        const uint8_t *p = j + at + 4u;
        if (mark < 0xC0u || mark - 0xD0u < 10u || n < 2u || n > len - at - 4u) return 0u;
        if (mark == 0xC0u) {
            const uint32_t colours = p[5];
            if (seen & 1u || p[0] != 8u || be(p + 1) != height || be(p + 3) != width || n != 8u + 3u * colours) return 0u;
            if (colours == 3u ? p[7] != 0x21u || p[10] != 0x11u || p[13] != 0x11u : colours != 1u) return 0u;
            *sof = at + 5u;
            *across = width / (colours == 3u ? 16u : 8u);
            seen |= 1u;
        } else if (mark < 0xD0u && mark != 0xC4u) return 0u;                                          /* another kind of JPEG */
        else if (mark == 0xDDu) {
            if (n != 4u || be(p) != 4u) return 0u;
            seen |= 2u;
        }
        at += 2u + n;
        if (mark == 0xDAu) {
            const uint32_t channels = *across == width/16u ? 3u : 1u;
            return seen == 3u && p[0] == channels && n == 6u + channels*2u && at < len - 2u ? at : 0u;
        }
    }
    return 0u;
}

/* In the data a byte 0xFF is followed by 0, or by the number of a mark. 1: none of these four is 0xFF. */
static uint32_t plain(uint32_t w) { return !((~w - 0x01010101u) & w & 0x80808080u); }
/* Behind the n-th mark from p on, counting from 0. 0: something else is there. */
static const uint8_t *after(const uint8_t *p, const uint8_t *end, uint32_t n) {
    for (uint32_t seen = 0u; p < end;) {
        if (!((uintptr_t)p & 3u) && end - p >= 4 && plain(*(const Word *)(const void *)p)) { p += 4; continue; }
        if (*p++ != 0xFFu) continue;
        const uint32_t m = *p++;
        if (!m) continue;
        if (m != 0xD0u + (seen & 7u)) return 0;
        if (++seen == n) return p;
    }
    return 0;
}
/* The n-th mark back from the end. last: the number of the first one that way. */
static const uint8_t *before(const uint8_t *from, const uint8_t *end, uint32_t n, uint32_t last) {
    for (uint32_t seen = 0u; end > from;) {
        if (!((uintptr_t)end & 3u) && end - from >= 4 && plain(*(const Word *)(const void *)(end - 4))) { end -= 4; continue; }
        if (*--end != 0xFFu) continue;
        const uint32_t m = end[1];
        if (!m) continue;
        if (m != 0xD0u + ((last - seen) & 7u)) return 0;
        if (++seen == n) return end;
    }
    return 0;
}

/* n bytes to a lower place. Whole words are read, up to 3 bytes behind the last one. */
static void move(uint8_t *to, const uint8_t *from, uint32_t n) {
    while (n && (uintptr_t)to & 3u) { *to++ = *from++; --n; }
    const uint32_t low = ((uintptr_t)from & 3u) * 8u;
    const Word *s = (const Word *)(const void *)(from - low / 8u);
    Word *d = (Word *)(void *)to;
    uint32_t a = *s++;
    if (!low) {
        for (; n >= 16u; n -= 16u, s += 4, d += 4) {
            const uint32_t b = s[0], c = s[1], e = s[2];
            __builtin_prefetch(s + 32);
            d[0] = a; d[1] = b; d[2] = c; d[3] = e;
            a = s[3];
        }
    } else {
        for (; n >= 16u; n -= 16u, s += 4, d += 4) {
            const uint32_t b = s[0], c = s[1], e = s[2], f = s[3];
            __builtin_prefetch(s + 32);
            d[0] = a >> low | b << (32u - low); d[1] = b >> low | c << (32u - low);
            d[2] = c >> low | e << (32u - low); d[3] = e >> low | f << (32u - low);
            a = f;
        }
    }
    to = (uint8_t *)d;
    from = (const uint8_t *)(s - 1) + low / 8u;
    while (n--) *to++ = *from++;
}

/* 1: the photo's memory is ours for one piece. The first moved byte must be followed by all the others, so this waits up to 10 s,
 * longer than the other steps do. 0: the photo has lost its memory, and stock has nothing left to save either. */
static uint32_t take(struct LiveHold *hold) {
    for (uint32_t i = 0u; i < 50u && live_take(hold) == UHDR_LOCK; ++i) hold->waited = 0u;
    return !hold->why;
}

/* The new length, or 0. */
static uint32_t cut(uint8_t *j, uint32_t len, uint32_t k, struct LiveHold *hold) {
    if (k >= 5u || len < 16u) return 0u;
    const uint32_t height = k_cut[k].height, lines = 8u * k_cut[k].rows, top = 8u * k_cut[k].from;
    uint32_t sof = 0u, across = 0u, size = 0u, n = 0u;
    const uint32_t data = header(j, len, k_cut[k].width, height, &sof, &across);
    if (!data || be(j+4u) > len - 4u) return 0u;
    uint8_t *t = gfx_r64_tiff(j, &size);
    if (!t || size > data - 12u) return 0u;
    const uint32_t exif = gfx_r64_exif(t, size, word(t + 4), 0x8769u), tall = exif ? gfx_r64_exif(t, size, word(t + exif + 8u), 0xA003u) : 0u;
    if (!tall || half(t + tall + 8u) != height) return 0u;
    /* The place of the focus point, in the maker's part */
    const uint32_t maker = gfx_r64_exif_bytes(t, size, 0x927Cu, 7u, &n);
    const uint32_t focus = maker && n >= 32u && word(t + maker) == 0x494A5546u ? gfx_r64_exif(t + maker, n, word(t + maker + 8u), 0x1023u) : 0u;

    const uint32_t first = k_cut[k].from * across, last = first + k_cut[k].rows * across, marks = (height / 8u * across + 3u) / 4u - 1u;
    const uint8_t *end = j + len - 2u;
    if (first & 31u || last & 3u || be(end) != 0xFFD9u) return 0u;
    const uint8_t *a = after(j + data, end, first / 4u), *b = a ? before(a, end, marks - last / 4u + 1u, marks - 1u) : 0;
    if (!b) return 0u;

    const uint32_t keep = (uint32_t)(b - a);
    for (uint32_t done = 0u, piece; done < keep; done += piece) {
        piece = keep - done < PIECE ? keep - done : PIECE;
        if (!take(hold)) return 0u;
        move(j + data + done, a + done, piece);
        live_put(j + data + done, piece);
    }
    if (!take(hold)) return 0u;
    j[data + keep] = 0xFFu;
    j[data + keep + 1u] = 0xD9u;
    live_put(j + data + keep, 2u);
    if (!take(hold)) return 0u;
    j[sof] = (uint8_t)(lines >> 8);
    j[sof + 1u] = (uint8_t)lines;
    t[tall + 8u] = (uint8_t)lines;
    t[tall + 9u] = (uint8_t)(lines >> 8);
    if (focus && half(t + maker + focus + 2u) == 3u && word(t + maker + focus + 4u) == 2u) {
        uint8_t *y = t + maker + focus + 10u;
        uint32_t v = half(y);
        v = v < top ? 0u : v - top < lines ? v - top : lines - 1u;
        y[0] = (uint8_t)v;
        y[1] = (uint8_t)(v >> 8);
    }
    live_put(j, data);
    return data + keep + 2u;
}

#include "r31_save.inc"

/* Saving task, before anything else happens to the JPEG. A photo that stock saves twice is cut once: then it has another height. */
static void edit(uint8_t *job, uint32_t part, uint32_t reduce) {
    if (part > 1u || (reduce ? part || job[0x8D8] || job[0x8DA] || job[0xD46] || job[0x947] : !gfx_r64_uncut(job))) return;
    uint8_t *at = job + SOURCE + part * PART;
    /* Not for a computer, which already knows the size (0x02325728), nor where stock saves in another way or in pieces. */
    if (job[0x958] == 1u || job[0x4171] || job[0x4197] || job[0x4198] || word(at + 0x18) || word(at + 0x1C) || word(at + 0x20)) return;
    const uint8_t *tag = job + 0x2C, *stock = STOCK_ROW(tag, KIND, SUB - part);
    const uint32_t len = word(at + 8), room = STOCK_ROOM(job[0xD46], job[0x8E1], job[0x8DA]), span = (len + UNIT - 1u) & ~(UNIT - 1u);
    if (!stock || word(stock + 8) != word(at) || word(stock + 12) != word(at + 4) || len < 0x10000u || room > 0x5000000u || len > room) return;
    ProMemBlock b;
    b.pa = (uint64_t)word(at + 4) << 32 | word(at); b.size = span; b.cls = 0u;
    ProMemWindow w;
    struct LiveHold hold;
    for (uint32_t i = 0u; i < sizeof hold / 4u; ++i) ((volatile uint32_t *)&hold)[i] = 0u;
    live_row(&hold, tag, KIND, SUB - part, b.pa);
    hold.low = 0u;                                          /* only bytes that stock itself is about to save are written here */
    if (!pro_mem_open(PRO_MEM_UHDR, &b, span, OWNER, &w)) return;
    /* The stock cache loop compares signed addresses. */
    const uint32_t now = (w.va ^ (w.va + span)) >> 31 ? 0u :
                         reduce ? stage_half(tag,&b,&w,len,&hold,r31_fine(gfx_r64_shot(job))) : cut((uint8_t *)(uintptr_t)w.va, len, gate(job), &hold);
    if (now) {
        *(volatile uint32_t *)(void *)(at + 8) = now;
        if (reduce) r31_set_status(gfx_r64_shot(job),R31_REDUCED);
        else gfx_r64_shot(job)->wide = 2u;
        /* Not sent to the phone by itself: the smaller copy that stock makes for that (0x02359034) stops the camera with an
         * error for a shape it does not know. 0x02299D6C reads this mark after us, and 0x0232400C clears it for some photos too. */
        *(volatile uint8_t *)(job + 0xCD9) = 0u;
    }
    pro_mem_close(PRO_MEM_UHDR, &b, span, &w);
}

void gfx_r64_cut(uint8_t *job, uint32_t part) {
    if (part > 1u || job[0x935]) return;
    R64Shot *note = gfx_r64_shot(job);
    if (r31_status(note) == R31_STAGED) {
        edit(job,part,1u);
        if (r31_status(note) == R31_STAGED) r31_set_status(note,R31_ASK);
        pro_mem_shot_give(PRO_MEM_UHDR,job+0x2c,STAGE_SUB);
    } else if (note && note->wide == 1u) edit(job,part,0u);
}

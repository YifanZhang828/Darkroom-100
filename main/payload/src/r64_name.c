/* SPDX-License-Identifier: GPL-2.0-only */
/* The name of the film in a photo, and on the screen in Playback, for GFX100S 2.13.
 *
 * Written: stock leaves 256 blank bytes for the EXIF comment of each JPEG. "GFX100S V3.30 / Film 06 / Kodak Ektachrome E100" goes
 * there. R6.4 and V3.0 through V3.23 originals remain readable. The reserved field size is unchanged, and a comment that has anything in it stays.
 * Shown: stock reads the EXIF part of a file when it gets a picture, often one or two pictures ahead. The film is noted then,
 * under the photo's time. When a picture comes on the screen, stock hands its facts to the UI, its time among them. So the name
 * belongs to the picture that is there, and a picture without such a comment has none. */
#include "r64.h"
#include "r64_hold.h"

enum { KIND = 0x2B, SUB = 0x22, OWNER = 0x13, BLOCK = 0x1000000, SOURCE = 0x41B0, PART = 0x270,        /* as in pro_uhdr_live.inc */
       TEXT = 8 + 96 };

static uint32_t word(const uint8_t *p) { return p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24; }
static uint32_t half(const uint8_t *p) { return p[0] | (uint32_t)p[1] << 8; }

static uint32_t put(uint8_t *out, uint32_t n, const char *s) {
    while (*s) out[n++] = (uint8_t)*s++;
    return n;
}
/* The comment with EXIF's mark for ASCII before it and a zero after it. Returns its length. */
static uint32_t version_label(uint32_t film, uint8_t text[TEXT], uint32_t prior, uint32_t effect) {
    const uint32_t p = effect & 3u, filter = effect >> 2 & 7u;
    uint32_t n = put(text, 0u, "ASCII");
    while (n < 8u) text[n++] = 0u;
    /* Select the complete expected version. V3.21 adds one byte. */
    n = put(text, n, prior == 2u ? "GFX100S R6.4 / Film " : prior == 1u ? "GFX100S V3.0 / Film " :
                     prior == 3u ? "GFX100S V3.1 / Film " : prior == 4u ? "GFX100S V3.2 / Film " :
                     prior == 5u ? "GFX100S V3.21 / Film " : prior == 6u ? "GFX100S V3.22 / Film " : prior == 7u ? "GFX100S V3.23 / Film " : "GFX100S V3.30 / Film ");
    text[n++] = (uint8_t)('0' + film / 10u);
    text[n++] = (uint8_t)('0' + film % 10u);
    n = put(text, put(text, n, " / "), k_r64_film_name[film]);
    if (p) n = put(text, n, p == 1u ? " / PULL -1" : p == 2u ? " / PUSH +1" : " / PUSH +2");
    if (filter && filter < R31_FILTERS) {
        n = put(text, n, " / BW ");
        text[n++] = (uint8_t)"-YORGB"[filter];
    }
    if (effect & 32u) n = put(text, n, " / FINE");
    text[n++] = 0u;
    return n;
}

/* ---- EXIF, always "II" from this camera ---- */
#define entry gfx_r64_exif
#define bytes gfx_r64_exif_bytes
uint32_t entry(const uint8_t *tiff, uint32_t size, uint32_t ifd, uint32_t tag) {    /* where an entry is, or 0 */
    if (size < 10u || ifd < 8u || ifd > size - 2u) return 0u;
    const uint32_t n = half(tiff + ifd);
    if (n > 256u || n * 12u + 2u > size - ifd) return 0u;
    for (uint32_t i = 0u, at = ifd + 2u; i < n; ++i, at += 12u) if (half(tiff + at) == tag) return at;
    return 0u;
}
/* The bytes of a longer entry in the EXIF directory. 0: not there, or not all of it. */
uint32_t bytes(const uint8_t *t, uint32_t size, uint32_t tag, uint32_t type, uint32_t *n) {
    if (size < 10u) return 0u;
    const uint32_t exif = entry(t, size, word(t + 4), 0x8769u), at = exif ? entry(t, size, word(t + exif + 8u), tag) : 0u;
    if (!at || half(t + at + 2u) != type) return 0u;
    const uint32_t count = word(t + at + 4u), place = word(t + at + 8u);
    if (count < 8u || place < 8u || place > size || count > size - place) return 0u;
    *n = count;
    return place;
}
static uint32_t tiff_ok(const uint8_t *t, uint32_t size) { return size >= 64u && size <= 0x80000u && word(t) == 0x002A4949u; }
uint8_t *gfx_r64_tiff(uint8_t *j, uint32_t *size) {         /* SOI, APP1, its length, "Exif" and two zeros come first */
    *size = ((uint32_t)j[4] << 8 | j[5]) - 8u;
    return word(j) == 0xE1FFD8FFu && word(j + 6) == 0x66697845u && !half(j + 10) && *size < 0x10000u && tiff_ok(j + 12, *size) ? j + 12 : 0;
}

/* ---- Writing ---- */
void gfx_r64_caption(uint8_t *job, uint32_t part) {
    const uint32_t film = part < 2u ? gfx_r64_film(job) : 0u;
    if (!film || film > R31_LOOKS) return;
    uint8_t text[TEXT];
    const R64Shot *s = gfx_r64_shot(job);
    uint32_t effect = r31_look(s);
    if (s && !job[0x935]) {
        if (r31_bw(film)) effect |= (uint32_t)(s->marks >> R31_FILTER_AT & 7u) << 2;
        if ((s->done & R31_MARK_GRAIN) && gfx_r31_ei(film, 0u)) effect |= 32u;
    }
    const uint32_t n = version_label(film, text, 0u, effect);
    /* The JPEG as in live_add. */
    const uint8_t *tag = job + 0x2C, *at = job + SOURCE + part * PART;
    const uint8_t *stock = ((const uint8_t *(*)(const uint8_t *, uint32_t, uint32_t))0x02291B7Cu)(tag, KIND, SUB - part);
    if (!stock || word(stock + 8) != word(at) || word(stock + 12) != word(at + 4)) return;
    ProMemBlock b;
    b.pa = (uint64_t)word(at + 4) << 32 | word(at); b.size = BLOCK; b.cls = 0u;
    ProMemWindow w;
    struct LiveHold hold;
    for (uint32_t i = 0u; i < sizeof hold / 4u; ++i) ((volatile uint32_t *)&hold)[i] = 0u;
    live_row(&hold, tag, KIND, SUB - part, b.pa);
    if (!pro_mem_open(PRO_MEM_UHDR, &b, BLOCK, OWNER, &w)) return;
    if (!live_take(&hold)) {
        uint32_t room = 0u, blank = 0u, size;
        uint8_t *t = gfx_r64_tiff((uint8_t *)(uintptr_t)w.va, &size);
        if (t) {
            const uint32_t place = bytes(t, size, 0x9286u, 7u, &room);
            t += place;
            blank = place && room >= n;
        }
        for (uint32_t i = 0u; blank && i < room; ++i) if (t[i] && t[i] != ' ') blank = 0u;
        for (uint32_t i = 0u; blank && i < room; ++i) ((volatile uint8_t *)t)[i] = i < n ? text[i] : 0u;
        live_put(t, blank ? room : 0u);
    }
    pro_mem_close(PRO_MEM_UHDR, &b, BLOCK, &w);
}

/* ---- Reading ---- */
enum { SEEN = 16, TWO = 255 };                              /* TWO: photos of one second that don't have the same film */
static struct { volatile uint32_t day, time, film; } s_seen[SEEN];
static volatile uint32_t s_at, s_busy;

/* "2026:12:26 15:04:05" as two words of digits. 0: something else. */
static uint32_t moment(const uint8_t *t, uint32_t out[2]) {
    static const char k_form[] = "0000:00:00 00:00:00";
    out[0] = out[1] = 0u;
    for (uint32_t i = 0u, n = 0u; i < 19u; ++i) {
        if (k_form[i] != '0') { if (t[i] != (uint8_t)k_form[i]) return 0u; continue; }
        const uint32_t digit = t[i] - (uint32_t)'0';
        if (digit > 9u) return 0u;
        out[n >> 3] = out[n >> 3] << 4 | digit;             /* year, month and day, then the time */
        ++n;
    }
    return out[0] != 0u;
}

/* Tag 0x1436 in the maker's part: 0 in a photo, some bodies write 64, another number after a RAW conversion. */
static uint32_t converted(const uint8_t *tiff, uint32_t size) {
    uint32_t n = 0u;
    const uint32_t at = bytes(tiff, size, 0x927Cu, 7u, &n);
    const uint8_t *m = tiff + at;
    if (!at || n < 32u || word(m) != 0x494A5546u || word(m + 4) != 0x4D4C4946u) return 0u;      /* "FUJIFILM" */
    const uint32_t e = entry(m, n, word(m + 8), 0x1436u), v = e ? half(m + e + 8u) : 0u;
    return v && v != 64u;
}

void gfx_r64_seen(const uint8_t *tiff, uint32_t size) {
    uint32_t n = 0u, when[2];
    if (!tiff_ok(tiff, size)) return;
    const uint32_t date = bytes(tiff, size, 0x9003u, 2u, &n);
    if (!date || n < 20u || !moment(tiff + date, when)) return;
    const uint32_t at = bytes(tiff, size, 0x9286u, 7u, &n);
    const uint8_t *c = tiff + at;
    /* The writer accepts any blank field large enough for this particular
     * film, including its terminator. TEXT is only the stack bound. */
    if (!at || n < 30u) { c = tiff; n = 0u; }
    const uint32_t digit = n && ((c[19] == '2' && (c[20] - (uint32_t)'1' < 3u)) || (c[19]=='3' && c[20]=='0')) ? 29u : 28u;
    uint32_t film = n >= digit+2u && c[digit] - (uint32_t)'0' < 10u && c[digit+1u] - (uint32_t)'0' < 10u ?
                    (c[digit] - (uint32_t)'0') * 10u + c[digit+1u] - (uint32_t)'0' : 0u;
    if (film > R31_LOOKS) film = 0u;
    if (film) {
        uint8_t text[TEXT];                                 /* every byte must be as written above */
        const uint32_t prior = digit == 29u ? (c[20] == '1' ? 5u : c[20] == '2' ? 6u : c[20] == '3' ? 7u : 0u) : c[16] == 'R' ? 2u : c[19] == '0' ? 1u : c[19] == '1' ? 3u : 4u;
        const uint32_t legacy = prior == 1u || prior == 2u;
        uint32_t match = 0u;
        const uint32_t real = !legacy && gfx_r31_ei(film, 0u);
        const uint32_t choices = real ? R31_PROCESSES : 1u;
        for (uint32_t p = 0; p < choices && (!legacy || film <= 32u); ++p) {
            uint32_t length = version_label(film, text, prior, p), k = 0u;
            while (k < length && k < n && c[k] == text[k]) ++k;
            if (k == length) { match = film | p << 6; break; }
            if (legacy || k + 1u != length || k >= n) continue;
            /* At most two seven-character fields, always in this order.
             * Read a possible cue, then require the whole exact spelling. */
            uint32_t filter = 0u;
            if (r31_bw(film) && n - k > 7u)
                for (uint32_t f=1u; f<R31_FILTERS; ++f) if (c[k+3u]=='B' && c[k+6u]==(uint8_t)"-YORGB"[f]) filter=f;
            const uint32_t pos = k + (filter ? 7u : 0u);
            const uint32_t fine = real && n - pos > 7u && c[pos+3u]=='F';
            if (!fine && !filter) continue;
            length = version_label(film, text, prior, p | filter << 2 | fine << 5);
            while (k < length && k < n && c[k] == text[k]) ++k;
            if (k == length) { match = film | p << 6; break; }
        }
        film = match;
    }
    if (!film) {                                            /* a RAW file converted in the camera has the time of its photo */
        if (!converted(tiff, size)) return;
        film = TWO;
    }
    /* Even = stable. Never wait for a reader or writer in the display interrupt. */
    uint32_t free = __atomic_load_n(&s_busy, __ATOMIC_RELAXED);
    if (free & 1u) return;
    if (!__atomic_compare_exchange_n(&s_busy, &free, free + 1u, 0, __ATOMIC_ACQUIRE, __ATOMIC_RELAXED)) return;
    uint32_t i = 0u;
    while (i < SEEN && !(s_seen[i].film && s_seen[i].day == when[0] && s_seen[i].time == when[1])) ++i;
    if (i < SEEN) {
        if (s_seen[i].film != film) s_seen[i].film = TWO;
    } else {
        i = s_at++ % SEEN;
        s_seen[i].film = 0u;                                /* the display looks between any two of these */
        s_seen[i].day = when[0];
        s_seen[i].time = when[1];
        s_seen[i].film = film;
    }
    __atomic_store_n(&s_busy, free + 2u, __ATOMIC_RELEASE);
}

/* From the display interrupt. 0x03B7C56C leads to the facts that 0x0433C018 passes on with each picture, the time is at 0x9D. */
uint32_t gfx_r64_shown(void) {
    const uint32_t facts = *(const volatile uint32_t *)(uintptr_t)0x03B7C56Cu;
    uint32_t when[2];
    if (facts - 0x00800000u > 0x7F000000u || !moment((const uint8_t *)(uintptr_t)(facts + 0x9Du), when)) return 0u;
    const uint32_t epoch = __atomic_load_n(&s_busy, __ATOMIC_ACQUIRE);
    if (epoch & 1u) return 0u;
    for (uint32_t i = 0u; i < SEEN; ++i) {
        const uint32_t film = s_seen[i].film;
        if (film && s_seen[i].day == when[0] && s_seen[i].time == when[1]) {
            __atomic_thread_fence(__ATOMIC_ACQUIRE);
            return film != TWO && epoch == __atomic_load_n(&s_busy, __ATOMIC_RELAXED) ? film : 0u;
        }
    }
    return 0u;
}

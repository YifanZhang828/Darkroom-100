/* SPDX-License-Identifier: GPL-2.0-only */
/* Portable, synthetic row store for date_styles.py. No device I/O. */
#include <stdint.h>
#include <string.h>

enum { STRIDE = 11808, STAMP_ROWS = 320 };
static uint16_t plane[STAMP_ROWS][STRIDE];
static uint32_t top, count, frame_width, cut_height;
static uint8_t input[0x6000];

static uint16_t *pro_mf_row(uint32_t row) {
    if (!count) top = row;
    if (row != top + count || count >= STAMP_ROWS || row >= 8749u) return 0;
    memset(plane[count], 0, sizeof plane[count]);
    return plane[count++];
}
static uint32_t pro_mf_mark_owned(void) { return 1; }
static void pro_mf_row_done(const uint16_t *p, uint32_t n) { (void)p; (void)n; }
static uint32_t ask_stock(const uint8_t *job) { (void)job; return 0; }
#define R64_MARKS_HOST 1
#include "r64_marks.c"
static R64Shot shot;
volatile uint32_t g_r64_roll;
uint32_t gfx_r64_window(const uint8_t *job) { (void)job; return frame_width; }
uint32_t gfx_r64_wide_height(const uint8_t *job, int32_t *down) { (void)job; (void)down; return cut_height; }
R64Shot *gfx_r64_shot(const uint8_t *job) { (void)job; return &shot; }
uint32_t live_take(struct LiveHold *l) { (void)l; return 0; }
void live_put(const uint8_t *p, uint32_t n) { (void)p; (void)n; }
void live_row(struct LiveHold *l, const uint8_t *t, uint32_t c, uint32_t s, uint64_t pa) {
    (void)l; (void)t; (void)c; (void)s; (void)pa;
}

int stamp_check(const uint8_t *t, const uint8_t *z, uint32_t packed, char *out,
                uint32_t width, int32_t *box) {
    if (!clock_text(t, z, packed, out)) return 0;
    memcpy(input + 0x3384, t, 19);
    memcpy(input + 0x5E36, z, 6);
    frame_width = width;
    shot.zone = (uint8_t)packed;
#ifndef TEST_LEGACY_321
    shot.style = (uint16_t)(packed >> 8);
#endif
    shot.done = 0;
    if (gfx_r64_date_box(input, box)) return -1;
    shot.done = R64_MARK_DATE;
    return gfx_r64_date_box(input, box) ? 1 : -2;
}

const uint16_t *stamp_render(uint32_t packed, uint32_t mono, uint32_t *span) {
    Photo p;
    const uint32_t black[] = {4096,4096,4096,4096};
    char label[DATE_CHARS];
    count = 0;
    look(input, black, &p);
    if (!date_label(input, packed, label) || !print_date(input, &p, label, mono)) return 0;
    span[0] = top;
    span[1] = count;
    return &plane[0][0];
}
int stamp_stroke(char c, int32_t x, int32_t y) { return distance(c,x,y); }

void stamp_shape(uint32_t shape, uint32_t cut) {
    input[0x8DA] = (uint8_t)shape;
    cut_height = cut;
}

#ifdef DATE_STYLE_SANITIZE
#include <assert.h>
#include <stdio.h>

/* Fixed seed, fixed lengths: EXIF fields are byte spans, not C strings. */
static uint32_t seed = 34882332u;
static uint32_t next_sample(void) {
    seed = seed * 1103515245u + 12345u;
    return seed;
}
int main(void) {
    static const uint8_t time[] = "2024:02:29 23:59:59", offset[] = "-10:15";
    static const uint8_t bad[] = "2009:55:14 24:00:00";
    char out[DATE_CHARS];
    int32_t box[4];
    uint32_t span[2], labels = 0, prints = 0;
    for (uint32_t style = 0; style <= 65535u; ++style) {
        uint32_t id = (style << 8) | (1 + style % 27);
        int valid = (style & 31) < 30 && ((style >> 5) & 15) < 10 && (style >> 9) < 3;
        assert(stamp_check(time, offset, id, out, 2912, box) == valid);
        if (valid) ++labels;
        assert(!stamp_check(bad, offset, id, out, 2912, box));
        if (valid && style % 3u == 0) {
            assert(stamp_render(id, style % 2u, span));
            ++prints;
        }
    }
    assert(labels == 900 && prints == 300);
    unsigned accepted = 0;
    for (unsigned i = 0; i < 200000u; ++i) {
        uint8_t t[19], z[6];
        memcpy(t, time, sizeof t);
        memcpy(z, offset, sizeof z);
        unsigned a = next_sample() % 19, b = next_sample() % 6;
        t[a] = (uint8_t)(next_sample() >> 24);
        z[b] = (uint8_t)(next_sample() >> 24);
        uint32_t city = 1u + next_sample() % 27u;
        uint32_t style = next_sample() % 1536u;
        if (clock_text(t, z, city | style << 8, out)) {
            assert(out[0] >= '0' && out[0] <= '9');
            ++accepted;
        }
    }
    assert(accepted && accepted < 200000u);
    puts("PASS ASan/UBSan 65536 style encodings, 300 prints and 200000 altered EXIF date/offset pairs");
}
#endif

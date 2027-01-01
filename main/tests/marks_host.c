/* SPDX-License-Identifier: GPL-2.0-only */
/* r64_marks.c on the computer, for replay_marks.py: the same source as in the card, over a plane the test gives. */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
static uint16_t *plane;
static uint32_t window;
volatile uint32_t g_r64_roll;
#if defined(TEST_GRAIN_ROWS)
uint16_t *pro_mf_row(uint32_t y);
uint32_t pro_mf_mark_owned(void);
void pro_mf_row_done(const uint16_t *first, uint32_t samples);
#else
uint16_t *pro_mf_row(uint32_t y) { return plane + (size_t)y * 11808u; }
uint32_t pro_mf_mark_owned(void) { return 1u; }
void pro_mf_row_done(const uint16_t *first, uint32_t samples) { (void)first; (void)samples; }
#endif
static uint32_t ask_stock(const uint8_t *job);
#define R64_MARKS_HOST 1
#include "../payload/src/r64_marks.c"
static uint32_t corrected;
static uint32_t ask_stock(const uint8_t *job) { (void)job; return corrected; }
void host_lens(uint32_t scale, const uint32_t *step) {      /* scale 0: a lens without a table */
    corrected = scale != 0;
    s_table.scale[0] = s_table.scale[1] = (uint16_t)scale;
    memcpy(s_table.step, step, sizeof s_table.step);
}
/* Ordinary exposures have no roll word. Mirror the film captured in
 * the shutter record instead of treating every ordinary frame as ID 0. */
static uint32_t single_film;
uint32_t gfx_r64_film(const uint8_t *job) {
    (void)job;
    return r64_roll_film() ? r64_roll_film() : single_film;
}
uint32_t gfx_r64_window(const uint8_t *job) { (void)job; return window; }
uint32_t gfx_r64_wide_height(const uint8_t *job, int32_t *down) { (void)job; (void)down; return 0; }
R64Shot *gfx_r64_shot(const uint8_t *job) { (void)job; return 0; }
#ifndef TEST_GRAIN_ROWS
uint32_t live_take(struct LiveHold *l) { (void)l; return 0; }
void live_put(const uint8_t *p, uint32_t n) { (void)p; (void)n; }
void live_row(struct LiveHold *l, const uint8_t *t, uint32_t c, uint32_t s, uint64_t pa) { (void)l; (void)t; (void)c; (void)s; (void)pa; }

#endif

uint32_t host_clock(const uint8_t *time, const uint8_t *offset, uint32_t zone, char *out, uint32_t capacity) {
    return time && offset && out && capacity >= DATE_CHARS && clock_text(time,offset,zone,out);
}
uint32_t host_label(const uint8_t *job, char *out, uint32_t capacity) {
    return job && out && capacity >= DATE_CHARS && date_label(job, 1u, out);
}
static Photo setup(uint16_t *raw, const uint8_t *job, uint32_t roll, uint32_t win, uint32_t black) {
    const uint32_t b[4] = { black, black, black, black };
    Photo p;
    plane = raw; g_r64_roll = roll; window = win;
    look(job, b, &p);
    return p;
}
uint32_t host_date(uint16_t *raw, const uint8_t *job, uint32_t roll, uint32_t win, uint32_t black, uint32_t mono) {
    Photo p = setup(raw, job, roll, win, black);
    char label[DATE_CHARS];
    return date_label(job, r64_roll_zone(roll), label) && print_date(job, &p, label, mono);
}
uint32_t host_glow(uint16_t *raw, const uint8_t *job, uint32_t roll, uint32_t win, uint32_t black, uint8_t *work, uint32_t film) {
    Photo p = setup(raw, job, roll, win, black);
    struct LiveHold hold = { 0 };
    if (roll && film != r64_roll_film()) return 0;
    single_film = film;
    const uint32_t done = glow_with(job, &p, work, &hold);
    single_film = 0;
    return done;
}
uint32_t host_work(void) { return WORK; }
uint32_t host_net(uint32_t c16) { return net(c16); }
uint32_t host_code(uint32_t v) { return k_code[min(v >> 9, 127u)]; }
uint32_t host_stroke(int32_t ch, int32_t x, int32_t y) { return (uint32_t)distance((char)ch,x,y); }
/* Full precision texture on a synthetic plane, cross-checked against the packaged build. */
uint32_t host_emulsion(uint16_t *raw, const uint8_t *job, uint32_t roll, uint32_t win, uint32_t black,
                       const R31Grain *grain, uint32_t process, uint32_t seed) {
    Photo p = setup(raw, job, roll, win, black);
    return grain_with(job, &p, grain, r64_roll_format(), process, seed);
}

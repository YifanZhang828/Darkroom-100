/* SPDX-License-Identifier: GPL-2.0-only */
/* V3.1 development simulations. EI is a metering guide, never a write to
 * the ISO selector. These are aesthetic controls for rendered photographs,
 * not measured sensitometry or a prescription for a processing lab.
 *
 * Derive each curve from that film's existing 93 knots. Pull opens the toe
 * and restrains the shoulder. Push steepens the middle and deepens shadows.
 * Gentle, opposing RGB changes are strongest in low midtones. B&W uses
 * identical channel transforms. 0 = digital look: leave it alone.
 */
#include "r64.h"
typedef struct {
    uint16_t speed;                   /* nominal speed */
    uint8_t slope, head;              /* contrast and change of HDR headroom */
    int8_t warmth, tint;              /* small film-specific interlayer shifts */
} Stock;
static const Stock stock[R31_LOOKS+1] = {
    [2] = {400,  48, 21,  3,  1},    /* Portra */
    [3] = {400,  43, 18, -2, -2},    /* PRO 400H */
    [4] = {64,   26, 10,  3,  0},    /* historical reversal look */
    [5] = {250,  44, 17,  1, -1},
    [6] = {100,  28, 12, -2,  2},    /* E100 */
    [7] = {1600, 50, 24, -2, -1},
    [12]= {800,  49, 20,  2,  2},    /* 800T: its separate highlight glow stays on */
    [13]= {200,  39, 16,  4,  1},
    [14]= {100,  33, 13,  3,  2},
    [17]= {50,   41, 17,  2, -1},
    [18]= {200,  45, 18,  0, -1},
    [19]= {500,  48, 22,  1,  2},
    [20]= {100,  43, 17,  2,  1},
    [21]= {100,  39, 13, -1, -1},
    [22]= {320,  52, 22,  0,  1},
    [23]= {500,  46, 19, -3, -1},
    [24]= {500,  32, 13, -3,  1},
    [25]= {400,  55, 18,  0,  0},    /* Tri-X */
    [27]= {400,  60, 25,  0,  0},    /* HP5 Plus */
    [28]= {100,  39, 15,  0,  0},
    [29]= {400,  37, 17,  0,  0},    /* chromogenic XP2 */
    [31]= {80,   42, 14,  0,  0},
    [32]= {200,  46, 16,  0,  0},
#include "r31_extra_develop.inc"
};

uint32_t gfx_r31_ei(uint32_t id, uint32_t process) {
    const uint32_t iso = id <= R31_LOOKS ? stock[id].speed : 0u;
    return process == R31_PULL ? iso / 2u : process == R31_PUSH ? iso * 2u : process == R31_PUSH2 ? iso * 4u : iso;
}
uint32_t gfx_r31_ev(uint32_t id, uint32_t process) {
    uint32_t ev = gfx_r64_film_ev100(id);
    if (!ev || !process || process >= R31_PROCESSES || id > R31_LOOKS) return ev;
    uint32_t d = stock[id].head;
    if (process == R31_PULL) return ev+d > 300u ? 300u : ev+d;
    if (process == R31_PUSH2) d += d*3u/4u;
    return ev < 100u+d ? 100u : ev-d;
}
void gfx_r31_tone(uint32_t id, uint32_t process, uint8_t *out) {
    if (!out || !process || process >= R31_PROCESSES || id > R31_LOOKS || !stock[id].speed) return;
    const Stock *f = stock + id;
    const int32_t gain = process == R31_PULL ? -4 : process == R31_PUSH ? 5 : 8;
    for (uint32_t c = 0; c < 3u; ++c) {
        const int32_t dye = (c == 0 ? f->warmth : c == 2u ? -f->warmth : 0) + (c == 1u ? -2 : 1)*f->tint;
        int32_t floor = 0;
        for (uint32_t i = 0; i < 31u; ++i, out += 2) {
            int32_t y = out[0] + 256*out[1];
            if (y > 16383) y = 16383;
            int32_t bell = y*(16383-y) >> 14;
            int32_t pivot = ((2*y-16383)*f->slope >> 10) + dye*3;
            y += (bell * pivot * gain + 4096) >> 13;
            if (y < floor) y = floor;
            if (y > 16383) y = 16383;
            out[0] = (uint8_t)y;
            out[1] = (uint8_t)(y >> 8);
            floor = y;
        }
    }
}

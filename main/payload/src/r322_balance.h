/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef GFX_R322_BALANCE_H
#define GFX_R322_BALANCE_H
#include <stdint.h>

/* Compensate in the existing print matrix, after r5_ccm[_filter] and
 * only for a selected physical film. Input is a linear RGB model. The
 * current multipliers are estimated from the same two triplets as
 * pro_natcolor_wb_alpha_q10(). No write to original gains, raw samples,
 * camera WB memory, C1-C6, presets or RAF metadata.
 *
 * Reference G,R,B: first-generation GFX100S 2.13 (gc843), 3200 K and
 * mired interpolation near 5500 K. The eight tungsten stocks match
 * lab/looks/tune31.py. B&W uses the daylight reference *before* its
 * stock-specific spectral mix. Individual bodies, tint and clipping
 * before the matrix can leave residual error. See docs/V322.md. */
static inline uint32_t r322_u16(const uint8_t *p) {
    return p[0] | (uint32_t)p[1] << 8;
}
static inline uint32_t r322_compensate(uint32_t film, uint8_t *out, const uint8_t *cfg) {
    if (film - 1u >= 61u || !cfg || !out || out[0] != 1u || cfg[0x142]) return 0u;
    uint32_t g = r322_u16(cfg + 0xAAu), r, b;
    if (g) {
        r = r322_u16(cfg + 0xA8u);
        b = r322_u16(cfg + 0xACu);
    } else {
        g = r322_u16(cfg + 0x13Cu);
        r = r322_u16(cfg + 0x13Eu);
        b = r322_u16(cfg + 0x140u);
    }
    if (g - 64u > 4032u || r < g / 2u || b < g / 2u || r > 8u*g || b > 8u*g) return 0u;
    const uint32_t tungsten = film == 12u || film - 18u < 7u;
    const int32_t red = (int32_t)((((g << 16) + r/2u) / r * (tungsten ? 357u : 539u) + 151u) / 302u);
    const int32_t blue = (int32_t)((((g << 16) + b/2u) / b * (tungsten ? 806u : 520u) + 151u) / 302u);
    uint16_t pending[9];
    for (uint32_t i = 0; i < 9u; ++i) {
        const int32_t m = (int16_t)r322_u16(out + 2u + i*2u);
        if (m < -4096 || m > 4095) return 0u;
        const int32_t q = i%3u == 0u ? red : i%3u == 2u ? blue : 65536;
        /* Even at g=65, b=32, 4096 * q fits into signed 32 bits. */
        const int32_t magnitude = ((m < 0 ? -m : m)*q + 32768) >> 16;
        const int32_t v = m < 0 ? -magnitude : magnitude;
        if (v < -4096 || v > 4095) return 0u;      /* never publish a partial matrix */
        pending[i] = (uint16_t)v;
    }
    for (uint32_t i = 0; i < 9u; ++i) {
        out[2u + i*2u] = (uint8_t)pending[i];
        out[3u + i*2u] = (uint8_t)(pending[i] >> 8);
    }
    return 1u;
}
#endif

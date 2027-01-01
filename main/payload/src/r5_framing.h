/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef GFX_R5_FRAMING_H
#define GFX_R5_FRAMING_H
#include <stdint.h>
/* Corresponding view angles at full size. The ratios are 1.300, 1.5965 and 2.0565. */
#define R5_GUIDE 9u
#define R5_CROP 12u
static inline uint32_t r5_width(uint32_t v) {
    if (v-R5_GUIDE>=6u) return 0;
    if (v>=R5_CROP)v-=3u;
    return v==R5_GUIDE ? 8960u : (v==R5_GUIDE+1u?7296u:5664u);
}
static inline uint32_t r5_full_frame(void) {
#if defined(__arm__)
    const volatile uint8_t *m=(const volatile uint8_t*)0x01c97eb8u;
    return (uint32_t)m[0]-0x21u<4u && !m[0x70] && !m[0x58d];
#else
    return 0;
#endif
}
#endif

/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef GFX_R31_HALF_H
#define GFX_R31_HALF_H
#include <stdint.h>

/* Memory belongs to the calling photo saver. The source and scratch area
 * must be disjoint. Only the scan (including EOI) is staged. Nothing in the
 * original file is modified. A failed sink or a bad scan returns zero. */
enum { R31_SCRATCH = 0x11000, R31_BATCH = 0x8000 };
typedef uint32_t (*R31Write)(void *to, const uint8_t *p, uint32_t n);
typedef struct {
    uint32_t scan, sof;                  /* offsets of scan and SOF height */
} R31Header;
uint32_t gfx_r31_half(const uint8_t *src, uint32_t len, uint32_t w, uint32_t h, void *scratch,
                      R31Write sink, void *to, R31Header *got);
/* fine=0 uses the 2:1 path, fine=1 uses the fixed 182:129 path. */
uint32_t gfx_r31_resize(const uint8_t *src, uint32_t len, uint32_t w, uint32_t h, void *scratch,
                        R31Write sink, void *to, R31Header *got, uint32_t fine);
#endif

/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef GF_GRAY63_H
#define GF_GRAY63_H
#include "gm64.h"
#ifdef __cplusplus
extern "C" {
#endif
/* Fill exactly rows*width bytes, no padding. Return a gm_reason.
 * The caller retains exclusive use of the staging buffer and stripe until
 * return. Zero output length on failure. Never use a base JPEG as staging. */
typedef unsigned (*gfx_stripe_reader)(void *ctx,uint32_t y,unsigned rows,
                                      unsigned width,uint8_t *pixels);
/* Conservative visible-sample check for one gain-mode band (up to 8
 * real rows). Does not change the stream or quantization. */
int gfx_gray63_signal(const uint8_t *pixels,unsigned width,unsigned rows);
int gfx_gray63(uint8_t *stage,size_t capacity,uint8_t *stripe,size_t stripe_bytes,
               unsigned width,unsigned height,unsigned gain_map,
               gfx_stripe_reader reader,void *ctx,uint64_t frame,
               const gm_hooks *hooks,uint32_t *written);
#ifdef __cplusplus
}
#endif
#endif

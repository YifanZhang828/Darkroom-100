/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef GFX_GRAIN_H
#define GFX_GRAIN_H
#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
struct gfx_roll;
/* Reference strengths and kernel widths are fitted model parameters, NOT
 * measurements of particle diameter or a conversion between PGI and RMS. */
typedef struct {
    uint32_t model;         /* revision << 16 | response << 8 | native hint */
    uint32_t code_x100;    /* reference gray noise, hundredths of an 8-bit code */
    uint32_t radius_x100;  /* model kernel scale, hundredths of a micrometre */
    uint32_t chroma_pct;   /* independent colour contribution, zero for B&W */
} gfx_grain;
enum gfx_grain_hint {
    GFX_NATIVE_WEAK_SMALL=1, GFX_NATIVE_WEAK_LARGE,
    GFX_NATIVE_STRONG_SMALL, GFX_NATIVE_STRONG_LARGE
};
enum gfx_response {
    GFX_NEGATIVE=1, GFX_REVERSAL, GFX_SILVER, GFX_FINE_MONO, GFX_CHROMOGENIC
};
int gfx_grain_get(unsigned film,gfx_grain *out);
unsigned gfx_grain_width_um(unsigned format);
size_t gfx_grain_scratch(void);
/* Only for uncommitted output of a reserved exposure. Pass an owned RGBA8
 * tile with source stride in bytes. Four-byte aligned private scratch must
 * not alias the tile or roll record. Pixel coordinates are absolute within
 * the finished crop. Alpha is invariant. Deterministic tiling and retries.
 * Do not also enable the camera's stock grain filter. */
int gfx_grain_tile(const struct gfx_roll *roll,unsigned serial,unsigned token,
                   uint32_t width,uint32_t height,uint32_t x0,uint32_t y0,
                   uint32_t tw,uint32_t th,uint8_t *pixels,size_t bytes,uint32_t stride,
                   void *scratch,size_t capacity);
#ifdef __cplusplus
}
#endif
#endif

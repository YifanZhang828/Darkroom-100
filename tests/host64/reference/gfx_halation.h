/* SPDX-License-Identifier: GPL-2.0-only
 * CineStill 800T emulation. Separate, owned record buffer. No finder hook.
 * Acquire complete neutral rows before the film transform, read the sealed
 * light map after the transform, then apply date and grain. Neither the
 * stamp, grain nor JPEG gain metadata are light sources.
 */
#ifndef GFX_HALATION_H
#define GFX_HALATION_H
#include "gfx_roll.h"
#ifdef __cplusplus
extern "C" {
#endif
#define GFX_800T 12u
#define GFX_HALATION_MAX (1344u*1024u)
size_t gfx_halation_bytes(unsigned width,unsigned height);
/* First row is y=0. Later bands must be contiguous within the same
 * exposure. No input pointer survives. Format is GFX_135..GFX_69, or 0
 * for a standalone still in the ordinary 35 mm simulation. */
int gfx_halation_rows(void *work,size_t cap,uint32_t hi,uint32_t lo,unsigned format,
                 unsigned w,unsigned h,unsigned y,unsigned rows,
                 const uint8_t *neutral,size_t n,unsigned stride);
int gfx_halation_tile(const void *work,size_t cap,uint32_t hi,uint32_t lo,unsigned format,
                 unsigned w,unsigned h,unsigned x,unsigned y,unsigned tw,unsigned th,
                 uint8_t *data,size_t n,unsigned stride);
/* Checks the live roll record, including the film number and frame token. */
int gfx_roll_halation(const gfx_roll *r,uint32_t serial,uint32_t token,
                unsigned w,unsigned h,uint8_t *neutral,size_t n,unsigned stride,
                void *work,size_t cap);
int gfx_roll_apply_halation(const gfx_roll *r,uint32_t serial,uint32_t token,
                unsigned w,unsigned h,uint8_t *graded,size_t n,unsigned stride,
                const void *work,size_t cap);
#ifdef __cplusplus
}
#endif
#endif

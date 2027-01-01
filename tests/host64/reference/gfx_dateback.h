/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef GFX_DATEBACK_H
#define GFX_DATEBACK_H
#include "gfx_roll.h"
#ifdef __cplusplus
extern "C" {
#endif

#define GFX_STAMP_BYTES 15u
/* Shutter UTC in minutes since 1970-01-01. Dates 1970..2399.
 * GMT is fixed. No numeric suffix, local timezone or DST substitution.
 * The string "YYYY.MM.DD GMT" includes its NUL in GFX_STAMP_BYTES.
 * The off state produces an empty string. No default when RTC is missing. */
int gfx_date_label(const gfx_roll *roll,unsigned serial,unsigned token,
                   uint32_t utc_minute,char *label,uint32_t size);
/* Apply once to the final, cropped RGBA8 record buffer BEFORE grain.
 * EXIF orientation 1..8 positions the LED at visible bottom right.
 * Absolute coordinates allow stripes without seams. Never for live view. */
int gfx_date_tile(const gfx_roll *roll,unsigned serial,unsigned token,
                  uint32_t utc_minute,unsigned orientation,
                  uint32_t width,uint32_t height,uint32_t x0,uint32_t y0,
                  uint32_t tw,uint32_t th,uint8_t *pixels,size_t bytes,uint32_t stride);
#ifdef __cplusplus
}
#endif
#endif

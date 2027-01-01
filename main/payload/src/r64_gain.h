/* SPDX-License-Identifier: GPL-2.0-only */
/* HDR gain map of the part of the frame that the JPEG shows, between pro_uhdr_live.inc, where the photo's memory and the file
 * are, and r64_gain.c. */
#ifndef PRO_R64_GAIN_H
#define PRO_R64_GAIN_H
#include <stdint.h>
#include "r64_hold.h"

/* The 16 MB block of one photo: 2 bytes for each cell from 0x1000 on, eight rows of codes, the finished JPEG of the map and
 * the bytes of the photo's header that change. */
enum { R64_CELLS = 2912, R64_CELL_ROWS = 2184, R64_LEAST = 182, R64_GRID = 0x1000, R64_STRIP = 0xC23000, R64_GAIN = 0xC29000,
       R64_SAVED = 0xE29000, R64_WORK = 0xE49000 };
_Static_assert(R64_GRID + 2 * R64_CELLS * R64_CELL_ROWS <= R64_STRIP && R64_STRIP + 8 * R64_CELLS <= R64_GAIN &&
               R64_GAIN + 0x200000 <= R64_SAVED && R64_SAVED + 0x20000 <= R64_WORK && R64_WORK <= 0x1000000, "work area");

/* LiveLevel in pro_uhdr_live.inc. The numbers are for the sum of eight samples. */
typedef struct { uint32_t black, floor, white8, lit, slope128, shift, highest, total; } R64Level;
/* The end of LiveHead. cells: columns << 16 | rows of the map, 0 for one of R6.3. size: the JPEG it is for, in the same way.
 * ev: what the last code stands for, in 1/100 EV. */
typedef struct { uint32_t peak, top, total, cells, size, ev, lit; } R64Map;

uint32_t gfx_r64_cells(const uint8_t *job);                 /* cells across the whole frame, or 0: as R6.3 does it */
uint32_t gfx_r64_ev(const uint8_t *job);
uint32_t gfx_r64_grid(const uint8_t *job, const uint8_t *raw, uint8_t *grid, uint32_t cols, R64Level *v, struct LiveHold *hold,
                      R64Map *map);                         /* 0, or why there is no map */
uint32_t gfx_r64_gain(uint8_t *work, R64Map *map, uint32_t cap, struct LiveHold *hold, uint32_t *why);      /* bytes at R64_GAIN, or 0 */
uint32_t gfx_r64_tone(uint8_t *codes, uint32_t n, uint32_t ev, struct LiveHold *hold);                      /* 0, or why not */
/* The JPEG of finished codes, with half the cells across and down each time until it fits. cells: before and after. */
uint32_t gfx_r64_fit(uint8_t *codes, uint32_t *cells, uint8_t *out, uint32_t cap, struct LiveHold *hold);

/* A finished map in memory of our own, for a photo that found no 16 MB block. */
typedef struct { uint32_t state, photo[5], at, len; R64Map map; } R64Kept;
uint8_t *gfx_r64_kept_head(void);                           /* 68 KB for the bytes of the photo's header, for the saving task alone */
uint32_t gfx_r64_keep(const uint8_t *job, const uint8_t *raw, const R64Level *v, struct LiveHold *hold, uint32_t *lit);  /* 0, or why not */
const R64Kept *gfx_r64_kept(const uint8_t *job);            /* the one of this photo, or 0. It belongs to the caller until */
/* One that is too long for the file of its photo gets an eighth of its cells across and down, in its place: its length, or 0. codes:
 * room for them. */
uint32_t gfx_r64_means(uint8_t *map, uint32_t len, uint32_t *cells, uint8_t *codes, uint32_t cap, struct LiveHold *hold);
void gfx_r64_drop(const R64Kept *k);
void gfx_r64_forget(const uint8_t *job);                    /* what an earlier photo left under the same tag */

/* The encoder of R6.3. more: makes the eight rows from y on in gray, and without it gray has all of them. */
#define uhdr_encode_gray gfx_r64_encode
uint32_t uhdr_encode_gray(const uint8_t *gray, int W, int H, uint8_t *out, uint32_t cap, int gain_map, struct LiveHold *hold,
                          uint32_t (*more)(void *, uint32_t), void *with);
#endif

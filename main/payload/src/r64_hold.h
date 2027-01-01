/* SPDX-License-Identifier: GPL-2.0-only */
/* Writing into the memory of one photo, shared by pro_uhdr_live.inc, where the rules stand, and r64_marks.c:
 * live_row names a block, live_take asks for the lock and whether the photo still owns it, live_put gives the lock back. */
#ifndef PRO_R64_HOLD_H
#define PRO_R64_HOLD_H
#include <stdint.h>
#include "pro_memory.h"
struct LiveHold { uint32_t n, low, why, waited; ProMemRow r[2]; };
#define live_take gfx_r64_hold_take
#define live_put  gfx_r64_hold_put
#define live_row  gfx_r64_hold_row
uint32_t live_take(struct LiveHold *l);                     /* 0: write now, at most 32 KB or one line */
void live_put(const uint8_t *p, uint32_t n);
/* While already holding the lock, publish the first of two small spans. */
void gfx_r31_hold_clean(const uint8_t *p, uint32_t n);
void live_row(struct LiveHold *l, const uint8_t *tag, uint32_t cls, uint32_t sub, uint64_t pa);
#endif

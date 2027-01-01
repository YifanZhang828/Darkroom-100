/* SPDX-License-Identifier: GPL-2.0-only */
/* Included by r64_wide.c. Single JPEG, L 4:3 only. The worker has already
 * reserved at most one block under this photo's tag. The saver uses only
 * its own scratch. Refusals, including timeout and malformed last marker,
 * happen before any change to the original scan. */
#include "r31_half.h"
#include "r64_gain.h"
enum { STAGE_SUB = 0x5F, STAGE_LIMIT = 2400 };    /* same tag as LIVE_SUB; ticks are 10 ms */
typedef struct {
    struct LiveHold *hold;
    uint8_t *data;
    uint32_t length, start;
} Stage;
static uint32_t stage_out(void *p, const uint8_t *src, uint32_t n) {
    Stage *s = (Stage *)p;
    if (n > PIECE || n > UNIT - 4u - s->length || R32(0x0005C104u) - s->start >= STAGE_LIMIT ||
        live_take(s->hold)) return 0u;
    uint8_t *dst = s->data + s->length;
    move(dst, src, n);
    live_put(dst, n);
    s->length += n;
    return 1u;
}
static void le16(uint8_t *p, uint32_t v) { p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); }
static uint32_t dimension(const uint8_t *t, uint32_t size, uint32_t dir, uint32_t tag, uint32_t want) {
    uint32_t i = gfx_r64_exif(t, size, dir, tag);
    if (!i || word(t + i + 4u) != 1u) return 0u;
    const uint32_t type = half(t + i + 2u);
    return (type == 3u ? half(t+i+8u) == want : type == 4u && word(t+i+8u) == want) ? i+8u : 0u;
}
static uint32_t smaller(uint8_t *j, uint32_t len, Stage *s, uint32_t fine) {
    if (len < 65536u || be(j + 4u) > len-4u) return 0;
    uint32_t size, n;
    uint8_t *t = gfx_r64_tiff(j, &size);
    if (!t || size > len-12u) return 0;
    const uint32_t exif = gfx_r64_exif(t, size, word(t+4), 0x8769u);
    if (!exif || half(t+exif+2u) != 4u || word(t+exif+4u) != 1u) return 0;
    const uint32_t dir = word(t+exif+8u);
    const uint32_t x = dimension(t,size,dir,0xA002u,11648u), y = dimension(t,size,dir,0xA003u,8736u);
    if (!x || !y) return 0;
    const uint32_t maker = gfx_r64_exif_bytes(t,size,0x927Cu,7u,&n);
    uint32_t focus = maker && n >= 32u && word(t+maker) == 0x494A5546u ?
                     gfx_r64_exif(t+maker,n,word(t+maker+8u),0x1023u) : 0u;
    if (focus && (half(t+maker+focus+2u) != 3u || word(t+maker+focus+4u) != 2u)) focus = 0;
    R31Header h;
    if (!gfx_r31_resize(j,len,11648u,8736u,gfx_r64_kept_head(),stage_out,s,&h,fine) ||
        h.scan < size+12u || h.sof < size+12u || s->length > len-h.scan || !s->length) return 0;
    /* Ownership and timeout checked one last time before publishing. The
     * original block remains stock's throughout. Like a wide cut, after
     * starting the copy only a lost block / lock can stop it. */
    if (R32(0x0005C104u) - s->start >= STAGE_LIMIT) return 0;
    for (uint32_t at = 0u, k; at < s->length; at += k) {
        k = s->length-at < PIECE-16u ? s->length-at : PIECE-16u;
        if (!take(s->hold)) return 0;
        move(j+h.scan+at,s->data+at,k);
        /* The last scan bytes, dimensions and focus point are one
         * operation. Never reacquire the stage after the final byte.
         * 16 bytes reserved for the metadata keeps each write <=32 KiB. */
        if (at+k == s->length) { gfx_r31_hold_clean(j+h.scan+at,k); break; }
        live_put(j+h.scan+at,k);
    }
    const uint32_t ow=fine?8256u:5824u, oh=fine?6192u:4368u;
    le16(t+x,ow); le16(t+y,oh);
    if (focus) {
        uint8_t *xy = t+maker+focus+8u;
        uint32_t fx = half(xy), fy = half(xy+2);
        if (fx < 11648u && fy < 8736u) { le16(xy,fx*ow/11648u); le16(xy+2,fy*oh/8736u); }
    }
    j[h.sof] = oh >> 8; j[h.sof+1u] = oh & 255u;
    j[h.sof+2u] = ow >> 8; j[h.sof+3u] = ow & 255u;
    live_put(j,h.scan);
    return h.scan+s->length;
}

/* Low JPEG memory must never wait for a high window reset. Also require
 * distinct physical ranges, the job mark for low memory and both rows. */
static uint32_t stage_half(const uint8_t *tag, ProMemBlock *photo, ProMemWindow *image, uint32_t len,
                           struct LiveHold *hold, uint32_t fine) {
    ProMemBlock b;
    ProMemWindow w;
    if (!pro_mem_shot_find(tag,STAGE_SUB,&b) || (photo->pa < 0x86000000u && b.pa >= 0x86000000u) ||
        (b.pa < photo->pa + photo->size && photo->pa < b.pa + UNIT)) return 0u;
    live_row(hold,tag,KIND,STAGE_SUB,b.pa);
    if (photo->pa < 0x86000000u) hold->low = 1u;
    if (!pro_mem_open(PRO_MEM_UHDR,&b,UNIT,OWNER,&w)) return 0u;
    uint32_t result = 0;
    if (!((w.va ^ (w.va + UNIT)) >> 31) &&
        (w.va >= image->va + photo->size || image->va >= w.va + UNIT) && !live_take(hold)) {
        live_put(0,0);
        Stage s = {hold,(uint8_t *)(uintptr_t)w.va,0,R32(0x0005C104u)};
        result = smaller((uint8_t *)(uintptr_t)image->va,len,&s,fine);
    }
    pro_mem_close(PRO_MEM_UHDR,&b,UNIT,&w);
    return result;
}

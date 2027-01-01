/* SPDX-License-Identifier: GPL-2.0-only
 * R5 2.13 experiment. Window geometry after xlxsui's GPL-2.0 digital_crop
 * (src/digital_crop/crop_rsz.S). No setting or backup writes, no edits of
 * the original teleconverter path. A distinct disabled-by-default control.
 */
#include "r5_framing.h"
#include "pro_native_menus.h"
#ifdef PRO_R64
#include "r64.h"
#endif
#if defined(__arm__)
__attribute__((used)) void r5_window(uint32_t *src,const uint8_t *job,uint32_t kind) {
#ifdef PRO_R64
    /* The front dial, or a roll of 135 film: this photo's own window, for every shape and for L, M and S. */
    if (job[0x935]) return; /* never apply either live crop to a RAW converted later in Playback */
    uint32_t own=gfx_r64_window(job);
    if (own) {
        if(kind || job[0x8d8]>2u || job[0x947] || src[2]!=11648u || src[3]!=8736u || src[0]>64u || src[1]>64u)return;
        src[0]+=11648u-own;src[1]+=8736u-own*3u/4u;
        src[2]=own;src[3]=own*3u/4u;
        return;
    }
    if (r64_roll() || r31_framed(gfx_r64_shot(job)))return;
#endif
    uint32_t v=__atomic_load_n(&g_pro_menu_state.values[PRO_MENU_SURROUND_VIEW],__ATOMIC_ACQUIRE);
    uint32_t w=r5_width(v);
    if(kind || job[0x8d8]!=0u || job[0x947]!=0u || !w || v<R5_CROP || !r5_full_frame())return;
    if(src[2]!=11648u || src[3]!=8736u || src[0]>64u || src[1]>64u)return;
    uint32_t h=w*3/4;
    src[0]+=src[2]-w;src[1]+=src[3]-h;
    src[2]=w;src[3]=h;
}
/* Arrive immediately after CMP [job+8D8],4. Reproduce both stock edges.
 * Only the still main branch may adjust the local source rectangle. */
__attribute__((naked)) void gfx_r5_window(void) {
    __asm__ volatile(
        "push {r0-r3,r12,lr}\n"
        "ldrb r3,[r5,#0x8d8]\n"
        "cmp r3,#4\n"
        "beq 1f\n"
        "sub r0,r11,#0x34\n"
        "mov r1,r5\n"
        "mov r2,r8\n"
        "bl r5_window\n"
        "pop {r0-r3,r12,lr}\n"
        "cmp r3,#4\n"
        "ldr pc,[pc,#-4]\n"
        ".word 0x0229F8F0\n"
        "1: pop {r0-r3,r12,lr}\n"
        "ldr pc,[pc,#-4]\n"
        ".word 0x0229FAB0\n");
}
#endif

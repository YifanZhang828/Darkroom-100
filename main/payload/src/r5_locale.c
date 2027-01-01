/* SPDX-License-Identifier: GPL-2.0-only
 * The camera loads exactly one language bank at 0x8a0000. Match two
 * fixed directory pointers in 2.13 rather than depending on a setting.
 * Only strings in the permanent extension menu pool can be localized. */
#include "r5_films.h"
__attribute__((used,section(".pro_menu_tables"),aligned(8)))
const volatile uint32_t g_r5_labels[R5_COUNT*3u]={0};
/* Read-only. packer/zh_menu.py writes a four-halfword header and sorted
 * (byte offset of ASCII, tagged UTF-16 index) pairs. No heap or cache
 * survives a language change. */
#define ZH_WORDS 3904u
#define ZH_INDEX_WORDS 1088u
extern const uint16_t g_r61_text[ZH_WORDS];
__attribute__((used,section(".pro_menu_tables"),aligned(8)))
const volatile uint16_t g_r61_names[ZH_INDEX_WORDS]={0};
static const uint16_t zh[R5_COUNT*2u][12]={
#include "r5_zh.inc"
};
const uint16_t *r5_localized(const char *text) {
    uint32_t p=(uint32_t)(uintptr_t)text;
    if(p<0x860000u || p>=0x880000u) return 0;
    const volatile uint32_t *lang=(const volatile uint32_t*)0x8a0000u;
    if(lang[3]!=0x8b3390u || lang[7]!=0x8b3954u)return 0;
    const volatile uint16_t *table=g_r61_names;
    uint32_t n=table[0], base=table[1]|((uint32_t)table[2]<<16);
    if(n && n<=(ZH_INDEX_WORDS-4u)/2u && p>=base && p-base<table[3]) {
        uint32_t lo=0, hi=n, off=p-base;
        while(lo<hi) {
            uint32_t mid=(lo+hi)/2u;
            uint32_t key=table[4u+mid*2u];
            if(off<key) hi=mid;
            else if(off>key) lo=mid+1u;
            else {
                uint32_t pos=table[5u+mid*2u];
                if(pos<0x8000u) return 0;
                pos-=0x8000u;
                if(pos+19u>=ZH_WORDS) return 0;
                return &g_r61_text[pos];
            }
        }
    }
    for(uint32_t i=0;i<R5_COUNT;i++){
        if(g_r5_labels[i*3u+1u]==p)return zh[i*2u];
        if(g_r5_labels[i*3u+2u]==p)return zh[i*2u+1u];
    }
    return 0;
}

/* The film help page uses three message-number widgets (0x0D). The picker
 * uses the firmware's string-capable type 0x29. Switch just the register for
 * these three fields when they point into our label pool. No descriptor
 * writes or lifetime changes, and the stock language bank stays intact.
 * 2.13 entry at 03BF6170 replaces LDR r5,[r0,#12]; LDRH r2,[r0,#24]. */
__attribute__((naked)) void gfx_r5_info_text(void) {
    __asm__ volatile(
        "ldr r5,[r0,#12]\n"
        "cmp r5,#13\n"
        "bne 2f\n"
        "ldr r2,[r0,#4]\n"
        "lsr r2,r2,#17\n"
        "cmp r2,#0x43\n"
        "bne 2f\n"
        "movw r2,#0xfdc8\n"
        "movt r2,#0x0403\n"
        "cmp r0,r2\n"
        "beq 1f\n"
        "movw r2,#0x0458\n"
        "movt r2,#0x0404\n"
        "cmp r0,r2\n"
        "addne r2,r2,#0x54\n"
        "cmpne r0,r2\n"
        "bne 2f\n"
        "1: mov r5,#0x29\n"
        "2: ldrh r2,[r0,#0x18]\n"
        "ldr pc,[pc,#-4]\n"
        ".word 0x03bf6178\n");
}

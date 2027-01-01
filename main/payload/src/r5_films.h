/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef GFX100S_R5_FILMS_H
#define GFX100S_R5_FILMS_H
#include <stdint.h>
#define R5_COUNT 61u
#define R5_GROUPS 3u
#define R5_ICONS (R5_GROUPS+R5_COUNT)
static inline uint32_t r5_mono(uint32_t i) { return i-24u<8u || i-48u<13u; }
#define R5_FIRST 0x26u
#define R5_MODE 16u
#define R5_ICON 0xff000fa6u
#define R5_RAIL R5_ICON
#define R5_SMALL R5_ICON
#define R5_TILE (R5_SMALL + R5_GROUPS)
static inline uint32_t r5_is_film(uint32_t id) { return id-R5_FIRST < R5_COUNT; }
static inline uint32_t r5_is_mode(uint32_t m) { return m-R5_MODE < R5_COUNT; }
static inline uint32_t r5_is_icon(uint32_t id) { return id-R5_ICON < R5_ICONS; }
static inline const char *r5_tag(uint32_t i) {
    static const char tags[R5_COUNT][3] = {
#include "r5_tags.inc"
    };
    return i < R5_COUNT ? tags[i] : "";
}
uint32_t r5_build(uint32_t idx, uint16_t *dst);
uint32_t r5_build_filter(uint32_t idx, uint32_t filter, uint16_t *dst);
uint32_t r5_active(const uint8_t *cfg);
void r5_ccm(uint32_t idx,uint8_t *out);
void r5_ccm_filter(uint32_t idx,uint32_t filter,uint8_t *out);
void r5_tone(uint32_t idx,uint8_t *out);
void r5_chroma(uint32_t idx,uint8_t *out);
#endif

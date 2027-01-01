/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef GFX_CAPTION_H
#define GFX_CAPTION_H
#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
#define GFX_CAPTION_SIZE 96u
/* Unknown, natural finder and untagged images must not inherit the
 * currently selected film. IDs are the stable 1-based R6.3 menu order. */
const char *gfx_film_name(unsigned id);
unsigned gfx_film_caption(unsigned id,char *dst,size_t cap);
/* Solely for a newly generated JPEG WITHOUT an existing EXIF block. When
 * integrating with an EXIF owner, pass the description to it or keep a
 * separately associated caption. Do not patch a camera's MakerNote. */
unsigned gfx_film_exif(unsigned id,uint8_t *dst,size_t cap);
/* Existing EXIF owner: emit one ordinary JPEG COM segment in the primary
 * header, before building the gain metadata. Do not alter stored photos.
 * Both representations carry exactly the same canonical English caption. */
unsigned gfx_film_comment(unsigned id,uint8_t *dst,size_t cap);
/* Read a confirmed photograph's primary header only, ending at the first
 * SOS. Return 0 for missing, ambiguous or non-canonical labels. Does not
 * authenticate or decode pixels. Pass 0..length bytes including SOI. */
unsigned gfx_film_read(const uint8_t *jpeg,size_t length);
#ifdef __cplusplus
}
#endif
#endif

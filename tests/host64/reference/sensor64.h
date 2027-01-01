/* SPDX-License-Identifier: GPL-2.0-only
 * Controlled model for a decoded, corrected GFX100S R6.3 still layout.
 * Supplied arrays only. No device calls, task parsing or media operations.
 * The original raw and JPEG leases must be valid through their own stage.
 */
#ifndef GFX_SENSOR64_H
#define GFX_SENSOR64_H
#include "gm64.h"
#ifdef __cplusplus
extern "C" {
#endif
#define GFX_SENSOR_STRIDE 11808u /* uint16_t elements per unpacked row */
#define GFX_SENSOR_ROWS 8749u
#define GFX_SENSOR_BYTES ((size_t)GFX_SENSOR_STRIDE*GFX_SENSOR_ROWS*2u)
enum gfx_alignment {
    GFX_SCALE_U16=1,            /* full 16-bit codes, including shifted RAW */
    GFX_SCALE_RIGHT14,          /* confirmed low-aligned 14-bit plane */
    GFX_SCALE_R63_AUTO14        /* explicit archived 24x32 compatibility test */
};
typedef struct {
    const uint16_t *plane;
    size_t bytes;
    uint64_t frame;
    uint32_t stride,rows,green_parity,alignment;
    uint32_t black16[4],radial_q16[31]; /* observed, for this frame */
    uint32_t actual_dr;         /* resolved 100, 200, 400, not AUTO */
    uint32_t confirmed_800;     /* 1 only for independently proven dual marker */
} gfx_sensor;
typedef struct {
    uint64_t frame;
    uint32_t jpeg_w,jpeg_h;
    /* One-to-one final field within the 11648x8736 projection. Do not
     * derive a native 35mm selection or a lens model from an aspect ratio.
     * With archived_center=1 only, use the original centered L/M/S aspect
     * formula. The caller confirms that center and scale independently. */
    gm_crop field;
    uint32_t archived_center;
} gfx_sensor_view;
size_t gfx_sensor_bytes(unsigned tier); /* 0,4,8. Includes all staging. */
int gfx_sensor_capture(void *arena,size_t bytes,uint64_t frame,unsigned tier,
                       unsigned ev100,const gfx_sensor *source,const gm_hooks *hooks);
/* The RGB base is read-only. On a valid fallback pass it through as a
 * single part. Never retry a failed sink. Accepted output needs one
 * synchronous transaction spanning all parts; a failed write is not durable. */
int gfx_sensor_finish(void *arena,size_t bytes,uint64_t frame,const gfx_sensor_view *view,
                      const uint8_t *jpeg,size_t len,size_t available,
                      const gm_hooks *hooks,gm_result *result);
int gfx_sensor_discard(void *arena,size_t bytes,uint64_t frame);
#ifdef __cplusplus
}
#endif
#endif

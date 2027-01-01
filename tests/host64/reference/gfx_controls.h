/* Portable still-JPEG framing model. No firmware hooks, register access,
   file handles, camera addresses or storage settings. Single UI owner. */
#ifndef GFX_CONTROLS_H
#define GFX_CONTROLS_H
#include "gm64.h"
#ifdef __cplusplus
extern "C" {
#endif
enum gfx_role {GFX_APERTURE=0,GFX_ISO=1,GFX_ZOOM=2};
enum gfx_event {GFX_CLICK=1,GFX_TURN=2};
enum gfx_context {
    GFX_STILL_JPEG=0, GFX_MENU=1, GFX_PLAYBACK=2, GFX_MOVIE=3,
    GFX_RAW_ONLY=4, GFX_HALF_PRESSED=5, GFX_BUSY=6, GFX_SLEEP=7, GFX_DISABLED=8
};
enum gfx_action {
    GFX_PASS=0, GFX_ROLE_CHANGED=1, GFX_FORWARD_APERTURE=2,
    GFX_FORWARD_ISO=3, GFX_CROP_CHANGED=4, GFX_AT_LIMIT=5, GFX_INVALID=6,
    GFX_BLOCKED=7
};
enum gfx_ratio {
    GFX_ORIGINAL=0, GFX_43, GFX_32, GFX_169, GFX_11, GFX_6524, GFX_54, GFX_76, GFX_219
};
#define GFX_LEVELS 15u
typedef struct {
    uint32_t role,level,ratio;
} gfx_dial;
typedef struct {
    uint64_t frame;
    uint32_t source_w,source_h,level,ratio;
    gm_crop area;
} gfx_shot;

/* The adapter supplies debounced, short click and signed detent events.
   A click is consumed exactly once. Forward aperture and ISO *by role*
   to the original handlers only if allowed by the native lens / mode.
   PASS is for unrelated contexts. BLOCKED consumes input while a still
   is latched. Preserve the role and magnification as separate settings. */
unsigned gfx_dial_event(gfx_dial *dial,unsigned context,unsigned event,int detents);
unsigned gfx_set_ratio(gfx_dial *dial,unsigned context,unsigned ratio);
unsigned gfx_magnification(unsigned level); /* hundredths, 100 = 1x */
const char *gfx_role_zh(unsigned role);
const char *gfx_ratio_name(unsigned ratio);

/* Width/height before EXIF rotation. For native L/M/S, the first seven
   ratios retain their exact published JPEG sizes. Other source sizes use a
   fit-inside rectangle. 21:9 is always exact (7:3) with integral 1/8 cells.
   ax/ay are start-alignment constraints, e.g. 1 for the ideal rectangle,
   the actual JPEG iMCU for a coefficient crop, or 8*gain denominator for
   aligned grayscale gain JPEGs. No enlargement, padding or letterboxing. */
int gfx_plan(uint32_t w,uint32_t h,unsigned ratio,unsigned level,
             unsigned ax,unsigned ay,gm_crop *out);
int gfx_latch(const gfx_dial *dial,uint64_t id,uint32_t w,uint32_t h,gfx_shot *out);
/* Request a crop only from the same latched exposure and geometry. */
int gfx_match(const gfx_shot *shot,uint64_t id,uint32_t w,uint32_t h,gm_crop *out);
#ifdef __cplusplus
}
#endif
#endif

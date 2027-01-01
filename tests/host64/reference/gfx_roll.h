/* SPDX-License-Identifier: GPL-2.0-only
 * One owner, atomic storage. This is a policy, not a card DRM system.
 * Serialised representation is 20 little-endian u32 words, never a pointer.
 * Mutate a candidate copy, commit to persistent storage, then adopt it.
 * A backend must distinguish a brand new store from a torn or missing record.
 */
#ifndef GFX_ROLL_H
#define GFX_ROLL_H
#include "gfx_controls.h"
#include "gfx_grain.h"
#ifdef __cplusplus
extern "C" {
#endif

#define GFX_ROLL_BYTES 80u
enum gfx_date_mode { GFX_DATE_OFF=0, GFX_DATE_GMT=1 };
enum gfx_size { GFX_135=1, GFX_645, GFX_66, GFX_67, GFX_68, GFX_69 };
enum gfx_stock_size { GFX_24=1, GFX_36=2, GFX_120=4 };
enum gfx_exposure { GFX_P=1, GFX_S, GFX_A, GFX_M };
enum gfx_phase { GFX_DAMAGED=0, GFX_EMPTY, GFX_LOADED, GFX_WRITING, GFX_COMPLETE };
enum gfx_write_status { GFX_AMBIGUOUS=0, GFX_DURABLE, GFX_NOT_SAVED };
enum gfx_roll_result {
    GFX_OK=0, GFX_BAD_ROLL, GFX_LOCKED, GFX_BAD_FILM, GFX_BAD_FORMAT,
    GFX_CHOOSE_LENGTH, GFX_BAD_LENGTH, GFX_WRONG_MODE, GFX_BUSY_ROLL,
    GFX_NO_ROLL, GFX_WRONG_FRAME, GFX_RECONCILE, GFX_LIMIT, GFX_ROLL_FULL,
    GFX_BAD_INPUT
};
enum gfx_gate {
    GFX_GATE_SHUTTER=1, GFX_GATE_EV, GFX_GATE_FOCUS, GFX_GATE_LIVE, GFX_GATE_SLEEP,
    GFX_GATE_NEW_ROLL, GFX_GATE_FILM, GFX_GATE_FORMAT, GFX_GATE_MODE, GFX_GATE_DRIVE,
    GFX_GATE_MOVIE, GFX_GATE_CUSTOM, GFX_GATE_PREVIEW_LUT, GFX_GATE_CROP, GFX_GATE_PLAY,
    GFX_GATE_AUTO_REVIEW, GFX_GATE_DELETE, GFX_GATE_THUMBNAIL, GFX_GATE_BACK,
    GFX_GATE_RESET, GFX_GATE_REMOTE_PLAY, GFX_GATE_USB_VIEW, GFX_GATE_RAW_CONVERT,
    GFX_GATE_FILE_TRANSFER, GFX_GATE_GRAIN, GFX_GATE_HDR_EV, GFX_GATE_HDR_MODE,
    GFX_GATE_DATE_BACK, GFX_GATE_QUALITY, GFX_GATE_RAF, GFX_GATE_SECONDARY,
    GFX_GATE_LAST=GFX_GATE_SECONDARY
};
/* All indices are 1-based as on the R6.3 menu; translate to r5_build(film-1, ...)
 * only for the latched still. The live target is never a film slot. */
typedef struct gfx_roll {
    uint32_t magic, schema, revision, serial;
    uint32_t film, format, capacity, used;
    uint32_t mode, token, pending;
    gfx_grain grain;
    /* Version 4. Positive HDR headroom in centistops, separate from the
     * physical exposure compensation dial. Keep a copy across restarts. */
    uint32_t hdr_ev100, contrast_ppm;
    /* Date back is optional. Revision fixes format and rendering for the
     * whole roll. The date comes from the UTC clock at shutter time. */
    uint32_t date_mode, date_version;
    uint32_t crc;
} gfx_roll;

uint32_t gfx_hdr_target(unsigned film);
uint32_t gfx_contrast(unsigned film);
uint32_t gfx_roll_bytes(void);
uint32_t gfx_stock_mask(unsigned film);
unsigned gfx_medium_count(unsigned format);
const char *gfx_format_name(unsigned format);
const char *gfx_roll_reason(unsigned code);
int gfx_roll_init(gfx_roll *r);
unsigned gfx_roll_state(const gfx_roll *r);
int gfx_roll_allowed(const gfx_roll *r,unsigned gate);
int gfx_roll_load_ex(gfx_roll *r,unsigned film,unsigned format,unsigned length,unsigned mode,
                     unsigned date_mode);
int gfx_roll_load(gfx_roll *r,unsigned film,unsigned format,unsigned length,unsigned mode);
/* A successful reserve produces the key (serial, token). Persist BEFORE
 * starting any capture. Never reuse a key, including after a failed save.
 * Resolve the durable write by its exact key, also after a restart. */
int gfx_roll_reserve(gfx_roll *r,unsigned serial,unsigned mode);
int gfx_roll_settle(gfx_roll *r,unsigned serial,unsigned token,unsigned status);
int gfx_roll_record_film(const gfx_roll *r,unsigned serial,unsigned token);
int gfx_roll_neutral(const gfx_roll *r);
unsigned gfx_roll_dial(const gfx_roll *r,gfx_dial *dial,unsigned context,unsigned event,int detents);
/* 135 requires observed native 35 mm mode AND L 3:2. 120 requires a full 4:3
 * source to allow a single crop. The UI mock uses gfx_roll_demo for the field
 * of view of 135, never as a replacement for a native confirmation. */
int gfx_roll_rect(const gfx_roll *r,unsigned native35,unsigned large,
                  uint32_t w,uint32_t h,gm_crop *out);
int gfx_roll_demo(unsigned format,uint32_t w,uint32_t h,gm_crop *out);
int gfx_roll_read(gfx_roll *r,const uint8_t *little_endian,unsigned n);
int gfx_roll_write(const gfx_roll *r,uint8_t *little_endian,unsigned n);

#ifdef __cplusplus
}
#endif
#endif

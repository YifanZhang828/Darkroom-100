/*
 * GFX100S R6.4 independent host experiment. No firmware entry points.
 * All lengths are in bytes except for raw stride (uint16_t elements).
 * Cookie, input buffers, output structures and arena must be disjoint.
 * One owner at a time. The caller must hold an exclusive task lease until
 * the synchronous sink has returned. Never copy an active job.
 */
#ifndef GM64_H
#define GM64_H
#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif

#define GM_ARENA (16u * 1024u * 1024u)
#define GM_TAIL  ( 2u * 1024u * 1024u)
#define GM_ALIGN 64u
#define GM_MAX_W 11648u
#define GM_MAX_H 8736u

enum gm_reason {
    GM_OK=0, GM_DISABLED, GM_HALF_RESEARCH, GM_STORAGE, GM_RAW, GM_BLACK_BUFFER,
    GM_GEOMETRY, GM_STALE, GM_BAD_STATE, GM_MISMATCH, GM_JPEG, GM_CONFLICT,
    GM_CAPACITY, GM_ENCODER, GM_CANCELLED, GM_IO, GM_ARGUMENT, GM_CORRUPT, GM_LOST_SIGNAL
};
enum gm_sampling {
    GM_BOX=1,             /* ordinary equal-area bins */
    GM_NODE=2,            /* centre the 4-pixel bins on decoder nodes */
    GM_DETAIL=3           /* GM_NODE + bounded contrast correction at 1/4 */
};
enum gm_clock_event {
    GM_BEGIN_SAMPLE=1, GM_END_SAMPLE, GM_BEGIN_CHECK, GM_END_CHECK,
    GM_BEGIN_STATS, GM_END_STATS, GM_BEGIN_ENCODE, GM_END_ENCODE,
    GM_BEGIN_HEADER, GM_END_HEADER, GM_BEGIN_SINK, GM_END_SINK
};
typedef struct {
    const uint16_t *pixels;  /* host-endian unpacked Bayer, not packed RAF */
    size_t bytes;
    uint32_t width, height, stride;
    uint32_t x, y, crop_w, crop_h;   /* half-open rectangle in source pixels */
    uint32_t out_w, out_h;          /* intended JPEG dimensions, BEFORE rotation */
    uint32_t bits, black, white;
    uint32_t green;    /* absolute (source column + row) & 1 at a green site */
    uint32_t sampling; /* registered sampling mode, 0 if unknown -> SDR */
} gm_raw;

typedef struct {
    const uint8_t *data;
    size_t size;
} gm_part;
typedef int (*gm_sink)(void *opaque, const gm_part *parts, unsigned count);
typedef int (*gm_current)(void *opaque, uint64_t frame);
typedef void (*gm_trace)(void *opaque, unsigned event, unsigned tier);
typedef struct {
    void *opaque;
    gm_sink save;        /* exactly one call on commit, 0 = success, no retry */
    gm_current current;  /* optional, 0 aborts before publication, never retry */
    gm_trace trace;      /* optional timing markers, no clock in the core */
} gm_hooks;

typedef struct {
    uint32_t requested, sampled, tier; /* denominators 2/4/8, or 0 for SDR */
    uint32_t first, last;             /* first downgrade and terminal result */
    uint32_t attempts, saves, committed;
    uint32_t map_w, map_h, peak_code, weak_ceiling;
    uint32_t gray_bytes, added_bytes, work_bytes, half_bytes;
    uint64_t brightness_sum, green_sites;
} gm_result;

/* Return required bytes, including staging, for denominator 4 or 8.
   Includes the job record at the beginning of the aligned memory. */
size_t gm_bytes(uint32_t w, uint32_t h, unsigned tier);
size_t gm_min_bytes(void);

/* Start with a zero-filled, 64-byte aligned, private arena. Only reset after
   finish or discard. On accepted jobs even captured failures are recorded
   for one safe SDR save. No raw or hook pointers survive this return. */
int gm_capture(void *arena, size_t bytes, uint64_t frame, unsigned requested,
               const gm_raw *raw, const gm_hooks *hooks);

/* Immutable original JPEG. available = actual additional bytes guaranteed
   by the caller. On fallback the sink receives the original in one part.
   Invalid/stale jobs and malformed main images do not invoke the sink. */
int gm_finish(void *arena, size_t bytes, uint64_t frame,
              const uint8_t *jpeg, size_t length, size_t available,
              const gm_hooks *hooks, gm_result *out);
/* Host-only opt-in. A nonzero registration token means the final crop
   and rectification have been fixed at RAW time. The same token is needed
   at save time. Only even, one-to-one crops initially admit 1/2. The first
   stage may reread the immutable input for a histogram and JPEG encoding.
   A 1/4 grid remains intact until the 1/2 JPEG fits the actual tail. */
size_t gm_locked_bytes(uint32_t w,uint32_t h);
int gm_capture_locked(void *arena,size_t bytes,uint64_t frame,uint64_t registration,
                      const gm_raw *raw,const gm_hooks *hooks);
/* Research option. Only 1/2 uses the coarser Q90 table. Lower tiers
   use the normal table without an additional pass on the RAW buffer. */
int gm_capture_locked_q90(void *arena,size_t bytes,uint64_t frame,uint64_t registration,
                          const gm_raw *raw,const gm_hooks *hooks);
int gm_finish_locked(void *arena,size_t bytes,uint64_t frame,uint64_t registration,
                     const uint8_t *jpeg,size_t length,size_t available,
                     const gm_hooks *hooks,gm_result *out);
/* Late crop variant, never resizes. raw describes the full active area,
   GM_BOX at 1:1. small ROI units are relative to that area. The crop may
   start four pixels into a legacy 1/8 bin. Every boundary must align on
   the 1/4 grid, otherwise the untouched original is passed through. */
typedef struct {uint32_t x,y,w,h;} gm_crop;
/* Explicit positive HDR target, latched BEFORE consuming the RAW lease.
 * No API at JPEG completion can change this. Unqualified functions retain
 * the original 3 EV reference. The 2x research path needs registration.
 * ev100: 100..300, use_q90: 0 or 1. Other parameters as above/below. */
int gm_capture_ev(void *arena,size_t bytes,uint64_t frame,unsigned requested,
                  const gm_raw *raw,const gm_hooks *hooks,unsigned ev100);
int gm_capture_locked_ev(void *arena,size_t bytes,uint64_t frame,uint64_t registration,
                         const gm_raw *raw,const gm_hooks *hooks,int use_q90,unsigned ev100);
int gm_capture_deferred_ev(void *arena,size_t bytes,uint64_t frame,unsigned requested,
                           const gm_raw *raw,const gm_hooks *hooks,unsigned ev100);
int gm_capture_regions_ev(void *arena,size_t bytes,uint64_t frame,unsigned requested,
                          const gm_raw *raw,const gm_crop *regions,unsigned count,
                          const gm_hooks *hooks,unsigned ev100);
int gm_capture_deferred(void *arena,size_t bytes,uint64_t frame,unsigned requested,
                        const gm_raw *raw,const gm_hooks *hooks);
/* Registered late crop. Declare candidate 1:1, four-aligned rectangles
   while RAW is available. The caller may release this list immediately.
   NODE and DETAIL use cached edge cells to avoid bleeding outside the
   final composition. An unregistered selection keeps the unmodified SDR.
   Finish with gm_finish_deferred, work area from gm_bytes(w,h,4). */
#define GM_MAX_CROPS 8u
int gm_capture_regions(void *arena,size_t bytes,uint64_t frame,unsigned requested,
                       const gm_raw *raw,const gm_crop *regions,unsigned count,const gm_hooks *hooks);
int gm_finish_deferred(void *arena,size_t bytes,uint64_t frame,const gm_crop *crop,
                       const uint8_t *jpeg,size_t length,size_t available,
                       const gm_hooks *hooks,gm_result *out);
int gm_discard(void *arena, size_t bytes, uint64_t frame);
const char *gm_reason_zh(unsigned reason);

/* Host measurements. This never attaches an image. Supports the wider
   half-resolution workload for experiments only. The function requires
   an initialized input plane (no alias with dst) and stages no header
   until the caller chooses to use the returned length. Zero = failure. */
size_t gm_gray_bench(const uint8_t *src, size_t src_bytes, unsigned w, unsigned h,
                     size_t stride, uint8_t *dst, size_t capacity, unsigned banded);

#ifdef __cplusplus
}
#endif
#endif

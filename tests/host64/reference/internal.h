#ifndef GM_INTERNAL_H
#define GM_INTERNAL_H
#include "gm64.h"

#define GM_CEIL(n,k) (((n)+(k)-1u)/(k))
#define GM_PAD(n) (((n)+63u)&~(size_t)63u)
#define GM_METADATA 2048u
#define GM_SOFT_MAX 34u /* 34 * 3/255 EV = 0.40 EV */
#define GM_STAGE_MAX 4096u
#define GM_HOST_MAX 8192u
#define GM_CODE_MAX 192u

static inline unsigned short gm_u16(const uint8_t *b) {
    return (uint16_t)((unsigned)b[0]*256u+b[1]);
}
static inline uint32_t gm_min(uint32_t a, uint32_t b) { return a<b?a:b; }
static inline void gm_event(const gm_hooks *h,unsigned e,unsigned t) {
    if (h && h->trace) h->trace(h->opaque,e,t);
}
static inline int gm_wraps(const void *p,size_t n) {
    return !p || (uintptr_t)p>UINTPTR_MAX-n;
}
static inline int gm_overlap(const void *a,size_t n,const void *b,size_t m) {
    const uintptr_t x=(uintptr_t)a,y=(uintptr_t)b;
    return gm_wraps(a,n)||gm_wraps(b,m)||(x<=y?y-x<n:x-y<m);
}

typedef struct {
    uint8_t matrix[64];
    uint32_t reciprocal[64];
    int dark_dc;
} gm_quant;
typedef struct {
    const gm_quant *quant;
    uint8_t *out;
    size_t len, cap;
    uint32_t bits;
    unsigned pending,rows,w,h;
    int last_dc,failed,signal;
    uint16_t dc[12],ac[256];
    uint8_t dclen[12],aclen[256];
} gm_encoder;
int gm_jpeg_begin_half(gm_encoder *s,uint32_t w,uint32_t h,uint8_t *buf,size_t cap,int use_q90);
int gm_jpeg_begin(gm_encoder *s,uint32_t w,uint32_t h,uint8_t *buf,size_t cap);
int gm_jpeg_push(gm_encoder *s,const uint8_t *pixels,size_t stride,unsigned lines);
size_t gm_jpeg_end(gm_encoder *s);

typedef struct {
    uint32_t w,h;
    size_t insert;
} gm_base;
int gm_read_base(const uint8_t *jpeg,size_t len,gm_base *out);
int gm_headers_ev(uint8_t *space,size_t len,size_t base_len,size_t insert,
                  size_t gray_len,gm_part *primary,gm_part *secondary,unsigned ev100);
int gm_headers(uint8_t *space,size_t len,size_t base_len,size_t insert,
               size_t gray_len,gm_part *primary,gm_part *secondary);
#endif

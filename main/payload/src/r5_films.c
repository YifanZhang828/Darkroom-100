/* SPDX-License-Identifier: GPL-2.0-only
 * V3.1: 52 emulsions plus nine earlier camera looks. Internal R5 symbols kept for compatibility. No malloc, no card access. The LUT builder is called
 * only inside the existing two-buffer lock, on a look change. Reference
 * implementation: lab/looks. Widths and HDR/LOG/proofing paths remain stock.
 */
#include "r5_films.h"
#pragma clang fp contract(off)
enum { R6_MONO=21, R6_RGB=39 };
typedef struct {
    int16_t m[R5_COUNT][13]; /* CCM and four chroma coefficients, Q10 */
    /* One neutral row for the D50 look, one per monochrome response,
     * then three rows per colour look. All endpoints are 0 and 16383.
     * This representation is lossless and requires no working copy. */
    uint16_t k[R5_COUNT + 2*R6_RGB][29];
    /* Fixed menu order. Slot 0 uses a compressed D50 table. No unused
       parameters in the monochrome responses. No additional buffer needed. */
    float p[R6_RGB][15]; /* 7 dye gains, 7 rotations, skin priority */
    float mono[R6_MONO][3];
    int8_t dye[R6_RGB][11]; /* three exposure zones, drift, seven lightness values */
} R5Resources;
_Static_assert(sizeof(R5Resources)==12672,"Unexpected descriptor dimensions");
#if defined(__arm__)
__attribute__((used,section(".pro_menu_tables"),aligned(16)))
#endif
const uint8_t g_r5_hn[6240] = { /* 6239 bytes of residuals plus alignment */
#include "r5_hn.inc"
};
const R5Resources g_r5_resources =
#include "r5_data.inc"
;
static const float sector[8][2] = {
#include "r5_angles.inc"
};
static inline float mx(float a,float b) { return a>b?a:b; }
static inline float mn(float a,float b) { return a<b?a:b; }
static inline float sq(float x) { return x*x; }
/* exp(-x) on x>=0. Range reduction to +/-ln(2)/2 before expanding. */
static __attribute__((noinline)) float decay(float x) {
    if(x>=18.f)return 0.f;
    if(x<=0.f)return 1.f;
    uint32_t n=(uint32_t)(1.44269504089f*x+.5f);
    union {uint32_t bits;float f;} v={ (127u-n)<<23 };
    float r=n*.69314718056f-x;
    return v.f*(1.f+r*(1.f+r*(.5f+r*(1.f/6+r*(1.f/24+r*(1.f/120+r*(1.f/720+r/5040)))))));
}
static inline uint16_t quant(float x) {
    return (uint16_t)(mx(0.f,mn(1.f,x))*4095.f+.5f);
}
static inline uint16_t limit(float x,float w) {
    if (w>1.e-8f) {
        if (x<w) x=w*decay((w-x)/w);
        else if (x>1.f-w) x=1.f-w*decay((x-1.f+w)/w);
    }
    return quant(x);
}
static float gray(float r,float g,float b) { return .26f*r+.64f*g+.10f*b; }
static void rgb(uint16_t *dst,float t,float r,float g,float b) {
    float y=gray(r,g,b);
    r-=y;g-=y;b-=y;
    float rad=mx(mx(r,mx(g,b))/mx(1.f-t,1.e-9f),-mn(r,mn(g,b))/mx(t,1.e-9f));
    float f=rad>.75f ? .92f+.08f*(1.f-.25f*decay(4.f*(rad-.75f)))/rad:1.f;
    float w=.36f*t*(1.f-t);
    dst[0]=limit(t+r*f,w); dst[1]=limit(t+g*f,w); dst[2]=limit(t+b*f,w); dst[3]=0;
}
/* Sine over the luminance interval [0,1]. */
static inline float bell(float l) {
    float x=sq((l-.5f)*3.14159265359f);
    return 1.f-x*(.5f-x*(1.f/24-x*(1.f/720-x*(1.f/40320-x*(1.f/3628800-x/479001600.f)))));
}
/* Every point on the same RGB diagonal has the same hue and magnitude.
 * Factor the expensive seven-sector model into just 721 diagonals. */
static const uint8_t portrait[R6_RGB][4] = {
#include "r5_portrait.inc"
};
static void color(uint16_t *dst,const float *p,const int8_t *q,const uint8_t *u8) {
    const float chroma=.01f*(u8[0]-64),hue=.01745329252f*(u8[1]-64);
    const float tilt=.01745329252f*(u8[2]-64),shoulder=.00125f*(u8[3]-64);
    for (int32_t dr=-15;dr<=15;dr++)for (int32_t dg=-15;dg<=15;dg++){
        int32_t lo=dr<0?-dr:0,hi=dr>0?15-dr:15;
        if(-dg>lo)lo=-dg;
        if(15-dg<hi)hi=15-dg;
        if(lo>hi)continue;
        float u=(dr-.5f*dg)/15.f,v=.86602540378f*dg/15.f;
        float mag=__builtin_sqrtf(sq(u)+sq(v));
        float norm=mag>0.f?1.f/mag:0.f;
        float sum=0,burst=0,turn=0,light=0;
        for(uint32_t k=0;k<7;k++){
            float h=norm*(sector[k][0]*u+sector[k][1]*v);
            float w=decay(13.f*(1.f-h));
            sum+=w;burst+=p[k]*w;turn+=p[7+k]*w;light+=(float)q[4+k]*w;
        }
        float skin=decay(8.f*(1.f-norm*(sector[7][0]*u+sector[7][1]*v))+sq((mag-.212f)/.244f));
        float sat=mag/(mag+.018f);
        burst=(burst/sum-1.f)*sat;
        turn=turn/sum;
        light=(light/sum)*.01f*mag;
        float fade=1.f-.065f*mag*mag*mag;
        for(int32_t b=lo;b<=hi;b++) {
            uint16_t *d=dst+4*((b<<8)+((b+dg)<<4)+(b+dr));
            float l=gray((b+dr)/15.f,(b+dg)/15.f,b/15.f);
            float area=skin*bell(l),keep=1.f-p[14]*area;
            float factor=(1.f+burst*keep)*(fade-.110f*sq(l*l*l));
            float ramp=4.f*l*(1.f-l);
            float shift=(l-.5f)*.01745329252f*q[3];
            float dye=q[0]*sq(1.f-l)+q[1]*ramp+q[2]*l*l;
            factor*=1.f+.01f*dye*sat*(.5f+.5f*keep);
            factor*=1.f+chroma*area*sat;
            factor*=1.f-shoulder*mag*mag;
            float a=(turn+shift)*sat*keep+(hue+tilt*(l-.5f))*area*sat,x=a*a;
            float cs=1.f-x*(.5f-x*(1.f/24-x*(1.f/720-x/40320)));
            float sn=a*(1.f-x*(1.f/6-x*(1.f/120-x*(1.f/5040-x/362880))));
            float m=(u*cs-v*sn)*factor/3.f, n=(u*sn+v*cs)*factor*.57735026919f;
            rgb(d,l+ramp*light*keep,2.f*m,-m+n,-m-n);
        }
    }
}
#if !defined(R5_CALIBRATE)
#include "r5_round.inc"
#endif
static inline uint32_t hn_bit(const uint8_t *s,uint32_t k) {
    return (s[k/8]>>(7u-(k&7u)))&1u;
}
static uint32_t hn_decode(uint16_t *dst) {
    const uint8_t *s=g_r5_hn;
    const uint32_t size=(sizeof(g_r5_hn)-1u)*8u;
    uint32_t pos=0;
    for (uint32_t i=0;i<4096;i++){
        for (uint32_t k=0;k<3;k++) {
            uint32_t len=0,w=1;
            while (pos<size && hn_bit(s,pos)==0) {
                pos++;
                if (++len>14u)return 0;
            }
            if(pos+1u+len>size)return 0;
            pos++;
            for(uint32_t j=0;j<len;j++)w=w*2u+hn_bit(s,pos++);
            w--;
            int32_t residual=(int32_t)(w>>1);
            if(w&1u)residual= -1-residual;
            /* Causal inverse using only values already in the inactive LUT. */
            uint16_t *p=dst+4*i+k;
            int x=i&15u,y=i&240u,z=i&3840u;
            if(x)residual+=p[-4];
            if(y)residual+=p[-64];
            if(z)residual+=p[-1024];
            if(x&&y)residual-=p[-68];
            if(x&&z)residual-=p[-1028];
            if(y&&z)residual-=p[-1088];
            if(x&&y&&z)residual+=p[-1092];
            if ((uint32_t)residual>4095u)return 0;
            *p=(uint16_t)residual;
        }
        dst[i*4+3]=0;
    }
    return 1;
}
static const float *spectral(uint32_t idx) {
    return g_r5_resources.mono[idx-(idx<32u?24u:40u)];
}
/* Per-channel filter transmission. Keep the emulsion's own spectral
 * response. Normalise so all neutral inputs retain their brightness. */
static void filter_weights(const float *p,uint32_t filter,float *q) {
    static const uint8_t dye[5][3]={{100,92,18},{100,52,6},{100,14,4},{24,100,28},{12,46,100}};
    float sum=0.f;
    for (uint32_t c=0;c<3u;c++) sum+=(q[c]=p[c]*dye[filter-1u][c]);
    for (uint32_t c=0;c<3u;c++) q[c]/=sum;
}
uint32_t r5_build_filter(uint32_t idx,uint32_t filter,uint16_t *dst) {
    if (idx>=R5_COUNT || !dst || filter>5u) return 0;
    if (!idx)return hn_decode(dst);
    if (!r5_mono(idx)) {
        const uint32_t j=idx-(idx<24u?1u:9u);
        color(dst,g_r5_resources.p[j],g_r5_resources.dye[j],portrait[j]);
    } else {
        const float *p=spectral(idx);
        float q[3];
        if (filter) { filter_weights(p,filter,q); p=q; }
        for(uint32_t i=0;i<4096;i++) {
            uint16_t *d=dst+4*i;
            float r=(i&15)/15.f,g=((i>>4)&15)/15.f,b=(i>>8)/15.f;
            uint16_t t=quant(r*p[0]+g*p[1]+b*p[2]);
            d[0]=d[1]=d[2]=t;d[3]=0;
        }
    }
#if !defined(R5_CALIBRATE)
    if (filter && r5_mono(idx)) return 1;
    /* Sparse exact rounding to the offline double-precision lattice. */
    for (uint32_t j=r5_start[idx];j<r5_start[idx+1];++j) {
        uint32_t code=r5_delta[j], pos=code&16383u;
        dst[pos]=(uint16_t)(dst[pos]+((code&16384u)?1:-1));
    }
#endif
    return 1;
}
uint32_t r5_build(uint32_t idx,uint16_t *dst) {
    return r5_build_filter(idx,0u,dst);
}
static inline void put(uint8_t *p,uint16_t n){p[0]=(uint8_t)n;p[1]=(uint8_t)(n>>8);}
void r5_ccm(uint32_t idx,uint8_t *out) {
    if (idx>=R5_COUNT || !out)return;
    const int16_t *m=g_r5_resources.m[idx];
    for (uint32_t j=0;j<9;j++)put(out+2+2*j,(uint16_t)m[j]);
    out[0]=1u;
}
/* Keep the pre-LUT monochrome matrix consistent with the selected
 * filter. Apply a common luminance adjustment, leaving row differences
 * untouched. Each row still sums to exactly 1024, even after rounding. */
void r5_ccm_filter(uint32_t idx,uint32_t filter,uint8_t *out) {
    if (idx>=R5_COUNT || filter>5u || !out) return;
    r5_ccm(idx,out);
    if (!filter || !r5_mono(idx)) return;
    const float *p=spectral(idx);
    float q[3];
    filter_weights(p,filter,q);
    int32_t dr=(int32_t)((q[0]-p[0])*384.f);
    int32_t db=(int32_t)((q[2]-p[2])*384.f);
    const int16_t *m=g_r5_resources.m[idx];
    for(uint32_t j=0;j<9;j+=3) {
        put(out+2+2*j,(uint16_t)(m[j]+dr));
        put(out+4+2*j,(uint16_t)(m[j+1]-dr-db));
        put(out+6+2*j,(uint16_t)(m[j+2]+db));
    }
}
void r5_tone(uint32_t idx,uint8_t *out) {
    if(idx>=R5_COUNT || !out)return;
    const uint32_t rgb=idx && !r5_mono(idx);
    const uint32_t row=!idx ? 0u : rgb ? 1u+R6_MONO+3u*(idx-(idx<24u?1u:9u))
                                        : 1u+idx-(idx<32u?24u:40u);
    for(uint32_t ch=0;ch<3u;ch++,out+=62) {
        const uint16_t *v=g_r5_resources.k[row+(rgb?ch:0u)];
        put(out,0u);
        for(uint32_t j=0;j<29u;j++)put(out+2u+2u*j,v[j]);
        put(out+60u,16383u);
    }
}
void r5_chroma(uint32_t idx,uint8_t *out) {
    if(idx>=R5_COUNT || !out)return;
    const int16_t *m=g_r5_resources.m[idx]+9;
    for (uint32_t j=0;j<4;j++) {
        put(out+8*j,(uint16_t)m[j]&8191u);
        for(uint32_t i=2;i<8;i++)out[8*j+i]=0;
    }
}
#if defined(__arm__)
/* 2.13's chroma seed call receives a 4*8 byte destination. The enclosing
 * function keeps cfg in r5. Keep Fuji's remaining adjustment and packing. */
__attribute__((used)) uint8_t *r5_chroma_seed(uint8_t *out,uint32_t source,const uint8_t *cfg) {
    uint32_t id=r5_active(cfg);
    if (!id) return ((uint8_t *(*)(uint8_t*,uint32_t))0x02194770u)(out,source);
    r5_chroma(id-1u,out);
    return out;
}
__attribute__((naked)) void gfx_r5_chroma(void) {
    __asm__ volatile("mov r2,r5\n b r5_chroma_seed\n");
}
#endif

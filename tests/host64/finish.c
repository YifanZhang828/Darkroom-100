/* SPDX-License-Identifier: GPL-2.0-only
 * Offline proof on a generated neutral chart. NEVER linked into a camera.
 * The camera's 12-bit lattice is exact. Interpolation, display gamma and the
 * Lab grain and halation references approximate the final appearance. */
#include <stdint.h>
#include "r5_films.h"
#include "r64.h"
#include "gfx_halation.h"
#ifdef __wasm__
#define WEB(name) __attribute__((export_name(#name)))
#else
#define WEB(name)
#endif

enum { PREVIEW_W=1580, PREVIEW_H=1000, RECORD_ONLY=99 };
static uint8_t pixels[PREVIEW_H*PREVIEW_W*4];
static _Alignas(16) uint8_t scratch[GFX_HALATION_MAX];
static uint8_t paper[R31_LOOKS][3][256];
static uint16_t lattice[4096*4];
static uint32_t current;
static const unsigned widths[]={9552,9552,11648,8736,10192,11648,11648,11648,11648};
static const unsigned heights[]={6368,6368,8736,8736,8736,8736,7768,5824,3880};
static const unsigned caps[]={24,36,16,12,10,9,8,6,4};
static uint32_t treatment,preview_span;
#ifdef GFX_PROOF_ONLY
uint32_t gfx_r64_film_ev100(uint32_t id) {
    static const uint16_t ev[]={
#include "r64_ev.inc"
    };
    return id<=R31_LOOKS?ev[id]:0;
}
#endif
/* Rendered RGB preview. The body uses its native levels in standard mode
 * or sensor-domain changes in fine mode. Both differ from this preview. */
static unsigned bw_filter,halation_level;
uint32_t sim_halo_level(void){return halation_level;}
WEB(sim_filter) unsigned sim_filter(unsigned f) {
    if(f>=R31_FILTERS)return 0;
    if(bw_filter!=f)current=0;
    bw_filter=f;return 1;
}
uint32_t sim_gate_um(void){return preview_span;}
uint32_t sim_grain_percent(void){
    const unsigned level[]={100,72,123,146};
    return level[treatment];
}
WEB(sim_mode) unsigned sim_mode(unsigned p){
    if(p>=4)return 0;
    treatment=p;return 1;
}
static unsigned preview_format(unsigned fmt){
    preview_span=fmt==7?112000:fmt==8?168000:0;
    return fmt==RECORD_ONLY?0:fmt>6?6:fmt?fmt:1;
}
/* Project the add-on's treatment on display codes with the same
 * 31-point integer transform. This remains an SDR viewing aid. */
static const uint8_t (*tones(unsigned film))[256] {
    static uint8_t developed[3][256];
    if(!treatment || !gfx_r31_ei(film,0))return paper[film-1];
    uint16_t ramp[3][31];
    for(unsigned c=0;c<3;++c)for(unsigned i=0;i<=30;i++)ramp[c][i]=(uint16_t)((i*16383+15)/30);
    gfx_r31_tone(film,treatment,(uint8_t *)ramp);
    for(unsigned c=0;c<3;++c)for(unsigned i=0;i<256;++i) {
        unsigned x=paper[film-1][c][i]*30,at=x/255,rem=x%255;
        unsigned y=ramp[c][at]*(255-rem)+ramp[c][at<30?at+1:30]*rem;
        developed[c][i]=(uint8_t)((y+8191)/16383);
    }
    return developed;
}
WEB(sim_pixels) uint8_t *sim_pixels(void) { return pixels; }
WEB(sim_paper) uint8_t *sim_paper(void) { return &paper[0][0][0]; }
WEB(sim_nodes) uint16_t *sim_nodes(unsigned film) {
    if(film-1u>=R31_LOOKS)return 0;
    if(current!=film) {
        if(!r5_build_filter(film-1u,bw_filter,lattice)) { current=0;return 0; }
        current=film;
    }
    return lattice;
}

static unsigned valid_image(unsigned w,unsigned h) {
    return w && h && w<=PREVIEW_W && h<=PREVIEW_H;
}
/* Tetrahedral interpolation. Blue is the slowest-changing coordinate.
 * 15 equal intervals of 17 input codes. The top node is inclusive. */
static void transform(uint8_t *p,const uint8_t tone[3][256],unsigned saturation) {
    unsigned base=0;
    unsigned order[3]={4,64,1024},frac[3];
    for(unsigned c=0;c<3;c++) {
        unsigned q=p[c]==255?14:p[c]/17;
        base+=order[c]*q;
        frac[c]=p[c]-17*q;
    }
    for(unsigned c=1;c<3;c++) {
        unsigned k=c;
        while(k && frac[k]>frac[k-1]) {
            unsigned t=frac[k];frac[k]=frac[k-1];frac[k-1]=t;
            t=order[k];order[k]=order[k-1];order[k-1]=t;--k;
        }
    }
    const uint16_t *a=lattice+base,*b=a+order[0],*c=b+order[1],*d=c+order[2];
    int channels[3];
    for(unsigned j=0;j<3;j++) {
        unsigned value=(17-frac[0])*a[j]+(frac[0]-frac[1])*b[j]+(frac[1]-frac[2])*c[j]+frac[2]*d[j];
        channels[j]=tone[j][(value*15+2047)/4095];
    }
    int y=(67*channels[0]+163*channels[1]+26*channels[2]+128)>>8;
    for(unsigned j=0;j<3;j++) {
        int v=(y*1024+(channels[j]-y)*(int)saturation+512)/1024;
        p[j]=(uint8_t)(v<0?0:v>255?255:v);
    }
}

WEB(sim_finish) unsigned sim_finish(unsigned film,unsigned fmt,unsigned w,unsigned h) {
    if(!valid_image(w,h) || (fmt!=RECORD_ONLY && fmt>=9) || !sim_nodes(film)) return 0;
    const unsigned format=preview_format(fmt), n=w*h*4;
    halation_level=r31_halation(film);
    if(halation_level && gfx_halation_rows(scratch,sizeof scratch,1,1,format,w,h,0,h,pixels,n,w*4))return 0;
    uint8_t chroma[32];
    r5_chroma(film-1,chroma);
    const unsigned gain=r31_bw(film)?0:((chroma[0]+256u*chroma[1])*1024u+554u)/1109u;
    const uint8_t (*profile)[256]=tones(film);
    for(unsigned i=0;i<n;i+=4)transform(pixels+i,profile,gain);
    if(halation_level && gfx_halation_tile(scratch,sizeof scratch,1,1,format,w,h,0,0,w,h,pixels,n,w*4))return 0;
    return 1;
}

/* Activate only on completed frames. This throwaway reference token is
 * independent of the actual roll state. Detail patches use a full-size grid. */
WEB(sim_grain) unsigned sim_grain(unsigned film,unsigned fmt,unsigned frame,unsigned w,unsigned h,unsigned detail) {
    if(fmt>=9 || !valid_image(w,h) || frame>=caps[fmt] || detail>1u)return 0;
    const unsigned format=preview_format(fmt), cap=fmt<2?caps[fmt]:0;
    gfx_roll r;
    if(gfx_roll_init(&r)||gfx_roll_load(&r,film,format,cap,GFX_P) || frame>=r.capacity)return 0;
    for(unsigned f=0;f<=frame;f++) {
        if(gfx_roll_reserve(&r,r.serial,GFX_P))return 0;
        if(f<frame && gfx_roll_settle(&r,r.serial,r.token,GFX_DURABLE))return 0;
    }
    const unsigned fullw=detail?widths[fmt]:w,fullh=detail?heights[fmt]:h;
    return !gfx_grain_tile(&r,r.serial,r.token,fullw,fullh,detail?100:0,detail?100:0,w,h,
                           pixels,4u*w*h,4u*w,scratch,sizeof scratch);
}

/* Fine-grain proof. Map neutral gray through the same 17-knot inverse,
 * perturb a virtual Bayer cell with the camera kernel, then return a
 * code delta to each RGB channel. This is a small viewing approximation,
 * independent of the manufacturer's demosaic and noise reduction. */
#define R31_GRAIN_RENDER 1
#include "r64_light.inc"
typedef struct {
    uint32_t w,h,unit,back,to_r,to_b,of_r,of_b,black;
} Photo;
static uint32_t min(uint32_t a,uint32_t b){return a<b?a:b;}
#include "r31_grain.inc"
static uint16_t sample_code(unsigned y) {
    unsigned i=y>>4,extra=y&15;
    return (uint16_t)(4096u+k_net[i]+((k_net[i+1]-k_net[i])*extra+8u)/16u);
}
static int print_code(uint16_t y) {
    if(y<=4096u)return 0;
    y-=4096u;
    unsigned i=0;
    while(i<15 && y>k_net[i+1])++i;
    int interval=k_net[i+1]-k_net[i];
    return (int)min(255u,16*i+((y-k_net[i])*16+interval/2)/interval);
}
static uint8_t adjust(int x,int delta,int k){
    int v=x+(delta*k+(delta<0?-128:128))/256;
    return v<0 ? 0u : (uint8_t)min(255u,(uint32_t)v);
}
WEB(sim_emulsion) unsigned sim_emulsion(unsigned film,unsigned fmt,unsigned seed,unsigned w,unsigned h,unsigned detail) {
    gfx_grain source;
    if(!valid_image(w,h) || detail>1u || (fmt!=RECORD_ONLY && fmt>=9u) || !gfx_grain_get(film,&source))return 0;
    const unsigned wide=fmt==RECORD_ONLY?11648u:widths[fmt];
    const unsigned tall=fmt==RECORD_ONLY?8736u:heights[fmt];
    const unsigned gate=fmt==RECORD_ONLY?0u:fmt<2?1u:fmt;
    const Photo p={wide,tall,4096,16,4096,4096,4096,4096,4096};
    R31Grain grain={source.code_x100,source.radius_x100,source.chroma_pct,(source.model>>8)&255u,0,0};
    r31_texture(film,&grain);
    const int k=detail?256:(int)min(256u,512u*w/wide);
    GrainScale t;
    grain_prepare(&p,&grain,gate,treatment,&t);
    for(unsigned y=0;y<h;y++) {
        GrainLine l;
        grain_begin(&l,seed,y);
        for(unsigned x=0;x<w;x++) {
            uint8_t *q=pixels+4*(x+y*w);
            const int mid=(67*q[0]+163*q[1]+26*q[2]+128)>>8;
            const uint16_t flat=sample_code(mid);
            uint16_t a[2]={flat,flat},b[2]={flat,flat};
            grain_cell(&t,&l,a,b);
            q[0]=adjust(q[0],print_code(b[0])-mid,k);
            q[1]=adjust(q[1],print_code(a[0])-mid,k);
            q[2]=adjust(q[2],print_code(a[1])-mid,k);
        }
    }
    return 1;
}

#include "gfx_controls.h"

static const uint16_t stops[GFX_LEVELS]={100,110,120,125,130,140,150,160,180,200,206,225,250,300,400};
static const uint16_t sizes[3][7][2]={
    {{11648,8736},{11648,7768},{11648,6552},{8736,8736},{11648,4304},{10928,8736},{10192,8736}},
    {{8256,6192},{8256,5504},{8256,4640},{6192,6192},{8256,3048},{7744,6192},{7232,6192}},
    {{4000,3000},{4000,2664},{4000,2248},{2992,2992},{4000,1480},{3744,3000},{3504,3000}}
};
static const uint8_t ratios[][2]={{0,0},{4,3},{3,2},{16,9},{1,1},{65,24},{5,4},{7,6},{7,3}};

static int valid_dial(const gfx_dial *d) {
    return d&&d->role<=GFX_ZOOM&&d->level<GFX_LEVELS&&d->ratio<=GFX_219;
}
unsigned gfx_magnification(unsigned level) {
    return level<GFX_LEVELS?stops[level]:0;
}
unsigned gfx_dial_event(gfx_dial *d,unsigned context,unsigned event,int detents) {
    if(!valid_dial(d)||context>GFX_DISABLED) return GFX_INVALID;
    if(context==GFX_HALF_PRESSED||context==GFX_BUSY) return GFX_BLOCKED;
    if(context!=GFX_STILL_JPEG) return GFX_PASS;
    if(event==GFX_CLICK) {
        if(detents) return GFX_INVALID;
        d->role=d->role==GFX_ZOOM?GFX_APERTURE:d->role+1;
        return GFX_ROLE_CHANGED;
    }
    if(event!=GFX_TURN||!detents) return GFX_PASS;
    if(d->role==GFX_APERTURE) return GFX_FORWARD_APERTURE;
    if(d->role==GFX_ISO) return GFX_FORWARD_ISO;
    unsigned old=d->level;
    if(detents>0) {
        unsigned left=GFX_LEVELS-1u-old;
        d->level=old+((unsigned)detents>left?left:(unsigned)detents);
    }else{
        /* Work for INT_MIN as well as long bursts of coalesced detents. */
        unsigned count=0u-(unsigned)detents;
        d->level=count>old?0:old-count;
    }
    return d->level==old?GFX_AT_LIMIT:GFX_CROP_CHANGED;
}
unsigned gfx_set_ratio(gfx_dial *d,unsigned context,unsigned ratio) {
    if(!valid_dial(d)||ratio>GFX_219||context>GFX_DISABLED) return GFX_INVALID;
    if(context==GFX_HALF_PRESSED||context==GFX_BUSY) return GFX_BLOCKED;
    if(context!=GFX_STILL_JPEG) return GFX_PASS;
    if(d->ratio==ratio) return GFX_AT_LIMIT;
    d->ratio=ratio;
    return GFX_CROP_CHANGED;
}
const char *gfx_role_zh(unsigned role) {
    static const char *const names[]={"光圈","ISO","数码裁切"};
    return role<=GFX_ZOOM?names[role]:"未知";
}
const char *gfx_ratio_name(unsigned ratio) {
    static const char *const names[]={"原画幅","4:3","3:2","16:9","1:1","65:24","5:4","7:6","21:9 电影"};
    return ratio<=GFX_219?names[ratio]:"未知";
}
static unsigned aligned_origin(unsigned excess,unsigned step) {
    /* Closest possible centre. Equidistant ties prefer the top/left. */
    return ((excess+step-1u)/(2u*step))*step;
}
static unsigned units(unsigned v,unsigned block,unsigned zoom) {
    unsigned n=v/block,divisor=zoom;
    return ((n*100u+divisor/2u)/divisor)*block;
}
int gfx_plan(uint32_t w,uint32_t h,unsigned ratio,unsigned level,unsigned ax,unsigned ay,gm_crop *out) {
    if(!out||ratio>GFX_219||level>=GFX_LEVELS||!ax||!ay||ax>256||ay>256) return GM_ARGUMENT;
    if(w<8||h<8||w>16384||h>16384||w*h>120000000u) return GM_GEOMETRY;
    const unsigned portrait=h>w;
    unsigned a=portrait?h:w,b=portrait?w:h;
    unsigned z=stops[level],u=a,v=b;
    int native=0;
    if(ratio>=GFX_43&&ratio<=GFX_76) {
        for(unsigned i=0;i<3;i++) if(a==sizes[i][0][0]&&b==sizes[i][0][1]) {
            u=sizes[i][ratio-1][0];v=sizes[i][ratio-1][1];native=1;break;
        }
    }
    if(ratio!=GFX_ORIGINAL&&!native) {
        unsigned x=ratios[ratio][0],y=ratios[ratio][1];
        if(ratio==GFX_219) {
            unsigned span=a/7u<b/3u?a/7u:b/3u;
            unsigned k=units(span,8,z);
            if(!k) return GM_GEOMETRY;
            u=k*7;v=k*3;
        }else{
            if(a*y>b*x) u=b*x/y;else v=a*y/x;
            u=units(u,8,z);v=units(v,8,z);
            if(x==y) u=v;
        }
    }else if(level) {
        /* Native 4:3/1:1 use exact aspect at higher magnifications when
           possible. Keep nominal manufacturer's dimensions at level zero. */
        if(u*3u==v*4u) {
            unsigned k=units(u/4u,8,z);u=k*4;v=k*3;
        }else{u=units(u,8,z);v=units(v,8,z);}
    }
    if(u<8||v<8||u>a||v>b) return GM_GEOMETRY;
    unsigned width=portrait?v:u,height=portrait?u:v;
    *out=(gm_crop){aligned_origin(w-width,ax),aligned_origin(h-height,ay),width,height};
    return GM_OK;
}
int gfx_latch(const gfx_dial *d,uint64_t id,uint32_t w,uint32_t h,gfx_shot *out) {
    if(!valid_dial(d)||!id||!out) return GM_ARGUMENT;
    gm_crop area;
    int rc=gfx_plan(w,h,d->ratio,d->level,1,1,&area);
    if(rc) return rc;
    *out=(gfx_shot){id,w,h,d->level,d->ratio,area};
    return GM_OK;
}
int gfx_match(const gfx_shot *s,uint64_t id,uint32_t w,uint32_t h,gm_crop *out) {
    if(!s||!id||!out) return GM_ARGUMENT;
    if(s->frame!=id) return GM_STALE;
    if(s->source_w!=w||s->source_h!=h) return GM_MISMATCH;
    gm_crop expected;
    if(gfx_plan(w,h,s->ratio,s->level,1,1,&expected)!=GM_OK||
       expected.x!=s->area.x||expected.y!=s->area.y||expected.w!=s->area.w||expected.h!=s->area.h)
        return GM_CORRUPT;
    *out=expected;
    return GM_OK;
}

/* SPDX-License-Identifier: GPL-2.0-only
 * Retain R6.3's 8x8 projection, DR transfer, packed pair encoding and
 * weak-scene knee. New path: a distinct set of eight green sites in
 * each projected 4x4 cell. Only 2 bytes per cell survive the RAW lease.
 * See tests64/reference63.py and main/NOTICE.md.
 */
#include "sensor64.h"
#include "gray63.h"
#include "internal.h"
#include "gfx_shoulder.h"

typedef uint32_t u32;
typedef int32_t i32;
typedef uint16_t u16;
typedef uint8_t u8;
enum { KEY=0x53363450, ACQUIRE=1, READY, WRITING, RELEASED, MARK=0x3d9b2254,
       CX=5832,CY=4374, WHITE=12288 };
_Static_assert((-1>>1)==-1,"requires arithmetic shift");
typedef struct {
    uint64_t frame,mirror;
    u32 key,state,requested,tier,first,skip,ev100,need,scale,seal;
} job;
typedef struct {
    u16 *grid;
    u32 *sums;
    u8 *stripe,*stage,*info;
    u32 *mark;
} layout;
typedef struct {
    u32 black,white,slope,step,highest,invalid,limit,flat;
    i32 mid;
} calibration;
typedef struct {
    const u16 *grid,*direct;
    u32 src,d,width,height,cols,rows,knee,slope,maximum,visible;
    gm_crop field;
    u8 lut[256];
} reader;

size_t gfx_sensor_bytes(unsigned tier) {
    size_t a=GM_PAD(sizeof(job));
    if(tier==0)return a;
    if(tier!=4&&tier!=8)return 0;
    unsigned x=GM_MAX_W/tier,y=GM_MAX_H/tier;
    return a+GM_PAD(x*y*2u)+GM_PAD(y*4u)+GM_PAD(8u*x)+GM_METADATA+GM_TAIL+GM_ALIGN;
}
static layout bind(job *j) {
    unsigned x=GM_MAX_W/j->tier,y=GM_MAX_H/j->tier;
    u8 *p=(u8 *)(void *)j+GM_PAD(sizeof(job));
    layout l;
    l.grid=(u16 *)(void *)p;p+=GM_PAD(x*y*2u);
    l.sums=(u32 *)(void *)p;p+=GM_PAD(y*4u);
    l.stripe=p;p+=GM_PAD(8u*x);
    l.info=p;p+=GM_METADATA;
    l.stage=p;p+=GM_TAIL;
    l.mark=(u32 *)(void *)p;return l;
}
static int address(void *a,size_t n) {
    return n>=GM_PAD(sizeof(job))&&!gm_wraps(a,n)&&!((uintptr_t)a&(GM_ALIGN-1u));
}
static u32 signature(const job *j) {
    return KEY^(j->requested*17u)^(j->tier<<5)^(j->first<<10)^(j->skip<<16)^
           (j->ev100*23333u)^j->need^(j->scale*7057u)^(u32)j->frame^(u32)(j->frame>>32);
}
static int ready(job *j,unsigned skip) {
    if(skip) {
        if(!j->first)j->first=skip;
        j->tier=0;j->need=(u32)GM_PAD(sizeof(job));
    }
    j->skip=skip;j->seal=signature(j);j->state=READY;return GM_OK;
}
static int verify(job *j,size_t bytes,uint64_t frame) {
    if(!address(j,bytes)||!frame)return GM_ARGUMENT;
    if(j->key!=KEY||j->state!=READY)return GM_BAD_STATE;
    if(j->frame!=frame)return GM_STALE;
    if(j->mirror!=~frame||j->seal!=signature(j)||j->ev100<100||j->ev100>300||
       (!j->skip&&(j->tier!=4&&j->tier!=8))||(j->skip&&j->tier)||
       j->need!=gfx_sensor_bytes(j->tier))return GM_CORRUPT;
    if(j->need>bytes)return GM_STORAGE;
    if(!j->skip&&*bind(j).mark!=MARK)return GM_CORRUPT;
    return GM_OK;
}
static int current(const gm_hooks *h,uint64_t frame) {
    return !h||!h->current||h->current(h->opaque,frame);
}
/* Sixteen-bit light/code cells reserve high byte zero as an invalid
 * sentinel. An additional per-row checksum also covers the low byte. */
static u32 checksum(const u16 *row,u32 n) {
    u32 a=0x742fa11du;
    for(u32 x=0;x<n;x+=2u)a=(a^(row[x]|((u32)row[x+1]<<16)))*16777619u;
    return a;
}
static i32 lens(const gfx_sensor *s,u32 r2) {
    u32 t=(u32)(((uint64_t)(r2>>4)*31119u)>>16),i=t>>16;
    if(i>=30u)return (i32)s->radial_q16[30];
    i32 a=(i32)s->radial_q16[i],b=(i32)s->radial_q16[i+1];
    return a+(((b-a)*(i32)((t&65535u)>>2))>>14);
}
static i32 factor(const gfx_sensor *s,const calibration *v,i32 x,i32 y) {
    /* x,y and m are bounded by the validated knots. The largest
     * interpolation product, 19660 * 65536, fits signed 32 bits. */
    return 65536+(lens(s,(u32)(x*x+y*y))-v->mid)*65536/v->mid;
}
static u32 detect(const gfx_sensor *s,const gm_hooks *h) {
    unsigned near=0,low=0,varied=0,clipped=0,peaks=0,lows=0,highest=0;
    for(u32 y=0;y<24;y++){
        if(!current(h,s->frame))return UINT32_MAX;
        const u16 *row=s->plane+(y*364u+182u)*s->stride;
        unsigned prev_low=low,prev_clip=clipped;
        for(u32 x=0;x<32;x++){
            unsigned v=row[182u+x*364u];
            if(v>16383u)return GFX_SCALE_U16;
            if(v>highest)highest=v;
            near+=(v>=800&&v<=1408);low+=(v>=800&&v<=2560);
            clipped+=v==16383u;varied+=(v&3u)!=0;
        }
        peaks+=clipped!=prev_clip;lows+=low!=prev_low;
    }
    if(!highest)return 0;
    if(varied>=16&&((near>=8&&lows>=2)||(low>=32&&lows>=3)||(clipped>=16&&peaks>=3)))
        return GFX_SCALE_RIGHT14;
    return GFX_SCALE_U16;
}
static unsigned calibrate(const gfx_sensor *s,job *j,calibration *v,const gm_hooks *h) {
    if(!s||!s->plane||s->frame!=j->frame||((uintptr_t)s->plane&1u)||
       s->stride!=GFX_SENSOR_STRIDE||s->rows!=GFX_SENSOR_ROWS||s->bytes<GFX_SENSOR_BYTES||
       s->green_parity!=0||s->alignment<1||s->alignment>3)return GM_RAW;
    if(!current(h,j->frame))return GM_CANCELLED;
    for(unsigned k=0;k<4;k++){
        u32 black=s->black16[k];
        if(black<3900||black>4400)return GM_RAW;
        v->black+=2u*black;
    }
    for(unsigned k=0;k<=30;k++)if(s->radial_q16[k]<65536u-9830u||
                                      s->radial_q16[k]>65536u+9830u)return GM_GEOMETRY;
    v->mid=lens(s,19079424u);
#ifndef GFX_SENSOR_SCALAR
    /* Exact equality only. Constant knots have the same factor as their
     * normalization at 60% radius. Never infer this from lens identity. */
    v->flat=1;
    for(unsigned k=1;k<=30;k++)if(s->radial_q16[k]!=s->radial_q16[0])v->flat=0;
#endif
    u32 dr=s->actual_dr,stops;
    if(dr==100)stops=0;
    else if(dr==200)stops=1;
    else if(dr==400)stops=2;
    else if(dr==800&&s->confirmed_800==1)stops=3;
    else return GM_RAW;
    if(dr!=800&&s->confirmed_800)return GM_RAW;
    j->scale=s->alignment==GFX_SCALE_R63_AUTO14?detect(s,h):s->alignment;
    /* A single lost lease is terminal even if later polls happen to pass.
     * Never mistake cancellation during the 24x32 probe for a black frame. */
    if(j->scale==UINT32_MAX)return GM_CANCELLED;
    if(!j->scale)return GM_BLACK_BUFFER;
    v->white=(8u*WHITE)>>stops;
    v->slope=stops==1?7605u:stops==2?5845u:stops==3?4747u:10880u;
    v->limit=65535;
    if(j->scale==GFX_SCALE_RIGHT14){
        v->black=(v->black+2u)>>2;v->white>>=2;v->limit=16383;
    }
    v->step=(u32)__builtin_ctz(v->white)-6u;
    return GM_OK;
}

static inline u32 code(u32 v,const calibration *p) {
    u32 q=v*4096u/p->white;
    if(q<=4096u)return 0;
    u32 e=31u-(u32)__builtin_clz(q);
    u32 f=((q<<(31u-e))>>16)-32768u;
    u32 log=((e-12u)<<15)+f+(((f*(32768u-f)>>15)*11240u)>>15);
    return gm_min(255u,(log*p->slope+(1u<<21))>>22);
}
static inline u16 pack(u32 sum,u32 bits,calibration *v) {
    if(bits>v->limit)v->invalid=1;
    if(sum>v->highest)v->highest=sum;
    if(sum>v->black+v->white)return (u16)((193u<<8)|code(sum-v->black,v));
    u32 threshold=v->black-(1u<<(v->step-1u));
    u32 light=sum>threshold?(sum-threshold)>>v->step:0;
    return (u16)((light+1u)<<8);
}
static inline i32 clip(i32 v,i32 lo,i32 hi){return v<lo?lo:v>hi?hi:v;}
static void row8(const gfx_sensor *s,calibration *v,u32 gy,u16 *row) {
    i32 y=8*(i32)gy+4-4368,x=4-5824,sx=0,sy=0;
    for(i32 node=0;node<=1456;node+=8,x+=64) {
        i32 m=factor(s,v,x,y),nx=clip(x*m,-(5828<<16),5828<<16),ny=y*m;
        if(node) {
            i32 cy=(((sy>>1)+(ny>>1))>>16)+CY-4;
            cy=clip(cy,0,8740)&~1;
            const u16 *line=s->plane+(u32)(cy+2)*s->stride+5828;
            i32 dx=(nx-sx)>>3;
            for(unsigned i=0;i<8;i++,sx+=dx) {
                const u16 *a=line+((sx>>16)&~1),*b=a+3*s->stride;
                u32 val=(u32)a[0]+a[2]+a[4]+a[6]+b[1]+b[3]+b[5]+b[7];
                u32 bits=(u32)a[0]|a[2]|a[4]|a[6]|b[1]|b[3]|b[5]|b[7];
                *row++=pack(val,bits,v);
            }
        }
        sx=nx;sy=ny;
    }
}
static inline u16 sample4(const u16 *a,calibration *v) {
    const u16 *b=a+GFX_SENSOR_STRIDE,*c=b+GFX_SENSOR_STRIDE,*d=c+GFX_SENSOR_STRIDE;
    u32 val=(u32)a[0]+a[2]+b[1]+b[3]+c[0]+c[2]+d[1]+d[3];
    u32 bits=(u32)a[0]|a[2]|b[1]|b[3]|c[0]|c[2]|d[1]|d[3];
    return pack(val,bits,v);
}
static void row4(const gfx_sensor *s,calibration *v,u32 gy,u16 *out) {
    if(v->flat) {
        const u16 *line=s->plane+(gy*4u+6u)*GFX_SENSOR_STRIDE+8u;
        for(u32 k=0;k<GM_MAX_W;k+=4) *out++=sample4(line+k,v);
        return;
    }
    i32 y=4*(i32)gy+2-4368;
    /* Sample every 4-pixel centre through its own calibrated radial
     * coordinate. Round the footprint origin to the nearest even site.
     * For unity correction the first tile starts at (8,6), then (12,6).
     * Axes are clamped before pointer arithmetic. No interpolated RAW.
     * The four rows contribute two green sites each, parity x+y even. */
    for(i32 x=2-5824;x<5824;x+=4) {
        i32 m=factor(s,v,x,y);
        i32 ox=clip((((x*m+65536)>>16)&~1)+CX-2,0,11660);
        i32 oy=clip((((y*m+65536)>>16)&~1)+CY-2,0,8744);
        *out++=sample4(s->plane+(u32)oy*s->stride+(u32)ox,v);
    }
}
int gfx_sensor_capture(void *arena,size_t bytes,uint64_t frame,unsigned tier,
                       unsigned ev100,const gfx_sensor *source,const gm_hooks *hooks) {
    if(!address(arena,bytes)||!frame||(tier!=0&&tier!=4&&tier!=8)||
       ev100<100||ev100>300||(hooks&&gm_overlap(hooks,sizeof(*hooks),arena,bytes))||
       (source&&(gm_overlap(source,sizeof(*source),arena,bytes)||
        (source->plane&&gm_overlap(arena,bytes,source->plane,source->bytes)))))return GM_ARGUMENT;
    job *j=arena;
    if(j->key&&(j->key!=KEY||j->state!=RELEASED||j->frame==frame))return GM_BAD_STATE;
    *j=(job){.frame=frame,.mirror=~frame,.key=KEY,.state=ACQUIRE,
             .requested=tier,.tier=tier,.ev100=ev100};
    if(!tier)return ready(j,GM_DISABLED);
    if(gfx_sensor_bytes(tier)>bytes) {
        j->first=GM_STORAGE;
        if(tier!=4||gfx_sensor_bytes(8)>bytes)return ready(j,GM_STORAGE);
        j->tier=tier=8;
    }
    j->need=(u32)gfx_sensor_bytes(tier);
    calibration v={0};
    unsigned rc=calibrate(source,j,&v,hooks);
    if(rc)return ready(j,rc);
    layout l=bind(j);*l.mark=MARK;
    u32 w=GM_MAX_W/tier,h=GM_MAX_H/tier;
    gm_event(hooks,GM_BEGIN_SAMPLE,tier);
    for(u32 y=0;y<h;y++){
        if(!current(hooks,frame)){rc=GM_CANCELLED;break;}
        u16 *row=l.grid+y*w;
        if(tier==8)row8(source,&v,y,row);
        else row4(source,&v,y,row);
        if(v.invalid){rc=GM_RAW;break;}
        l.sums[y]=checksum(row,w);
    }
    gm_event(hooks,GM_END_SAMPLE,tier);
    if(!rc&&!v.highest)rc=GM_BLACK_BUFFER;
    return ready(j,rc);
}
static int use_archived_size(u32 w,u32 h) {
    return (w==11648&&h<=8736)||(w==8256&&h<=6192)||(w==4000&&h<=3000)||
           (h==8736&&w<11648)||(h==6192&&w<8256)||(h==3000&&w<4000)||
           (w==2992&&h==2992);
}
static unsigned setup(reader *r,const job *j,layout l,const gfx_sensor_view *v,
                      unsigned tier,gm_result *result) {
    r->grid=l.grid;r->src=j->tier;r->d=tier;r->cols=GM_MAX_W/j->tier;r->rows=GM_MAX_H/j->tier;
    u32 w=v->jpeg_w,h=v->jpeg_h;
    if(w<8||w>GM_MAX_W||h<8||h>GM_MAX_H)return GM_GEOMETRY;
    gm_crop c=v->field;
    if(v->archived_center) {
        /* Only use when the owner explicitly confirms the archived
         * L/M/S center projection; M/S use L-equivalent spatial density. */
        if(v->archived_center!=1||c.x||c.y||c.w||c.h||!use_archived_size(w,h))return GM_GEOMETRY;
        u32 x=GM_MAX_W/tier,y=GM_MAX_H/tier;
        if(w*3u>=h*4u)y=(x*h+w/2)/w;else x=(y*w+h/2)/h;
        if(!x||!y||x>GM_MAX_W/tier||y>GM_MAX_H/tier)return GM_GEOMETRY;
        c.w=x*tier;c.h=y*tier;c.x=(GM_MAX_W-c.w)/2;c.y=(GM_MAX_H-c.h)/2;
    }else if(c.w!=w||c.h!=h||c.x>GM_MAX_W-w||c.y>GM_MAX_H-h)return GM_GEOMETRY;
    r->field=c;
#ifndef GFX_SENSOR_SCALAR
    if(tier==j->tier&&!((c.x|c.y)&(tier-1u)))
        r->direct=r->grid+(c.y/tier)*r->cols+c.x/tier;
#endif
    r->width=result->map_w=GM_CEIL(c.w,tier);
    r->height=result->map_h=GM_CEIL(c.h,tier);
    gfx_shoulder(r->lut,j->ev100);
    return GM_OK;
}
/* Average the photometric code and light channels independently before
 * the crop-dependent lowlight calculation. Unaligned edge weights use
 * exact area in the projected lattice. An 8-bin compatibility half-step
 * is exactly (a+b+1)/2. A cached 4->8 downgrade averages real quarter
 * measurements; it is not a replay of the old sparse readout. */
static inline u32 cell_at(const reader *r,u32 x,u32 y) {
    gm_crop c=r->field;
    u32 x0=c.x+x*r->d,y0=c.y+y*r->d,k=r->src;
    u32 x1=gm_min(c.x+c.w,x0+r->d),y1=gm_min(c.y+c.h,y0+r->d);
    u32 gx=x0/k,gy=y0/k;
    if(r->d==k&&!((x0|y0)&(k-1u)))return r->grid[gy*r->cols+gx];
    u32 light=0,signal=0,area=(x1-x0)*(y1-y0);
    for(u32 a=y0,cy=gy;a<y1;cy++) {
        u32 b=gm_min(y1,(cy+1)*k);
        for(u32 u=x0,cx=gx;u<x1;cx++) {
            u32 end=gm_min(x1,(cx+1)*k),n=(end-u)*(b-a);
            u32 v=r->grid[cy*r->cols+cx];
            light+=n*(v>>8);signal+=n*(v&255u);u=end;
        }
        a=b;
    }
    return (((light+area/2)/area)<<8)|((signal+area/2)/area);
}

static unsigned statistics(reader *r,gm_result *out,const gm_hooks *hooks,uint64_t frame) {
    uint64_t sum=0;
    u32 top=0,peak=0,count=r->width*r->height;
    for(u32 y=0;y<r->height;y++){
        if(!current(hooks,frame))return GM_CANCELLED;
        const u16 *line=r->direct?r->direct+y*r->cols:NULL;
        for(u32 x=0;x<r->width;x++){
            u32 v=line?line[x]:cell_at(r,x,y),l=(v>>8)-1u,a=v&255u;
            if(l>192u)return GM_CORRUPT;
            if(a>peak)peak=a;
            if(l>top)top=l;
            sum+=l;
        }
    }
    out->brightness_sum=sum;
    r->knee=192;r->slope=0;
    /* 6,359,808 cells at most, so the mean numerator fits uint32.
     * Retain 64-bit accumulation and reject unsupported larger sizes. */
    if(!count||sum>UINT32_MAX-count/2)return GM_CORRUPT;
    if(peak<34&&top>2) {
        r->knee=((u32)sum+count/2)/count;
        if(r->knee<top/3)r->knee=top/3;
        if(r->knee<2)r->knee=2;
        if(top>r->knee) {
            u32 width=top-r->knee;
            if(width<top/3)width=top/3;
            if(width<12)width=12;
            r->slope=(gm_min(34u-peak,top-2)<<12)/width;
        }
    }
    u32 fill=top>r->knee?((top-r->knee)*r->slope+2048u)>>12:0;
    out->weak_ceiling=r->lut[fill];
    /* Conservative bound before coding. After generating a crop the
     * actual peak replaces it, including fractional-cell boundaries. */
    out->peak_code=r->lut[peak+fill];
    return GM_OK;
}
static unsigned generate(void *ctx,u32 y,unsigned rows,unsigned width,u8 *to) {
    reader *r=ctx;
    u8 *start=to;
    for(u32 row=y;row<y+rows;row++){
        const u16 *line=r->direct?r->direct+row*r->cols:NULL;
        for(u32 x=0;x<width;x++){
            u32 v=line?line[x]:cell_at(r,x,row),l=(v>>8)-1u;
            if(l>192u)return GM_CORRUPT;
            u32 d=l>r->knee?l-r->knee:0;
            u32 a=(v&255u)+((d*r->slope+2048u)>>12);
            if(a>255u)return GM_CORRUPT;
            if(a>r->maximum)r->maximum=a;
            *to++=r->lut[a];
        }
    }
    if(!r->visible&&r->maximum)
        r->visible=(u32)gfx_gray63_signal(start,width,rows);
    return GM_OK;
}
static unsigned attempt(const job *j,layout l,const gfx_sensor_view *v,
                        unsigned tier,size_t limit,gm_result *out,const gm_hooks *h,
                        gm_part parts[5],size_t len,size_t at) {
    reader r={0};
    out->attempts++;
    unsigned rc=setup(&r,j,l,v,tier,out);
    if(rc)return rc;
    gm_event(h,GM_BEGIN_STATS,tier);
    rc=statistics(&r,out,h,j->frame);
    gm_event(h,GM_END_STATS,tier);
    if(rc)return rc;
    if(limit<310)return GM_CAPACITY;
    gm_event(h,GM_BEGIN_ENCODE,tier);
    rc=(unsigned)gfx_gray63(l.stage,limit,l.stripe,8u*r.cols,r.width,r.height,
             1,generate,&r,j->frame,h,&out->gray_bytes);
    gm_event(h,GM_END_ENCODE,tier);
    if(rc)return rc;
    out->peak_code=r.lut[r.maximum];
    if(out->peak_code&&!r.visible)return GM_LOST_SIGNAL;
    gm_event(h,GM_BEGIN_HEADER,tier);
    rc=(unsigned)gm_headers_ev(l.info,GM_METADATA,len,at,out->gray_bytes,parts+1,parts+3,j->ev100);
    gm_event(h,GM_END_HEADER,tier);
    if(rc)return rc;
    size_t added=parts[1].size+parts[3].size+out->gray_bytes-2u;
    if(added>limit)return GM_CAPACITY;
    parts[4]=(gm_part){l.stage+2,out->gray_bytes-2u};
    out->added_bytes=(u32)added;out->tier=tier;
    return GM_OK;
}
static int close_job(job *j,gm_result *out,unsigned reason) {
    out->last=reason;j->state=RELEASED;
    if(!out->committed||!out->tier){
        out->tier=out->map_w=out->map_h=out->gray_bytes=out->added_bytes=0;
        out->weak_ceiling=out->peak_code=0;out->brightness_sum=0;
    }
    return out->committed?GM_OK:(int)reason;
}
int gfx_sensor_finish(void *arena,size_t bytes,uint64_t frame,const gfx_sensor_view *view,
                      const uint8_t *jpeg,size_t len,size_t available,
                      const gm_hooks *h,gm_result *out) {
    if(!address(arena,bytes)||!h||!h->save||!jpeg||!out||
       gm_overlap(arena,bytes,h,sizeof(*h))||gm_overlap(arena,bytes,jpeg,len)||
       gm_overlap(arena,bytes,out,sizeof(*out))||gm_overlap(jpeg,len,out,sizeof(*out))||
       gm_overlap(h,sizeof(*h),out,sizeof(*out))||
       (view&&(gm_overlap(view,sizeof(*view),arena,bytes)||
               gm_overlap(view,sizeof(*view),out,sizeof(*out)))))return GM_ARGUMENT;
    job *j=arena;
    int chk=verify(j,bytes,frame);
    if(chk)return chk;
    j->state=WRITING;
    *out=(gm_result){.requested=j->requested,.sampled=j->tier,.first=j->first,.work_bytes=j->need};
    if(j->skip==GM_CANCELLED||!current(h,frame))return close_job(j,out,GM_CANCELLED);
    gm_base base;
    gm_event(h,GM_BEGIN_CHECK,j->tier);
    unsigned parsed=(unsigned)gm_read_base(jpeg,len,&base);
    gm_event(h,GM_END_CHECK,j->tier);
    if(parsed==GM_JPEG||parsed==GM_ARGUMENT)return close_job(j,out,parsed);
    unsigned why=j->skip?j->skip:parsed;
    if(!why&&(!view||view->jpeg_w!=base.w||view->jpeg_h!=base.h||view->frame!=frame))
        why=GM_MISMATCH;
    gm_part parts[5];
    unsigned count=1;
    if(!why) {
        layout l=bind(j);
        u32 w=GM_MAX_W/j->tier,rows=GM_MAX_H/j->tier;
        for(u32 y=0;y<rows;y++){
            if(!current(h,frame))return close_job(j,out,GM_CANCELLED);
            if(checksum(l.grid+y*w,w)!=l.sums[y])return close_job(j,out,GM_CORRUPT);
        }
        out->green_sites=(uint64_t)w*rows*8u;
        parts[0]=(gm_part){jpeg,base.insert};
        parts[2]=(gm_part){jpeg+base.insert,len-base.insert};
        unsigned tier=j->tier,had_signal=0;
        size_t limit=available>GM_TAIL?GM_TAIL:available;
        for(;;){
            why=attempt(j,l,view,tier,limit,out,h,parts,len,base.insert);
            if(*l.mark!=MARK||why==GM_CORRUPT)return close_job(j,out,GM_CORRUPT);
            if(why==GM_CANCELLED)return close_job(j,out,why);
            if(!why&&had_signal&&!out->peak_code)why=GM_LOST_SIGNAL;
            if(!why){count=5;break;}
            if(!out->first)out->first=why;
            if(tier!=4||(why!=GM_CAPACITY&&why!=GM_ENCODER&&why!=GM_LOST_SIGNAL))break;
            had_signal=out->peak_code;tier=8;
        }
    }
    if(why){
        if(!out->first)out->first=why;
        out->tier=0;parts[0]=(gm_part){jpeg,len};
    }
    if(!current(h,frame))return close_job(j,out,GM_CANCELLED);
    gm_event(h,GM_BEGIN_SINK,out->tier);
    out->saves=1;
    int status=h->save(h->opaque,parts,count);
    gm_event(h,GM_END_SINK,out->tier);
    if(status)return close_job(j,out,GM_IO);
    out->committed=1;
    return close_job(j,out,why);
}
int gfx_sensor_discard(void *arena,size_t bytes,uint64_t frame) {
    job *j=arena;
    int rc=verify(j,bytes,frame);
    if(!rc)j->state=RELEASED;
    return rc;
}

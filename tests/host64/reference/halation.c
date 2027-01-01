/* SPDX-License-Identifier: GPL-2.0-only
 * Spatial red halation of 800T, an estimate and not measured sensitometry.
 * A small dense core and wider faint skirt diffuse only the bright source
 * term. The local undiffused signal is subtracted so flat fields and lamp
 * cores cannot acquire a red veil. The underlying colour transform stays
 * untouched. Profile and tests are in docs/signatures.json and tests/.
 */
#include "gfx_halation.h"
#include "internal.h"

enum { KMAX=20, RING=2*KMAX+1, MAXSIDE=1536, AREA=1024*1024,
       UNIT=16384, OPEN=0x38305431, SEALED=0x38305432 };
typedef struct {
    uint32_t kind,hi,lo,format,w,h,d,cols,rows,next,guard;
} plate;
typedef struct {unsigned radius;uint16_t weight[KMAX+1];} kernel;
typedef union {
    struct {uint32_t sum[MAXSIDE];uint8_t peak[MAXSIDE];} source;
    uint16_t window[2][RING][MAXSIDE];
} scratch;
_Static_assert(sizeof(plate)+sizeof(scratch)+AREA<=GFX_HALATION_MAX,"800T work area");

static unsigned step(unsigned w,unsigned h) {
    if(!w||!h||w>GM_MAX_W||h>GM_MAX_W||(h>GM_MAX_H&&w>GM_MAX_H))return 0;
    for(unsigned d=1;d<=12;d++) {
        unsigned a=GM_CEIL(w,d),b=GM_CEIL(h,d);
        if(a<=MAXSIDE&&b<=MAXSIDE&&a*b<=AREA)return d;
    }
    return 0;
}
size_t gfx_halation_bytes(unsigned w,unsigned h) {
    unsigned d=step(w,h);
    return d?sizeof(plate)+sizeof(scratch)+GM_CEIL(w,d)*GM_CEIL(h,d):0;
}
static uint32_t seal(const plate *p) {
    return p->kind^p->hi^p->lo*2503u^p->format*17u^p->w*6757u^p->h*191u^
           p->cols*113u^p->rows*2971u^p->d*89u^p->next*1777u;
}
static int matches(const plate *p,uint32_t hi,uint32_t lo,unsigned format,unsigned w,unsigned h,
                   unsigned kind,unsigned row) {
    unsigned d=step(w,h);
    return d&&p->kind==kind&&p->hi==hi&&p->lo==lo&&p->format==format&&
        p->w==w&&p->h==h&&p->next==row&&p->d==d&&p->cols==GM_CEIL(w,d)&&
        p->rows==GM_CEIL(h,d)&&p->guard==seal(p);
}
static int valid(const void *work,size_t cap,uint32_t hi,uint32_t lo,unsigned format,
                 unsigned w,unsigned h,unsigned x,unsigned y,unsigned tw,unsigned th,
                 const void *data,size_t n,unsigned stride) {
    size_t need=gfx_halation_bytes(w,h);
    return (hi||lo)&&format<=GFX_69&&need&&cap>=need&&
           !((uintptr_t)work&3u)&&tw&&th&&tw<=w&&th<=h&&x<=w-tw&&y<=h-th&&
           stride>=tw*4&&n>=tw*4&&(n-tw*4)/stride>=th-1u&&
           !gm_overlap(work,cap,data,n);
}
/* Smooth threshold. Highly saturated red or green light may also emit,
 * at reduced strength. A typical blue sky alone does not meet the gate. */
static unsigned bright(unsigned v,unsigned start,unsigned end) {
    if(v<=start)return 0;
    if(v>=end)return 255;
    unsigned f=v-start,n=end-start,q=n*n*n;
    return (255u*f*f*(3*n-2*f)+q/2)/q;
}
static unsigned source(const uint8_t *p) {
    unsigned red=p[0],green=p[1],blue=p[2];
    unsigned y=(54u*red+183u*green+19u*blue+128u)>>8;
    unsigned t=bright(y,208,252);
    unsigned tungsten=bright((red*5u+green*3u+4u)>>3,216,253);
    if(tungsten>t)t=tungsten;
    unsigned neon=(bright(red,229,255)*81u+bright(green,239,255)*36u+128u)>>8;
    return neon>t?neon:t;
}
static float falloff(float x) {
    float a=1.f/(1.f+x/1024.f);
    for(unsigned i=0;i<10;i++)a*=a;
    return a;
}
static void make_kernel(kernel *k,float sigma) {
    if(sigma<.58f)sigma=.58f;
    unsigned r=gm_min(KMAX,(unsigned)(3.2f*sigma+1.f));
    float scale=.5f/(sigma*sigma),sum=1;
    float raw[KMAX+1];
    for(unsigned i=1;i<=r;i++){raw[i]=falloff((float)(i*i)*scale);sum+=2.f*raw[i];}
    unsigned center=UNIT;
    for(unsigned i=1;i<=r;i++) {
        unsigned v=(unsigned)(raw[i]*(float)UNIT/sum+.5f);
        k->weight[i]=(uint16_t)v;
        center-=2u*v;
    }
    k->weight[0]=(uint16_t)center;k->radius=r;
}
static void horizontal(const uint8_t *src,unsigned cols,const kernel *k,uint16_t *out) {
    for(unsigned x=0;x<cols;x++) {
        unsigned v=(unsigned)src[x]*k->weight[0];
        for(unsigned j=1;j<=k->radius;j++){
            unsigned a=x>j?x-j:0,b=gm_min(x+j,cols-1u);
            v+=((unsigned)src[a]+src[b])*k->weight[j];
        }
        out[x]=(uint16_t)((v+128u)>>8); /* Q6 */
    }
}
static unsigned vertical(const uint16_t *row[2*KMAX+1],unsigned x,const kernel *k) {
    unsigned v=(unsigned)row[KMAX][x]*k->weight[0];
    for(unsigned j=1;j<=k->radius;j++)
        v+=((unsigned)row[KMAX-j][x]+row[KMAX+j][x])*k->weight[j];
    return (v+8192u)>>14;
}
static void spread(const plate *p,uint8_t *image,scratch *s) {
    unsigned f=p->format?p->format:GFX_135;
    float pitch=(float)(gfx_grain_width_um(f)*p->d)/(float)(p->w>p->h?p->w:p->h);
    kernel k[2];
    make_kernel(k,64.f/pitch);make_kernel(k+1,191.f/pitch);
    unsigned r=k[1].radius,last=p->rows-1,loaded=0;
    for(unsigned y=0;y<p->rows;y++) {
        /* Load ahead before overwriting this row. All horizontal reads
         * see the undiffused source, including the last partial cell. */
        while(loaded<=gm_min(y+r,last)){
            for(unsigned j=0;j<2;j++)
                horizontal(image+loaded*p->cols,p->cols,k+j,s->window[j][loaded%RING]);
            loaded++;
        }
        const uint16_t *lines[2][RING];
        for(unsigned m=0;m<2;m++){
            for(unsigned z=0;z<=2*r;z++){
                unsigned yy=y+z<r?0:gm_min(last,y+z-r);
                lines[m][KMAX+z-r]=s->window[m][yy%RING];
            }
        }
        uint8_t *out=image+y*p->cols;
        for(unsigned x=0;x<p->cols;x++) {
            unsigned local=64u*out[x],inner=vertical(lines[0],x,k),outer=vertical(lines[1],x,k+1);
            unsigned a=inner>local?inner-local:0,b=outer>local?outer-local:0;
            unsigned light=(a*61u+b*39u+50u)/100u;
            /* Compression in the bright annulus. Medium format has lower
             * apparent scatter from the larger negative, plus less apparent
             * halation. Calibrate each term separately using reference scans. */
            unsigned amount=f==GFX_135?218u:135u;
#ifdef GFX_DESK31
            extern uint32_t sim_halo_level(void);
            amount=sim_halo_level();
            if(f!=GFX_135)amount=(amount*159u+128u)>>8;
#endif
            out[x]=(uint8_t)((amount*light+(light+4352u)/2u)/(light+4352u));
        }
    }
}

int gfx_halation_rows(void *work,size_t cap,uint32_t hi,uint32_t lo,unsigned format,
                 unsigned w,unsigned h,unsigned y,unsigned rows,
                 const uint8_t *data,size_t n,unsigned stride) {
    if(!valid(work,cap,hi,lo,format,w,h,0,y,w,rows,data,n,stride))return GFX_BAD_INPUT;
    plate *p=work;
    scratch *s=(scratch *)(void *)(p+1);
    uint8_t *image=(uint8_t *)(void *)(s+1);
    if(!y) {
        unsigned d=step(w,h);
        *p=(plate){OPEN,hi,lo,format,w,h,d,GM_CEIL(w,d),GM_CEIL(h,d),0,0};
    } else if(!matches(p,hi,lo,format,w,h,OPEN,y))return GFX_WRONG_FRAME;
    unsigned d=p->d,cols=p->cols;
    for(unsigned yy=y;yy<y+rows;yy++){
        const uint8_t *line=data+(size_t)(yy-y)*stride;
        uint8_t *to=image+(yy/d)*cols;
        unsigned start=yy%d==0,finish=(yy+1)%d==0||yy+1==h;
        if(d==1){
            for(unsigned x=0;x<w;x++)to[x]=(uint8_t)source(line+x*4);
            continue;
        }
        for(unsigned x=0,i=0;x<w;x+=d,i++){
            unsigned sum=start?0:s->source.sum[i];
            unsigned peak=start?0:s->source.peak[i];
            unsigned cw=gm_min(d,w-x);
            for(unsigned j=0;j<cw;j++) {
                unsigned v=source(line+4u*(x+j));
                sum+=v;if(v>peak)peak=v;
            }
            if(finish){
                unsigned count=cw*((yy%d)+1u);
                /* Restrict the peak term to small highlights spanning
                 * multiple sites; an isolated hot pixel cannot dominate. */
                unsigned avg=(sum+count/2)/count;
                unsigned extra=gm_min((peak-avg+4u)/8u,avg/2u);
                to[i]=(uint8_t)gm_min(255,avg+extra);
            }else{
                s->source.sum[i]=sum;s->source.peak[i]=(uint8_t)peak;
            }
        }
    }
    p->next=y+rows;
    if(p->next==h){spread(p,image,s);p->kind=SEALED;}
    p->guard=seal(p);
    return GFX_OK;
}
/* A pixel belongs to a continuous cell-centred field. Last cells have
 * their physical centres, even when they are shorter at the border. */
static unsigned fraction(unsigned a,unsigned d,unsigned length,unsigned cells,unsigned *i) {
    unsigned t=2*a+1;
    if(t<=d||cells==1){*i=0;return 0;}
    unsigned left=(t-d)/(d*2u);
    if(left>=cells-1){*i=cells-1;return 0;}
    unsigned gap=left+2==cells?d+length-(cells-1u)*d:2u*d;
    unsigned num=t-d-left*2u*d;
    *i=left;
    return gm_min(256u,(num*256u+gap/2u)/gap);
}
static void expose(uint8_t *p,unsigned glow) {
    if(!glow)return;
    unsigned light=(54u*p[0]+183u*p[1]+19u*p[2]+128u)>>8;
    unsigned v=(glow*gm_min(110u,255u-light)+55u)/110u;
    /* Optical red with a much fainter pink skirt. Compress the added red
     * into the available channel headroom, keeping a lamp's centre white.
     * Using luma to suppress the whole midrange would erase the halo in
     * ordinary street lighting and mist. */
    unsigned room=255u-p[0],lo=gm_min(room,v),hi=room+v-lo;
    if(lo)p[0]=(uint8_t)(p[0]+(lo*hi+(hi+lo/3u)/2u)/(hi+lo/3u));
    p[1]=(uint8_t)(p[1]+((255u-p[1])*v*6u+12750u)/25500u);
    p[2]=(uint8_t)(p[2]+((255u-p[2])*v*11u+12750u)/25500u);
}
int gfx_halation_tile(const void *work,size_t cap,uint32_t hi,uint32_t lo,unsigned format,
                 unsigned w,unsigned h,unsigned x,unsigned y,unsigned tw,unsigned th,
                 uint8_t *data,size_t n,unsigned stride) {
    if(!valid(work,cap,hi,lo,format,w,h,x,y,tw,th,data,n,stride))return GFX_BAD_INPUT;
    const plate *p=work;
    if(!matches(p,hi,lo,format,w,h,SEALED,h))return GFX_WRONG_FRAME;
    const uint8_t *image=(const uint8_t *)(p+1)+sizeof(scratch);
    for(unsigned j=0;j<th;j++){
        uint8_t *dst=data+(size_t)j*stride;
        if(p->d==1) {
            const uint8_t *a=image+(y+j)*p->cols+x;
            for(unsigned i=0;i<tw;i++)expose(dst+4u*i,a[i]);
            continue;
        }
        unsigned y0;
        unsigned fy=fraction(y+j,p->d,h,p->rows,&y0);
        const uint8_t *a=image+y0*p->cols,*b=image+gm_min(y0+1,p->rows-1)*p->cols;
        for(unsigned i=0;i<tw;i++){
            unsigned x0;
            unsigned fx=fraction(x+i,p->d,w,p->cols,&x0),x1=gm_min(x0+1,p->cols-1u);
            unsigned u=a[x0]*(256u-fx)+a[x1]*fx,v=b[x0]*(256u-fx)+b[x1]*fx;
            expose(dst+4u*i,(u*(256u-fy)+v*fy+32768u)>>16);
        }
    }
    return GFX_OK;
}
int gfx_roll_halation(const gfx_roll *r,uint32_t serial,uint32_t token,
                unsigned w,unsigned h,uint8_t *neutral,size_t n,unsigned stride,
                void *work,size_t cap) {
    if(gfx_roll_record_film(r,serial,token)!=(int)GFX_800T)return GFX_WRONG_FRAME;
    if(gm_overlap(work,cap,r,sizeof(*r))||gm_overlap(neutral,n,r,sizeof(*r)))return GFX_BAD_INPUT;
    return gfx_halation_rows(work,cap,serial,token,r->format,w,h,0,h,neutral,n,stride);
}
int gfx_roll_apply_halation(const gfx_roll *r,uint32_t serial,uint32_t token,
                unsigned w,unsigned h,uint8_t *graded,size_t n,unsigned stride,
                const void *work,size_t cap) {
    if(gfx_roll_record_film(r,serial,token)!=(int)GFX_800T)return GFX_WRONG_FRAME;
    if(gm_overlap(work,cap,r,sizeof(*r))||gm_overlap(graded,n,r,sizeof(*r)))return GFX_BAD_INPUT;
    return gfx_halation_tile(work,cap,serial,token,r->format,w,h,0,0,w,h,graded,n,stride);
}

/* SPDX-License-Identifier: GPL-2.0-only
 * Stationary, exposure-dependent film grain for an owned, rendered still.
 * The Gaussian core and its wider skirt approximate grain clumps, not
 * individual silver grains. Only kernel preparation uses floating point.
 */
#include "gfx_roll.h"

static const gfx_grain presets[62]={
#include "grain.inc"
};
static const unsigned image_um[]={0,36000,56000,56000,65333,74667,84000};
int gfx_grain_get(unsigned film,gfx_grain *out) {
    if(!out||film>61||!presets[film].model)return 0;
    *out=presets[film];
    return 1;
}
#ifdef GFX_DESK31
/* Optional preview only. The old seven-format storage reference is
 * unchanged. Two wide masks share its final 120 reference token. */
extern uint32_t sim_gate_um(void);
extern uint32_t sim_grain_percent(void);
#endif
unsigned gfx_grain_width_um(unsigned format) {
#ifdef GFX_DESK31
    if(format==6 && sim_gate_um())return sim_gate_um();
#endif
    return format<=6?image_um[format]:0;
}

enum { R=7, TILE=128, ROWS=R*2+1, Q=1024 };
typedef struct {
    int16_t row[ROWS][3][TILE];
    int16_t input[3][TILE+2*R];
    int kernel[R+1],gain[256];
} work;
_Static_assert(sizeof(work)<=16384,"grain scratch limit");
size_t gfx_grain_scratch(void){return sizeof(work);}

static unsigned mix(unsigned x){
    /* Non-cryptographic integer finalizer. Absolute coordinates keep the
       field continuous across independently processed strips and tiles. */
    x^=x>>16;x*=0x7feb352du;x^=x>>15;x*=0x846ca68bu;return x^(x>>16);
}
static int noise(unsigned x) {
    unsigned a=(x&0x00ff00ffu)+((x>>8)&0x00ff00ffu);
    return (int)((a&65535u)+(a>>16))-510; /* E=0, SD=sqrt(21845) */
}
static float decay(float x) {
    if(x>12.f)return 0.f;
    float e=1.f/(1.f+x*(1.f/1024.f));
    for(unsigned j=0;j<10;j++)e*=e;
    return e;
}
static unsigned prepare(work *m,const gfx_grain *f,float pitch) {
    /* Per-stock relative amplitude at 7 brightness knots. Values are
       percentages, independently designed for the five response families. */
    static const int response[5][7]={
        {0,75,98,100,72,41,0}, {0,41,75,100,83,51,0},
        {0,58,86,100,89,59,0}, {0,49,82,100,86,56,0},
        {0,90,111,100,57,28,0}
    };
    static const int knots[7]={0,32,64,128,192,224,255};
    const int *k=response[((f->model>>8)&255u)-1u];
    float span=(float)f->radius_x100*.01f/pitch;
    float s=span*span;
    float core=1.f/(2.f*(s+.0864f)); /* effective pixel integration */
    float skirt=1.f/(2.f*(4.84f*s+.22f));
    float weights[R+1],sum=1.f;
    for(unsigned i=1;i<=R;i++){
        float q=(float)(i*i);
        weights[i]=.926f*decay(q*core)+.074f*decay(q*skirt);
        sum+=2.f*weights[i];
    }
    int mid=Q;
    unsigned radius=0;
    for(unsigned i=1;i<=R;i++){
        int v=(int)(weights[i]*(float)Q/sum+.5f);
        mid-=2*v;
        if(v)radius=i;
        m->kernel[i]=v;
    }
    m->kernel[0]=mid;
    /* Area-equivalent square side of a 48 um circular aperture is 42.54 um.
       Narrow kernels lose a small fraction of that aperture's variance.
       Avoid unbounded extrapolation at resolutions beyond the model. */
    float ref=(float)f->code_x100*.01f;
    float sd=ref*42.54f/pitch*(1.f+.000314f*(float)f->radius_x100);
    if(sd>42.f)sd=42.f;
    float factor=sd*(8192.f/147.80054f);
    unsigned band=0;
    for(int i=0;i<256;i++){
        while(band<5&&i>knots[band+1])band++;
        float t=(float)(i-knots[band])/(float)(knots[band+1]-knots[band]);
        float mult=(float)k[band]+t*(float)(k[band+1]-k[band]);
        m->gain[i]=(int)(mult*.01f*factor+.5f);
    }
    return radius;
}
static int rounded(int n,int unit) {
    return n<0?-((-n+unit/2)/unit):(n+unit/2)/unit;
}
static uint8_t add_code(uint8_t px,int change) {
    int v=(int)px+change;
    return (uint8_t)(v<0?0:v>255?255:v);
}
static void row_filter(work *m,unsigned slot,unsigned seed,unsigned x0,unsigned y,
                       unsigned tw,unsigned r,unsigned channels) {
    unsigned salt=mix(seed+y*0x9e3779b9u);
    for(unsigned x=0;x<tw+r*2;x++){
        /* Unsigned wrap at the border gives a real neighbourhood outside the
           image. There is no clamped first row or repeated edge pixel. */
        unsigned p=salt+(x0+x-r)*0x85ebca77u;
        m->input[0][x]=(int16_t)noise(mix(p));
        if(channels==3){
            m->input[1][x]=(int16_t)noise(mix(p^0x3c6ef372u));
            m->input[2][x]=(int16_t)noise(mix(p^0xb46d90f5u));
        }
    }
    for(unsigned c=0;c<channels;c++){
        const int16_t *a=m->input[c]+r;
        for(unsigned x=0;x<tw;x++){
            int v=a[x]*m->kernel[0];
            for(unsigned j=1;j<=r;j++)
                v+=m->kernel[j]*(m->input[c][x+r-j]+a[x+j]);
            m->row[slot][c][x]=(int16_t)rounded(v,64); /* 16 fractional units */
        }
    }
}
static void emit(const work *m,const int16_t *rows[ROWS][3],unsigned tw,unsigned r,
                 int chroma,uint8_t *out) {
    for(unsigned x=0;x<tw;x++,out+=4){
        int n[3]={0,0,0};
        for(unsigned c=0;c<(chroma?3u:1u);c++){
            int v=rows[r][c][x]*m->kernel[0];
            for(unsigned j=1;j<=r;j++)
                v+=m->kernel[j]*(rows[r-j][c][x]+rows[r+j][c][x]);
            n[c]=rounded(v,Q);
        }
        unsigned l=(54u*out[0]+183u*out[1]+19u*out[2]+128u)>>8;
        int gain=m->gain[l];
        int cr=rounded(n[1]*chroma,100),cb=rounded(n[2]*chroma,100);
        int cg=-rounded(cr*54+cb*19,183);
        out[0]=add_code(out[0],rounded((n[0]+cr)*gain,8192*16));
        out[1]=add_code(out[1],rounded((n[0]+cg)*gain,8192*16));
        out[2]=add_code(out[2],rounded((n[0]+cb)*gain,8192*16));
    }
}
static int overlap(const void *a,size_t n,const void *b,size_t z) {
    uintptr_t pa=(uintptr_t)a,pb=(uintptr_t)b;
    return n>UINTPTR_MAX-pa||z>UINTPTR_MAX-pb||(pa<pb+z&&pb<pa+n);
}
int gfx_grain_tile(const gfx_roll *roll,unsigned serial,unsigned token,
                   uint32_t width,uint32_t height,uint32_t x0,uint32_t y0,
                   uint32_t tw,uint32_t th,uint8_t *pixels,size_t bytes,uint32_t stride,
                   void *scratch,size_t capacity) {
    if(!roll||!pixels||!scratch||(uintptr_t)scratch%_Alignof(work)||capacity<sizeof(work)||
       !width||!height||width>16384||height>16384||width*height>120000000u||
       !tw||!th||tw>width||th>height||x0>width-tw||y0>height-th||stride<4u*tw||
       stride>1048576u||bytes<tw*4u||(bytes-tw*4u)/stride<th-1||
       overlap(roll,sizeof(*roll),pixels,bytes)||overlap(roll,sizeof(*roll),scratch,sizeof(work))||
       overlap(scratch,sizeof(work),pixels,bytes))return GFX_BAD_INPUT;
    if(!gfx_roll_record_film(roll,serial,token))return GFX_WRONG_FRAME;
    unsigned longest=width>height?width:height;
    float pitch=(float)gfx_grain_width_um(roll->format)/(float)longest;
    work *m=(work *)scratch;
    const gfx_grain *profile=&roll->grain;
#ifdef GFX_DESK31
    gfx_grain view=*profile;
    view.code_x100=(view.code_x100*sim_grain_percent()+50)/100;
    profile=&view;
#endif
    unsigned r=prepare(m,profile,pitch),n=r*2+1;
    unsigned seed=mix(serial*0xa511e9b3u)^mix(token*0x27d4eb2fu+roll->film);
    int chroma=(int)roll->grain.chroma_pct;
    unsigned channels=chroma?3u:1u;
    for(unsigned off=0;off<tw;off+=TILE){
        unsigned count=tw-off<TILE?tw-off:TILE;
        for(unsigned j=0;j<2*r;j++)
            row_filter(m,j,seed,x0+off,y0+j-r,count,r,channels);
        unsigned first=0;
        for(unsigned y=0;y<th;y++){
            unsigned slot=first?first-1:n-1;
            row_filter(m,slot,seed,x0+off,y0+y+r,count,r,channels);
            const int16_t *q[ROWS][3];
            unsigned next=first;
            for(unsigned j=0;j<n;j++){
                for(unsigned c=0;c<channels;c++)q[j][c]=m->row[next][c];
                if(++next==n)next=0;
            }
            emit(m,q,count,r,chroma,pixels+(size_t)y*stride+4u*off);
            if(++first==n)first=0;
        }
    }
    return GFX_OK;
}

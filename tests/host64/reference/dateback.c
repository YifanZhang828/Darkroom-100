/* SPDX-License-Identifier: GPL-2.0-only
 * Date-back light exposure for a single recorded frame, no font or RTC
 * dependencies. Gregorian calendar, GMT throughout the year.
 */
#include "gfx_dateback.h"
#include "internal.h"

static void decimal(char *s,unsigned v) {
    s[0]=(char)('0'+v/10u);
    s[1]=(char)('0'+v%10u);
}
static unsigned leap(unsigned y) {
    return y%4u==0&&(y%100u!=0||y%400u==0);
}
int gfx_date_label(const gfx_roll *r,unsigned serial,unsigned token,
                   uint32_t utc_minute,char *label,uint32_t size) {
    static const uint8_t month_days[]={31,28,31,30,31,30,31,31,30,31,30,31};
    if(!r||!label||size<GFX_STAMP_BYTES||gm_overlap(r,sizeof(*r),label,size))
        return GFX_BAD_INPUT;
    if(!gfx_roll_record_film(r,serial,token)) return GFX_WRONG_FRAME;
    if(!r->date_mode) {label[0]=0;return GFX_OK;}
    unsigned days=utc_minute/1440u,year=1970,month=1;
    while(year<2400) {
        unsigned n=365+leap(year);
        if(days<n) break;
        days-=n;year++;
    }
    if(year>=2400) return GFX_BAD_INPUT;
    while(month<=12) {
        unsigned n=month_days[month-1]+(month==2?leap(year):0u);
        if(days<n) break;
        days-=n;month++;
    }
    decimal(label,year/100);decimal(label+2,year%100);
    label[4]='.';decimal(label+5,month);label[7]='.';decimal(label+8,days+1);
    label[10]=' ';label[11]='G';label[12]='M';label[13]='T';label[14]=0;
    return GFX_OK;
}

/* Segmented exposure mask. Geometry is in units of 1/160 of a digit's
 * nominal height. Analytic strokes permit tile-independent rendering and
 * independent positioning in either orientation without a bitmap atlas.
 */
static int squared(int x) {return x*x;}
static int outside(int v,int a,int b) {return v<a?a-v:(v>b?v-b:0);}
static int closer(int a,int b) {return a<b?a:b;}
static int hor(int x,int y,int x1,int x2,int y1) {
    return squared(outside(x,x1,x2))+squared(outside(y,y1-5,y1+5));
}
static int vert(int x,int y,int x1,int y1,int y2) {
    return squared(outside(x,x1-5,x1+5))+squared(outside(y,y1,y2));
}
static int diagonal(int x,int y) {
    /* Two short diagonals for the M. */
    int dot=(x-13)*35+(y-16)*61;
    if(dot<0) return squared(x-13)+squared(y-16);
    if(dot>4946) return squared(x-48)+squared(y-77);
    return squared((x-13)*61-(y-16)*35)/4946;
}
static int distance(char ch,int x,int y) {
    static const uint8_t seven[]={63,6,91,79,102,109,125,7,127,111};
    int d=3000;
    if(x< -36||x>132||y< -36||y>196) return d;
    if(ch=='.') return squared(outside(x,21,26))+squared(outside(y,143,148));
    if(ch=='G') {
        d=hor(x,y,14,80,13);d=closer(d,hor(x,y,14,83,147));
        d=closer(d,vert(x,y,13,14,146));d=closer(d,vert(x,y,83,86,146));
        return closer(d,hor(x,y,53,84,86));
    }
    if(ch=='M') {
        d=closer(vert(x,y,13,12,148),vert(x,y,83,12,148));
        return closer(d,closer(diagonal(x,y),diagonal(96-x,y))*3/5);
    }
    if(ch=='T') return closer(hor(x,y,5,91,13),vert(x,y,48,17,148));
    if(ch<'0'||ch>'9') return d;
    unsigned seg=seven[(unsigned)(ch-'0')];
    if(seg&1u) d=hor(x,y,10,84,13);
    if(seg&2u) d=closer(d,vert(x,y,83,10,76));
    if(seg&4u) d=closer(d,vert(x,y,83,84,149));
    if(seg&8u) d=closer(d,hor(x,y,10,84,147));
    if(seg&16u) d=closer(d,vert(x,y,13,84,149));
    if(seg&32u) d=closer(d,vert(x,y,13,10,76));
    if(seg&64u) d=closer(d,hor(x,y,13,83,80));
    /* The small left flag is present on the printed seven, not the LCD. */
    if(ch=='7') d=closer(d,vert(x,y,13,9,74));
    return d;
}
static unsigned lerp(unsigned x,unsigned y,unsigned amount) {
    return (x*(256u-amount)+y*amount+128u)>>8;
}
static void light(uint8_t *p,int d,int aa,int colour) {
    if(d>=1600) return;
    /* Red LED spill is strongest next to an emitting segment. In a bright
     * field the existing exposure washes out the imprint. In deep shade
     * the core is warmer and almost saturated. No outline or drop shadow. */
    int inner=squared(8-aa),outer=squared(8+aa);
    unsigned t=d<=inner?256u:d>=outer?0u:(unsigned)((outer-d)*256/(outer-inner));
    unsigned core=(t*t*(768u-2u*t)+32768u)>>16;
    unsigned halo=41000u/((unsigned)d+330u)-21u;
    unsigned y=(54u*p[0]+183u*p[1]+19u*p[2]+128u)>>8;
    unsigned base=colour?225u:236u;
    core=(core*(base-y*y/665u)+128u)>>8;
    if(colour) {
        unsigned out[3]={255,102u+((155u*y)>>8),31u+((144u*y)>>8)};
        for(unsigned k=0;k<3;k++) {
            unsigned q=(unsigned)p[k];
            unsigned glow=k==0?halo:(k==1?halo/5u:halo/22u);
            p[k]=(uint8_t)lerp(lerp(q,255u,glow),out[k],core);
        }
    }else{
        for(unsigned k=0;k<3;k++)
            p[k]=(uint8_t)lerp(lerp(p[k],245u,halo/2u),250u,core);
    }
}
int gfx_date_tile(const gfx_roll *r,unsigned serial,unsigned token,
                  uint32_t utc_minute,unsigned orientation,
                  uint32_t width,uint32_t height,uint32_t x0,uint32_t y0,
                  uint32_t tw,uint32_t th,uint8_t *pixels,size_t bytes,uint32_t stride) {
    if(!r||!pixels||orientation<1||orientation>8||!width||!height||
       width>16384||height>16384||width*height>120000000u||
       !tw||!th||tw>width||th>height||x0>width-tw||y0>height-th||
       stride<4u*tw||stride>1048576u||bytes<tw*4u||(bytes-tw*4u)/stride<th-1||
       gm_overlap(r,sizeof(*r),pixels,bytes)) return GFX_BAD_INPUT;
    char label[GFX_STAMP_BYTES];
    int status=gfx_date_label(r,serial,token,utc_minute,label,sizeof(label));
    if(status||!label[0]) return status;
    unsigned swap=orientation>=5,rx=orientation==2||orientation==3||orientation==6||orientation==7,
             ry=orientation==3||orientation==4||orientation==7||orientation==8;
    unsigned w=swap?height:width,h=swap?width:height;
    if(w<240||h<180) return GFX_BAD_INPUT;
    /* 0.5 mm per 24 mm short edge for 135. Keep the same proportional
     * mask on 120; use a legibility floor only for reduced proofs. */
    unsigned size=(gm_min(w,h)+24u)/48u;
    if(size<15) size=gm_min(15,w/28u);
    int aa=3+(int)(64u/size);
    if(aa>8) aa=8;
    int start[14],advance=0;
    for(int k=0;k<14;k++) {
        start[k]=advance;
        advance+=label[k]=='.'?108:label[k]==' '?122:155;
    }
    unsigned extent=((unsigned)(advance-59)*size+159u)/160u;
    unsigned left=w-w*8u/100u-extent,top=h-h*8u/100u-size,edge=(size+3u)/4u+1u;
    unsigned u=swap?y0:x0,v=swap?x0:y0,a=swap?th:tw,b=swap?tw:th;
    if(rx) u=w-u-a;
    if(ry) v=h-v-b;
    unsigned endx=gm_min(u+a,left+extent+edge),endy=gm_min(v+b,top+size+edge);
    if(u<left-edge) u=left-edge;
    if(v<top-edge) v=top-edge;
    if(u>=endx||v>=endy) return GFX_OK;
    for(unsigned j=v;j<endy;j++) {
        int y=(((int)j-(int)top)*160+80)/(int)size;
        int k=0;
        for(unsigned i=u;i<endx;i++) {
            int x=(((int)i-(int)left)*160+80)/(int)size;
            while(k<13&&x>start[k]+132) k++;
            int d=distance(label[k],x-start[k],y);
            if(k<13&&x>=start[k+1]-36) d=closer(d,distance(label[k+1],x-start[k+1],y));

            if(d>=1600) continue;
            unsigned dx=rx?w-1-i:i,dy=ry?h-1-j:j;
            unsigned px=swap?dy:dx,py=swap?dx:dy;
            light(pixels+(size_t)(py-y0)*stride+(px-x0)*4u,d,aa,r->grain.chroma_pct!=0);
        }
    }
    return GFX_OK;
}

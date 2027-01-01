/* SPDX-License-Identifier: GPL-2.0-only
 * Compare fixed-seed linear samples on the same synthetic exposure.
 * The visibility count uses one half of the original luma SD as a
 * common threshold. It counts changed sites, not microscopic crystals. */
#include <stdio.h>
#include <assert.h>
#include <math.h>
#include "../../main/tests/marks_host.c"
enum { W=512, H=192, N=W*H, BLACK=4096 };
static int changes[2][N];
static const unsigned widths[]={11648,9552,11648,8736,10192,11648,11648,11648,11648};
typedef struct {
    double mean,sd,horizontal,vertical,colour;
    unsigned count,signature;
} Result;

static Result measure(R31Grain g,unsigned gate,unsigned dev,unsigned k,unsigned which) {
    const Photo p={.w=widths[gate],.h=gate?6368:8736,.unit=4096,.back=16,.to_r=4096,.to_b=4096,.black=BLACK};
    GrainScale t;
    grain_prepare(&p,&g,gate,dev,&t);
    int64_t sx=0,ss=0,hs=0,vs=0,cc=0;
    unsigned index=0;
    const uint16_t flat=BLACK+k_net[k];
    uint32_t signature=0;
    for(unsigned y=0;y<H;y++) {
        GrainLine l;
        grain_begin(&l,2130000u,y);
        for(unsigned x=0;x<W;x++,index++) {
            uint16_t a[2]={flat,flat},b[2]={flat,flat};
            grain_cell(&t,&l,a,b);
            int d=a[0]-flat,c=b[0]-a[1];
            assert(a[0]==b[1]);
            assert(g.chroma || (a[0]==b[0] && a[0]==a[1]));
            sx+=d;ss+=(int64_t)d*d;cc+=(int64_t)c*c;
            if(x)hs+=(int64_t)d*changes[which][index-1];
            if(y)vs+=(int64_t)d*changes[which][index-W];
            changes[which][index]=d;
            signature=signature*65599u^((uint32_t)b[0]<<16|a[1]);
        }
    }
    assert(index==N && ss>0);
    double mu=sx/(double)N;
    Result r={mu,sqrt(ss/(double)N-mu*mu),hs/(double)ss,vs/(double)ss,sqrt(cc/(double)N),0u,signature};
    return r;
}

static void compare(unsigned film,R31Grain g,unsigned level,unsigned gate,unsigned dev,unsigned k) {
    R31Grain legacy=g;
    legacy.code-=level;
    legacy.radius-=g.rise;
    legacy.rise=legacy.activity=0u;
    Result a=measure(legacy,gate,dev,k,0),b=measure(g,gate,dev,k,1);
    int v=(int)(a.sd*.5);
    for(unsigned i=0;i<N;i++) {
        int x=changes[0][i],y=changes[1][i];
        a.count+=x>v||x<-v;
        b.count+=y>v||y<-v;
    }
    assert(a.count && b.count && a.signature!=b.signature);
    printf("%u,%u,%u,%u,%u,%u,%u,%.6f,%.6f,%.7f,%.7f,%.7f,%.7f,%.7f,%.7f,%.7f,%.7f,%u,%u\n",
           film,gate,dev,k*16,v,a.count,b.count,a.sd,b.sd,a.mean,b.mean,a.horizontal,b.horizontal,
           a.vertical,b.vertical,a.colour,b.colour,a.signature,b.signature);
}
int main(void) {
    unsigned film,code,radius,chroma,family,mask,increase,rise,activity,count=0;
    while(scanf("%u%u%u%u%u%u%u%u%u",&film,&code,&radius,&chroma,&family,&mask,&increase,&rise,&activity)==9) {
        assert(family>=1 && family<=5 && code>increase && radius>rise);
        R31Grain g={code,radius,chroma,family,0,0};
        r31_texture(film,&g);
        assert(g.rise==rise && g.activity==activity);
        for(unsigned gate=0;gate<=8;++gate) if(!gate || (gate==1 ? mask&3 : mask&4))
            for(unsigned dev=0;dev<4;++dev) compare(film,g,increase,gate,dev,8);
        for(unsigned i=1;i<16;i++) if(i!=8) compare(film,g,increase,0,0,i);
        ++count;
    }
    assert(count==52);
    return 0;
}

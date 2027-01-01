/* SPDX-License-Identifier: GPL-2.0-only
 * Optional emulsion test with no device files. Exercise the production
 * arithmetic, lease checks and strips on synthetic G B / R G samples. */
#include <stdio.h>
#include <math.h>
#include <assert.h>
#define TEST_GRAIN_ROWS 1
#include "../../main/tests/marks_host.c"
enum { STRIDE=11808, GROWS=8749, BASE=4096, MID=BASE+7216 };
static const R31Grain heavy={277,524,0,4,0,0};
static uint32_t busy,changed,grants,checks,miss,deny,loss,need;
static uint16_t *first_row;
uint16_t *pro_mf_row(uint32_t y) {
    assert((busy || !need) && y<GROWS);
    return y==miss ? NULL : plane+(size_t)STRIDE*y;
}
uint32_t pro_mf_mark_owned(void) {
    assert(busy || !need);
    return ++checks<loss;
}
void pro_mf_row_done(const uint16_t *first,uint32_t n) {
    assert(busy || !need);
    assert(first>=first_row && first+n<=first_row+STRIDE*12u && n<=2048u && !(n%2));
    changed+=n;
}
uint32_t live_take(struct LiveHold *hold) {
    assert(hold && !busy && need);
    if(++grants==deny)return 1;
    busy=1;
    return 0;
}
void live_put(const uint8_t *p,uint32_t n) { assert(busy && !n && !p);busy=0; }
void live_row(struct LiveHold *l,const uint8_t *t,uint32_t c,uint32_t s,uint64_t pa) {
    assert(l && t && c==0x1B && s==1 && pa==9);
}
static uint8_t job[0x4200];
static void restart(uint32_t direct) {
    memset(job,0,sizeof job);
    need=direct;
    job[0x38]=!direct; job[0x48]=9;
    assert(!busy);
    grants=checks=changed=0;
    miss=loss=deny=UINT32_MAX;
    for(unsigned i=0;i<12u*STRIDE;++i)first_row[i]=MID;
}
static uint32_t paint(Photo *p) { return grain_with(job,p,&heavy,0,0,213); }
static void lease_test(void) {
    /* A full-width eight-line crop crosses five strip boundaries.
     * Compare every sample to a scan with no strip boundaries. */
    plane=calloc(STRIDE*GROWS,sizeof *plane);
    assert(plane);
    first_row=plane+(CY-6u)*STRIDE;
    Photo p={ .w=11648,.h=8,.unit=4096,.back=16,.to_r=4096,.to_b=4096,.black=BASE };
    for(unsigned direct=0;direct<=1;++direct) {
        restart(direct);
        assert(paint(&p) && !busy && grants==24*direct && changed==11648*8);
        GrainScale t;
        grain_prepare(&p,&heavy,0,0,&t);
        for(unsigned y=0;y<12;y+=2) {
            GrainLine l;
            grain_begin(&l,213,y/2u-1u);
            for(unsigned x=0;x<STRIDE;x+=2) {
                uint16_t a[2]={MID,MID},b[2]={MID,MID};
                if(y>=2u && y<10u && x>=8u && x<11656u) grain_cell(&t,&l,a,b);
                assert(!memcmp(a,first_row+y*STRIDE+x,sizeof a));
                assert(!memcmp(b,first_row+(y+1)*STRIDE+x,sizeof b));
            }
        }
        restart(direct); miss=CY-3;
        assert(!paint(&p) && !changed && !busy);
        restart(direct); miss=CY-2;
        assert(!paint(&p) && changed==23296u && !busy);
        restart(direct); loss=1;
        assert(!paint(&p) && !changed && !busy);
        restart(direct); loss=4;
        assert(!paint(&p) && changed==48u && !busy);
        for(unsigned y=0;y<12u;++y)for(unsigned x=0;x<STRIDE;++x)
            if(y<2u||y>=4u||x<8u||x>=32u)assert(first_row[y*STRIDE+x]==MID);
    }
    restart(1); deny=2;
    assert(!paint(&p) && !busy && changed==4096 && checks==257);
    restart(1); p.w=0; assert(!paint(&p));
    p.w=11649; assert(!paint(&p));
    p.w=11648; p.h=8737;assert(!paint(&p));
    p.h=8;p.black=65536;assert(!paint(&p));p.black=BASE;
    for(unsigned i=0;i<9;++i) {
        R31Grain bad=heavy;
        if(!i) bad.family=0;
        if(i==1)bad.family=6;
        if(i==2)bad.code=401;
        if(i==3)bad.chroma=41;
        if(i==4)bad.radius=801;
        if(i==6)bad.rise=32;
        if(i==7)bad.activity=65;
        if(i==8)bad.radius=bad.rise=12;
        assert(!grain_with(job,&p,i==5?NULL:&bad,0,0,99));
    }
    assert(!grants && !checks && !changed);
    free(plane);plane=NULL;
    puts("LEASE OK");
}

static void measure(unsigned film,R31Grain *g,unsigned gate,unsigned dev) {
    /* 512 x 192 cells. Each contributes one independent position, not
     * four artificially replicated pixels. Keep the same seed for A/B. */
    enum { W=512,H=192 };
    static const unsigned widths[]={11648,9552,11648,8736,10192,11648,11648,11648,11648};
    const Photo p={ .w=widths[gate],.h=gate?6368:8736,.unit=4096,.back=16,.to_r=4096,.to_b=4096,.black=BASE };
    GrainScale t;
    grain_prepare(&p,g,gate,dev,&t);
    int64_t sx=0,ss=0,hs=0,vs=0,cc=0, cross=0;
    int row[W];
    uint32_t fingerprint=0;
    const uint32_t seed=2130000u;
    for(unsigned y=0;y<H;y++) {
        GrainLine l,alt;
        grain_begin(&l,seed,y);grain_begin(&alt,seed+1,y);
        int last=0;
        for(unsigned x=0;x<W;x++) {
            uint16_t a[2]={MID,MID},b[2]={MID,MID},q[2]={MID,MID},r[2]={MID,MID};
            grain_cell(&t,&l,a,b);grain_cell(&t,&alt,q,r);
            int k=a[0]-MID,d=b[0]-a[1];
            assert(a[0]==b[1]);
            if(!g->chroma)assert(a[0]==a[1] && a[0]==b[0]);
            sx+=k;ss+=k*k;hs+=k*last;cc+=d*d;
            cross+=k*(q[0]-MID);
            if(y) vs+=k*row[x];
            last=k;row[x]=k;
            fingerprint=(fingerprint*65599u)^((uint32_t)b[0]<<16|a[1]);
        }
    }
    double mu=sx/(double)(W*H),sd=sqrt(ss/(double)(W*H)-mu*mu);
    assert(ss>0 && (cc>0)==(g->chroma!=0));
    assert(fabs(mu)<sd*.02 && fabs(cross/(double)ss)<.03);
    assert(fabs((hs-vs)/(double)ss)<.035);
    printf("%u,%u,%u,%.6f,%u,%.5f,%.5f,%.6f,%.6f,%.6f,%.6f,%u\n",
        film,gate,dev,t.spread/256.0,t.dye,mu,sd,hs/(double)ss,vs/(double)ss,
        cross/(double)ss,sqrt(cc/(double)(W*H)),fingerprint);
}
static void extremes(void) {
    R31Grain g={400,800,40,1,0,0};
    Photo p={ .w=11648,.h=8736,.unit=4096,.back=16,.to_r=8192,.to_b=8192,.black=BASE };
    uint32_t loops=0;
    for(unsigned kind=1;kind<=5;++kind)for(unsigned dr=0;dr<=3;++dr) {
        p.back=16u<<dr; p.unit=4096u>>dr;
        g.family=(uint8_t)kind;
        GrainScale t;
        grain_prepare(&p,&g,0,3,&t);
        GrainLine l;
        grain_begin(&l,UINT32_MAX,0u);
        for(unsigned code=0;code<=65535;++code) {
            uint16_t a[2]={code,code},b[2]={code,code};
            grain_cell(&t,&l,a,b);
            if(code<=BASE || code>=BASE+(45000u>>dr)) {
                assert(a[0]==code && a[1]==code && b[0]==code && b[1]==code);
            }else{
                assert(a[0]>=BASE && a[1]>=BASE && b[0]>=BASE && b[1]>=BASE);
                assert(a[0]==b[1]);
            }
            a[0]=b[1]=MID;a[1]=65535u;b[0]=0;
            grain_cell(&t,&l,a,b);
            assert(!b[0] && a[1]==65535 && a[0]==b[1]);++loops;
        }
    }
    printf("LIMITS OK %u\n",loops);
}
int main(void) {
    lease_test(); extremes();
    unsigned film,code,radius,chroma,family,mask,count=0;
    while(scanf("%u%u%u%u%u%u",&film,&code,&radius,&chroma,&family,&mask)==6) {
        assert(family>=1 && family<=5);
        R31Grain g={code,radius,chroma,family,0,0};
        r31_texture(film,&g);
        for(unsigned i=0;i<=8;++i) if(!i || (i==1 ? mask&3 : mask&4))
            for(unsigned dev=0;dev<4;++dev) measure(film,&g,i,dev);
        count++;
    }
    assert(count==52);
    return 0;
}

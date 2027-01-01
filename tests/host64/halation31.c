/* SPDX-License-Identifier: GPL-2.0-only
 * Additional offline calibration proof for the three remjet-free stock simulations.
 * Use the actual single-frame native operators on numerical patches. Dimensions for the
 * light kernels are taken from the long edge of the nominal sensor gates.
 */
#include <assert.h>
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include "marks_host.c"
enum { N=512, P=N/8, STRIDE=11808, BK=4096 };
static uint16_t reference[N][N], padded[N][STRIDE], first[N/2][N/2];
static uint8_t scratch[WORK] __attribute__((aligned(64)));
static const uint16_t source_sample[][3]={
    {44600,44600,44600}, /* daylight point source */
    {47000,31000,13000}, /* tungsten */
    {45800,2300,1100},   /* red sign */
    {2100,46500,1300},   /* green sign */
    {26000,26000,26000}, /* moderate glint */
    {1450,1400,48000},   /* blue only */
    {10000,10100,10500}, /* dull grey */
    {45200,45200,45200}  /* uniform bright field */
};
static const uint16_t widths[]={11648,9552,11648,8736,10192,11648,11648,11648,11648};
static const uint32_t lens[]={28800000u,28800000u,44800000u,44800000u,52266400u,59733600u,67200000u,89600000u,134400000u};
static void prepare(const Photo *p,unsigned scene) {
    for(int y=0;y<N;y+=2){
        for(int x=0;x<N;x+=2){
            int dx=x-N/2,dy=y-N/2;
            int inside=scene==7 || (scene==2 || scene==3 ? dx>=-10 && dx<10 && dy>=-88 && dy<88 : dx*dx+dy*dy<46*46);
            const uint16_t *src=source_sample[scene];
            unsigned r=inside?src[0]:1300u,g=inside?src[1]:1300u,b=inside?src[2]:1300u;
            reference[y][x]=reference[y+1][x+1]=BK+((g*p->unit)>>12);
            reference[y][x+1]=BK+((((b*p->unit)>>12)*p->to_b)>>12);
            reference[y+1][x]=BK+((((r*p->unit)>>12)*p->to_r)>>12);
        }
    }
}
typedef struct {uint64_t r,g,b,external;uint32_t nr,peak;} Stats;
static Stats solve(const Photo *p,unsigned original,unsigned gate,unsigned amount,unsigned scene){
    for(int y=0;y<N;y++)memcpy(padded[y],reference[y],N*sizeof(uint16_t));
    plane=(uint16_t*)padded;
    const Map lights={scratch,WIDE,P,P},half_done={scratch+AREA,WIDE,P,P},near={scratch+2*AREA,WIDE,P,P},
        small={scratch+3*AREA,HALF,P/2,P/2},small_done={scratch+AREA,HALF,P/2,P/2},far={scratch+3*AREA+SMALL,HALF,P/2,P/2};
    struct LiveHold h={0};
    uint32_t t=0,pitch=lens[gate]/widths[gate];
    while(t+1<sizeof k_glow/sizeof k_glow[0] && k_glow[t].pitch+(uint32_t)k_glow[t+1].pitch < 2*pitch)++t;
    unsigned r=k_glow[t].near,s=k_glow[t].far;
    const uint16_t *w=k_weight+k_glow[t].at,*v=w+r+1;
    unsigned found=find_lights(p,&lights,0,0,&h);
    assert(found==((scene==5||scene==6)?1:2));
    if(found==2){
        assert(blur(&lights,&half_done,0,w,r,&h) && blur(&half_done,&near,1,w,r,&h) && halve(&lights,&small,&h));
        assert(blur(&small,&small_done,0,v,s,&h) && blur(&small_done,&far,1,v,s,&h));
        assert(mix(p,&lights,&near,&far,gate<2 ? amount : (amount*159u+128u)>>8,&h) && add_glow(p,&near,0,0,&h));
    }
    Stats result={0};
    for(int y=0;y<N;y+=2)for(int x=0;x<N;x+=2){
        int red=padded[y+1][x]-reference[y+1][x],green=padded[y][x]-reference[y][x],blue=padded[y][x+1]-reference[y][x+1];
        assert(red>=0 && green>=0 && !blue);
        assert(green==padded[y+1][x+1]-reference[y+1][x+1]);
        assert(red>=green);
        if(original)first[y/2][x/2]=red;
        else assert(red>=first[y/2][x/2]);
        result.r+=red;result.g+=green;result.b+=blue;
        result.nr+=(red>0);
        if(red>(int)result.peak)result.peak=red;
        if(reference[y][x]==(BK+((1300u*p->unit)>>12)))result.external+=red;
    }
    if(scene>=5)assert(!result.r && !result.g && !result.b);
    else assert(result.r && result.r>result.g && result.external);
    return result;
}
int main(void){
    const unsigned ids[]={46,47,12},old[]={127,178,214};
    for(unsigned light=0;light<3;light++)for(unsigned dr=0;dr<4;dr++)for(unsigned scene=0;scene<8;scene++){
        unsigned red=light==0?516:light==1?490:980,green=light==0?302:light==1?400:420,blue=light==0?574:light==1?1180:570;
        Photo p={.w=N,.h=N,.unit=4096>>dr,.back=16<<dr,.of_r=(4096*red+green/2)/green,.of_b=(4096*blue+green/2)/green,
            .to_r=(4096*green+red/2)/red,.to_b=(4096*green+blue/2)/blue,.black=BK};
        prepare(&p,scene);
        for(unsigned gate=0;gate<9;gate++){
            uint64_t last=0;
            for(unsigned k=0;k<3;k++){
                const Stats a=solve(&p,1,gate,old[k],scene),b=solve(&p,0,gate,r31_halation(ids[k]),scene);
                assert(b.r>=a.r && b.r>=last);
                last=b.r;
                printf("%u,%u,%u,%u,%u,%llu,%llu,%llu,%llu,%llu,%llu,%u,%u,%u,%u\n",ids[k],gate,dr,light,scene,
                    (unsigned long long)a.r,(unsigned long long)b.r,(unsigned long long)a.external,(unsigned long long)b.external,
                    (unsigned long long)a.g,(unsigned long long)b.g,a.nr,b.nr,a.peak,b.peak);
            }
        }
    }
}

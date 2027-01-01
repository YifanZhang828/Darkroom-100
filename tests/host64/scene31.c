/* SPDX-License-Identifier: GPL-2.0-only
 * Test only. Probe centred grey fields under several synthetic exposure
 * and white-balance conditions with the production 2x2-cell operator.
 * All inputs are numerical fixtures. No camera or proprietary data.
 */
#include <stdlib.h>
#include <stdio.h>
#include <stdint.h>
#include <assert.h>
#include <math.h>
#include "marks_host.c"

enum { CW=256, CH=128, N=CW*CH, OFFSET=4096 };
typedef struct { unsigned k, stops, more, green, red, blue; } Light;
static const Light bucket[]={
    { 8,0,100,302,516,574},   /* nominal */
    { 8,1,160,400,490,1180},  /* warm */
    { 8,2,100,420,980,570},   /* shade */
    { 4,0,100,302,516,574},   /* deep tones */
    { 4,1,100,312,384,660},   /* dark under warm residual */
    {12,2,100,350,672,522},   /* high tones */
    {14,0,100,302,516,574}    /* very light */
};
static int16_t diff[2][N];
typedef struct { double sd, mean, red, blue, horizontal, vertical; } Matrix;
static Matrix test(const R31Grain *g,unsigned now,unsigned setting,unsigned seed,unsigned process) {
    const Light *q=bucket+setting;
    const unsigned wb_red=(4096u*q->green+q->red/2)/q->red;
    const unsigned wb_blue=(4096u*q->green+q->blue/2)/q->blue;
    const Photo photo={.w=11648,.h=8736,.black=OFFSET,.unit=(409600u>>q->stops)/q->more,
        .back=(q->more<<q->stops)*16u/100u,.to_r=wb_red,.to_b=wb_blue};
    const unsigned flat=(k_net[q->k]*photo.unit+2048u)>>12;
    const int green=OFFSET+flat,red=OFFSET+((flat*wb_red+2048u)>>12),blue=OFFSET+((flat*wb_blue+2048u)>>12);
    assert(red<65000 && blue<65000 && green<65000);
    GrainScale t;
    grain_prepare(&photo,g,0,process,&t);
    int64_t sx=0,ss=0,sr=0,sb=0,h=0,v=0;
    for(unsigned y=0;y<CH;y++){
        GrainLine p;
        grain_begin(&p,seed,y+880);
        for(unsigned x=0;x<CW;++x){
            int index=(int)(y*CW+x);
            uint16_t a[2]={green,blue},b[2]={red,green};
            grain_cell(&t,&p,a,b);
            const int z=(int)a[0]-green,rx=(int)b[0]-red,bx=(int)a[1]-blue;
            assert(a[0]==b[1] && abs(z)<32768);
            assert(a[0]>OFFSET && a[1]>OFFSET && b[0]>OFFSET && a[0]<65535 && a[1]<65535 && b[0]<65535);
            if(!g->chroma){
                assert(abs(4096*rx-z*(int)wb_red)<=2048 && abs(4096*bx-z*(int)wb_blue)<=2048);
            }
            diff[now][index]=(int16_t)z;
            sx+=z;ss+=(int64_t)z*z;sr+=(int64_t)rx*rx;sb+=(int64_t)bx*bx;
            if(x)h+=(int64_t)z*diff[now][index-1];
            if(y)v+=(int64_t)z*diff[now][index-CW];
        }
    }
    double avg=sx/(double)N;
    assert(ss>0 && sr>0 && sb>0);
    Matrix result={sqrt(ss/(double)N-avg*avg),avg,sqrt(sr/(double)N)*4096/wb_red,
        sqrt(sb/(double)N)*4096/wb_blue,h/(double)ss,v/(double)ss};
    return result;
}
int main(void) {
    const unsigned seeds[]={0u,1u,123456u,UINT32_MAX};
    unsigned film,code,radius,chroma,family,level,total=0;
    while(scanf("%u%u%u%u%u%u",&film,&code,&radius,&chroma,&family,&level)==6) {
        R31Grain g={code,radius,chroma,family,0,0};
        r31_texture(film,&g);
        assert(family>0 && family<=5 && code>level && radius>g.rise && g.activity && g.rise);
        const R31Grain old={code-level,radius-g.rise,chroma,family,0,0};
        for(unsigned p=0;p<4;p++)for(unsigned s=0;s<sizeof(bucket)/sizeof(bucket[0]);s++)
            for(unsigned l=0;l<sizeof(seeds)/sizeof(seeds[0]);l++){
                Matrix a=test(&old,0,s,seeds[l],p),b=test(&g,1,s,seeds[l],p);
                unsigned before=0,after=0;
                int v=(int)(a.sd*.5);
                for(int j=0;j<N;j++){
                    before+=abs(diff[0][j])>v;after+=abs(diff[1][j])>v;
                }
                assert(before>0 && after>0);
                printf("%u,%u,%u,%u,%u,%u,%d,%.7f,%.7f,%.7f,%.7f,%.7f,%.7f,%.7f,%.7f,%.7f\n",
                    film,p,s,seeds[l],before,after,v,a.sd,b.sd,b.mean,a.red,b.red,a.blue,b.blue,b.horizontal,b.vertical);
                ++total;
            }
    }
    assert(total==5824);
    return 0;
}

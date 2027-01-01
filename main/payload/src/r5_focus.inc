/* SPDX-License-Identifier: GPL-2.0-only
 * R5 manual center meter. Opt-in and independent of electronic lens data.
 * Samples the live view Y plane only. Never commands a lens, release, or IBIS.
 * The cyan mark means near a recent maximum, not absolute focus confirmation.
 */
typedef struct { u32 score, best, tick, held, samples, width, height; } R5Focus;
static R5Focus r5_meter;
static inline int r5_pair(u32 a) {
    u32 p=RD32(a);
    return (int)((p&255u)+((p>>8)&255u));
}
/* The first input is the address of a 96 x 66 crop inside a validated
 * live buffer. Use equal horizontal/vertical finite differences of paired
 * luma samples. A small dead band attenuates low-amplitude quantization. */
__attribute__((noinline)) static u32 r5_focus_score(u32 first,u32 stride) {
    u32 sum=0;
    for(u32 y=0;y<64;y+=4) {
        u32 line=first+(y+2u)*stride;
        drop(line-2u*stride,line-2u*stride+192u);
        drop(line,line+192u);
        drop(line+2u*stride,line+2u*stride+192u);
        for(u32 x=4;x<188;x+=8) {
            u32 a=line+x;
            int dx=iabs(r5_pair(a+4)-r5_pair(a-4));
            int dy=iabs(r5_pair(a+2u*stride)-r5_pair(a-2u*stride));
            u32 d=(u32)(dx>dy?dx:dy);
            if(d>16u){d=(d-16u)>>1;sum+=d*(d+16u);}
        }
    }
    return sum;
}
__attribute__((noinline)) static void r5_focus_update(R5Focus *m,u32 score,u32 now) {
    if(!m->samples || now-m->tick>70u) {
        m->score=score; m->best=score; m->held=now;
    } else {
        m->score=(m->score+3u*score+2u)/4u;
        if(now-m->held>220u)m->best-=((m->best+31u)>>5);
        if(m->score>=m->best){m->held=now;m->best=m->score;}
    }
    m->tick=now; ++m->samples;
}
static void r5_center(u32 now,int valid) {
    R5Focus *m=&r5_meter;
    if(!valid){m->samples=0;return;}
    if(m->width!=V.w || m->height!=V.h) {
        m->samples=0;m->width=V.w;m->height=V.h;
    }
    if(!m->samples || now-m->tick>=7u) {
        u32 origin=V.lo+(V.h/2u-33u)*V.pitch+((V.w/2u-48u)&~1u)*2u;
        r5_focus_update(m,r5_focus_score(origin,V.pitch),now);
    }
    int x=P.x+P.w/2, y=P.y+P.h/2;
    int w=48*P.w/(int)V.w,h=33*P.h/(int)V.h;
    if(w<14)w=14;
    if(h<12)h=12;
    int bar=y-h-S(32);
    AX=x;AY=bar;
    rb(DARK,-68,-8,136,16);
    rb(WHITE,-63,-1,126,2);
    if(m->score>=24000u && m->best>=m->score) {
        /* 368 positions x 247 x 263 x 126 < 2^32 */
        u32 fill=m->score*126u/m->best;
        rb(fill>=119u?CYAN:AMBER,-63,-4,(int)(fill?fill:1),8);
        rb(WHITE,63,-6,2,12);
    }else{
        rb(DARK,-32,-2,64,4);                 /* insufficient detail */
    }
    int d=S(2),k=S(8);
    for(int j=-1;j<=1;j+=2)for(int i=-1;i<=1;i+=2){
        int u=x+i*w,v=y+j*h;
        box(WHITE,i>0?u-k+d:u,v,k,d);
        box(WHITE,u,j>0?v-k+d:v,d,k);
    }
}

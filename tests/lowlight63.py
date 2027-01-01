# SPDX-License-Identifier: GPL-2.0-only
"""Test the shipping scalar gain logic, without a proprietary image.
Extract the firmware logic. Model row ownership and timing and return error codes directly.
The independent reference uses the original four-cell interpolation and
wide integer math to check the accelerated paths byte-for-byte.
"""
from pathlib import Path
import tempfile,subprocess,os,sys
root=Path(__file__).resolve().parents[1]
source=(root/'main/payload/src/pro_uhdr_live.inc').read_text()
def part(a,b):
 i=source.index(a)
 return source[i:source.index(b,i)]
defs=part('enum {\n    LIVE_MIB16','/* The last eight photos.')
code=part('static u32 live_code(','/* Stock distortion factor')
cells=part('typedef struct { u32 black, floor, white8','static i32 live_edge(')
summary=part('    *why=v.highest ?', '    return v.lit;')
crop=part('    u32 gw=LIVE_W','    *why=UHDR_LATE_ENCODE;')
program=r"""
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <math.h>
#include <assert.h>
#include <string.h>
typedef unsigned char u8; typedef uint16_t u16; typedef uint32_t u32; typedef int32_t i32;
enum { UHDR_MADE=1, UHDR_LATE_HEAD=40,UHDR_BLACK=17 };
""" + defs+code+cells+r"""
static u32 row_locks,fail_at;
static int held;
static uint64_t checked;
static u32 live_take(void *unused) {
    (void)unused;
    assert(!held);
    if (++row_locks==fail_at) return 24;
    held=1; return 0;
}
static void live_put(const u8 *p,u32 n){assert(held&&p&&n<=LIVE_W);held=0;}
#define live_time(a,b) ((void)0)
#define live_gone(a) 0
#define live_late(n) (n)
static u32 execute(u32 w,u32 h,u8 *work,const LiveHead *head) {
    void *hold=NULL; u32 gone,why_storage=0,*why=&why_storage;
    row_locks=0;
"""+crop.replace('return 0;','return *why;')+r"""
    assert(!held);
    return *why;
}
static u32 summarize(LiveLevel v,LiveHead *ready) {
    u32 storage,*why=&storage;
""" +summary+r"""
    return *why;
}
static u16 samples[5*LIVE_PITCH/2+64];
static void sensor(void) {
    const u32 slopes[]={10880,7605,5845,4747};
    u32 count=0;
    for (u32 dr=0;dr<4;dr++) for(u32 depth=0;depth<=2;depth+=2) {
        LiveLevel v={0};
        v.black=32768>>depth;
        v.white8=98304>>(dr+depth);
        v.shift=(u32)__builtin_ctz(v.white8)-6u;
        v.slope128=slopes[dr];v.floor=v.black+v.white8;
        assert((192u<<v.shift)==v.white8);
        u32 last=0;u16 *a=samples+5828,*b=a+3*LIVE_PITCH/2;
        for(u32 sum=0;sum<=524280u;sum++) {
            for (u32 k=0;k<8;k++) {
                u16 q=(u16)(sum/8+(k<sum%8));
                if(k<4)a[2*k]=q;else b[2*(k-4)+1]=q;
            }
            u16 values[10]={0xa55a};values[9]=0x55aa;
            v.lit=v.highest=v.total=0;
            live_cells((u8 *)samples,0,0,values+1,&v);
            assert(values[0]==0xa55a && values[9]==0x55aa);
            u32 light=sum<=v.black?0:(u32)(((uint64_t)(sum-v.black)*192+v.white8/2)/v.white8);
            if(light>192)light=192;
            u32 code=sum<=v.floor?0:live_code(sum-v.black,v.white8,v.slope128);
            assert(code>=last && code<=255);
            for (u32 k=1;k<=8;k++) assert(values[k]==(light+1)*256+code);
            LiveHead h={0};
            assert(summarize(v,&h)==(sum?UHDR_MADE:UHDR_BLACK));
            assert(h.top==light && h.total==8*light && h.peak==code && v.lit==(code?8u:0u));
            last=code;count++;
        }
    }
    printf("Sensor PASS %u sums at 4 DR scales and two depth scales\n",count);
}
static u8 mem[LIVE_USED],want[LIVE_W*LIVE_H],level[LIVE_W*LIVE_H];
static u32 bigger(u32 a,u32 b){return a>b?a:b;}
static u32 smaller(u32 a,u32 b){return a<b?a:b;}
static void one(u32 w,u32 h,u32 scene) {
    u16 *data=(u16 *)(void *)(mem+LIVE_GRID);
    LiveHead head={0};
    u32 gw=smaller(LIVE_W,(u32)llround((double)LIVE_H*w/h));
    u32 gh=smaller(LIVE_H,(u32)llround((double)LIVE_W*h/w));
    u32 ox=LIVE_W-gw,oy=LIVE_H-gh;
    assert(!ox||!oy);
    memset(mem,0x6d,sizeof mem);
    for(u32 y=0;y<LIVE_H;y++)for(u32 x=0;x<LIVE_W;x++){
        u32 l=x*192/(LIVE_W-1),v=0;
        switch(scene){
        case 0:l=0;break;
        case 1:l=81;break;
        case 2:l=(x+3*y)%3;break;
        case 3:break;
        case 4:l=(x*73+y*19)%73;break;
        case 5:if(2*x+1<ox||2*y+1<oy){v=195;l=192;}break;
        case 6:case 7:case 8:case 9:
            if (x>340&&x<485&&y>425&&y<712){l=192;v=scene==6?1:scene==7?33:scene==8?34:255;}
            break;
        case 10:l=(x+y)%9==0?4:3;break;
        case 11:l=150+(x%5);break;
        case 12:l=(x>LIVE_W/2)?180:15;v=l==180?(x*2+y*5)%201:0;if(v)l=192;break;
        }
        data[y*LIVE_W+x]=(u16)((l+1)*256+v);
        head.top=bigger(head.top,l);head.peak=bigger(head.peak,v);head.total+=l;
    }
    u32 max=0,top=0,n=gw*gh;uint64_t total=0;
    for(u32 y=0;y<gh;y++)for(u32 x=0;x<gw;x++){
        u32 sum=0,luma=0;
        for(u32 r=0;r<2;r++)for(u32 c=0;c<2;c++){
            u32 v=data[(y+(oy+r)/2)*LIVE_W+x+(ox+c)/2];
            sum+=v&255;luma+=(v>>8)-1;
        }
        u32 i=y*gw+x;
        want[i]=(u8)((sum+2)/4);level[i]=(u8)((luma+2)/4);
        max=bigger(want[i],max);top=bigger(level[i],top);total+=level[i];
    }
    if(max<34 && top>2){
        u32 start=bigger(2,bigger(top/3,(u32)((total+n/2)/n)));
        u32 range=bigger(12,bigger(top/3,top-start));
        u32 numerator=smaller(34-max,top-2);
        u32 per=(4096*numerator)/range;
        for(u32 i=0;i<n;i++){
            if(level[i]>start)want[i]+=(u8)llround((level[i]-start)*per/4096.0);
            assert(want[i]<=34);
        }
    }
    fail_at=0;
    assert(execute(w,h,mem,&head)==0);
    assert(!memcmp(mem+LIVE_GRAY,want,n));
    assert(mem[LIVE_GRAY-1]==0x6d && mem[LIVE_GRAY+n]==0x6d && mem[LIVE_GAIN]==0x6d);
    checked+=n;
    if(scene==3){
        u32 last=row_locks;
        for(u32 stop=1;stop<=last;stop+=last/2){
            fail_at=stop;assert(execute(w,h,mem,&head)==24&&!held);
        }
        fail_at=last;assert(execute(w,h,mem,&head)==24&&!held);
        fail_at=0;
        data[LIVE_W*(LIVE_H/2)+LIVE_W/2]=0;
        assert(execute(w,h,mem,&head)==UHDR_LATE_HEAD&&!held);
    }
}
/* A separated 16-bit pair can fail in either lane. Replay all byte
 * values against both copies inside each group of four, including a
 * deliberately unaligned-to-four (still two-byte aligned) buffer. */
static _Alignas(8) u8 arena[LIVE_USED+8];
static void boundaries(void) {
    u32 trials=0;
    for(u32 shift=0;shift<=2;shift+=2)for(u32 weak=0;weak<2;weak++) {
        u8 *base=arena+shift;
        memset(arena,0x6d,sizeof arena);
        u16 *q=(u16 *)(void *)(base+LIVE_GRID);
        u32 n=LIVE_H*LIVE_W;
        LiveHead h={.top=192,.peak=weak?0:197,.total=n*82};
        for(u32 k=0;k<n;k++)q[k]=(u16)(((k%193)+1)*256+(weak?0:((k*73+19)%198)));
        for (u32 lane=0;lane<4;lane++)for(u32 t=0;t<256;t++) {
            if (t>=1 && t<=193)continue;
            u32 p=4u*((17u*t+lane)%(LIVE_W/4))+lane;
            u16 old=q[p];
            q[p]=(u16)((t<<8)+(old&255));
            assert(execute(11648,8736,base,&h)==UHDR_LATE_HEAD && row_locks==1 && !held);
            q[p]=old;
            ++trials;
        }
        for(u32 lane=0;lane<4;lane++){
            u16 old=q[n-lane-1];
            q[n-lane-1]=lane==2?0u:0xffffu;
            assert(execute(11648,8736,base,&h)==UHDR_LATE_HEAD && row_locks==LIVE_H && !held);
            q[n-lane-1]=old;
            ++trials;
        }
        assert(execute(11648,8736,base,&h)==0 && !held);
        for (u32 k=0;k<n;k++) {
            u32 code=(u8)q[k],l=(q[k]>>8)-1;
            if (weak && l>82)code+=(u32)llround((l-82)*((34u<<12)/110)/4096.0);
            assert(base[LIVE_GRAY+k]==code);
        }
        assert(base[LIVE_GRAY-1]==0x6d && base[LIVE_GRAY+n]==0x6d);
    }
    printf("Packed PASS %u invalid cells at first and last rows; aligned and halfword paths\n",trials);
}
static u32 rng=12345;
static u32 drawnum(void) {
    rng^=rng<<13;
    rng^=rng>>17;
    return rng^=rng<<5;
}
static void groups(void) {
    const u32 steps[]={10880,7605,5845,4747};
    u32 cases=0;
    for(u32 t=0;t<24000u;t++) {
        u32 dr=t&3u,depth=(t>>1)&2u;
        u32 black=((31200u+drawnum()%4001u)+(depth?2u:0u))>>depth;
        u32 span=98304u>>(dr+depth);
        u32 slope=steps[dr];
        LiveLevel v={black,black+span,span,drawnum()%10000u,slope,9-dr-depth,drawnum()%230000u,drawnum()%20000000u};
        u32 lit=v.lit,high=v.highest,total=v.total;
        u16 *line=samples+(drawnum()&1u);
        i32 sx=(i32)(drawnum()%700000001u)-350000000;
        i32 dx=(i32)(drawnum()%1700001u)-850000;
        u16 result[10]={0x3ac1},expect[8];
        result[9]=0xc433;
        for(u32 i=0;i<8;i++){
            u16 *pos=line+5828+(((sx+(i32)i*dx)>>16)&~1);
            for (u32 j=0;j<8;j++)pos[(j&1)*3*LIVE_PITCH/2+j]=(u16)(drawnum()>>(16+(t%6)));
        }
        for (u32 i=0;i<8;i++) {
            u16 *pos=line+5828+(((sx+(i32)i*dx)>>16)&~1);
            u32 sum=0;
            for(u32 j=0;j<8;j++)sum+=pos[(j&1)*3*LIVE_PITCH/2+j];
            u32 net=sum>black?sum-black:0;
            u32 l=smaller(192,(net*192+span/2)/span);
            u32 g=net>span?live_code(net,span,slope):0;
            high=bigger(high,sum);lit+=g!=0;total+=l;
            expect[i]=(u16)(((l+1)<<8)|g);
        }
        live_cells((const u8 *)line,sx,dx,result+1,&v);
        assert(result[0]==0x3ac1 && result[9]==0xc433 && !memcmp(result+1,expect,16));
        assert(high==v.highest && total==v.total && lit==v.lit);
        cases++;
    }
    printf("Grid PASS %u multi-cell groups, variable black, step, alignment and prior state\n",cases);
}

int main(void){
    sensor(); groups(); boundaries();
    static const u32 dims[][2]={
        {11648,8736},{11648,7768},{11648,6552},{8736,8736},{11648,4304},{10928,8736},{10192,8736},
        {8256,6192},{8256,5504},{8256,4640},{6192,6192},{8256,3048},{7744,6192},{7232,6192},
        {4000,3000},{4000,2664},{4000,2248},{2992,2992},{4000,1480},{3744,3000},{3504,3000}};
    for(u32 k=0;k<sizeof dims/sizeof *dims;k++) {
        for(u32 i=0;i<13;i++)one(dims[k][0],dims[k][1],i);
    }
    printf("Crop PASS 21 sizes x 13 scenes. %llu pre-encode gain codes agree; row loss and blank cell checks pass\n",(unsigned long long)checked);
}
"""
with tempfile.TemporaryDirectory() as d:
 a=Path(d)/'test.c';b=Path(d)/'run'
 a.write_text(program)
 opts=['-fsanitize=address,undefined','-fno-sanitize-recover=all'] if '--sanitize' in sys.argv else []
 subprocess.run([os.environ.get('HOST_CC','cc'),'-std=c11','-O2','-Wall','-Wextra','-Werror',*opts,a,'-lm','-o',b],check=True)
 subprocess.run([b],check=True)


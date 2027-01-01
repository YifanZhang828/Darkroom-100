/* SPDX-License-Identifier: GPL-2.0-only */
/* Run under sanitizers, compare every output byte with a separate hosted
 * build. Inputs are deterministic charts from sampling31.py. */
#include "r31_half.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint32_t U;
typedef uint8_t B;
typedef struct { U calls,stop,used,size; B *ref; } Sink;
static U put(void *p, const B *data, U n) {
    Sink *a=(Sink *)p;
    assert(n && n<=4096 && n<=a->size-a->used);
    assert(!memcmp(data,a->ref+a->used,n));
    if (++a->calls==a->stop) return 0;
    a->used+=n;
    return 1;
}
static B *read_chart(const char *name,U *n) {
    FILE *f=fopen(name,"rb");assert(f);
    assert(!fseek(f,0,SEEK_END));
    long size=ftell(f);assert(size>10000 && size<20000000);
    B *b=malloc(*n=(U)size);assert(b);
    rewind(f);assert(fread(b,1,*n,f)==*n);fclose(f);return b;
}
int main(int argc,char **argv) {
    assert(argc==4);
    Sink out={0};
    U n,w=(U)atoi(argv[3]);
    assert(w==5824||w==11648);
    B *src=read_chart(argv[1],&n);
    out.ref=read_chart(argv[2],&out.size);
    B *scratch=malloc(R31_SCRATCH),*pristine=malloc(n);
    assert(scratch && pristine);
    memcpy(pristine,src,n);
    R31Header hdr={0};
    U count=0;
    for (U round=0;round<7;round++) {
        U stops[]={0,1,count/2,count,0,0,0};
        out.calls=out.used=0;out.stop=stops[round];
        memcpy(src,pristine,n);
        memset(scratch,round*37,R31_SCRATCH);
        if (round==4) src[n-1]=0;
        if (round==5) {
            U k=n-3;
            while (k>1 && !(src[k-1]==255 && src[k]>=208 && src[k]<=215)) --k;
            assert(k>n/2);
            src[k]^=1; /* bad final restart, after hundreds of batches */
        }
        U ok=gfx_r31_resize(src,n,w,1456,scratch,put,&out,&hdr,1);
        assert(ok==(round==0||round==6));
        if(ok) {
            assert(out.used==out.size);
            assert(!memcmp(src,pristine,n));
            if(!round) count=out.calls;
            assert(out.calls==count);
        } else if(out.stop) assert(out.calls==out.stop);
        else if(round==5) assert(out.calls>count/2);
    }
    assert(!gfx_r31_resize(src,n,w,1456,scratch,put,&out,&hdr,2));
    assert(!gfx_r31_resize(src,n,w,1440,scratch,put,&out,&hdr,1));
    assert(!gfx_r31_resize(src,n,w-128,1456,scratch,put,&out,&hdr,1));
    printf("PASS 50HQ %u x 1456, %u byte scan, %u calls, interrupted sinks and final restart\n",w,out.size,count);
    free(src); free(pristine); free(out.ref); free(scratch); return 0;
}

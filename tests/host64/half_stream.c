/* SPDX-License-Identifier: GPL-2.0-only */
/* Hosted exercise for our own JPEG reducer. No camera code or I/O beyond
 * reading the generated 256 x 32 test chart. Pass an exact sized input on
 * each call so ASan can see even a one-byte read past the EOI. */
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include "r31_half.h"
typedef uint8_t B;
typedef uint32_t U;
typedef struct { U calls, stop, total; B line[65536]; } Bytes;
static U supply(void *to, const B *p, U n) {
    Bytes *b=to;
    assert(p && n && n<=R31_BATCH && n<=sizeof(b->line)-b->total);
    if (++b->calls == b->stop) return 0;
    memcpy(b->line+b->total,p,n);
    b->total+=n;
    return 1;
}
static U calls, accepts;
static Bytes target;
static void *work;
static U convert(const B *p,U n,U stop) {
    B *data=malloc(n?n:1);
    assert(data);
    memcpy(data,p,n);
    R31Header h={0};
    target.calls=target.total=0; target.stop=stop;
    U ok=gfx_r31_half(data,n,256,32,work,supply,&target,&h);
    assert(ok<=1 && !memcmp(p,data,n));
    if (ok) {
        assert(h.scan<n && h.sof+4<h.scan && target.total>=2 && target.calls>=2);
        assert(target.line[target.total-2]==255 && target.line[target.total-1]==217);
        ++accepts;
    }
    free(data);
    ++calls;
    return ok;
}
int main(int argc,char **argv) {
    assert(argc==2);
    FILE *f=fopen(argv[1],"rb");
    assert(f);
    B a[65536];
    U n=(U)fread(a,1,sizeof(a)-2,f);
    assert(feof(f) && n>250 && n<65533 && !ferror(f));
    fclose(f);
    work=malloc(R31_SCRATCH);
    assert(work);
    memset(work,0x5A,R31_SCRATCH);
    assert(convert(a,n,0));
    Bytes reference=target;
    U stops=reference.calls;
    for(U i=1;i<=stops;++i) {
        assert(!convert(a,n,i));
        assert(target.calls==i);
    }
    assert(!gfx_r31_half(a,n,256,32,(B *)work+1,supply,&target,(R31Header *)a));
    for(U i=0;i<n;++i) {
        assert(!convert(a,i,0));
        B saved=a[i],saved2=a[i+1];
        a[i]=255; a[i+1]=217;
        if(i<n-2) assert(!convert(a,i+2,0));
        a[i]=saved; a[i+1]=saved2;
        a[i]^=(B)(1u<<(i%8));
        convert(a,n,0);  /* many changes to data remain legal */
        a[i]=saved;
    }
    for(U i=0;i<3;++i) {
        a[n]=255; a[n+1]=217;
        assert(!convert(a,n+2,0));
        assert(convert(a,n,0));
        assert(target.total==reference.total && target.calls==stops &&
               !memcmp(reference.line,target.line,target.total));
    }
    free(work);
    printf("PASS %u stream checks, %u valid outcomes, %u injected sink failures\n",calls,accepts,stops);
    return 0;
}

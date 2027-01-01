/* SPDX-License-Identifier: GPL-2.0-only
 * Extract texture patches from the exact before/after regression fixture.
 * The stored value is one luminance sample per 2 x 2 block, in signed
 * linear units. The Python renderer applies a single common display gain.
 */
#define main grain_suite_main
#include "grain_pairs.c"
#undef main

int main(void) {
    unsigned film,code,radius,chroma,family,level,rise,activity,n=0;
    while(scanf("%u%u%u%u%u%u%u%u",&film,&code,&radius,&chroma,&family,
                &level,&rise,&activity)==8) {
        R31Grain now={code,radius,chroma,family,0,0};
        r31_texture(film,&now);
        assert(now.rise==rise && now.activity==activity);
        assert(family>=1 && family<=5 && code>level && radius>rise);
        R31Grain old={code-level,radius-rise,chroma,family,0,0};
        for(unsigned i=0;i<2;i++) {
            Result s=measure(i?now:old,0,0,8,i);
            uint32_t signature=s.signature;
            assert(fwrite(&signature,4,1,stdout)==1);
            for(unsigned y=0;y<96;y++) {
                int16_t row[192];
                for(unsigned x=0;x<192;x++) {
                    int d=changes[i][(y+48)*W+x+160];
                    assert(d>=-32768 && d<=32767);
                    row[x]=(int16_t)d;
                }
                assert(fwrite(row,sizeof(row),1,stdout)==1);
            }
        }
        ++n;
    }
    assert(n==52);
    return ferror(stdout)!=0;
}

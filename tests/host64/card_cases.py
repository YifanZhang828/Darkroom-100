#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Use the existing simulated file I/O task and the real menu's card_news
selection. All test cubes and files are in process memory. No device.
"""
import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile
from roll_test import SRC
MAIN=SRC.parents[1]


def news():
    menus=(SRC/'pro_native_menus.c').read_text()
    notice=menus[menus.index('static uint32_t card_news('):menus.index('uint32_t gfx_pro_hook_menu_get(')]
    notice,n=re.subn(r'#ifdef __arm__.*?#endif','',notice,flags=re.S)
    assert n==1 and 'CANCEL_' not in notice and 'PRO_REFUSED + says' in notice
    assert '#define PRO_REFUSED 0x80u' in menus
    return r'''
#define main existing_cases
#include "test_card_load.c"
#undef main
enum { LUT_ROW=4, PRO_REFUSED=0x80 };
static uint32_t card_kind(uint32_t index) { assert(index==LUT_ROW);return PRO_CARD_LUT; }
'''+notice+r'''
int main(void) {
    static char red[60000], green[60000];
    char bad[]="LUT_3D_SIZE 16\nx\n";
    uint32_t x=cube(red,16,"1 0 0\n"),y=cube(green,16,"0 1 0\n");
    const uint32_t reasons[]={PRO_CARD_NO_CARD,PRO_CARD_NO_FILE,PRO_CARD_BAD_FILE};
    unsigned n=0;
    for(uint32_t i=1;i<=2;i++) for(unsigned which=0;which!=3;which++) {
        quiet(); files=0; add("A:\\LUTS\\USER.CUB",red,x);
        choose(PRO_CARD_LUT,0x7D9u,i,0); loader(); ui();
        const uint16_t *prev=gfx_pro_hwlut_card_lut();
        assert(prev && prev[0]==4095u && !prev[1] && !card_news(LUT_ROW,1));
        quiet(); files=0; mounted[0]=which!=0;
        if(which==2) add("A:\\LUTS\\USER.CUB",bad,sizeof bad-1);
        const uint32_t start=now, before=applied[0], value=3-i;
        choose(PRO_CARD_LUT,0x7D9u,value,0);
        assert(card_news(LUT_ROW,1)==PRO_REFUSED+PRO_CARD_LOADING);
        loader(); ui();
        assert(row(PRO_CARD_LUT)==reasons[which] && !opened && applied[0]==before);
        assert(card_news(LUT_ROW,1)==PRO_REFUSED+reasons[which]);
        assert(now-start<1999);
        now=start+1999;
        assert(card_news(LUT_ROW,1)==PRO_REFUSED+reasons[which]);
        now++;
        assert(!card_news(LUT_ROW,1));
        assert(card_news(LUT_ROW,0)==PRO_REFUSED+reasons[which]);
        assert(gfx_pro_hwlut_card_lut()==prev);
        /* Now dismiss the message, then exercise a good replacement. */
        pro_card_drop(PRO_CARD_LUT);
        assert(!card_news(LUT_ROW,0) && !card_news(LUT_ROW,1));
        quiet(); files=0; add("A:\\LUTS\\USER.CUB",green,y);
        choose(PRO_CARD_LUT,0x7D9u,value,0);
        assert(card_news(LUT_ROW,1)==PRO_REFUSED+PRO_CARD_LOADING);
        loader(); ui();
        assert(applied[0]==before+1 && !card_news(LUT_ROW,1));
        assert(gfx_pro_hwlut_card_lut()!=prev && gfx_pro_hwlut_card_lut()[1]==4095);
        ++n;
    }
    printf("PASS %u LUT replacements: LOADING, no card, no file, bad file, old look intact, notice at 19.99s, expired at 20.00s, valid recovery. No LOG needed.\n",n);
    return 0;
}
'''


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--sanitize',action='store_true')
    p.add_argument('--news-only',action='store_true')
    args=p.parse_args()
    if not __debug__:p.error('Assertions required')
    flags=['-std=c11','-O1','-g','-I'+str(SRC),'-I'+str(MAIN/'tests'),
           '-DPRO_HWLUT_HOST_TEST','-fdata-sections','-ffunction-sections','-Wl,--gc-sections']
    if args.sanitize:
        flags+=['-fno-omit-frame-pointer','-fsanitize=address,undefined','-fno-sanitize-recover=all','-no-pie']
    with tempfile.TemporaryDirectory() as tmp:
        src=Path(tmp)/'news.c'
        src.write_text(news())
        for test in ([src] if args.news_only else [src,MAIN/'tests/test_card_load.c']):
            exe=Path(tmp)/test.stem
            subprocess.run([os.environ.get('HOST_CC','cc'),*flags,test,SRC/'pro_hw_lut_rawconv.c','-o',exe],check=True)
            subprocess.run([exe],cwd=tmp,check=True)
if __name__=='__main__': main()

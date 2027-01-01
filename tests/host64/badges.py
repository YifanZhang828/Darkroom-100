#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check the rendered version and film number in the portable Q tile renderer.
The emitted PNGs, if requested, are crops of the software output, never camera photos.
"""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile
from PIL import Image
from roll_test import SRC

def snippet():
    src=(SRC/'pro_ui_font_icons.c').read_text()
    def function(signature):
        a=src.index(signature)
        return src[a:src.index('\n}',a)+2]
    return '\n'.join(('''
#include "pro_font5x7.h"
#include "r5_films.h"
#include <stdio.h>
#include <assert.h>
typedef uint32_t u32;
typedef uint8_t u8;
static struct { int starlight_enabled; } g_pro_ui_theme;
''',function('static const u8 *badge_glyph('),function('static void badge_line('),
                  function('static void r5_badge('),r'''
int main(void) {
    static const u32 sizes[][2]={{100,86},{120,100},{150,120},{200,172}};
    static const u32 palette[16]={0};
    u32 count=0;
    for(u32 theme=0;theme<2;theme++) for(u32 shape=0;shape<4;shape++) {
        const u32 w=sizes[shape][0], h=sizes[shape][1], area=w*h;
        const u32 border=w/10, box=w-2*border, band=h/5, height=band-4;
        const u32 scale=height>=14?2:1;
        const u32 cells=8*6-1, x0=border+(box-cells*scale)/2, y0=h-band+(height-7*scale)/2;
        assert(cells*scale<=box);
        const u32 half=(box-cells*scale)&1u;
        for(u32 film=1;film<=61;film++) {
            u32 frame[200*172+2]={0}, *dst=frame+1;
            frame[0]=frame[area+1]=0x57414c4c;
            g_pro_ui_theme.starlight_enabled=(int)theme;
            r5_badge(R5_TILE+film-1,dst,w,h,palette);
            assert(frame[0]==0x57414c4c && frame[area+1]==0x57414c4c);
            char text[9]={0}; int n=snprintf(text,sizeof text,"V3.23 %02u",film);
            assert(n==8);
            const u32 ink=dst[3*w+border],paper=dst[(h-band)*w+border+1];
            assert(ink!=paper && ink && paper);
            for(u32 i=0;i<8;i++) {
                const u8 *rows=pro_glyph5x7(text[i]);
                u32 lit=0;
                for(u32 y=0;y<7*scale;y++) for(u32 x=0;x<5*scale+half;x++) {
                    const u32 px=dst[(y0+y)*w+x0+i*6*scale+x];
                    /* Half-pixel optical centering at the smallest width
                       gives both bordering pixels at least half coverage. */
                    const u32 current=(rows[y/scale]>>(x/scale))&1u;
                    const u32 previous=(half && x)?(rows[y/scale]>>((x-1)/scale))&1u:0;
                    const u32 want=current | previous;
                    assert(px==(want?ink:paper));
                    lit+=want;
                }
                assert(!!lit==(text[i]!=' '));
            }
            ++count;
            if(theme || shape!=2) continue;
            for(u32 i=0;i<area;i++) {
                const u32 v=dst[i];
                const u8 rgba[4]={v>>24,v>>16,v>>8,v};
                assert(fwrite(rgba,1,4,stdout)==4);
            }
        }
    }
    assert(count==488);
    return 0;
}
'''))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,help='optional new directory for rendered test tiles')
    p.add_argument('--sanitize',action='store_true')
    a=p.parse_args()
    if not __debug__: p.error('Assertions required')
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/'badge.c'
        exe=Path(d)/'test'
        path.write_text(snippet())
        flags=['-std=c11','-O2','-Wall','-Wextra','-Werror','-I'+str(SRC)]
        if a.sanitize:
            flags+=['-O1','-g','-fsanitize=address,undefined','-fno-sanitize-recover=all','-no-pie']
        subprocess.run([os.environ.get('HOST_CC','cc'),*flags,path,'-o',exe],check=True)
        data=subprocess.check_output([exe],cwd=d)
    width,height=150,120
    frame=width*height*4
    assert len(data)==61*frame
    if a.output:
        a.output.mkdir(parents=True,exist_ok=False)
        for i in range(61):
            im=Image.frombytes('RGBA',(width,height),data[i*frame:(i+1)*frame])
            im.save(a.output/('Q-%02d.png'%(i+1)))
    print('PASS 488 software Q tiles, V3.23 and digits 01..61 match glyphs, 4 sizes, 2 themes, no overflow.')

if __name__=='__main__': main()

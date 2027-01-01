#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Recreate six original synthetic test charts, without any user photos.
The source project supplies both the generator and the IFD layout."""
import sys
import argparse
from pathlib import Path
import io
import struct
import hashlib
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'main'))
from tests import replay_wide as w

def generate(dest):
    dest.mkdir(exist_ok=True,parents=True)
    for size in range(3):
        width,h,top,rows=w.CUT[size]
        for grey in (False,True):
            name='LMS'[size]+('-BW' if grey else '-RGB')
            focus=(width//2, (h//2 if not grey else 3))
            old=w.picture(size,64+size+int(grey),grey=grey,focus=focus)
            if not grey:
                wanted=w.cut(old,size,focus)
            else:
                count,body,at,sof=w.rows(old,width//8,top,rows)
                assert count==(width//8*(h//8)+3)//4
                orig=w.head(width,h,focus)
                assert old.startswith(orig)
                wanted=(w.head(width,rows*8,(width//2,0))+old[len(orig):sof]+struct.pack('>H',rows*8)+old[sof+2:at]+body)
            a=w.pixels(old);b=w.pixels(wanted)
            assert b.shape[:2]==(rows*8,width) and (a[top*8:(top+rows)*8]==b).all()
            del a,b
            (dest/(name+'.jpg')).write_bytes(old)
            (dest/(name+'.ref')).write_bytes(wanted)
            print(f'{name}: {width} x {h} to {width} x {rows*8}, reference decoded every retained pixel identically, SHA256 {hashlib.sha256(wanted).hexdigest()}',flush=True)
    print('All six synthetic reference files ready.')

if __name__=='__main__':
    if not __debug__:raise SystemExit('Assertions required')
    p=argparse.ArgumentParser()
    p.add_argument('directory',type=Path)
    generate(p.parse_args().directory)

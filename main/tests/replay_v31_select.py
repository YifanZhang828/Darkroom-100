#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Committed film selection through a half press and the exposure note.
Modelled key events only. The independent scroll test covers display LUTs.
"""
import argparse
import ctypes
from pathlib import Path
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tests.isp_guest import library
from tests.film31 import BW,REAL
from tests.replay_roll import Stock,RAW,CLARITY,GRAIN,SETTLE,MENU,MODE
from tests.replay_v30 import FS,menu


class Notes(Stock):
    def saved(self,job,part=0,ok=1):
        g=self.g
        address=g.call(g.sym['gfx_r64_shot'],job)
        assert address
        self.note=tuple(g.get(address+10,6))
        self.frame=g.call(g.sym['gfx_r64_film'],job)
        return super().saved(job,part,ok)


def check(c,slot):
    c.start()
    c.choose({RAW:0,GRAIN:2,GRAIN+1:1,CLARITY:0})
    c.pump(SETTLE)
    menu(c,(24,1),(48,3),(50,2))
    g=c.g
    rows=deferred=0
    # Every destination exactly once. Use both directions and wrap the
    # list edges. Include a digital control between real emulsions.
    for j in range(61):
        film=(j*17+60)%61+1
        g.u8(MENU,1)
        g.u8(MODE,5)
        for i in range(3+j%9,-1,-1):
            target=(film-1+(-1 if j%2 else 1)*i)%61+1
            assert g.call(g.sym['gfx_pro_hook_menu_commit'],FS,0x25+target) in (2,3)
            assert g.call(g.sym['gfx_r64_film_now'])==target
            assert g.call(g.sym['gfx_pro_native_menus_get_film_sim_pro'])==15+target
            rows+=1
        c.close()
        c.note=None
        n=len(c.taken)
        # No artificial settle before S1/S2. If the camera simulated a
        # temporary refusal it must have produced no frame. Release and
        # try again once when settings have been delivered.
        if not c.photo():
            deferred+=1
            assert c.note is None and len(c.taken)==n
            c.pump(SETTLE)
            assert c.photo()
        c.pump(SETTLE)
        assert not c.roll() and len(c.taken)==n+1
        expected=(2 if film in (12,46,47) else 0)|(4 if film in REAL else 0)|(24 if film in BW-REAL else 0)
        assert c.note and c.frame==film and c.note[:2]==(film,expected),(slot,j,film,expected,c.note,c.frame)
        assert c.note[3]==1 and c.note[4:]==(0,0),c.note
        assert g.call(g.sym['gfx_r64_film_now'])==film
        assert c.taken[-1][GRAIN]==(0 if film in REAL else 2), (film,c.taken[-1][GRAIN])
        if j%10==0:print(slot,'frames',j+1,'choices',rows,'deferred',deferred,flush=True)
    print('PASS',slot,rows,'rapid selections, 61 shutter sequences with last film, filter, development, grain and glow flags; retries',deferred)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('card',type=Path)
    parser.add_argument('--stock-ram',required=True,type=Path)
    parser.add_argument('--lib',required=True)
    parser.add_argument('--slot',default='ab',choices=('a','b','ab'))
    args=parser.parse_args()
    if not __debug__:raise SystemExit('Assertions required')
    with tempfile.TemporaryDirectory() as t:
        uc=library(args.lib,t)
        uc.uc_close.argtypes=[ctypes.c_void_p]
        for slot in args.slot:
            c=Notes(uc,args.stock_ram.read_bytes(),args.card,slot,())
            try:
                check(c,slot)
            finally:
                c.g.ok(c.release_guest())


if __name__=='__main__':
    main()

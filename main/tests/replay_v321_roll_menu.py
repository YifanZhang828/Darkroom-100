# SPDX-License-Identifier: GPL-2.0-only
"""Combine V3.22 menu event replay and the in-memory SD/roll test adapter.
Exercise load, reject, cancel and explicit exit through the actual list cursor.
The physical switch matrix, rendering and storage devices are simulated.
"""
import argparse
import ctypes as C
from pathlib import Path
import struct
import sys
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tests.replay_v32_navigation import Keys,IQ,ROW,GROUP,ROLL,entries,library,mc,ui,DATE_ROWS,DATE_CHOICES,STATE_SIZE
from tests.replay_v30 import Stock,MODE,MENU,SETTLE,PLAY,UP,A,B,KEEP,LOAD,EXIT,CONFIRM,options,QUALITY,RAW


class RollUI(ui.Camera):
    def __init__(self,cam,regions):
        self.cam=cam
        self.g=g=cam.g
        for address,payload in regions:g.put(address,payload)
        self.ours,self.asked,self.active=True,[],False
        # The capture task and card callbacks run unmodified outside the menus.
        def bind(address,fn):
            cam.files._on(address,lambda *args:fn(*args) if self.active else None)
        self.attach_menu(bind)
        g.put(mc.STUB,struct.pack('<2I',0xEE0D0F30,0xE12FFF1E))
        g.call(mc.STUB,1)
        self.keys=Keys(self)
        self.parent=entries(g,IQ)
        self.visits=0

    def begin(self):
        g=self.g
        assert not self.active
        self.active=True
        g.u8(MODE,5)
        g.u8(MENU,1)
        self.keys.root()

    def pick(self,ident,dest,keep=True,allowed=None):
        k=self.keys
        assert self.active and k.current()==IQ
        k.walk(ROW+ident)
        leaf=self.parent[ROW+ident][0]
        before=self.cam.roll()
        k.select(leaf,right=bool(self.visits&1))
        options_shown=k.visible(leaf,self.cursor(),check_states=True)
        if allowed is not None: assert options_shown==allowed,(options_shown,allowed)
        for _ in options_shown:
            if self.cursor()==(GROUP+ident,dest):break
            k.step()
        k.visible(leaf,(GROUP+ident,dest))
        k.leave(IQ,keep)
        k.visible(IQ,(9,ROW+ident))
        assert self.cam.roll()==before,'action executed while menu still open'
        self.visits+=1

    def end(self):
        assert self.active and self.keys.current()==IQ
        self.active=False
        self.cam.close()
        self.cam.pump(SETTLE)
        self.cam.told()
        assert not self.cam.row(ROLL)

    def command(self,option,keep):
        self.begin()
        self.pick(ROLL,option,keep,[KEEP,option])
        self.end()


def check_date(ui, expected):
    """Read the owner's three saved bytes separately from a roll's fixed values."""
    g=ui.g
    state=g.sym['g_pro_menu_state']
    get=g.sym['gfx_pro_native_menus_get_val']
    assert g.get(state+84,3)==bytes(expected)
    assert [g.call(get,i) for i in DATE_ROWS]==list(expected)
    if ui.cam.roll():
        ui.begin()
        saved=g.get(state,STATE_SIZE)
        for ident,value in zip(DATE_ROWS,expected,strict=True):
            assert g.call(mc.ROW,9,ROW+ident)==1
            assert ui.mark(GROUP+ident)==value
            for invalid in (0,len(DATE_CHOICES[ident])-1):
                ui.choose(GROUP+ident,invalid)
                assert g.get(state,STATE_SIZE)==saved
                assert g.call(get,ident)==value
        ui.end()


def exercise(c,regions):
    ui=RollUI(c,regions)
    c.start()
    c.pump(SETTLE)
    options(c,LOAD)
    ui.begin()
    ui.pick(25,5)
    ui.pick(26,6)
    ui.pick(28,2)
    style=(29,9,2)
    saved=c.g.get(c.g.sym['g_pro_menu_state']+20,64)
    for ident,value in zip(DATE_ROWS,style,strict=True):
        ui.pick(ident,value,False,list(range(len(DATE_CHOICES[ident]))))
        assert c.g.call(c.g.sym['gfx_pro_native_menus_get_val'],ident)==0
        ui.pick(ident,value)
    ui.end()
    assert c.g.get(c.g.sym['g_pro_menu_state']+20,64)==saved, "legacy values overwritten"
    check_date(ui,style)
    assert not c.roll() and [c.row(i) for i in (25,26,28)]==[5,6,2]
    print('PASS film, format and date by controller, no automatic load',flush=True)
    ui.command(LOAD,False)
    assert not c.roll()
    ui.command(LOAD,True)
    assert c.roll()&63==12 and c.roll()>>24==8 and c.frames()==0 and c.files[A]==c.files[B]
    options(c,EXIT)
    check_date(ui,style)
    assert not c.key(PLAY) and not c.key(PLAY,UP)
    assert c.photo() and c.frames()==1 and c.taken[-1][RAW]==0 and c.taken[-1][QUALITY]==2
    print('PASS cancel and accept LOAD, playback blocked, JPEG photo 1/8',flush=True)
    saved=[c.files[f] for f in (A,B)]
    ui.command(EXIT,False)
    options(c,EXIT)
    assert [c.files[f] for f in (A,B)]==saved
    ui.command(EXIT,True)
    options(c,CONFIRM)
    ui.command(CONFIRM,False)
    assert c.roll() and c.frames()==1
    # Cancelling the confirmation clears the 30-second request.
    options(c,EXIT)
    ui.command(EXIT,True)
    options(c,CONFIRM)
    ui.command(CONFIRM,True)
    assert not c.roll() and c.files[A]==c.files[B]
    assert c.key(PLAY)==PLAY and c.key(PLAY,UP)==PLAY
    options(c,LOAD)
    print('PASS request, cancel and confirm exit, playback restored,',ui.visits,'direct list visits',flush=True)
    assert ui.visits==16
    check_date(ui,style)
    # An accidental load can be ended before any exposures, through
    # the same selection path without clearing a state file by hand.
    ui.command(LOAD,True)
    assert c.roll() and c.frames()==0
    ui.command(EXIT,True)
    ui.command(CONFIRM,True)
    assert not c.roll() and c.key(PLAY)==PLAY and c.key(PLAY,UP)==PLAY
    print('PASS explicit exit before first exposure',flush=True)
    ui.command(LOAD,True)
    assert c.roll() and c.roll()>>24==8
    for i in range(8):
        if i==7:
            assert c.photo(ok=0) and c.frames()==7
            assert not c.key(PLAY) and not c.key(PLAY,UP)
        assert c.photo() and c.taken[-1][RAW]==0 and c.taken[-1][QUALITY]==2
        if i<7: assert c.frames()==i+1
    assert not c.roll() and c.box()=='ROLL COMPLETE - PRESS PLAY'
    assert c.key(PLAY)==PLAY and c.key(PLAY,UP)==PLAY
    assert c.files[A]==c.files[B]
    old=c.files[A]
    ui.begin()
    ui.pick(25,4)
    ui.end()
    assert c.row(25)==4 and not c.roll()
    assert c.files[A]==c.files[B]==old
    assert c.key(PLAY)==PLAY and c.key(PLAY,UP)==PLAY
    assert ui.visits==21
    check_date(ui,style)
    print('PASS failed final save stays locked, 8/8 completes, switching film cannot load, 21 list visits including date BACK, commit and roll locks',flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('card',type=Path)
    p.add_argument('--lib',required=True)
    p.add_argument('--stock-ram',type=Path,required=True)
    p.add_argument('--slot',choices=('a','b','ab'),default='ab')
    a=p.parse_args()
    if not __debug__:raise SystemExit('Enable assertions')
    ram=a.stock_ram.read_bytes()
    regions=mc.shipped_tables(a.card)
    with tempfile.TemporaryDirectory() as tmp:
        uc=library(a.lib,tmp)
        uc.uc_close.argtypes=[C.c_void_p]
        for slot in a.slot:
            print('slot',slot,flush=True)
            c=Stock(uc,ram,a.card,slot,())
            try:exercise(c,regions)
            finally:c.g.ok(c.release_guest())


if __name__=='__main__':main()

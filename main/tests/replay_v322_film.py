#!/usr/bin/env python3
"""V3.22 physical film selection on both packaged ARM layouts.
The queue, drive and card are simulated. No physical measurements.
SPDX-License-Identifier: GPL-2.0-only
"""
import argparse
from contextlib import contextmanager
import ctypes as C
from pathlib import Path
import struct
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.isp_guest import library
from tests.film31 import REAL, EV, SPEED, FILMS
from tests.replay_roll import (Stock, JOB, READY, MODE, MENU, INPUT, QUALITY,
    RAW, DRIVE, MULTI, SHAPE, CLARITY, REVIEW, SIZE, GRAIN, DEPTH, PLAY, UP,
    SETTLE, A, B, WAYS, press, owners, SWITCHED, TWICE, FIXED)
from tests.replay_v30 import (FS, GROUP, ROLL, LOAD, CONFIRM, FILM, FORMAT, DATE,
    menu, ask, ordinary)
from tests.replay_look_base import BLOCK, OUT, LIVE
from tests.roll_guest import HDR, STATE, KEYS, SCREEN
NATIVE = {0x66:(0x43A,), 0x119:(0x5E4,0x5E5,0x5E6), 0x11A:(0xF9,0xFA,0xFB,0xFC),
          0x11B:(0xFD,), 0x11C:(0xFE,), 0x11D:(0xFF,), 0x2F:(0x47A,0x47C,0x47E),
          4:(0x476,), 0x39:(0x3E7,), 0x31:(), 0x33:(), 0x7E:(),
          0x28:(0x469,), 0x2A:(0x473,), 0x35:(0x3D7,), 0x2D:(0x478,), 0x37:(0x3E5,)}
FIXED_MENU = {2:3, 3:0, 4:0, 5:0, 6:0, 7:0, 8:0, 10:0, 24:1, 34:0, 48:0, 50:0, 55:0}
# Non-colour controls must not be locked by the film. Includes negative
# controls, roll setup, output, crop, date style, Q and F2.
FREE = (11,12,13,14,15,18,21,22,25,26,28,29,31,33,35,37,38,39,40,41,45,47,53,56,57,58)


def call(c, name, *args):
    return c.g.call(c.g.sym[name], *args)


def pick(c, film, *, source='menu', wait=SETTLE):
    g = c.g
    if source == 'menu':
        g.u8(MENU,1)
        g.u8(MODE,5)
    r = call(c, 'gfx_pro_hook_menu_commit', FS, 0x25 + film if film else 0)
    assert r in ((2,3) if film else (0,)), (film,source,r,c.box())
    assert call(c, 'gfx_r64_film_now') == film
    if source == 'menu':
        c.close()
    else:
        # Fn or Q can change the active look without sending a settings
        # copy. Send only a UI event, not the stock settings builder.
        c.raw(3)
    if wait:
        c.pump(wait)
        c.told()


def verify_copy(c, film, copy):
    assert not c.roll() and not c.row(ROLL)
    assert ordinary(c, copy, film), (film, {hex(i):(v,copy[i]) for i,v in c.own.items() if v != copy[i]})
    if film in REAL:
        assert not c.g.call(SWITCHED), 'one-shot RAW reset loop'
        assert not copy[RAW] and copy[QUALITY] == 2 and copy[DEPTH] == 1
        assert call(c,'gfx_pro_native_menus_get_jpeg_hdr') == 3
    for pos in (0,DRIVE,MULTI,SIZE,SHAPE,REVIEW,REVIEW+1,0x57D,0xCE,0x79):
        assert copy[pos] == c.own[pos], (pos,copy[pos],c.own[pos])


def ordinary_matrix(open_camera):
    assert len(REAL)==52 and len({f for f,_ in FILMS})==43
    requests = shots = 0
    with open_camera() as c:
        g = c.g
        c.param[TWICE] = 1
        # Preferences disagree deliberately. They must round-trip.
        for i,v in ((2,0),(24,0),(48,4),(50,3)):
            c.row(i,v)
        for stored in (1,2,0):
            c.choose({RAW:stored,QUALITY:1,0:0x21+stored,SIZE:1,SHAPE:0})
            c.pump(SETTLE)
            for step in range(61):
                film = 1 + ((step * 17 + stored) % 61)
                pick(c,film,source='menu' if step&1 else 'quick')
                assert call(c,'gfx_r322_single')==(film if film in REAL else 0)
                verify_copy(c,film,c.task)
                assert c.key(PLAY)==PLAY and c.key(PLAY,UP)==PLAY
                # Never writes either journal file. In ordinary stills a
                # failed card write is just a failed picture.
                assert c.photo(ok=int(step%8!=0))
                verify_copy(c,film,c.taken[-1])
                note = call(c,'gfx_r64_shot',JOB)
                assert g.r8(note+10)==film
                assert not (g.r8(note+13) & 0x32) and not g.r8(note+15)
                if film in REAL:
                    assert c.film==1, 'no alternating film base under the print'
                    assert g.r8(note+11)==4+(2 if film in (12,46,47) else 0)
                    assert call(c,'gfx_r64_ev',JOB)==EV[film]>=100
                    assert call(c,'gfx_r31_ei',film,0)==SPEED[film]
                else:
                    assert not (g.r8(note+11)&7)
                shots += 1
                if stored==1:
                    for k in NATIVE:
                        assert bool(g.call(0x02170F44,9,k))==(film in REAL), (film,k)
                    requests+=len(NATIVE)
                assert A not in c.files and B not in c.files
            pick(c,0)
            assert owners(c,c.task) and call(c,'gfx_pro_native_menus_get_jpeg_hdr')==0
            assert [c.row(i) for i in (2,24,48,50)]==[0,0,4,3]
            assert c.photo() and owners(c,c.taken[-1])
    print('PASS',shots,'ordinary selections and photos from three file preferences,',requests,
          'row checks. JPG, exposure notes, failures, playback and native restore.',flush=True)


def menu_paths(open_camera):
    with open_camera() as c:
        g=c.g
        c.row(2,0)
        pick(c,12)
        for frame in (3,5):
            g.u8(MODE,frame)
            g.u8(MENU,int(frame==5))
            for row,groups in NATIVE.items():
                assert g.call(0x02170F44,9,row)==2,hex(row)
                for group in groups:
                    for v in range(3):
                        assert g.call(0x02170F44,group,v)>=2,(row,group,v)
                        assert call(c,'gfx_pro_hook_menu_commit',group,v)==1,(row,group,v)
            for row,want in FIXED_MENU.items():
                got=call(c,'gfx_pro_native_menus_get_val',row)
                assert got==want and g.call(0x021697E4,GROUP+row)==want,(row,want,got)
                assert g.call(0x02170F44,9,0x300+row)==1,row
                for v in (0,1,2,3,0x7E,0x7F):
                    assert call(c,'gfx_pro_hook_menu_commit',GROUP+row,v)==1
                    assert call(c,'gfx_pro_native_menus_get_val',row)==want
            # Stock film list, natural live view, frame size, C and Fn routes.
            for row in (0x24,0x64,0x142,0x1D5):
                assert not call(c,'gfx_r64_row_locked',9,row)
            for group in (FS,0x452,0x453,0x435,0x439,0x113):
                assert not call(c,'gfx_r64_row_locked',group,0)
            for row in FREE:
                assert not call(c,'gfx_r64_menu_value',row,OUT), row
        assert call(c,'gfx_r322_single')==12
        for mode in (4,6):
            g.u8(MODE,mode)
            assert call(c,'gfx_r322_single')==0
            for row in (0x28,0x35,0x66,0x11A):
                assert not call(c,'gfx_r64_row_locked',9,row)
        g.u8(MODE,3)
        g.u8(MENU,0)
        for addr,n in ((INPUT,0x2C),(KEYS,0x04000000),(SCREEN,0x208)):
            before=g.w32(addr)
            g.u32(addr,n)
            assert not call(c,'gfx_r322_single')
            assert not call(c,'gfx_r64_menu_value',2,OUT)
            g.u32(addr,before)
        pick(c,0)
        for row in NATIVE:
            assert not call(c,'gfx_r64_row_locked',9,row)
        for row in FIXED_MENU:
            assert not call(c,'gfx_r64_menu_value',row,OUT)
        assert g.r8(g.sym[STATE]+77)==0
    print('PASS native, Q/Fn, BACK guards, blocked stores and stale choices; playback and video exceptions.',flush=True)

def return_window(open_camera):
    # A list can be opened again before the next UI tick or any settings
    # builder. The working copy still belongs to the previous emulsion.
    for frame in (3,5):
        for dest in (0,1):
            with open_camera() as c:
                g=c.g
                c.row(2,0)
                c.choose({RAW:2,QUALITY:1,CLARITY:3})
                c.pump(SETTLE)
                pick(c,12)
                verify_copy(c,12,c.task)
                g.u8(MODE,frame)
                g.u8(MENU,int(frame==5))
                result=call(c,'gfx_pro_hook_menu_commit',FS,0x25+dest if dest else 0)
                assert result in ((2,3) if dest else (0,))
                assert not call(c,'gfx_r322_single') and not g.r8(INPUT+RAW)
                assert call(c,'gfx_r64_film_now')==dest
                for row,groups in NATIVE.items():
                    assert call(c,'gfx_r64_row_locked',9,row),(frame,dest,hex(row))
                    for group in groups:
                        assert call(c,'gfx_r64_row_locked',group,0),(frame,dest,hex(group))
                        assert call(c,'gfx_pro_hook_menu_commit',group,0)==1
                for group in (FS,0x452,0x453,0x435,0x439,0x113):
                    assert not call(c,'gfx_r64_row_locked',group,0)
                if frame==5: c.close()
                else: c.raw(3)
                c.pump(SETTLE)
                c.told()
                assert owners(c,c.task) and c.task[RAW]==2
                for row in NATIVE:
                    assert not call(c,'gfx_r64_row_locked',9,row),(frame,dest,row)
                assert c.photo() and owners(c,c.taken[-1])
    print('PASS film exit before next UI tick, four menu and quick transitions, RAW restored with no stale lock.')


def interruptions(open_camera):
    events = 0
    for way in WAYS:
        with open_camera() as c:
            g=c.g
            # Refuse settings past the former ten-second cutoff. The
            # first shot must never use an old RAW or an old emulsion.
            c.refuse=100000
            pick(c,12,source='quick',wait=0)
            c.pump(1300)
            assert c.refused>0 and not c.taken and c.task[RAW] and not c.roll(),way
            assert not press(c,way),way
            c.refuse=0
            c.broken=2
            c.pump(300)
            c.told()
            verify_copy(c,12,c.task)
            assert press(c,way)==1,way
            verify_copy(c,12,c.taken[-1])
            # Changing to another stock or a native simulation while
            # processing would otherwise alter the frame's JPEG label.
            for v in (0,0x25+61):
                assert call(c,'gfx_pro_hook_menu_commit',FS,v)==1
                assert call(c,'gfx_r322_single')==12
            c.develop()
            assert not c.roll()
            # An intervening writer changed the working setting after
            # acceptance. The final gate sees it even for touch and remote.
            g.u8(INPUT+RAW,2)
            n=len(c.taken)
            assert not press(c,way) or all(not x[RAW] for x in c.taken[n:]),way
            if len(c.taken)>n: c.develop()
            c.pump(150)
            verify_copy(c,12,c.task)
            # Reverse transition needs the same protection. Never leave
            # the photographer in JPG-only after going back to native.
            c.refuse=100000
            pick(c,0,source='quick',wait=0)
            c.pump(1300)
            assert not press(c,way), way
            c.refuse=0
            c.pump(150)
            c.told()
            assert owners(c,c.task)
            assert press(c,way)==1 and owners(c,c.taken[-1]),way
            c.develop()
            assert not c.writes()
            events+=1
    print('PASS',events,'button, retry, touch and remote schedules. Persistent refusal, lost completions, busy film switch, tamper and owner restoration.',flush=True)


def colour(open_camera):
    # Check the actual two compiled stage paths. check_wb322.py separately
    # compares all matrix coefficients and stresses invalid gains in C.
    points=((302,539,520),(302,357,806),(302,592,533),(512,1008,840),(0,0,0),(59,59,59))
    runs=0
    with open_camera() as c:
        g=c.g
        for film in range(1,62):
            pick(c,film)
            g.put(OUT,bytes(128))
            call(c,'r5_ccm',film-1,OUT)
            base=struct.unpack('<9h',g.get(OUT+2,18))
            if film in REAL:
                # Stale user recipes and alternate print settings should
                # not stack with a real emulsion, even if a UI is stale.
                c.row(5,2)
                c.row(24,0)
                c.row(48,5)
                c.row(50,3)
            else:
                c.row(5,0)
                c.row(48,0)
            ir,ib=(357,806) if film in {12,*range(18,25)} else (539,520)
            for green,red,blue in points:
                changed=film in REAL and green>=64
                def expected(i,x):
                    if not changed or i%3==1: return x
                    ref,actual=(ir,red) if i%3==0 else (ib,blue)
                    return x*ref*green/(302*actual)
                for cfg in (LIVE,BLOCK):
                    g.put(cfg,bytes(0x314))
                    if cfg==LIVE:
                        g.put(cfg+0xA8,struct.pack('<3H',red,green,blue))
                        if green:
                            g.put(cfg+0x13C,struct.pack('<3H',420,730,550))
                    else:
                        g.put(cfg+0x13C,struct.pack('<3H',green,red,blue))
                    g.put(OUT,bytes(128))
                    call(c,'gfx_pro_natcolor_stage_ccm',OUT,cfg)
                    assert g.r8(OUT)==1
                    got=struct.unpack('<9h',g.get(OUT+2,18))
                    for i,(m,x) in enumerate(zip(got,base)):
                        assert abs(m-expected(i,x))<.6,(film,cfg,green,i,m,expected(i,x))
                    runs+=1
            if film in REAL:
                # 93 points of the film, with no hidden push/pull.
                g.put(BLOCK,bytes(0x314))
                g.put(OUT,bytes(512))
                call(c,'r5_tone',film-1,OUT)
                base=g.get(OUT,186)
                g.put(OUT,bytes(512))
                call(c,'gfx_pro_natcolor_stage_tone',BLOCK,OUT)
                assert g.get(OUT,186)==base,film
        for v in (1,2,3):
            g.u8(BLOCK+0x142,v)
            assert not call(c,'r5_active',BLOCK)
    print('PASS',runs,'live and photo colour stages. Daylight/tungsten compensation, fallback, recipes, 52 unmodified stock curves.',flush=True)


def roll_crossing(open_camera):
    with open_camera() as c:
        g=c.g
        menu(c,(HDR,0),(24,0),(48,4),(50,3),(FILM,8),(FORMAT,6),(DATE,2))
        pick(c,12)
        verify_copy(c,12,c.task)
        assert g.call(0x021697E4,GROUP+24)==1
        assert g.call(0x021697E4,GROUP+48)==g.call(0x021697E4,GROUP+50)==0
        menu(c,(ROLL,LOAD))
        assert c.roll()&63==25 and c.roll()>>24==8
        assert call(c,'gfx_r322_single')==0
        assert call(c,'gfx_r31_emulsion',25)==1 and not call(c,'gfx_r31_filter',25)
        assert not call(c,'gfx_r31_process',25)
        assert not c.key(PLAY) and not c.key(PLAY,UP)
        assert call(c,'gfx_pro_hook_menu_commit',FS,0)==1
        assert c.photo(ok=0) and c.frames()==0
        for _ in range(8): assert c.photo()
        c.pump(SETTLE)
        assert not c.roll() and call(c,'gfx_r322_single')==12
        assert c.key(PLAY)==PLAY and c.key(PLAY,UP)==PLAY
        verify_copy(c,12,c.task)
        pick(c,0)
        assert [c.row(i) for i in (HDR,24,48,50)]==[0,0,4,3]
        menu(c,(ROLL,LOAD))
        assert c.roll()&63==25 and call(c,'gfx_r31_emulsion',25)==0
        assert call(c,'gfx_r31_filter',25)==4 and call(c,'gfx_r31_process',25)==3
        ask(c)
        menu(c,(ROLL,CONFIRM))
        assert not c.roll() and owners(c,c.task)
    print('PASS ordinary to roll and back. Hidden preferences isolated, failed frame, auto exit, film preview and early exit.',flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('card',type=Path)
    p.add_argument('--stock-ram',type=Path,required=True)
    p.add_argument('--lib',required=True)
    p.add_argument('--slot',choices=('a','b','ab'),default='ab')
    p.add_argument('--part',default='menu_paths,return_window,ordinary_matrix,interruptions,colour,roll_crossing')
    a=p.parse_args()
    if not __debug__: raise SystemExit('Assertions required')
    ram=a.stock_ram.read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        lib=library(a.lib,tmp)
        lib.uc_close.argtypes=[C.c_void_p]
        for slot in a.slot:
            @contextmanager
            def open_camera():
                c=Stock(lib,ram,a.card,slot)
                try:
                    c.start()
                    c.pump(SETTLE)
                    yield c
                finally:
                    c.g.ok(c.release_guest())
            print('slot',slot,flush=True)
            for part in a.part.split(','):
                if part not in ('menu_paths','return_window','ordinary_matrix','interruptions','colour','roll_crossing'):
                    raise ValueError(part)
                globals()[part](open_camera)


if __name__=='__main__': main()

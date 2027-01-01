"""V3.1 still controls and persistent roll projections on both packaged slots.

Uses the existing camera test adapters, in-memory settings, synthetic key
events and simulated files. No access to a device or storage card.
SPDX-License-Identifier: GPL-2.0-only
"""
import argparse
from contextlib import contextmanager
import ctypes as C
from pathlib import Path
import struct
import sys
import tempfile
import zlib

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tests.isp_guest import library, Guest
from tests.replay_controls import (Camera, Dial, LARGER, SMALLER, FULL, HIGH, WIDTHS, window, middle, SURROUND)
from tests.replay_roll import (FORMATS, Stock, JOB, SETTLE, A, B, PLAY, UP, RAW, CLARITY, SIZE, SHAPE,
                                DRIVE, MULTI, INPUT, QUALITY, GRAIN, of_roll, owners)
from tests.replay_v30 import (GROUP, FILM, FORMAT, DATE, ROLL, LOAD, CONFIRM, FS, menu, normal, ask)
from tests.roll_guest import DIAL, WIDE, HDR
from tests import replay_menu_cancel as mc, replay_own_rows as ui
from tests.film31 import FILMS, SPEED, DELTA, EV

OUTPUT, PROCESS = 31, 50
FORMS = FORMATS + [(7,6,4,2),(8,4,4,2)]
LENS = 0x0552803A
PRIMARY = (16,18,21,24,28,35,40,50,58,65,75,85,100,105,120,135,150,180,200,240,280,300,350,400,450,500,600,700,800,900,1000,1200,1400,1600)
MINS = (25,36,50,12)


def limit(film,p):
    d=DELTA[film]
    return min(300,max(100,EV[film]+(0,d,-d,-(d*7//4))[p]))


def last(c, schema, film, p, form, zone, used, bw=0, fine=0):
    """Independent journal checks. The legacy reference has no idea of the two extra gates."""
    size,frames,_,shape=FORMS[form]
    # Load and stop write twice. Mid-roll writes alternate, leaving the
    # preceding valid version on the other side for interruption recovery.
    entries=[]
    for path in (A,B):
        d=c.files[path]
        assert len(d)==512 and not any(d[80:])
        w=struct.unpack_from('<20I',d)
        assert w[-1]==zlib.crc32(d[:76])
        entries.append(w)
    if schema in (5,8) or used in (0,frames): assert entries[0]==entries[1]
    elif used==1: assert sorted(x[7] for x in entries)==[0,1]
    w=max(entries,key=lambda x:x[2])
    assert w[0]==int.from_bytes(b'RL64','little') and w[1]==schema and w[2]>w[3]>0
    assert w[4:11]==(film,size,frames,used,1,used,0),w
    assert w[15]==limit(film,p) and w[17:19]==(int(zone>0),zone|(p<<6)|(bw<<8)|(fine<<11)),w
    return w


def book(open_cam):
    total=pics=0
    for stock,(film,sold) in enumerate(FILMS):
        for fmt in (7,8):
            for p in range(4):
                with open_cam() as c:
                    g=c.g
                    menu(c,(FILM,stock))
                    if not (sold&4):
                        assert g.call(mc.ROW,GROUP+FORMAT,fmt)==3
                        continue
                    total+=1
                    zone=(stock*5+p*7+fmt)%28
                    size,frames,_,shape=FORMS[fmt]
                    menu(c,(FORMAT,fmt),(DATE,zone),(PROCESS,p))
                    assert not c.roll() and not c.files.keys()
                    menu(c,(ROLL,LOAD))
                    word=film | 7<<6 | p<<22 | frames<<24 | (512|(zone-1)<<10 if zone else 0)
                    assert c.roll()==word,(stock,p,hex(c.roll()),hex(word))
                    assert c.box()=='ROLL LOADED'
                    w=last(c,7,film,p,fmt,zone,0)
                    grain=(w[11]&255)-1
                    grain=(grain,0,min(3,grain+1),3)[p]
                    assert c.task[GRAIN]==1+(grain>>1) and c.task[GRAIN+1]==int(p==3)
                    assert c.task[SHAPE]==shape and c.task[SIZE]==0 and c.task[RAW]==0 and c.task[QUALITY]==2
                    assert g.call(g.sym['gfx_r64_wide_used'])==fmt-5
                    assert c.task[0xCE]==0 and c.task[0x79]==0
                    assert [g.call(mc.ROW,9,0x300+x) for x in (31,33,2,55,4,5,8,25,26,50,48,24,28,29)]==[1]*13+[0]
                    assert [g.call(mc.ROW,9,0x360+j) for j in range(5)]==[3]*5
                    assert [g.call(mc.ASK,GROUP+x) for x in (FILM,FORMAT,PROCESS,DATE)]==[stock,fmt,p,zone]
                    for row,choice in ((PROCESS,(p+1)%4),(FORMAT,2),(DATE,(zone+1)%28),(FILM,1)):
                        assert g.call(mc.ROW,9,0x300+row)
                        assert g.call(g.sym['gfx_pro_hook_menu_commit'],GROUP+row,choice)
                    assert [g.call(mc.ASK,GROUP+x) for x in (FILM,FORMAT,PROCESS,DATE)]==[stock,fmt,p,zone]
                    assert ('6X12' if fmt==7 else '6X17')+' 0/'+str(frames) in c.state(),c.state()
                    if p: assert ('',' -1',' +1',' +2')[p] in c.state()
                    assert not c.key(PLAY) and not c.key(PLAY,UP)
                    assert c.photo(ok=0) and c.roll()==word
                    assert c.photo() and c.roll()==word|(1<<16)
                    pics+=1
                    c.pump(SETTLE)
                    assert of_roll(c.taken[-1]) and c.task[SHAPE]==2
                    last(c,7,film,p,fmt,zone,1)
                    copy=dict(c.files)
                with open_cam(copy) as c:
                    g=c.g
                    assert c.roll()==word|(1<<16)
                    assert g.call(mc.ASK,GROUP+PROCESS)==p and g.call(mc.ASK,GROUP+FORMAT)==fmt
                    assert c.task[SHAPE]==shape and not c.key(PLAY) and not c.key(PLAY,UP)
                    for used in range(1,frames):
                        assert c.roll()==word|(used<<16)
                        assert c.photo() and of_roll(c.taken[-1])
                        pics+=1
                        note=g.call(g.sym['gfx_r64_shot'],JOB)
                        assert g.r8(note+15)==zone and g.r8(note+10)==film
                        assert g.r8(note+13)==3 | (fmt-6)<<2 | p<<4
                        assert g.call(g.sym['gfx_r64_ev'],JOB)==limit(film,p)
                    c.pump(SETTLE)
                    assert not c.roll() and not c.row(ROLL) and owners(c,c.task)
                    assert not g.call(g.sym['gfx_r64_wide_used'])
                    last(c,7,film,p,fmt,zone,frames)
                    normal(c,(2,12))
    assert total==280 and pics==1400
    print('PASS 280 wide rolls / 1400 saved. All physical 120 stocks, 4 developments, refused write, cold resume, locks, JPG, auto end, normal stills.',flush=True)


def interrupted(open_cam):
    for fmt in range(9):
        with open_cam() as c:
            menu(c,(FILM,8),(FORMAT,fmt),(DATE,27),(PROCESS,3),(ROLL,LOAD))
            assert c.roll() and c.photo() and c.photo()
            ask(c)
            menu(c,(ROLL,CONFIRM))
            c.pump(SETTLE)
            assert not c.roll() and owners(c,c.task)
            last(c,8,25,3,fmt,27,2)
            copy=dict(c.files)
        with open_cam(copy) as c:
            assert not c.roll()
            normal(c,(12,25,32))
            menu(c,(FILM,8),(FORMAT,3),(PROCESS,0),(DATE,1),(ROLL,LOAD))
            assert c.roll() and c.roll()>>24==12 and not ((c.roll()>>22)&3)
    print('PASS early exit in 9 formats, two real counts retained, restart, explicit load only.',flush=True)


def ordinary_grain(open_cam):
    """A physical film always uses its fine texture, even at CLARITY 0."""
    with open_cam() as c:
        g=c.g
        c.choose({RAW:0,GRAIN:2,GRAIN+1:1,CLARITY:0})
        c.pump(SETTLE)
        def change(film):
            from tests.replay_v30 import MENU,MODE
            g.u8(MENU,1);g.u8(MODE,5)
            assert g.call(g.sym["gfx_pro_hook_menu_commit"], FS, 0x25+film) in (2,3)
            assert g.call(g.sym['gfx_r64_film_now'])==film
            c.close();c.pump(SETTLE)
            assert not c.roll()
        def check(fine,desc):
            assert c.task[GRAIN]==(0 if fine else 2) and c.task[GRAIN+1]==int(not fine),(desc,c.task[GRAIN],c.task[GRAIN+1])
            assert bool(g.call(g.sym['gfx_r64_row_locked'],9,0x11A))==fine,desc
            for group in (0xF9,0xFA,0xFB,0xFC):
                assert bool(g.call(g.sym['gfx_r64_row_locked'],group,0))==fine,(desc,group)
            assert bool(g.call(g.sym['gfx_r64_row_locked'],9,0x11B))==fine
            assert bool(g.call(g.sym['gfx_r64_row_locked'],0xFD,0))==fine
        change(61)
        check(True,'automatic')
        assert g.call(g.sym['gfx_pro_hook_menu_commit'],GROUP+24,0)
        assert c.row(24)==0 and g.call(g.sym['gfx_pro_native_menus_get_val'],24)==1
        check(True,'fixed fine')
        assert c.photo()
        change(1); check(False,'digital')
        menu(c,(24,1),(48,3))
        change(39);check(True,'colour')
        assert not g.call(g.sym['gfx_r31_filter'],39)
        for key,value in [(RAW,2),(DRIVE,1),(MULTI,1),(0,0x2C)]:
            old=c.own.get(key,0)
            c.choose({key:value});c.pump(SETTLE)
            check(key!=0,(key,value))
            if key in (DRIVE,MULTI):
                assert not c.photo(),(key,'incompatible drive slipped through')
            if key==RAW:
                assert c.photo() and not c.taken[-1][RAW]
            c.choose({key:old});c.pump(SETTLE)
            check(True,(key,old))
        change(1)
        menu(c,(24,0))
        check(False,'back to stored')
        assert owners(c,c.task)
    print("PASS emulsion refresh, original grain restored, digital / RAW override / drive / multiple / movie guards")


def output(open_cam):
    with open_cam() as c:
        g=c.g
        for mode in (3,2,1,0):
            menu(c,(OUTPUT,mode))
            assert c.row(OUTPUT)==mode
            assert g.call(g.sym['gfx_r31_output'])==mode
            assert g.call(g.sym['gfx_r31_applied'])==mode,(mode,c.used())
            assert c.task[SIZE]==(0 if mode>=2 else 1)
            assert c.task[SHAPE]==0 and c.task[RAW]==c.own[RAW]
            assert g.call(mc.ROW,9,0x300+WIDE)==3   # IMAGE SIZE contains the three wides
            assert bool(g.call(mc.ROW,9,0x300+DIAL))==bool(mode)
            if mode: assert all(g.call(mc.ROW,0x435,k)==3 for k in (97,98,99))
            assert bool(g.call(mc.ROW,9,0x64))==bool(mode)
            if mode: assert ('25MP' if mode==2 else '50MP') in c.state(),c.state()
            if mode:
                # Last dial step from the preceding shot, before the settings message.
                g.u32(g.sym['s_next'],8960)
            assert c.photo()
            at=g.call(g.sym['gfx_r64_shot'],JOB)
            if mode:
                assert g.r8(at+13) & 12 == (0 if mode==2 else 12)
                assert not g.call(g.sym['gfx_r64_window'],JOB)
            assert (g.r8(at+13)>>6)==int(mode>=2)
        assert owners(c,c.task)
        c.own[SHAPE]=2; c.renew()
        menu(c,(WIDE,1),(DIAL,2),(OUTPUT,2))
        assert not g.call(g.sym['gfx_r64_wide_used']) and not g.call(g.sym['gfx_r64_frame'])
        assert c.photo() and c.box()=='RESIZE SKIPPED - CHECK SIZE',c.box()
        for item,value in ((DRIVE,1),(MULTI,1),(RAW,1),(0x52C,1),(0x58D,1),(0,0x2C)):
            old=c.own.get(item,0)
            c.choose({item:value})
            c.pump(SETTLE)
            assert not g.call(g.sym['gfx_r31_applied']),(item,c.used())
            assert c.task[SIZE]==c.own[SIZE] and c.task[RAW]==c.own[RAW]
            c.choose({item:old})
            c.pump(SETTLE)
            assert g.call(g.sym['gfx_r31_applied'])==2
        menu(c,(FILM,5),(FORMAT,8),(ROLL,LOAD))
        assert c.task[SHAPE]==2 and c.task[RAW]==0 and not g.call(g.sym['gfx_r31_applied'])
        for _ in range(4): assert c.photo() and of_roll(c.taken[-1])
        c.pump(SETTLE)
        assert not c.roll() and g.call(g.sym['gfx_r31_applied'])==2
        menu(c,(OUTPUT,0))
        assert g.call(g.sym['gfx_r64_wide_used'])==1 and c.task[SHAPE]==2
        menu(c,(WIDE,0))
        assert owners(c,c.task)
    print('PASS M/25MP/50HQ priority, RAW preserved, non-single exclusions, 35mm, mode and 21:9 restoration.',flush=True)



def prime(open_cam, stock):
    with open_cam(cls=Camera) as c:
        g=c.g
        d=Dial(c,stock)
        c.menu(DIAL=2)
        g.put(LENS,b'GF45mmF2.8 R WR\0')
        assert [d.press(),d.press()]==[1,'crop']
        assert c.state()=='EQ 36MM X1.0 102MP',c.state()
        # Ordinary exposure shape and resolution changes, fitted primes,
        # unknown lenses/zooms, two end stops, quantisation and reporting.
        n=0
        for size,shape in ((0,0),(1,3),(2,4),(0,6)):
            c.own[SIZE]=size; c.own[SHAPE]=shape
            c.renew()
            width,height=((11648,8736),(11648,7768),(11648,6552),(8736,8736),(11648,4304),(10928,8736),(10192,8736))[shape]
            for i,floor in enumerate(MINS):
                c.row(DIAL,i+2)
                for focal in (0,20,23,30,45,50,55,63,80,110,120,250,500):
                    g.put(LENS,(f'GF{focal}mmF2.8 R WR' if focal else 'GF32-64mmF4 R').encode()+b'\0')
                    assert c.ask('gfx_r31_focal')==focal
                    area=lambda w: (width*w//FULL)*(height*w//FULL)
                    if focal: widths=[int(FULL*focal*.79/mm/16+.5000000001)*16 for mm in PRIMARY]
                    else: widths=WIDTHS[1:]
                    starts=[w for w in widths if WIDTHS[12+size]<=w<=FULL-116 and area(w)>=floor*1000000]
                    expected=[0]+starts
                    assert c.ask('gfx_r64_frame')==0
                    for way,sequence in ((LARGER,expected[1:]+expected[-1:]),(SMALLER,expected[-2::-1]+[0])):
                        for wanted in sequence:
                            assert d.turn(way)==3
                            got=c.ask('gfx_r64_frame')
                            assert got==wanted,(size,shape,floor,focal,wanted,got)
                            mp=(area(got or FULL)+500000)//1000000
                            line=c.state()
                            # No UI dispatch between turns of this geometry sweep.
                            suffix = ' AE WAIT' if 0 < got <= FULL//2 else ''
                            assert line.endswith(' '+str(mp)+'MP'+suffix),line
                            if focal:
                                eq=int((focal*79*FULL+50*(got or FULL))//(100*(got or FULL)))
                                assert line.startswith('EQ '+str(eq)+'MM X'),(line,eq)
                            else:
                                assert line.startswith('CROP X'),line
                            n+=1
        for malformed in (b'',b'G',b'GF',b'GF50-100mm',b'GF23m',b'GF9mm',b'GF1001mm',b'XF50mm',b'GF12.7mm'):
            g.put(LENS,malformed+b'\0'*8)
            assert c.ask('gfx_r31_focal')==0
        c.own[SIZE]=c.own[SHAPE]=0
        c.menu(DIAL=2)
        g.put(LENS,b'GF45mmF2.8\0')
        c.row(SURROUND,12)
        assert c.photo(JOB) and window(g,JOB)==(16,12,FULL,HIGH)
        assert d.turn(LARGER)==3 and d.turn(LARGER)==3
        w=c.ask('gfx_r64_frame')
        assert c.state().startswith('EQ 50MM X') and 8256<w<8320,(w,c.state())
        assert c.photo(JOB)
        g.put(LENS,b'GF63mmF2.8\0')
        assert not c.ask('gfx_r64_frame') and window(g,JOB)==middle(w)
        assert d.turn(LARGER)==3
        assert c.state().startswith('EQ 58MM X')
        c.own[0x52C]=1; c.renew()
        assert not c.ask('gfx_r64_frame') and d.turn(LARGER)==3 and '35MM' in c.box()
        c.own[0x52C]=0; c.renew()
        assert d.press()==0 and d.press()==1 and d.press()=='crop'
        assert d.turn(SMALLER)==3 and not c.ask('gfx_r64_frame')
        c.menu(DIAL=1)
        assert c.photo(JOB) and window(g,JOB)==middle(8960)
        print('PASS',n,'virtual lens clicks. GF aperture / ISO / framing, MP floors, swaps and legacy crop priority.',flush=True)


def sections(uc,ram,card,slot):
    """Use the same generated menu regions the two images were built from.
    Feed button events via the supplied adapter. SET UP starts on its subpage,
    using the same simulated screen context as replay_touch_menus.
    """
    c=ui.Camera(uc,ram,card,slot)
    g=c.g
    try:
        for pos,data in mc.tables(ram,card): g.put(pos,data)
        g.put(mc.STUB,struct.pack('<2I',0xEE0D0F30,0xE12FFF1E))
        g.call(mc.STUB,1)
        g.u8(mc.OPEN,1)
        def table(t):
            e=g.w32(t+20)
            entries=[]
            for i in range(128):
                val,child=struct.unpack('<2I',g.get(e+i*8,8))
                if val==0x7ffffffe: return entries
                entries.append((val,child))
            raise AssertionError('sentinel not found')
        def root(t):
            c.move(1,93,0,0)
            if t!=mc.IQ:
                g.u8(mc.OPEN,1);g.u8(0x01CBFC98,5)
                g.put(0x01CC6424,struct.pack('<H',0x45e));g.u8(0x02D6A89C,3)
                count=len(table(t))
                g.u32(mc.LIST,t)
                g.put(mc.LIST+8,struct.pack('<5I',0,0,count,0,count)+bytes(count))
                g.put(mc.LIST+0xB78,bytes(48))
            assert g.w32(mc.LIST)==t
        def enter(row,t):
            # Use real navigation events, including all three gate questions
            # and the synchronous RAM store for each highlighted selector.
            for _ in range(96):
                if c.cursor()[1]==row: break
                g.u32(mc.EVENT,mc.DOWN)
                c.menu(4,c.page(),1)
            assert c.cursor()[1]==row,(row,c.cursor())
            g.u32(mc.EVENT,mc.OK)
            c.menu(0x16,c.page(),0x25)
            assert g.w32(mc.LIST)==t,(hex(row),hex(t),hex(g.w32(mc.LIST)))
        def leave(parent,key):
            g.u32(mc.EVENT,mc.BACK if key==0x22 else mc.OK)
            c.menu(0x17,c.page(),key)
            g.call(mc.ROW,9,0x24)
            assert g.w32(mc.LIST)==parent,(hex(parent),hex(g.w32(mc.LIST)))
        alias=g.sym['g_r321_aux']
        expected=[(31,33),(25,26,50,48,24,28,56,57,58,29),(2,55,4,5,8),(41,40,45,44,43,42),(38,35,37,39)]
        used=0
        for j,members in enumerate(expected):
            parent=mc.IQ if j<3 else 0x017DFA9C
            root(parent)
            ordered=table(parent)
            assert not {0x360+k for k in range(5)}.intersection(dict(ordered))
            start=[x for x,_ in ordered].index(0x300+members[0])
            options=ordered[start:start+len(members)]
            assert [x-0x300 for x,_ in options]==list(members)
            for val,leaf in options:
                assert g.w32(leaf+16)==parent and g.w32(leaf+4)&65535==GROUP+val-0x300
                assert table(leaf) and not any(child for _,child in table(leaf))
                if g.call(mc.ROW,9,val): continue
                enter(val,leaf)
                original=c.cursor()
                g.u32(mc.EVENT,mc.DOWN)
                c.menu(4,c.page(),1)
                leave(parent,0x22)
                assert c.cursor()==(9,val),(j,val,c.cursor())
                if val==0x300+ROLL: assert not g.w32(g.sym['g_r64_roll'])
                if val in (0x300+OUTPUT,0x300+PROCESS,0x300+24,0x300+48,0x300+DIAL):
                    enter(val,leaf)
                    assert original==c.cursor(),(val,c.cursor(),original)
                    leave(parent,0x25)
                    assert c.cursor()==(9,val),(j,val,c.cursor())
                used+=1
        buttons=0x017DCDCC
        root(buttons)
        front=dict(table(buttons))[0x300+DIAL]
        assert front!=alias and g.w32(front+16)==buttons
        assert table(front)==table(alias)
        for row in (DIAL,53,47):
            child=dict(table(buttons))[0x300+row]
            enter(0x300+row,child)
            leave(buttons,0x22)
        assert used>=24,used
        print('PASS five direct blocks,',used,'accessible settings, no nested popups, both front-dial paths and BACK.',flush=True)
    finally: g.ok(uc.uc_close(g.uc))


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('card',type=Path)
    ap.add_argument('--stock-ram',type=Path,required=True)
    ap.add_argument('--lib',required=True)
    ap.add_argument('--slot',default='ab')
    ap.add_argument('--part',default='book,interrupted,output,ordinary_grain,prime,sections')
    a=ap.parse_args()
    ram=a.stock_ram.read_bytes()
    with tempfile.TemporaryDirectory() as t:
        uc=library(a.lib,t)
        uc.uc_close.argtypes=[C.c_void_p]
        for slot in a.slot:
            print('slot',slot,flush=True)
            @contextmanager
            def open_cam(files=(), cls=Stock):
                c=cls(uc,ram,a.card,slot,files)
                try:
                    c.start(); c.pump(SETTLE)
                    yield c
                finally: c.g.ok(c.release_guest())
            for part in a.part.split(','):
                if part in ('book','interrupted','output','ordinary_grain'): globals()[part](open_cam)
                elif part=='prime': prime(open_cam,Guest(uc,ram,bytes(0x72000),None))
                elif part=='sections': sections(uc,ram,a.card,slot)
                else: raise ValueError(part)


if __name__=='__main__': main()

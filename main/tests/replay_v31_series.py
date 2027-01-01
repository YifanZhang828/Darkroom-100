"""Chained in-memory rolls, without resetting the camera between changes.
The previous roll's real journal bytes and the user's settings are carried
forward. Covers every supported length, format, stock and development.
SPDX-License-Identifier: GPL-2.0-only
"""
import argparse
import ctypes as C
from pathlib import Path
import random
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tests.replay_v31 import (Stock,library,SETTLE,A,B,FILM,FORMAT,PROCESS,DATE,ROLL,PLAY,UP,
                              ask,menu,normal,CONFIRM,LOAD,JOB,GROUP,FILMS,FORMS,GRAIN,
                              of_roll,owners,limit,last,mc)
from tests.replay_v30 import options, EXIT
from tests.film31 import BW

BASE=(1,1,1,1,4,4,3,1,4,4,1,1,1,3,1,4,3,3,1,3,1,1,1,1,1,3,1,1,3,4,1,3,4,1,1,1,3,4,1,3,3,4,1)


def matrix():
    cases=[]
    for s,(ident,sold) in enumerate(FILMS):
        for fmt,(_,length,kind,_) in enumerate(FORMS):
            if not sold & kind:
                continue
            for process in range(4):
                cases.append((s,ident,fmt,length,process))
    assert len(cases)==1232 and sum(i[3] for i in cases)==17212
    return cases


def run(c,slot,limit_cases):
    cases=matrix()
    random.Random(31100+(slot=='b')).shuffle(cases)
    saved=refused=regular=stopped=loaded=tip=extra=0
    zones=set()
    versions=set()
    for index,(s,ident,fmt,length,p) in enumerate(cases[:limit_cases]):
        size,_,_,shape=FORMS[fmt]
        base=BASE[s]-1
        grain=(base,0,min(3,base+1),3)[p]
        color=(index*5+int(slot=='b'))%6
        bw=color if ident in BW else 0
        fine=((index//3)+int(slot=='b'))%2
        want=(0 if fine else 1+(grain>>1),grain&1 if size==1 else int(p==3))
        # Every fourth combination: exit, load again and refuse a final save.
        retry=index%4==0
        for early in ([True,False] if retry else [False]):
            z=(index*11+int(early)*13+int(slot=='b')*7)%28
            zones.add(z)
            count=(index//4)%length if early else length
            if early: extra+=count
            print(slot,'load',loaded+1,ident,fmt,p,z,length,'ending at',count,flush=True)
            options(c,LOAD)
            prev=(c.files.get(A),c.files.get(B))
            menu(c,(FILM,s),(FORMAT,fmt),(DATE,z),(PROCESS,p),(48,color),(24,fine))
            assert not c.roll() and not c.row(ROLL) and prev==(c.files.get(A),c.files.get(B))
            assert [c.g.call(mc.ASK,GROUP+x) for x in (FILM,FORMAT,DATE,PROCESS)]==[s,fmt,z,p]
            menu(c,(ROLL,LOAD))
            loaded+=1
            options(c,EXIT)
            schema=7 if p or fmt>=7 or ident>32 or bw or fine else 6 if z>1 else 4
            book=last(c,schema,ident,p,fmt,z,0,bw,fine)
            assert [c.g.call(mc.ASK,GROUP+x) for x in (48,24)]==[bw,fine]
            for row,val in ((48,(bw+1)%6),(24,1-fine)):
                assert c.g.call(mc.ROW,9,0x300+row)
                assert c.g.call(c.g.sym['gfx_pro_hook_menu_commit'],GROUP+row,val)
            assert [c.g.call(mc.ASK,GROUP+x) for x in (48,24)]==[bw,fine]
            assert c.box()=='ROLL LOADED' and c.files[A]==c.files[B]
            assert book[2]>tip and book[3]==loaded and book[11]&255==BASE[s]
            tip=book[2]
            assert of_roll(c.task,shape,fine)
            for i in range(count):
                assert c.roll()&63==ident and c.roll()>>24==length and c.frames()==i
                assert c.roll()>>22&3==p and not c.key(PLAY) and not c.key(PLAY,UP)
                if retry and not early and i+1==count:
                    previous=(c.files[A],c.files[B])
                    assert c.photo(ok=0) and c.frames()==i
                    assert previous==(c.files[A],c.files[B])
                    assert not c.key(PLAY) and not c.key(PLAY,UP)
                    refused+=1
                assert c.photo()
                saved+=1
                shot=c.taken[-1]
                assert of_roll(shot,shape,fine) and (shot[GRAIN],shot[GRAIN+1])==want
                note=c.g.call(c.g.sym['gfx_r64_shot'],JOB)
                assert note and c.g.r8(note+15)==z and c.g.r8(note+10)==ident
                assert c.g.r8(note+13)>>4&3==p
                assert c.g.r8(note+11)==(bool(z) | ((ident in (12,46,47))<<1) | fine<<2 | bw<<3)
                assert c.g.call(c.g.sym['gfx_r64_ev'],JOB)==limit(ident,p)
                cur=last(c,schema,ident,p,fmt,z,i+1,bw,fine)
                assert cur[2]>tip and cur[3:7]==book[3:7] and cur[11:19]==book[11:19]
                tip=cur[2]
            if early:
                stopped+=1
                ask(c)
                menu(c,(ROLL,CONFIRM))
                assert c.box()=='ROLL ENDED - PHOTOS KEPT'
                schema=8 if schema==7 else 5
            else:
                assert c.box()=='ROLL COMPLETE - PRESS PLAY'
            assert not c.roll() and not c.row(ROLL) and c.files[A]==c.files[B] and owners(c,c.task)
            assert c.key(PLAY)==PLAY and c.key(PLAY,UP)==PLAY
            end=last(c,schema,ident,p,fmt,z,count,bw,fine)
            assert end[2]>=tip and end[3]==loaded and end[11:19]==book[11:19]
            tip=end[2]
            versions.add(schema)
            normal(c,(ident,1+(5*loaded)%61,1+(5*loaded+1)%61))
            assert last(c,schema,ident,p,fmt,z,count,bw,fine)==end and owners(c,c.taken[-1])
            assert not of_roll(c.taken[-1])
            regular+=1
    print('results',slot,'saved',saved,'extra',extra,'exits',stopped,'refused',refused,
          'loaded',loaded,'regular',regular,'versions',sorted(versions),flush=True)
    if limit_cases is None:
        assert versions=={4,5,6,7,8} and zones==set(range(28))
        assert (saved-extra,stopped,refused,loaded,regular)==(17212,308,308,1540,1540)
        print('PASS continuous',slot,'1232 complete, 308 deliberate exits, 308 retries, 1540 ordinary photos, 28 date settings, 5 versions')


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('card',type=Path)
    ap.add_argument('--stock-ram',type=Path,required=True)
    ap.add_argument('--lib',required=True)
    ap.add_argument('--slot',choices=['a','b','ab'],default='ab')
    ap.add_argument('--quick',action='store_true',help='only four complete plus one early exit per slot')
    a=ap.parse_args()
    if not __debug__: raise SystemExit('Enable assertions')
    ram=a.stock_ram.read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        uc=library(a.lib,tmp)
        uc.uc_close.argtypes=[C.c_void_p]
        for slot in a.slot:
            c=Stock(uc,ram,a.card,slot,())
            try:
                c.start()
                c.pump(SETTLE)
                run(c,slot,4 if a.quick else None)
            finally: c.g.ok(c.release_guest())


if __name__=='__main__': main()

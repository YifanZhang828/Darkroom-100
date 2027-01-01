# SPDX-License-Identifier: GPL-2.0-only
"""V3.30 additional regression. Walk native parent lists including all non-extension rows.

Run with Python 3.12 (assertions enabled). --source contains the main/ directory.
The card argument is a retained build tree, not the SD root.
Example from that source directory:
  python3 -B main/tests/page_walk.py build/rebuilt --source . --stock-ram RAM --lib LIB
The screen, key source, setup initialization and scheduler are simulated.
"""
import argparse
import ctypes as C
from hashlib import sha256
from pathlib import Path
import sys
import tempfile

def main():
    if not __debug__:
        raise SystemExit('Please enable assertions')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('card',type=Path)
    parser.add_argument('--source',type=Path,default=Path(__file__).resolve().parents[2],help="root containing main/ (defaults to this source tree)")
    parser.add_argument('--stock-ram',type=Path,required=True)
    parser.add_argument('--lib',required=True)
    parser.add_argument('--slot',choices=('a','b','ab'),default='ab')
    args=parser.parse_args()
    sys.path.insert(0,str((args.source/'main').resolve()))
    from tests.replay_v32_navigation import (mc,Keys,IQ,SCREEN,BUTTONS,USER,ENTRY,
        STAGED_ROLL,ROW,PHOTO_ROWS,entries,camera,library,ROWS,DATE_ROWS,BUTTON_ROWS,
        DIAL,STATE_SIZE,VALUE_BYTES,ANCHORS)
    # F2 (47) already existed under its previous name. Q adds one page row.
    # Row 33 has two routes and only one stored value. About is independent.
    panels=((IQ,'iq',42,17),(SCREEN,'screen',37,10),(BUTTONS,'dial',21,3),(USER,'user',13,1))
    assert DATE_ROWS==(56,57,58) and BUTTON_ROWS==(33,53,47) and DIAL==33
    assert STATE_SIZE==88 and VALUE_BYTES==68
    assert sum(map(len,ROWS))==27 and len(PHOTO_ROWS)==29
    expected={IQ:{ROW+i for group in ROWS[:3] for i in group},
              SCREEN:{ROW+i for group in ROWS[3:] for i in group},
              BUTTONS:{ROW+i for i in BUTTON_ROWS}, USER:{ENTRY+5}}
    addon=PHOTO_ROWS | {ENTRY+5}
    def one(c,mode,panel):
        parent,title,n,own=panel
        c.again()
        g=c.g
        if mode=='locked':g.u32(g.sym['g_r64_roll'],STAGED_ROLL)
        if mode=='fixed':c.value(31,2)
        k=Keys(c)
        k.root(parent)
        sequence=list(entries(g,parent))
        assert len(sequence)==n and len(set(sequence)&addon)==own,(title,len(sequence),len(set(sequence)&addon))
        assert set(sequence)&addon==expected[parent],('extensions',title)
        assert ROW+30 not in sequence and set(sequence).isdisjoint(range(ENTRY,ENTRY+5))
        def follows(anchor,ids):
            j=sequence.index(anchor)+1
            assert sequence[j:j+len(ids)]==[ROW+i for i in ids],('placement',title,ids)
        if parent in (IQ,SCREEN):
            for i,ids in enumerate(ROWS):
                if parent==(IQ if i<3 else SCREEN):
                    follows(ANCHORS[i],ids)
        elif parent==BUTTONS:
            follows(0x1f6,(53,47))
            follows(0x156,(33,))
        else:
            assert sequence[-1]==ENTRY+5
        flags=g.get(mc.LIST+32,n)
        assert set(flags)<={0,1,2,3}
        if parent in (IQ,BUTTONS):
            assert flags[sequence.index(ROW+DIAL)]==int(mode!='normal'),('dial gate',mode,title)
        if parent==IQ:
            assert [flags[sequence.index(ROW+i)] for i in DATE_ROWS]==[int(mode=='locked')]*3
        if parent==BUTTONS:
            assert [flags[sequence.index(ROW+i)] for i in (53,47)]==[0,0],('button states',mode)
        # The native controller may highlight a grey row (1), while state 2
        # is not focusable. State 3 is absent. Highlighting is not accepting.
        focus=[i for i,v in enumerate(flags) if v in (0,1)]
        visible=[i for i,v in enumerate(flags) if v!=3]
        assert len(focus)>1 and all(flags[i]<=1 for i in range(n) if sequence[i] in addon)
        assert g.w32(mc.LIST+8)==focus[0]
        def settings():
            return (c.store(),g.get(g.sym['g_pro_menu_state'],STATE_SIZE),g.w32(g.sym['g_r64_roll']))
        saved=settings()
        windows=set()
        visited=set()
        def inspect(want):
            assert k.current()==parent
            raw,pos,count,first,size=[g.w32(mc.LIST+8+4*i) for i in range(5)]
            assert g.get(mc.LIST+32,n)==flags
            assert raw==want and size==n and visible[pos]==raw and count==len(visible)
            assert first<=pos<min(first+8,count),(title,first,pos)
            windows.add(first)
            assert c.cursor()==(9,sequence[want])
            if sequence[want] in addon:
                assert g.call(mc.ROW,9,sequence[want])==flags[want]
                visited.add(sequence[want])
            # Include extended date fields at offsets 64..66 relative to values.
            assert settings()==saved,('transient write',mode,title,want)
        inspect(focus[0])
        steps=0
        for side,indices in ((1,focus[1:]),(-1,focus[-2::-1])):
            for goal in indices:
                result=k.step(side)
                inspect(goal)
                assert not result or (result==[c.cursor()] and c.cursor()[1]<ROW)
                steps+=1
        assert visited==expected[parent],('unreached extensions',mode,title)
        assert settings()==saved,('changed while browsing',mode,title)
        assert steps==2*(len(focus)-1) and len(windows)>=2
        print('PASS',mode,title,'rows',n,'extensions',len(visited),'focus',len(focus),'grey',flags.count(1),
              'windows',len(windows),'steps',steps,flush=True)
        return steps
    print('ffboot.bin sha256:',sha256((args.card/'ffboot.bin').read_bytes()).hexdigest())
    ram=args.stock_ram.read_bytes()
    data=mc.shipped_tables(args.card)
    with tempfile.TemporaryDirectory() as tmp:
        lib=library(args.lib,tmp)
        lib.uc_close.argtypes=[C.c_void_p]
        print('V3.30: 27 IQ/screen settings, Q 53, F2 47, dial 33 alias and About. Simulated navigation only.')
        for slot in args.slot:
            print('slot',slot,flush=True)
            with camera(lib,ram,args.card,slot,data) as c:
                total=0
                for mode in ('normal','fixed','locked'):
                    for p in panels:
                        total+=one(c,mode,p)
                print('PASS',slot,'12 parent list round trips',total,'steps, no setting changed',flush=True)
if __name__=='__main__':main()

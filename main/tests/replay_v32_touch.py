# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the photo-specific touchscreen layer on packed menu tables.
Run with GFX_STOCK_RAM, GFX_UNICORN_LIB and a --keep-build card directory.
Complements replay_touch_menus (stock tables) and replay_v32_navigation
(key handling and saved values). Uses simulated contact coordinates.
"""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import replay_touch_menus as tm
from tests import replay_menu_cancel as mc
from tests.replay_v32_navigation import ROWS,ROW,IQ,SCREEN,BUTTONS,USER,ENTRY,GROUP,DATE_CHOICES,BUTTON_NAMES,BY_ROLL


def rows(e,t):
    entries=e.r32(t+20)
    result={}
    for i in range(180):
        val,p=e.r32(entries+8*i,2)
        if val==0x7ffffffe:
            assert result and not p
            return result
        assert val not in result
        result[val]=p
    raise AssertionError(hex(t))


def replay(card,slot,regions):
    c=tm.Cam(card,slot)
    e=c.e
    try:
        for address,data in regions: e.w(address,data)
        # The generic touch fixture restores the original IMAGE SIZE and
        # IQ heads. Install their actual shipped pointers for this replay.
        for patch in json.loads((card/'manifest.json').read_text())['words']:
            a=int(patch['address'],16)
            if any(t<=a<t+32 for t in (tm.POPUP,IQ,SCREEN,BUTTONS,USER)):
                e.w32(a,int(patch['new'],16))
        for t in (tm.POPUP,IQ,SCREEN,BUTTONS,USER): c.lines[t]=e.r(t,32)
        aux=c.sym['g_r321_aux']
        e.w(tm.EN,b'\1')
        c.option(1)
        e.w32(tm.TICK,1000)
        verified=grey=cancel=slide=0
        def install(t):
            # The original general-purpose touch replay deliberately restores
            # original stock tables. Keep these exact packed additions instead.
            while 0x860000<=t<0x880000:
                c.lines[t]=e.r(t,32)
                t=e.r32(t+16)
        def popup(t,setup,start=0,state=None):
            install(t)
            c.tick(50)
            c.menu(t,0x45e if setup else 0x400,ui=5 if setup else 3,row=start,state=state)
            assert c.values, ("popup not recognized by adapter",hex(t))
            c.stored=c.row()
        def y(index,n):
            return 56+77*(index+max(0,8-n)//2)+38
        def test(t,setup,state):
            nonlocal verified,grey,cancel,slide
            visible=[i for i,s in enumerate(state) if s!=3]
            enabled=[i for i in visible if not state[i]]
            assert enabled
            for event in (tm.TAP,tm.UNTOUCH,tm.TWICE):
                for j,dest in enumerate(visible[:8]):
                    popup(t,setup,enabled[0],state)
                    key=c.tap(790,y(j,len(visible)),event)
                    if state[dest]:
                        assert (key,c.row(),c.after)==(0,enabled[0],[]),('locked',hex(t),dest)
                        grey+=1
                    else:
                        assert (key,c.row())==(1,dest), ('tap',hex(t),event,dest,key,c.row(),c.after)
                        assert c.after==([1] if dest!=enabled[0] else [])
                        verified+=1
                    assert c.follow()==[],('extra key',hex(t),event,dest)
                popup(t,setup,enabled[0],state)
                assert c.tap(185,320,event)==9 and c.row()==enabled[0]
                assert c.follow()==[]
                cancel+=1
            if len(enabled)>1 and enabled[:2]==[0,1]:
                popup(t,setup,0,state)
                finger,_=c.down(x=790,y=470)
                assert c.send(tm.DRAG,finger,790,391,790,470)==0 and c.row()==1,('drag',hex(t),c.row())
                c.fingers(0)
                assert c.send(tm.UNTOUCH,finger,790,391)==0
                assert not c.after and not c.follow(),('drag must not accept',hex(t))
                slide+=1
        # Tap each real parent line both from another row on the same
        # page and while already highlighted. A first tap moves the cursor,
        # a second tap yields exactly one OK. Never seed the child pointer
        # to simulate a successful parent tap.
        direct=locked=0
        def open_row(parent,entry,disabled=False):
            nonlocal direct,locked
            top=rows(e,parent)
            dest=list(top).index(entry)
            n=len(top)
            setup=parent!=IQ
            start=dest-1 if dest%8 else dest+1
            assert start<n
            c.tick(50)
            state=[0]*n
            if disabled: state[dest]=1
            c.menu(parent,0x45e if setup else 0x400,ui=5 if setup else 3,row=start,state=state)
            assert not c.values
            y=96+77*(dest%8)+38
            k=c.tap(500,y)
            assert k==0 and c.row()==(start if disabled else dest), ('first tap',hex(parent),hex(entry),start,dest,c.row(),k)
            if disabled:
                assert not c.cmds and not c.follow()
                locked+=1
                return
            assert c.tap(500,y)==1 and c.row()==dest and not c.follow(), ('open',hex(entry),c.row(),c.after)
            leaf=top[entry]
            assert e.r32(leaf+16)==parent and not any(rows(e,leaf).values())
            direct+=1
            return leaf

        paths=[]
        for j,ids in enumerate(ROWS):
            parent=IQ if j<3 else SCREEN
            assert set(range(ENTRY,ENTRY+5)).isdisjoint(rows(e,parent))
            for ident in ids:
                entry=ROW+ident
                leaf=open_row(parent,entry)
                assert e.r32(leaf+4)&65535==GROUP+ident
                paths.append(leaf)
                choices=rows(e,leaf)
                # Simulate visibility of hidden notices, active roll and invalid files.
                assert 0x7a not in choices
                status=[3 if v>=BY_ROLL else 0 for v in choices]
                if entry==0x31D: status=[0,0,3,3]
                test(leaf,parent!=IQ,status)
                if parent==IQ and ident!=29:open_row(parent,entry,True)
        alias=open_row(BUTTONS,ROW+33)
        assert rows(e,alias)==rows(e,aux) and alias!=aux
        test(alias,True,[3 if v>=BY_ROLL else 0 for v in rows(e,alias)])
        open_row(BUTTONS,ROW+33,True)
        for ident in BUTTON_NAMES:
            leaf=open_row(BUTTONS,ROW+ident)
            assert e.r32(leaf+4)&65535==GROUP+ident
            assert list(rows(e,leaf))==list(range(2 if ident==53 else 6))
            test(leaf,True,[0]*len(rows(e,leaf)))
            open_row(BUTTONS,ROW+ident,True)
        info=open_row(USER,ENTRY+5)
        assert info==aux+32
        test(info,True,[1,1,1,0])
        test(rows(e,IQ)[ROW+29],False,[0,3,0,3])
        assert direct==31 and locked==19
        # Visit date choices below the first eight rows too. Each entry must
        # return exactly one OK, even on the last partially scrolled window.
        below=0
        for ident,options in DATE_CHOICES.items():
            leaf=rows(e,IQ)[ROW+ident]
            assert list(rows(e,leaf))==list(range(len(options)))
            for dest in range(8,len(options)):
                start=min(dest+1,len(options)-1)
                for event in (tm.TAP,tm.UNTOUCH,tm.TWICE):
                    popup(leaf,False,start)
                    assert c.tap(790,y(dest-(start-7),len(options)),event)==1 and c.row()==dest
                    assert c.after==([1] if dest!=start else []) and not c.follow()
                    verified+=1
                    below+=1
        assert below==72
        recipes=rows(e,IQ)[ROW+5]
        test(recipes,False,[0,1,3,0]+[3]*(len(rows(e,recipes))-4))
        # Test each 21:9 position on a scrolling window and its reverse.
        t=tm.POPUP
        q=list(rows(e,t))
        assert len(q)==24
        for wide in (97,98,99):
            i=q.index(wide)
            for start,dest in ((i,i-1),(i+1,i)):
                popup(t,False,start)
                local=dest-max(0,start-7)
                assert c.tap(790,y(local,24))==1 and c.row()==dest
                assert c.after==[1] and not c.follow()
                verified+=1
        # A finger landing in one group must not commit in a replacement.
        fmt,fields,dst=(rows(e,IQ)[ROW+i] for i in DATE_CHOICES)
        for before,after in ((paths[0],paths[1]),(paths[1],recipes),(recipes,paths[0]),
                             (fmt,fields),(fields,dst),(dst,rows(e,IQ)[ROW+29])):
            popup(before,False)
            f,_=c.down(x=790,y=372)
            popup(after,False)
            c.fingers(0)
            assert not c.send(tm.TAP,f,790,372) and not c.after and not c.follow()
        print('PASS',slot,direct,'main row tap pairs,',locked,'unavailable rows, 27 values lists, dial alias, F2, Q, about and 21:9;',verified,'taps,',cancel,'outside BACK,',
              grey,'disabled,',slide,'drags without OK; 6 gesture handoffs',flush=True)
    finally: e.close()


if __name__=='__main__':
    if not __debug__: raise SystemExit('Enable assertions')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('card',type=Path)
    parser.add_argument('--slot',choices=('a','b','ab'),default='ab')
    args=parser.parse_args()
    regions=mc.tables(tm.arm_guest.IMG,args.card)
    for slot in args.slot: replay(args.card,slot,regions)

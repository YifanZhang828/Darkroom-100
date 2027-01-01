# SPDX-License-Identifier: GPL-2.0-only
"""Reach every photo choice offered before loading a roll by ordinary list navigation.
Two active-roll commands are checked in replay_v30.py. Run from a --keep-build directory.
"""
import argparse
import ctypes as C
from pathlib import Path
import sys
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tests.replay_v32_navigation import mc, Keys, IQ, SCREEN, BUTTONS, ROLL, ROWS, GROUP, ROW, BUTTON_ROWS, VALUE_BYTES, DATE_CHOICES, BY_ROLL
from tests.replay_v32_navigation import entries, camera, library
from tests.film31 import FILMS
from tests.card_files import mount, MODE, NEXT_MODE, SCREEN as LCD, CLIPS


def walk(c):
    g=c.g
    files=mount(g)
    c.first=c.memory()
    files[r'A:\LUTS\USER.CUB']=mc.cube(16,(2,1,0))
    files[r'A:\RECIPES\RECIPE.TXT']=b'WARMTH=10\n'
    # An unexposed roll stock offered in all three pack sizes.
    both=next(idx for idx,(_,mask) in enumerate(FILMS) if mask==7)
    reached=set()
    steps=0
    cases=[(IQ if i<3 else SCREEN,n) for i,ids in enumerate(ROWS) for n in ids]
    cases.extend((BUTTONS,ident) for ident in BUTTON_ROWS)
    for page,ident in cases:
        c.again()
        k=Keys(c)
        if ident==26: c.value(25,both)
        k.root(page)
        g.u8(MODE,5)
        g.u8(NEXT_MODE,0)
        g.put(LCD,bytes(2))
        g.u32(CLIPS,0)
        k.walk(ROW+ident)
        leaf=entries(g,page)[ROW+ident][0]
        group=GROUP+ident
        k.select(leaf)
        initial=c.cursor()
        values=[v for v in entries(g,leaf) if g.call(mc.ROW,group,v)==0]
        assert 0x7a not in entries(g,leaf), (ident,"obsolete ROLL ON reason")
        expected=[v for v in entries(g,leaf) if v<BY_ROLL and not(ident==ROLL and v>=2)]
        assert values==expected,('available',ident,values,expected)
        assert len(values)>1 and initial[0]==group and initial[1] in values
        if ident in DATE_CHOICES:
            assert values==list(range(len(DATE_CHOICES[ident]))) and initial==(group,0)
        if ident in (47,53):
            assert values==list(range(6 if ident==47 else 2)) and initial==(group,0)
        start=values.index(initial[1])
        saved=g.get(g.sym['g_pro_menu_state']+20,VALUE_BYTES)
        for direction in (1,-1):
            for offset in range(len(values)):
                old=values[(start+direction*offset)%len(values)]
                want=values[(start+direction*(offset+1))%len(values)]
                k.visible(leaf,(group,old))
                requested=k.step(direction)
                assert requested==[(group,want)],(page,ident,direction,offset,requested,want)
                if files.wakes:files.load()
                k.visible(leaf,(group,want))
                reached.add((ident,want,direction))
                steps+=1
            assert c.cursor()==initial
        k.step()
        if files.wakes: files.load()
        k.leave(page)
        k.visible(page,(9,ROW+ident))
        assert saved==g.get(g.sym['g_pro_menu_state']+20,VALUE_BYTES),('BACK',ident)
        assert not g.w32(g.sym['g_r64_roll']) and not files.due()
        k.select(leaf,right=True)
        k.visible(leaf,initial)
        k.leave(page)
        print('PASS',hex(page),ident,len(values),'values in both directions',flush=True)
    # Preserve the 173 distinct choices of the pre-date menu plus the 43
    # date options and the 8 choices on the F2 and Q rows under BUTTON/DIAL.
    assert sum(ident not in (47,53,56,57,58) for ident,_,_ in reached)==346
    assert len(cases)==30 and steps==460 and len(reached)==448
    print('PASS 224 distinct choices before loading, 30 paths, 460 bidirectional steps, BACK, RIGHT and re-entry',flush=True)


def main():
    if not __debug__:raise SystemExit('Enable assertions')
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('card',type=Path)
    p.add_argument('--stock-ram',required=True,type=Path)
    p.add_argument('--lib',required=True)
    p.add_argument('--slot',choices=('a','b','ab'),default='ab')
    a=p.parse_args()
    ram=a.stock_ram.read_bytes()
    data=mc.shipped_tables(a.card)
    with tempfile.TemporaryDirectory() as tmp:
        lib=library(a.lib,tmp)
        lib.uc_close.argtypes=[C.c_void_p]
        for slot in a.slot:
            print('slot',slot,flush=True)
            with camera(lib,ram,a.card,slot,data) as c:walk(c)


if __name__=='__main__':main()

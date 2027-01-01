# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the V3.22 output/dial interaction without reinitializing the menu.
Supply a retained build tree, --source with main/, --stock-ram RAM and --lib LIB.
Input key messages and display state are simulated.
Example from the source root:
  python3 -B main/tests/output_dial.py build/rebuilt --source . --stock-ram RAM --lib LIB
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
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('card',type=Path)
    p.add_argument('--source',type=Path,default=Path(__file__).resolve().parents[2],help="root containing main/ (defaults to this source tree)")
    p.add_argument('--stock-ram',type=Path,required=True)
    p.add_argument('--lib',required=True)
    p.add_argument('--slot',choices=('a','b','ab'),default='ab')
    a=p.parse_args()
    sys.path.insert(0,str((a.source/'main').resolve()))
    from tests.replay_v32_navigation import (mc,Keys,IQ,BUTTONS,DIAL,ROW,GROUP,
        entries,camera,library,BUTTON_ROWS,DATE_ROWS,VALUE_BYTES)
    def exercise(c,zh):
        c.again()
        k,g=Keys(c),c.g
        g.u32(0x8a000c,0x8b3390 if zh else 0)
        g.u32(0x8a001c,0x8b3954 if zh else 0)
        k.root(IQ)
        records=entries(g,IQ)
        assert list(records)[:3]==[0x64,ROW+31,ROW+DIAL]
        k.visible(IQ,(9,0x64))
        assert c.mark(GROUP+31)==0
        assert DIAL==33 and BUTTON_ROWS==(33,53,47) and DATE_ROWS==(56,57,58)
        assert VALUE_BYTES==68
        buttons=entries(g,BUTTONS)
        j=list(buttons).index(0x1f6)+1
        assert list(buttons)[j:j+2]==[ROW+53,ROW+47]
        assert list(buttons)[list(buttons).index(0x156)+1]==ROW+DIAL
        twin,alias=records[ROW+DIAL][0],buttons[ROW+DIAL][0]
        assert twin!=alias and entries(g,twin)==entries(g,alias)
        expected={31:0,DIAL:c.mark(GROUP+DIAL)}
        base=g.sym['g_pro_menu_state']+20
        before=g.get(base,VALUE_BYTES)
        saved=bytearray(before)
        store=c.store()
        seen=set()
        visits=0
        def verify(table):
            j=list(entries(g,table)).index(ROW+DIAL)
            assert k.current()==table
            # Assert both the controller's cached display flag and the current gate.
            cached=g.r8(mc.LIST+32+j)
            live=g.call(mc.ROW,9,ROW+DIAL)
            assert cached==live==int(expected[31]!=0),(table,expected,cached,live)
            assert not g.w32(g.sym['g_r64_roll'])
            assert c.store()==store,('native settings changed',table)
            assert g.get(base,VALUE_BYTES)==saved,('unexpected setting change',table,expected)
            for i,v in expected.items():
                assert c.mark(GROUP+i)==v
                assert g.r8(g.sym['g_pro_menu_state']+20+i)==v
        def visit(i,choice,commit):
            nonlocal visits
            assert i==31 or expected[31]==0
            verify(IQ)
            k.walk(ROW+i)
            k.visible(IQ,(9,ROW+i))
            leaf=records[ROW+i][0]
            k.select(leaf,right=bool(visits%2))
            n=4 if i==31 else 6
            current=expected[i]
            assert k.visible(leaf,(GROUP+i,current),check_states=True)==list(range(n))
            direction=-1 if (visits+zh)%2 else 1
            for _ in range(n):
                if choice==current:break
                current=(current+direction)%n
                assert k.step(direction)==[(GROUP+i,current)]
                k.visible(leaf,(GROUP+i,current))
            assert current==choice
            k.leave(IQ,keep=commit)
            k.visible(IQ,(9,ROW+i))
            if commit:
                expected[i]=choice
                saved[i]=choice
            verify(IQ)
            visits+=1
        verify(IQ)
        first=expected[DIAL]
        for off in range(6):
            dial=(first+1+off)%6
            visit(DIAL,dial,False)
            visit(DIAL,dial,True)
            fixed=1+(off%3)
            visit(31,fixed,False)
            visit(31,fixed,True)
            # Even when a grey row can receive focus, this must not change its value.
            k.walk(ROW+DIAL)
            verify(IQ)
            k.walk(ROW+31)
            visit(31,0,False)
            visit(31,0,True)
            visit(DIAL,dial,False)
            seen.add((dial,fixed))
        assert expected=={31:0,DIAL:first} and len(seen)==6 and visits==42
        # Check that both front dial links still work after 42 successive edits.
        for table in (BUTTONS,IQ):
            k.root(table)
            verify(table)
            k.walk(ROW+DIAL)
            leaf=entries(g,table)[ROW+DIAL][0]
            k.select(leaf,right=True)
            k.visible(leaf,(GROUP+DIAL,first))
            k.leave(table)
            k.visible(table,(9,ROW+DIAL))
            verify(table)
        assert g.get(base,VALUE_BYTES)==before
        print('PASS','zh' if zh else 'en','42 continuous visits, 6 lock/unlock cycles, all dial positions, both links',flush=True)

        # Keep this controller alive. Put non-default values on the three date
        # rows and both shortcut rows, then lock/unlock and re-check both links.
        # Date rows have IDs 56..58, but use three bytes after the old 64 values.
        neighbors=(56,57,58,53,47)
        sizes={56:30,57:10,58:3,53:2,47:6}
        offsets={56:64,57:65,58:66,53:53,47:47}
        def neighbor(i,direction,keep):
            table=IQ if i in DATE_ROWS else BUTTONS
            if k.current()!=table:k.root(table)
            verify(table)
            k.walk(ROW+i)
            k.visible(table,(9,ROW+i))
            leaf=entries(g,table)[ROW+i][0]
            off=offsets[i]
            start=saved[off]
            assert c.mark(GROUP+i)==start
            k.select(leaf,right=bool(keep)^zh)
            assert k.visible(leaf,(GROUP+i,start),check_states=True)==list(range(sizes[i]))
            target=(start+direction)%sizes[i]
            assert k.step(direction)==[(GROUP+i,target)]
            k.visible(leaf,(GROUP+i,target))
            k.leave(table,keep=keep)
            k.visible(table,(9,ROW+i))
            if keep:saved[off]=target
            assert c.mark(GROUP+i)==saved[off],('neighbor',i,direction,keep)
            verify(table)

        direction=1 if zh else -1
        for i in neighbors:
            neighbor(i,direction,False)
            neighbor(i,direction,True)
        assert {i for i,v in enumerate(saved) if v!=before[i]}==set(offsets.values())
        k.root(IQ)
        visit(31,2,True)
        k.root(BUTTONS)
        verify(BUTTONS)
        k.walk(ROW+DIAL)
        verify(BUTTONS)
        k.root(IQ)
        visit(31,0,True)
        k.root(BUTTONS)
        verify(BUTTONS)
        k.walk(ROW+DIAL)
        k.select(alias)
        k.visible(alias,(GROUP+DIAL,first),check_states=True)
        changed=(first+direction)%6
        assert k.step(direction)==[(GROUP+DIAL,changed)]
        k.leave(BUTTONS,keep=True)
        k.visible(BUTTONS,(9,ROW+DIAL))
        expected[DIAL]=saved[DIAL]=changed
        verify(BUTTONS)
        k.root(IQ)
        verify(IQ)
        visit(DIAL,first,True)
        for i in reversed(neighbors):
            neighbor(i,-direction,True)
        assert visits==45 and expected=={31:0,DIAL:first}
        assert g.get(base,VALUE_BYTES)==before and c.store()==store
        print('PASS','zh' if zh else 'en','15 adjacent edits (Q, F2, 3 dates), another lock cycle, shared dial write, 68 value bytes and native settings restored',flush=True)
    print('ffboot.bin sha256:',sha256((a.card/'ffboot.bin').read_bytes()).hexdigest())
    ram=a.stock_ram.read_bytes()
    data=mc.shipped_tables(a.card)
    with tempfile.TemporaryDirectory() as tmp:
        lib=library(a.lib,tmp)
        lib.uc_close.argtypes=[C.c_void_p]
        for slot in a.slot:
            print('slot',slot,flush=True)
            with camera(lib,ram,a.card,slot,data) as c:
                for zh in (False,True):
                    exercise(c,zh)
if __name__=='__main__':main()

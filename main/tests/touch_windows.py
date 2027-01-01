# SPDX-License-Identifier: GPL-2.0-only
"""V3.22 touch supplement. Test every position in every full eight-row window
of the six long photography lists, from both top and bottom focus positions.
Uses the same environment as replay_v32_touch.py. The menu and touch coordinates
are fixtures, not LCD captures. Supply a retained build tree and --source root.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

def main():
    if not __debug__:raise SystemExit('Please enable assertions')
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('card',type=Path)
    p.add_argument('--source',type=Path,required=True)
    p.add_argument('--slot',choices=('a','b','ab'),default='ab')
    a=p.parse_args()
    sys.path[:0]=[str((a.source/'main').resolve()),str((a.source/'main/tests').resolve())]
    from tests.replay_v32_touch import tm,mc,rows,IQ,ROW
    print('ffboot.bin sha256:',sha256((a.card/'ffboot.bin').read_bytes()).hexdigest())
    regions=mc.tables(tm.arm_guest.IMG,a.card)
    def run(slot):
        c=tm.Cam(a.card,slot)
        e=c.e
        try:
            for address,data in regions:e.w(address,data)
            for patch in json.loads((a.card/'manifest.json').read_text())['words']:
                x=int(patch['address'],16)
                if any(t<=x<t+32 for t in (tm.POPUP,IQ)):
                    e.w32(x,int(patch['new'],16))
            e.w(tm.EN,b'\1')
            c.option(1)
            e.w32(tm.TICK,1000)
            tables=rows(e,IQ)
            assert tables[0x64]==tm.POPUP
            c.lines[IQ]=e.r(IQ,32)
            total=0
            widths=[]
            for item,n in ((0x64,24),(ROW+25,43),(ROW+26,9),(ROW+28,28),(ROW+56,30),(ROW+57,10)):
                t=tables[item]
                widths.append(n)
                c.lines[t]=e.r(t,32)
                choices=rows(e,t)
                assert not any(choices.values())
                # A stock which allows all 135 and 120 sizes. Hide status-only rows.
                states=[3 if v>=122 else 0 for v in choices]
                live=[i for i,v in enumerate(states) if not v]
                assert len(live)==n,(item,n,live)
                if item in (ROW+56,ROW+57):
                    assert list(choices)==list(range(n))
                selected=set()
                for top in range(n-7):
                    for start in (top,top+7):
                        for pos in range(8):
                            dest=live[top+pos]
                            c.tick(50)
                            c.menu(t,0x400,ui=3,row=live[start],state=states)
                            assert c.values and c.row()==live[start]
                            e.w32(tm.CTX+20,top)
                            key=c.tap(790,56+77*pos+38)
                            assert (key,c.row())==(1,dest),(slot,item,top,start,pos,dest,c.row(),key,c.after)
                            assert c.after==([] if dest==live[start] else [1])
                            assert not c.follow(),(slot,item,top,start,pos)
                            selected.add(dest)
                            total+=1
                assert selected==set(live)
                print('PASS',slot,hex(item),n,'values',n-7,'scroll positions',16*(n-7),'taps',flush=True)
            assert total==1632 and sum(widths)==144 and sum(k-7 for k in widths)==102
            print('PASS',slot,'144 choices, 102 windows, 1632 taps, no extra acceptance events',flush=True)
        finally:e.close()
    for slot in a.slot:run(slot)
if __name__=='__main__':main()

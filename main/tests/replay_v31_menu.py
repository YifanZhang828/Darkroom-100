"""Walk the nine V3.23 photography lists as actually assembled in the archive.
SPDX-License-Identifier: GPL-2.0-only
Run from the project root with a build directory and test fixture paths.
"""
from pathlib import Path
import sys,ctypes as C,tempfile,struct,json
src=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(src/'main'))
from tests import replay_menu_cancel as mc
from tests.replay_roll import FORMATS
from tests.film31 import FILMS
from tests.roll_guest import ROLL,FILM,DATE,FORMAT,WIDE,DIAL
import argparse
ap=argparse.ArgumentParser(description=__doc__)
ap.add_argument('card',type=Path)
ap.add_argument('--stock-ram',type=Path,required=True)
ap.add_argument('--cfgdata',type=Path,required=True)
ap.add_argument('--lib',required=True)
ap.add_argument('--slot',default='ab',choices=('a','b','ab'))
a=ap.parse_args()
if not __debug__: raise SystemExit('Enable assertions')
card=a.card
ram=a.stock_ram.read_bytes()
cfg=a.cfgdata.read_bytes()
manifest=json.loads((card/'manifest.json').read_text())
assert 'r64' in manifest['features'] and manifest['profile']=='photos'
rows=mc.open_rows(card)
mc.CLOSED=not rows&{0x20,0x21}
mc.STOCK_ONLY=['MOVIE SIZE']*mc.CLOSED+['MOVIE RATE']*(75 not in rows)
wanted=[FILM,FORMAT,DATE,ROLL,DIAL,31,50,48,24]
assert wanted==[25,26,28,29,33,31,50,48,24]
def inspect(m,i):
    group=mc.FIRST+i
    table=m.own[group]
    kind,found=struct.unpack('<2H',m.g.get(table+2,4))
    assert kind not in (2,3) and found==group,(i,kind,found)
    parent=m.g.w32(table+16) or mc.IQ
    vals=mc.values(m,table,group)
    return group,table,parent,vals
def test(m,slot):
    m.mode(33)
    assert mc.FIRST+WIDE not in m.own, "21:9 has a standalone entry"
    for i in wanted:
        group,table,parent,vals=inspect(m,i)
        print(slot,i,vals,flush=True)
    counts=dict.fromkeys(('lists','steps','BACK','kept','pictures','stock only'),0)
    for i,length in [(FILM,43),(FORMAT,None),(DATE,28),(DIAL,6),(31,4),(50,4),(48,6),(24,2),(ROLL,2)]:
        for idx in (range(43) if i==FORMAT else [None]):
            if idx is not None:
                group,table,parent,vals=inspect(m,FILM)
                m.at(parent,mc.OK);m.ask(group)
                assert m.step(table,group,idx,mc.OK)
                m.at(parent,mc.OK);m.ask(group)
                assert m.ask(group)==idx
            group,table,parent,vals=inspect(m,i)
            expected=([f for f,form in enumerate(FORMATS+[(7,6,4,2),(8,4,4,2)]) if FILMS[idx][1]&form[2]] if idx is not None else list(range(length)))
            assert vals==expected,(i,idx,expected,vals)
            counts['lists']+=1
            for start in vals:
                if i==ROLL and start!=0:continue
                mc.visit(m,'V3.23 '+str(i),table,group,vals,start,'BACK',parent,counts)
                assert not m.g.w32(m.g.sym['g_r64_roll'])
                assert m.g.r8(m.state+20+ROLL)==0
            print('BACK',slot,i,idx,len(vals),counts['BACK'],flush=True)
    assert counts['BACK']==402 and counts['lists']==51 and counts['pictures']==10,counts
    print('PASS selection',slot,counts,'max depth',m.depth,flush=True)
with tempfile.TemporaryDirectory() as tmp:
    lib=mc.library(a.lib,tmp)
    lib.uc_close.argtypes=[C.c_void_p]
    regions=mc.tables(ram,card)
    for slot in a.slot:
        m=mc.Menu(lib,ram,cfg,card,slot,regions)
        try:
            m.built_in,m.dr800,m.rows=bool(manifest['user_cube']),'dr800' in manifest['features'],rows
            test(m,slot)
        finally:m.g.ok(lib.uc_close(m.g.uc))
print('PASS menu walk')

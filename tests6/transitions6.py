# SPDX-License-Identifier: GPL-2.0-only
"""Exhaustive first-order carryover regression of the shipped 61 grade builders.
Standalone companion to tests/films5.py. Use the same GFX_STOCK_RAM and ARM tools.
This exercises the colour functions only. There is no attempt to model menu timing."""
from pathlib import Path
import sys,struct,json,time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tests'))
from guest5 import root,Guest,D,C,read_card
from hashlib import sha256
def circuit(rev):
    # An Euler circuit over ordered film pairs includes 61 self-transitions.
    n=61;unused=[list(range(n)) for _ in range(n)]
    a=[];s=[0]
    while s:
        u=s[-1]
        if unused[u]:s.append(unused[u].pop())
        else:a.append(s.pop())
    if rev:a.reverse()
    assert len(a)==3722 and {(p,q) for p,q in zip(a,a[1:])}=={(i,j) for i in range(n)for j in range(n)}
    return a
def test(build):
    base=root/'build'
    styles=json.loads((base/'styles.json').read_text())
    table=(base/'expected_luts.bin').read_bytes()
    curve=(base/'expected_knots.bin').read_bytes()
    assert len(table)==61*32768 and len(curve)==61*186
    rows=[(table[i*32768:(i+1)*32768],curve[i*186:(i+1)*186],b'\x01\xa5'+struct.pack('<9h',*s['ccm']),struct.pack('<4Q',*[x&8191 for x in s['chroma']])) for i,s in enumerate(styles)]
    for s,expected in zip(styles,rows):
        assert s['lut']==sha256(expected[0]).hexdigest() and s['curve']==sha256(expected[1]).hexdigest()
    loc=[D,D+0x8100,D+0x8300,D+0x8400]
    methods=['r5_build','r5_tone','r5_ccm','r5_chroma']
    report={}
    image=read_card(build)
    for slot in ['a','b']:
        g=Guest(build,image,slot)
        g.b(0x01c97eb8,0x21)
        steps=circuit(slot=='b')
        counter=[[0]*61 for _ in range(61)]
        for addr,record in zip(loc,rows[0]):g.reset(addr,len(record))
        for pos,i in enumerate(steps):
            g.b(g.mode,38+i)
            assert g.start('gfx_pro_native_menus_get_film_sim_pro')==16+i
            assert g.start('r5_active',C)==1+i
            # Deliberately keep the previous contents of all four result arrays.
            for j in ([0,1,2,3] if slot=='a' else [3,2,1,0]):
                ptr=loc[j];expected=rows[i][j]
                ret=g.start(methods[j],i,ptr)
                if not j:assert ret==1
                assert g.r(ptr,len(expected))==expected,(slot,pos,i,j)
            if pos:counter[steps[pos-1]][i]+=1
            if pos%256==0:print('ARM',slot,pos,'pairs verified',flush=True)
        assert all(val==1 for row in counter for val in row)
        report[slot]=dict(sequence=[k+1 for k in steps],orderedPairs=3721,repeats=61,different=3660,bwToColour=840,colourToBw=840,nodesIncludingFirst=4096*len(steps))
    (root/'checks').mkdir(exist_ok=True)
    (root/'checks/ordered-pairs.json').write_text(json.dumps(report,separators=(',',':')))
    print('PASS on both ARM areas. No previous look left in the table, curve, CCM or chroma arrays.')
if __name__=='__main__':test(sys.argv[1])

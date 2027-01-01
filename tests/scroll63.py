# SPDX-License-Identifier: GPL-2.0-only
"""Long runs of GFX100S monitor updates on the compiled ARM image.
This does not emulate an LCD or key scanning. The separate menu test does.
Test both directions, pauses at unequal intervals, masking and a 32-bit rollover.
"""
from monitor63 import (cfg,flags,call,base,tab,expected,state,positive,guard,
                       Guest,root,read_card,pack32)
from collections import Counter
from hashlib import sha256
import time,json,struct,sys,random

def drive(tag,slot,count=4096):
    seed=63213
    rng=random.Random(seed)
    g=Guest(tag,read_card(tag),slot)
    state(g)
    st=g.sym['g_pro_hwlut_stats']
    addresses=Counter()
    seen=Counter()
    switches=Counter()
    stops=Counter()
    seq=[]
    nm=1
    offset=0
    direction=1
    last=0
    t=time.monotonic()
    # Ascend and descend the full list, then reverse early at an irregular time.
    # Every stop re-submits the same look with an alternate stock base, without
    # reinitialising the extension. Do not synthesize an OK or a key event.
    while offset<count:
        step=[7,8,9,8,7,9,6,7,8,10,7,8][len(seq)%12]
        if offset>=1024 and rng.randrange(3)==1: direction=-direction
        for _ in range(min(step,count-offset)):
            if not 1<=nm+direction<=61:direction=-direction
            if offset:nm+=direction
            if offset in [14,255,1023,count-2]:
                # Force a counter wrapping in this *test fixture* only.
                g.w(st+4,pack32(0xffffffff))
            g.b(g.mode,37+nm);g.b(base,rng.randrange(2))
            original=rng.randrange(0x400)
            g.w(cfg+0x74,pack32(original))
            before=g.i(st+4)
            g.start(call,cfg,flags,stop=call+4,limit=8000000)
            cur=struct.unpack('<6I',g.r(st,24))
            assert cur[1]==(before+1)&0xffffffff and cur[3:5]==(15+nm,4),(offset,nm,cur,before)
            assert g.i(cfg+0x74)==(original|0x400)
            assert g.i(tab+0x24)==0x29152e0 and cur[-1] in (0x880000,0x888000)
            ref=expected[32768*(nm-1):32768*nm]
            assert g.r(cur[-1],32768)==ref and g.r(0x29152e0,32768)==ref
            if last:switches[(last,nm)]+=1
            addresses[cur[-1]]+=1;seen[nm]+=1
            last=nm;offset+=1
        if offset!=count:stops[step]+=1
        seq.append(nm)
        if len(seq)%8==0:
            # Synthetic mode conflicts should leave the partial colour-table request off.
            g.b(g.opts+27,1);guard(g);g.b(g.opts+27,0)
        positive(g,nm,len(seq))
        if len(seq)%32==0:
            print(slot,'monitor steps',offset,'stops',len(seq),'elapsed',round(time.monotonic()-t,1),flush=True)
    if count>=1024:
        assert len(seen)==61 and len(switches)==120
        assert len(addresses)==2
    data=dict(slot=slot,steps=offset,extra_refresh=len(seq),guards=len(seq)//8,adjacent=len(switches),
              min_per_item=min(seen.values()),max_per_item=max(seen.values()),stops=stops,positions=seq,
              look_counts=seen,buffer_counts=addresses,sha=sha256((root/'build'/tag/'ffboot.bin').read_bytes()).hexdigest())
    print('PASS',slot,'steps',offset,'repeats',len(seq),'adjacent pairs',len(switches),flush=True)
    (root/'checks').mkdir(exist_ok=True)
    (root/'checks'/(tag+'-scroll-'+slot+str(count)+'.json')).write_text(json.dumps(data,indent=1))
if __name__=='__main__':
    assert len(sys.argv) in [3,4] and sys.argv[2] in ('a','b')
    drive(sys.argv[1],sys.argv[2],int(sys.argv[3])if len(sys.argv)>3 else 4096)


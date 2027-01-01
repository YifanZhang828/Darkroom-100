# SPDX-License-Identifier: GPL-2.0-only
"""Unmodified deployed ARM code, entered through the original 2.13 partial monitor call site.
One Euler circuit covers all ordered pairs of the 61 custom films without resetting the camera."""
from guest5 import *
from hashlib import sha256
cfg=0x02d6cd18
flags=0x02d6e544
call=0x0236b1e4
base=0x0089a780
tab=cfg+0x698
expected=(root/'build/expected_luts.bin').read_bytes()
def state(g):
    # Ordinary stills, 2.13 partial update. All input here is synthetic.
    g.b(0x1c97eb8,0x21)
    g.w(cfg,bytes(0x314))
    g.w(flags,bytes(80))
    g.b(cfg+0x310,1)
    g.b(g.mode,38)
    g.b(g.opts+4,0)
    g.b(g.opts+27,0)
    g.b(base,1)

import itertools,random,collections,time
def circuit():
    edges={x:list(range(1,62)) for x in range(1,62)}
    rng=random.Random(62263)
    for a in edges.values():rng.shuffle(a)
    walk=[1];path=[]
    while walk:
        v=walk[-1]
        if edges[v]:walk.append(edges[v].pop())
        else:path.append(walk.pop())
    path=path[::-1]
    assert len(path)==3722 and set(zip(path,path[1:]))==set(itertools.product(range(1,62),repeat=2))
    return path
def guard(g):
    st=g.sym['g_pro_hwlut_stats']
    before=g.i(st+4)
    g.w(cfg+0x74,pack32(0x101))
    g.start(call,cfg,flags,stop=call+4,limit=8000000)
    assert g.i(cfg+0x74)==0x101 and g.i(st+4)==before,(hex(g.i(cfg+0x74)),hex(g.i(st+4)),before)
def positive(g,n,j):
    st=g.sym['g_pro_hwlut_stats']
    before=g.i(st+4)
    g.b(g.mode,37+n)
    g.b(base,j&1)
    g.w(cfg+0x74,pack32(0x101))
    for r in range(4,12):g.set(r,0x22620000+r)
    g.start(call,cfg,flags,stop=call+4,limit=8000000)
    for r in range(4,12):assert g.reg(r)==0x22620000+r,(r,'callee-saved')
    cur=struct.unpack('<6I',g.r(st,24))
    assert cur[1]==before+1 and cur[3:5]==(15+n,4),(n,j,cur,before)
    assert g.i(cfg+0x74)==0x501 and g.r(flags+0x17,1)==b'\1',(j,n,hex(g.i(cfg+0x74)))
    assert g.i(tab+0x24)==0x29152e0 and cur[-1] in (0x880000,0x888000)
    ref=expected[32768*(n-1):32768*n]
    assert g.r(cur[-1],32768)==ref and g.r(g.i(tab+0x24),32768)==ref,(j,n,'table content')
    return cur[-1]
def verify(tag,slot,img,quick=False):
    t=time.monotonic()
    g=Guest(tag,img,slot);state(g)
    path=circuit();report={'slot':slot}
    if quick:path=path[:19]
    ptr=collections.Counter()
    for j,n in enumerate(path):
        ptr[positive(g,n,j)]+=1
        if not j%128:print(slot,'monitor',j,n,round(time.monotonic()-t,2),flush=True)
    report.update(transitions=len(path)-1,distinct_pairs=len(set(zip(path,path[1:]))),bytes=32768,buffer_selection=dict(ptr),path=path)
    # Exercise real stock exclusions and preserved flags. Interleave recoveries.
    skip=[(g.mode,0),(cfg+0x142,1),(cfg+0x142,2),(cfg+0x142,0x41),(cfg+0x142,0x42),
          (cfg+0x311,1),(cfg+0x310,0),(base,2),(g.opts+4,1),(g.opts+4,2)]+[(g.opts+27,k)for k in (1,2,3,4)]
    for idx,(a,v) in enumerate(skip):
        state(g);g.b(a,v);guard(g)
        state(g);positive(g,idx+3,idx)
    report['exclusions']=len(skip)
    # Out-of-menu LUT value 3 resolves to OFF in this specific build.
    state(g);g.b(g.opts+4,3)
    assert g.start('gfx_pro_native_menus_get_val',4)==0
    positive(g,20,0)
    # Simulate a newer selection arriving during either native stage. No
    # monitor request should be set for a result from the previous selection.
    for at in [0x021a4560,0x021a4b04,0x021a4b14]:
        state(g);g.b(g.mode,38)
        triggered=[]
        def change(u,addr,size,ctx):
            g.b(g.mode,63)
            triggered.append(addr)
        k=g.u.hook_add(UC_HOOK_CODE,change,begin=at,end=at)
        g.u.ctl_remove_cache(at,at+16)
        g.w(cfg+0x74,pack32(0x101))
        g.start(call,cfg,flags,stop=call+4,limit=8000000)
        g.u.hook_del(k)
        g.u.ctl_remove_cache(at,at+16)
        assert g.i(cfg+0x74)==0x101 and triggered==[at],(hex(at),triggered,hex(g.i(cfg+0x74)))
        positive(g,26,0)
    report['races']=3
    report['sha']=sha256((root/'build'/tag/'ffboot.bin').read_bytes()).hexdigest()
    print(slot,'PASS',report['transitions'],'pairs; exclusions, stage changes, register and mask preservation',round(time.monotonic()-t,1),flush=True)
    return report
if __name__=='__main__':
    tag=sys.argv[1];q='quick' in sys.argv
    img=read_card(tag);r=[verify(tag,slot,img,q)for slot in ('a','b')]
    assert r[0]['path']==r[1]['path'] and r[0]['buffer_selection']==r[1]['buffer_selection']
    (root/'checks').mkdir(exist_ok=True)
    (root/'checks'/(tag+'-'+('mini' if q else 'allpairs')+'.json')).write_text(json.dumps(r,indent=1))

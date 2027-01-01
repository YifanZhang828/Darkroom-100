# SPDX-License-Identifier: GPL-2.0-only
"""Beyond upstream: every R5 added look across C1..6 in both modes
and all four card profiles. Requires simulator CFGDATA from the user."""
from pathlib import Path
import os,sys,tempfile,json
root=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root/'main'),str(root/'main/tests')]
from tests import replay_bank_look as b, replay_lens as l
from tests.isp_guest import Guest,library
tag=sys.argv[1];card=root/'build'/tag
ram=Path(os.environ['GFX_STOCK_RAM']).read_bytes()
cfg=Path(os.getenv('GFX_CFGDATA',root/'linux/share/results/a2cfg.bin')).read_bytes()
assert len(cfg)>=0x7d0000
def lenses(lib,slot):
    g=Guest(lib,ram,cfg,card,slot);stock=Guest(lib,ram,cfg)
    files=l.mount(g);read=g.sym['gfx_pro_native_menus_get_val']
    g.call(read,0)
    def choose(i):
        before=g.call(read,22)
        g.run(0x0215debc,0x7ff00000,(0x7eb,i))
        if i:
            assert g.call(read,22)==before
            files.finish()
        return g.call(read,22)
    for k in range(1,5):
        name=f'LENS{k}.TXT'
        files['A:\\LENSES\\'+name]=(root/'build/LENSES'/name).read_bytes()
        assert choose(k)==k,(slot,k,g.call(read,22))
        assert l.frame(g)[l.ADAPTER]==bytes([1]+[0]*10)
        for f in ({'x944':0},{'x5D68':2,'x5D72':1}):
            assert l.frame(g,**f)==l.frame(stock,**f)
        assert choose(0)==0 and l.frame(g)==l.frame(stock)
    files['A:\\LENSES\\LENS4.TXT']=b'LIGHT=-3\nRED1=2\nBLUE4=-8\n'
    assert choose(4)==4
    assert l.frame(g)[l.ADAPTER]==bytes([1,0,2,0,0,0,0,0,0,248,253])
    assert choose(0)==0
    files['A:\\LENSES\\LENS4.TXT']=b'LIGHT=6\n'
    assert choose(4)==0
    return 4
def banks(lib,slot):
    cases=[]
    for mode,group in ((b.PHOTO,0x451),(b.MOVIE,0x454)):
        for auto in (0,1):
            real,cn=(b.Camera(lib,ram,cfg,card,slot,True)for _ in range(2))
            cn.auto(auto);real.auto(auto)
            for n in range(32 if mode==b.MOVIE else 61):
                look=0x26+n; start=(1,0,3,5)[n%4]; ix=n%6
                real.dial(b.NORMAL_DIAL,mode);cn.dial(ix+5,mode)
                for m in real,cn:m.choose(start,group)
                assert real.used()==cn.used()
                earlier=cn.stored(ix)
                for m in real,cn:m.choose(look,group)
                assert real.look()==cn.look()==look,(mode,auto,n,real.look(),cn.look())
                assert real.used()==cn.used()
                assert cn.stored(ix)==earlier,(mode,n)
                # Movie applies its base on a mode transition. Compare both
                # controls just after selection and after identical reloads.
                real.dial(b.NORMAL_DIAL,mode);cn.dial(ix+5,mode)
                assert real.look()==cn.look()==look and cn.used()==real.used()
                cn.dial(5+(ix+1)%6,mode)
                cn.dial(ix+5,mode)
                assert cn.look()==look and cn.used()==real.used(),(mode,n,cn.look(),cn.used(),real.used())
                assert cn.stored(ix)==earlier
                cases.append([mode,auto,ix+1,look])
            print('PASS',slot,'dial',mode,'auto',auto,n+1,flush=True)
    return cases
if __name__=='__main__':
    report={}
    with tempfile.TemporaryDirectory() as td:
        lib=library(os.environ['GFX_UNICORN_LIB'],td)
        for slot in sys.argv[2] if len(sys.argv)>2 else 'ab':
            r=report[slot]={'lenses':lenses(lib,slot)}
            print('PASS',slot,r,flush=True)
            r['dial']=banks(lib,slot)
    (root/'experiments'/(tag+'-routing.json')).write_text(json.dumps(report))
    print('PASS',tag,'both paths')

# SPDX-License-Identifier: GPL-2.0-only
"""V3.1 still tone stage, not a rendering of the stock image processor."""
from pathlib import Path
import sys
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tests'))
from guest5 import Guest, root, D, C, pack32, read_card, record

VIEW=0x02D6CD18
IN=0x01c97eb8
sys.path.insert(0,str(root/"main"/"tests"))
from film31 import SPEED,DELTA as HEAD,EV,ROLL,BW


def validate(tag,image,slot):
    g=Guest(tag,image,slot)
    plain=np.fromfile(root/'build/expected_knots.bin','<u2').reshape(61,3,31)
    g.b(IN,0x21)
    g.start('gfx_pro_native_menus_get_film_sim_pro')
    # The job of the stock tone generator is stubbed. This leaves the test
    # pattern alone so we can tell when the extension is a genuine no-op.
    g.stub(g.sym['gfx_pro_tramp_natcolor_tone'],17)
    g.w(VIEW,bytes(1024))
    def stage(cfg):
        g.reset(D,186)
        assert g.start('gfx_pro_natcolor_stage_tone',cfg,D)==17
        g.fence(D,186)
        return g.r(D,186)
    def apply(f,p,buf):
        g.reset(D+1,186)
        g.w(D+1,buf)
        g.start('gfx_r31_tone',f,p,D+1)
        g.fence(D+1,186)
        return g.r(D+1,186)
    report={}
    modified=natural=0
    for film in range(1,62):
        g.b(g.mode,37+film)
        ref=plain[film-1].tobytes()
        assert g.start('gfx_r64_film_now')==film
        results=[]
        for p in range(4):
            g.b(g.opts+50,p)
            assert g.start('gfx_r31_process',film)==0
            assert g.r(g.opts+50,1)==bytes([p])
            goal=(SPEED[film],SPEED[film]//2,SPEED[film]*2,SPEED[film]*4)[p]
            assert g.start('gfx_r31_ei',film,p)==goal
            d=HEAD[film]
            target=max(100,min(300,EV[film]+(0,d,-d,-(d*7//4))[p]))
            assert g.start('gfx_r31_ev',film,p)==target
            got=apply(film,p,ref)
            assert stage(C)==ref,(slot,film,p)
            assert stage(VIEW)==ref,(slot,'outside a roll',film,p)
            assert (ref!=got)==bool(p and SPEED[film]),(slot,film,p)
            y=np.frombuffer(got,'<u2').astype(int).reshape(3,31)
            if ref!=got:
                assert np.all(np.diff(y,axis=1)>=0) and 0<=y.min()<=y.max()<=16383
                modified+=1
            if film in ROLL:
                # A different process in the setup menu must never leak in.
                g.b(g.opts+50,(p+1)%4)
                g.w(g.sym['g_r64_roll'],pack32(film | 1<<6 | p<<22 | 36<<24))
                assert g.start('gfx_r31_process',film)==p
                assert g.start('r5_active',C)==film and g.start('r5_active',VIEW)==0
                assert stage(C)==got and stage(VIEW)==b'\xa5'*186
                g.w(g.sym['g_r64_roll'],bytes(4))
                natural+=1
            results.append([goal,target,int(np.abs(y-plain[film-1]).max())])
            g.b(IN,0x2C)
            assert g.start('gfx_r31_process',film)==0 and stage(C)==ref
            g.b(IN,0x21)
        report[film]=results
    assert modified==52*3 and natural==43*4
    # Run a common neutral wedge through all treatments, in addition to
    # the real 93 knots. Demand order, endpoints and unchanged neutral B&W.
    source=np.linspace(0,16383,31).astype('<u2')
    for f in range(1,62):
        if not SPEED[f]: continue
        treatments=[]
        for p in range(4):
            y=np.frombuffer(apply(f,p,source.tobytes()*3),'<u2').astype(int).reshape(3,31)
            assert np.all(y[:,0]==0) and np.all(y[:,-1]==16383) and np.all(np.diff(y,axis=1)>0)
            if f in BW: assert np.array_equal(y[0],y[1]) and np.array_equal(y[0],y[2])
            treatments.append(y[:,22].mean()-y[:,8].mean())
        std,pull,plus,plus2=treatments
        assert pull<std<plus<plus2
    print(slot,'PASS 244 single frames at box speed and 244 film/processing pairs, 156 modified curves, 52 ordered wedges, 172 natural roll views, no change to digital looks or movie input.')
    return report


if __name__=='__main__':
    tag=sys.argv[1]; img=read_card(tag)
    a,b=[validate(tag,img,slot) for slot in 'ab']
    assert a==b
    record(tag,'process',a)

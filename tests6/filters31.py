# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the emitted BW filter tables, cache and live path on both slots."""
import sys,struct
from pathlib import Path
import numpy as np
p=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(p/'tests'),str(p/'lab/looks'),str(p/'main/tests')]
from guest5 import Guest,root,D,C,read_card,record
from monitor63 import state,call,cfg,flags,tab
from film31 import BW, REAL
from styles import LOOKS
FILTERS=((100,100,100),(100,92,18),(100,52,6),(100,14,4),(24,100,28),(12,46,100))
xyz=np.arange(4096)
rgb=np.array([xyz & 15,xyz>>4 & 15,xyz>>8]).T/15.
def test(g,slot):
    state(g)
    g.start('gfx_pro_native_menus_get_film_sim_pro')
    st=g.sym['g_pro_hwlut_stats']
    ref=(root/'build/expected_luts.bin').read_bytes()
    data=[]
    for film in range(1,62):
        idx=film-1
        look=LOOKS[idx]
        assert look.is_bw==(film in BW)
        g.b(g.mode,37+film)
        current=[]
        for i in [0,1,2,3,4,5,0]:
            g.b(g.opts+48,i)
            active=i if film in BW-REAL else 0
            assert g.start('gfx_r31_filter',film)==active
            assert g.r(g.opts+48,1)==bytes([i])
            g.reset(D,32768)
            assert g.start('r5_build_filter',idx,i,D)==1
            g.fence(D,32768)
            b=g.r(D,32768)
            a=np.frombuffer(b,'<u2').astype(int).reshape(4096,4)
            g.reset(C+1,20)
            g.start('r5_ccm_filter',idx,i,C+1)
            g.fence(C+1,20)
            raw=g.r(C+1,20)
            assert raw[:2]==b'\x01\xa5'
            matrix=np.frombuffer(raw[2:],'<i2').astype(int).reshape(3,3)
            assert np.all(matrix.sum(1)==1024) and np.abs(matrix).max()<4096
            difference=matrix-np.array(look.matrix()).reshape(3,3)
            if not look.is_bw or not i:
                assert b==ref[32768*idx:32768*film] and not difference.any(),(film,i,'unchanged')
            if not look.is_bw: continue
            w=np.array(look.bw)*FILTERS[i]
            w/=w.sum()
            assert np.all(np.ptp(a[:,:3],axis=1)==0) and not a[:,3].any()
            assert np.max(np.abs(a[:,0]-np.rint(4095*rgb.dot(w))))<=1
            assert np.all(a[::273,0]==np.arange(16)*273)
            assert np.max(np.abs(difference[:,[0,2]]-(w-np.array(look.bw))[[0,2]]*384))<=1.01
            assert not np.ptp(difference,axis=0).any()
            if current and film in REAL:
                # The ignored menu value must never invalidate the fixed pointer.
                assert g.start('gfx_pro_hwlut_live_get_ptr',C+128,4)
                assert g.r(g.i(C+128),32768)==ref[32768*idx:32768*film]
            elif current:
                # A cached pointer with a different filter must be refused
                # until the new LUT has been published.
                g.reset(C+128,4)
                assert not g.start('gfx_pro_hwlut_live_get_ptr',C+128,4)
                assert g.r(C+128,4)==b'\xa5'*4
            hit=g.i(st+4)
            g.start(call,cfg,flags,stop=call+4,limit=8000000)
            ptr=g.i(st+20)
            assert g.i(st+4)==hit+1 and ptr in (0x880000,0x888000)
            assert g.r(ptr,32768)==g.r(g.i(tab+0x24),32768)==(b if active else ref[32768*idx:32768*film]),(film,i,'display cache')
            assert g.start('gfx_pro_hwlut_live_get_ptr',C+128,4) and g.i(C+128)==ptr
            current.append(a[[15,240,3840],0].tolist())
        if look.is_bw:
            assert len(set(map(tuple,current)))==6 and current[-1]==current[0]
            assert current[3][0]>current[2][0]>current[1][0]>current[0][0]
            assert current[4][1]>current[0][1] and current[5][2]>current[0][2]
            data.append({'film':film,'rgb':current[:6]})
    for film,i in ((61,0),(0,6),(48,7),(0xffffffff,4),(55,0xffffffff)):
        g.reset(D,32768)
        g.start('r5_ccm_filter',film,i,D)
        assert not g.start('r5_build_filter',film,i,D)
        g.fence(D,32768)
        assert g.r(D,32768)==b'\xa5'*32768
    assert not g.start('r5_build_filter',60,5,0)
    print('PASS',slot,'21 mono x 6 spectral responses, 40 non-mono unaffected, 147 live lookups, 19 fixed and two adjustable B&W films, stale pointer guards, neutral axis, all 4096 nodes per table.')
    return data
if __name__=='__main__':
    tag=sys.argv[1]
    image=read_card(tag)
    a,b=(test(Guest(tag,image,slot),slot) for slot in 'ab')
    assert a==b and len(a)==21
    record(tag,'filters31',a)

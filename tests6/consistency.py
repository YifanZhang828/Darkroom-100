# SPDX-License-Identifier: GPL-2.0-only
"""Standalone tests of generated R6 look assets. Run from the top of the source archive."""
from pathlib import Path
import json,sys,hashlib
from itertools import combinations
import numpy as np
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'lab/looks'))
from styles import LOOKS,apply,lattice,lut_bytes
from curves import HN_X,knots
from catalog import LABELS
def weights(cube,rgb):
    x=rgb*15
    i=np.minimum(x.astype(int),14)
    t=x-i
    v=np.zeros_like(x)
    for v0,v1,v2 in np.ndindex(2,2,2):
        w=np.prod(np.where((v0,v1,v2),t,1.-t),axis=1)
        v+=w[:,None]*cube[i[:,2]+v2,i[:,1]+v1,i[:,0]+v0,:3]
    return v
def run():
    build=root/'build'
    lut=np.fromfile(build/'expected_luts.bin','<u2').reshape(61,16,16,16,4)
    gamma=np.fromfile(build/'expected_knots.bin','<u2').reshape(61,3,31)
    info=json.loads((build/'styles.json').read_text())
    assert len(LOOKS)==len(LABELS)==len(info)==61
    assert sum(q.is_bw for q in LOOKS)==21
    grid=lattice(33)
    test=np.repeat(np.linspace(0,1,16384)[:,None],3,axis=1)
    results=[]
    for i,(q,row,v,k) in enumerate(zip(LOOKS,info,lut,gamma)):
        assert LABELS[i][0]==q.code==row['code']
        assert v.tobytes()==lut_bytes(q)
        assert not v[...,3].any() and v.max()<=4095 and v.min()==0
        assert not v[0,0,0].any() and np.all(v[-1,-1,-1,:3]==4095)
        assert bool(np.max(np.ptp(v[...,:3],axis=-1))==0)==q.is_bw
        assert np.array_equal(k,knots(q,np.array(HN_X)))
        assert np.all(np.diff(k.astype(int),axis=-1)>0)
        assert np.all(k[:,0]==0) and np.all(k[:,-1]==16383)
        assert row['ccm']==q.matrix() and row['chroma']==q.chroma()
        assert (np.array(q.matrix()).reshape(3,3).sum(-1)==1024).all()
        for key,blob in [('lut',v),('curve',k)]:assert row[key]==hashlib.sha256(blob.tobytes()).hexdigest()
        z=weights(v,test)
        assert np.all(np.diff(z,axis=0)>-1.e-8)
        if q.is_bw or i==0:assert np.max(np.ptp(z,axis=1))<1e-8
        err=np.max(np.abs(weights(v,grid)/4095.-apply(q,grid)),axis=1)*255.
        assert np.percentile(err,95)<4.
        results.append(dict(slot=i+1,code=q.code,gridErrorP95=float(np.percentile(err,95))))
    for a,b in combinations(info,2):
        for field in ('ccm','code','lut','curve','cn','short'):assert a[field]!=b[field],(a['code'],b['code'],field)
    print('OK 61 individual looks, 1830 pairs, 249856 LUT nodes, 5673 RGB tone values.')
    print('Grid',len(grid),'per look. Worst per-look p95 error (8-bit scale)',max(results,key=lambda d:d['gridErrorP95']))
    return results
if __name__=='__main__':run()

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Cross-check colour through C-generated coefficients, including optional
processing and B&W filters. A code-domain projection, not a camera ISP model.
Uses exact quantised output with independent linear/trilinear interpolation.
"""
import argparse
import csv
import ctypes as ct
import tempfile
import sys

import numpy as np
from scipy.ndimage import map_coordinates

from calibrate31 import (table, styles, lab, LUMA, SAMPLES, SHAPES, TRIM, REF, ROOT)
from look_proof import build
sys.path.insert(0,str(ROOT/'main/tests'))
from film31 import EV, DELTA, SPEED

FILTERS=np.array([[100,100,100],[100,92,18],[100,52,6],[100,14,4],[24,100,28],[12,46,100]],float)
SIGNS=('none','yellow','orange','red','green','blue')
STOPS=(0,-1,1,2)
DIMS=(16,16,16,4)
PTR=ct.c_void_p
def code_tables(q,old):
    lut,knots=table(q,old)
    return np.frombuffer(lut,'<u2').reshape(DIMS),np.frombuffer(knots,'<u2').reshape(3,31)


def filtered(q,plain,k):
    cm=np.array(q.matrix()).reshape(3,3)
    if not k:
        return plain,cm
    weight=FILTERS[k]*q.bw
    weight/=weight.sum()
    v=np.trunc((weight-q.bw)*384).astype(int)
    v[1]=-v[0]-v[2]
    points=styles.lattice()@weight
    cube=np.zeros(DIMS,dtype='<u2')
    cube[...,:3]=np.rint(4095*points).reshape(16,16,16,1)
    return cube,cm+v


def c_tables(lib,i,f):
    cube=np.empty(DIMS,'<u2')
    assert lib.r5_build_filter(i-1,f,PTR(cube.ctypes.data))==1
    record=np.zeros(20,'u1')
    lib.r5_ccm_filter(i-1,f,PTR(record.ctypes.data))
    assert record[0]==1
    mat=record[2:].view('<i2').reshape((3,3)).copy()
    assert (mat.sum(1)==1024).all()
    return cube,mat


def c_tone(lib,i,process,k):
    m=k.copy()
    lib.gfx_r31_tone(i,process,PTR(m.ctypes.data))
    assert np.all(m[:,0]==0) and np.all(m[:,-1]==16383)
    assert np.all(np.diff(m.astype('i4'),axis=1)>0),(i,process,m)
    return m


def transform(cube,matrix):
    xyz=np.clip((SAMPLES@matrix.T)/1024.,0.,1.)
    xyz=np.ascontiguousarray((xyz[:,::-1]*15.).T)
    return np.stack([map_coordinates(cube[...,k],xyz,order=1,mode='nearest',
                         output=np.float64) for k in range(3)],1)/4095.


def render(ink,knots,sat):
    channels=np.stack([np.interp(ink[:,j],REF,knots[j]) for j in range(3)],1)/16383.
    y=(channels@LUMA)[:,None]
    return np.clip(y+sat*(channels-y),0.,1.)


def compare(lib):
    result=[]
    for i,(b,q) in enumerate(zip(styles.UNTRIMMED,styles.LOOKS,strict=True),1):
        actual=q.code in TRIM
        b0,k0=code_tables(b,True)
        b1,k1=code_tables(q,False)
        raw=np.full((3,31),65535,'<u2')
        lib.r5_tone(i-1,PTR(raw.ctypes.data))
        assert np.array_equal(k1,raw)
        chroma=np.empty(16,'<u2')
        lib.r5_chroma(i-1,PTR(chroma.ctypes.data))
        assert np.array_equal(chroma[::4],np.array(q.chroma())&8191)
        sat0=0 if b.is_bw else b.chroma()[0]/1109.
        sat1=0 if q.is_bw else int(chroma[0])/1109.
        for f in range(6 if q.is_bw else 1):
            old,cm0=filtered(b,b0,f)
            target,m=filtered(q,b1,f)
            native,cm1=c_tables(lib,i,f)
            assert np.abs(native.astype(int)-target).max()<=int(f!=0)
            assert np.abs(m-cm1).max()<=int(f!=0)
            src0=transform(old,cm0)
            src1=transform(native,cm1)
            for p in range(4):
                ev=lib.gfx_r31_ev(i,p)
                speed=lib.gfx_r31_ei(i,p)
                d=DELTA[i]
                assert ev==min(300,max(100,EV[i]+(0,d,-d,-(d*7//4))[p]))
                assert speed==(SPEED[i],SPEED[i]//2,SPEED[i]*2,SPEED[i]*4)[p]
                a=c_tone(lib,i,p,k0)
                z=c_tone(lib,i,p,k1)
                if not actual:
                    assert not speed and np.array_equal(k1,z) and np.array_equal(k0,a)
                    if p:continue
                before=render(src0,a,sat0)
                after=render(src1,z,sat1)
                if q.is_bw:
                    assert np.ptp(after,axis=1).max()==0.
                    assert np.ptp(z,axis=0).max()==0
                if not f and not actual:
                    assert np.array_equal(before,after)
                delta=np.linalg.norm(lab(after)-lab(before),axis=-1).reshape(SHAPES.shape[:2])
                skin=delta[:,11**3:11**3+10]
                change=np.abs(z.astype(int)-a).max()*255./16383.
                def slope(k):
                    return float((np.stack([np.interp([.25,.75],REF,v) for v in k])@np.array([-1.,1.]))@LUMA)*2/16383.
                ratio=slope(z)/slope(a)
                grey=after.reshape(SHAPES.shape)[0,-257:]
                assert (np.diff(grey@LUMA)>0).all(),(q.code,f,p)
                assert grey[0].max()<.0001 and grey[-1].min()>.9999
                result.append(dict(film=i,tag=q.code,actual=int(actual),filter=SIGNS[f],process=STOPS[p],
                                   ei=speed,hdr_ev=ev*.01,contrast_ratio=round(ratio,6),max_tone_code=round(float(change),6),
                                   maximum=round(float(delta.max()),6),skin=round(float(skin.max()),6),
                                   p95=round(float(np.quantile(delta,.95)),6)))
    return result


def main():
    if not __debug__:raise SystemExit('Assertions required')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--csv',type=str)
    args=parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        rows=compare(build(tmp))
    if args.csv:
        with open(args.csv,'x',newline='') as h:
            w=csv.DictWriter(h,fieldnames=rows[0])
            w.writeheader()
            w.writerows(rows)
    active=[x for x in rows if x['actual']]
    assert len(active)==588 and len(rows)==607
    for key in ('contrast_ratio','max_tone_code','p95','maximum','skin'):
        values=[(r[key],r['tag'],r['filter'],r['process']) for r in active]
        print(key,min(values),max(values))
    for r in rows:
        assert .9<=r['contrast_ratio']<=1.10 and r['max_tone_code']<1.5,r
        assert r['p95']<2 and r['skin']<2 and r['maximum']<4,r
    print('PASS C print proof, 588 film and 19 reference paths, 7990 targets each, all development and filter settings')
    print('Synthetic projection with interpolated native 16³ LUT, 3×31 levels, CCM and chroma. No camera profiles.')


if __name__=='__main__':
    main()

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Off-grid colour and neutral sweeps on quantised desktop print paths.
Use normal processing with no added filter. Independent of sensor spectra
and any manufacturer's calibrated results. Input values are synthetic.
"""
from pathlib import Path
import argparse, csv, tempfile
import numpy as np
from scipy.ndimage import map_coordinates
from print_chain import (REF, TRIM, LUMA, PTR, styles, lab, build, code_tables,
                         filtered, c_tables, c_tone, render)

HUES=720
LIGHTS=(.015,.045,.08,.14,.21,.28,.39,.48,.55,.64,.73,.82,.88,.93,.965,.986)
SAT=(.06,.20,.46,.74,.99)
def targets():
    theta=(np.arange(HUES,dtype=float)+.375)*6/HUES
    x=np.mod(theta[:,None]+np.array([0,4,2]),6.)
    rgb=np.clip(np.abs(x-3.)-1.,0.,1.)*2.-1.
    levels=np.array(LIGHTS)
    span=np.minimum(levels,1-levels)[:,None]*np.array(SAT)
    out=levels[:,None,None,None]+span[:,:,None,None]*rgb
    assert out.shape==(len(LIGHTS),len(SAT),HUES,3)
    assert out.min()>0. and out.max()<1.
    return out.reshape(-1,3)
HSL=targets()
T64=np.arange(65536,dtype=float)/65535.
NEUTRAL=np.broadcast_to(T64[:,None],(len(T64),3))

def project(x,cube,matrix):
    # The three BGR axes index a 16x16x16 cube whose values are stored RGB.
    q=np.clip((x@matrix.T)/1024.,0.,1.)
    coord=np.ascontiguousarray(q[:,::-1].T*15.)
    return np.stack([map_coordinates(cube[...,j],coord,order=1,mode='nearest',
                                    output=np.float64) for j in range(3)],1)/4095.

def proof(lib):
    results=[]
    for i,(a,b) in enumerate(zip(styles.UNTRIMMED,styles.LOOKS,strict=True),1):
        old,k0=code_tables(a,True)
        old,m0=filtered(a,old,0)
        new,m1=c_tables(lib,i,0)
        k1=np.zeros((3,31),'<u2')
        lib.r5_tone(i-1,PTR(k1.ctypes.data))
        k1=c_tone(lib,i,0,k1)
        chroma=np.zeros(16,'<u2')
        lib.r5_chroma(i-1,PTR(chroma.ctypes.data))
        sat0=a.chroma()[0]/1109. if not b.is_bw else 0.
        sat1=chroma[0]/1109. if not b.is_bw else 0.
        assert b.code==a.code
        data=np.concatenate((HSL,NEUTRAL))
        regs=[]
        for cube,matrix,k,sat in ((old,m0,k0,sat0),(new,m1,k1,sat1)):
            y=render(project(data,cube,matrix),k,sat)
            assert np.isfinite(y).all() and y.min()>=0 and y.max()<=1
            if b.is_bw:assert np.all(y==y[:,:1])
            regs.append(np.split(y,[len(HSL)]))
        (u,g),(v,h)=regs
        if b.code not in TRIM:assert np.array_equal(u,v) and np.array_equal(g,h)
        l0,l1=g@LUMA,h@LUMA
        assert np.min(np.diff(l1))>=-1e-10,(i,b.code,float(np.min(np.diff(l1))))
        assert abs(l1[0])<1.e-9 and abs(l1[-1]-1)<1.e-9
        y=np.abs(l1-l0)*255.
        c0=np.any((u<=0)|(u>=1),axis=1)
        c1=np.any((v<=0)|(v>=1),axis=1)
        before,after=lab(u),lab(v)
        distance=np.linalg.norm(after-before,axis=1)
        peak=int(distance.argmax())
        brightness,saturation,angle=np.unravel_index(peak,(len(LIGHTS),len(SAT),HUES))
        def chromaticity(z):return np.hypot(z[:,1],z[:,2])
        c_before,c_after=map(chromaticity,(before,after))
        mask=(c_before>=10.)&(c_after>=10.)
        # Only compare hue where both samples have a meaningful hue.
        angles=np.rad2deg(np.arctan2(after[:,2],after[:,1])-np.arctan2(before[:,2],before[:,1]))
        hue=np.abs((angles[mask]+180.)%360.-180.)
        # Ratio of the endpoint segments of the actual rounded curves.
        end0=16383.-k0[:,-2]@LUMA
        end1=16383.-k1[:,-2]@LUMA
        ratio=end1/end0
        if b.code in TRIM:
            assert 0<ratio<1,(i,b.code,ratio)
        r=dict(id=i,tag=b.code,film=int(b.code in TRIM),
               tone=y.max(),last_ratio=ratio,p95=np.quantile(distance,.95),
               peak=distance[peak],light=LIGHTS[brightness],sat=SAT[saturation],
               angle=(angle+.375)*360/HUES,clip0=100*c0.mean(),clip1=100*c1.mean(),
               net=100*(c1.mean()-c0.mean()),fresh=100*(~c0&c1).mean(),
               chromatic=int(mask.sum()),hue95=np.quantile(hue,.95) if len(hue) else '',
               hue_peak=hue.max() if len(hue) else '')
        results.append({k:round(float(v),7) if isinstance(v,(float,np.floating)) else v for k,v in r.items()})
    return results

def main():
    if not __debug__: raise SystemExit('Assertions required')
    options=argparse.ArgumentParser(description=__doc__)
    options.add_argument('--csv',type=Path,required=True)
    args=options.parse_args()
    with tempfile.TemporaryDirectory() as d:
        rows=proof(build(d))
    with args.csv.open('x',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    films=[r for r in rows if r['film']]
    assert len(rows)==61 and len(films)==52
    assert sum(r['chromatic']!=0 for r in films)==33
    for k in ('tone','last_ratio','p95','peak','net','fresh','hue95','hue_peak'):
        vals=[(r[k],r['tag']) for r in films if r[k]!='']
        print(k,min(vals),max(vals))
    for r in films:
        assert r['p95']<2 and r['peak']<4 and r['tone']<1.5,r
        if r['chromatic']:
            assert r['hue95']<2 and r['hue_peak']<5,r
        assert r['net']<.5 and r['fresh']<1.0,r
    print('PASS',len(HSL),'off-grid HSL targets and',len(NEUTRAL),'monotone neutral steps per look through the quantised C tables.')

if __name__=='__main__':main()

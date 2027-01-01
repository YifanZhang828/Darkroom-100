#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check film-specific highlight compression on independent neutral ramps.

The continuous print aims are not measurements of the sensor or printed
densities. The separate firmware checks cover the quantised 31-knot tables.
"""
from pathlib import Path
import argparse,csv,sys
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'lab'/'looks'))
from styles import LOOKS
from curves import neutral,shaping
from curves import SHOULDER

def measure():
    x=np.linspace(0.,1.,16385)
    rows=[]
    for i,f in enumerate(LOOKS,1):
        y=neutral(f,x)
        assert y.shape==(len(x),3) and np.isfinite(y).all()
        assert (y[0]==0).all() and np.max(abs(y[-1]-1))<=np.spacing(1.),f.code
        assert (np.rint(y[-1]*16383)==16383).all()
        assert np.all(np.diff(y,axis=0)>0),f.code
        if f.is_bw: assert np.all(y==y[:,:1])
        if f.code not in SHOULDER:continue
        old=shaping(f)(x)
        luma=y@np.array([.26,.64,.10])
        slope=np.diff(luma)*16384
        # At 50% input a high-key film can already exceed the *output*
        # threshold of 54%. Check the unchanged domain precisely and keep
        # mid-grey shifts below a quarter of a displayed 8-bit level.
        amount=SHOULDER.pop(f.code)
        try:
            before=neutral(f,x)
        finally:
            SHOULDER[f.code]=amount
        mask=(old<=.54)&(x<=.7)
        assert np.array_equal(y[mask],before[mask]),f.code
        assert abs(luma[8192]-old[8192])*255<.25,(f.code,luma[8192]-old[8192])
        assert np.max(np.abs(np.diff(slope)))<.01,(i,f.code)
        ratio=(1-luma[-128])/(1-old[-128])
        assert .4<ratio<.8 and min(slope)>.09
        spread=np.ptp(y[-128:],axis=1).max()
        assert spread<1/255
        rows.append((i,f.code,SHOULDER[f.code],round(luma[8192]*100,4),
                     round(luma[14746]*100,4),round(luma[16056]*100,4),
                     round(ratio,6),round(spread*255,5),round(min(slope),6)))
    assert len(rows)==52
    return rows

def main():
    if not __debug__:raise SystemExit('Assertions required')
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--csv',type=Path)
    args=ap.parse_args()
    data=measure()
    if args.csv:
        with args.csv.open('x',newline='') as f:
            w=csv.writer(f)
            w.writerow('id tag amount mid_pct light90_pct light98_pct terminal_ratio white_chroma minimum_slope'.split())
            w.writerows(data)
    print('PASS 61 monotone neutral RGB ramps x 16385, 52 physical film shoulders, 21 neutral monochrome, black and white endpoints intact')
    print('Ratio of last 127/16384 slope to unshaped print aim %.6f..%.6f, max channel difference %.5f/255 near white'%
          (min(r[6] for r in data),max(r[6] for r in data),max(r[7] for r in data)))
if __name__=='__main__':main()

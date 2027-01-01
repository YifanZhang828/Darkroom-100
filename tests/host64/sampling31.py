#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""JPEG-domain signal checks, NOT GFX100S sensor measurements.

Run with python3 tests/host64/sampling31.py --csv <new.csv>.
The native M path is deliberately out of scope: we have no measurement
of the manufacturer’s resizing filter. Reference data are generated
in memory. No camera file, hidden media or downloaded images.
"""
import argparse
import csv
import os
from pathlib import Path
import subprocess
import tempfile
import numpy as np
from half_test import library, jpeg, get, reduce, ROOT

def kernel(start, end, bounds):
    # Pixel centres, true unit-integral Lanczos2 over discrete source samples.
    # This independent floating-point implementation is intentionally unrelated
    # to the integer cosine transforms in the saver.
    u = (np.arange(start, end) + .5) * 182/129 - .5
    index = np.floor(u[:, None]).astype(int) + np.arange(-2,4)
    d = (u[:, None] - index) * 129/182
    weights = np.where(abs(d)<2, np.sinc(d)*np.sinc(.5*d), 0)
    weights /= weights.sum(axis=1,keepdims=True)
    return np.clip(index,0,bounds-1), weights

def reference(old, x, y, width, height):
    h,w = old.shape
    xs, wx = kernel(x,x+width,w)
    ys, wy = kernel(y,y+height,h)
    rows = np.arange(ys.min(),ys.max()+1)
    tmp = np.einsum('kij,ij->ki',old[rows[:,None,None],xs],wx)
    result = np.einsum('ijk,ij->ik',tmp[ys-rows[0]],wy)
    return np.clip(result,0,255)

def check_field(src,dst,limit):
    assert dst.shape == tuple(k*129//182 for k in src.shape)
    h,w=dst.shape
    sums, total, bias, large = 0.,0,0.,0.
    # all 129 block phases at the top, bottom and centre, including all edges
    for y in (0,(h-172)//2,h-172):
        for x in (0,(w-1032)//2,w-1032):
            target = reference(src,x,y,1032,172)
            e = dst[y:y+172,x:x+1032]-target
            sums += np.square(e).sum()
            bias += e.sum()
            total += e.size
            large = max(large,np.abs(e).max())
    rms=(sums/total)**.5
    print('  floating spatial reference, %d samples, RMS %.4f, bias %+.5f, peak %.3f' %
          (total,rms,bias/total,large),flush=True)
    assert rms<limit and abs(bias/total)<.3

def charts(lib, out):
    h,w=1456,11648
    rng=np.random.default_rng(129182)
    a=np.full((h,w),128,dtype='B')
    conditions=['uniform','white_sd12','neighbor_sd12','bands_sd12','sine_.05','sine_.15',
                'sine_.20','sine_.29','sine_.34','sine_.40','sine_.47']
    levels={}
    for i,key in enumerate(conditions):
        y=i*128
        if key=='uniform':
            data=np.full((128,w),128.)
        elif key=='white_sd12':
            data=128+rng.normal(0,12,(128,w))
        elif key=='neighbor_sd12':
            t=rng.normal(0,12,(130,w+2))
            t=(t[:,:w]+2*t[:,1:-1]+t[:,2:])/np.sqrt(6.)
            data=128+(t[:-2,:]+2*t[1:-1,:]+t[2:,:])/np.sqrt(6.)
        elif key=='bands_sd12':
            data=128+np.repeat(rng.normal(0,12,(1,w//16)),16,axis=1)
        else:
            f=float(key.split('_')[1])
            data=128+45*np.sin(2*np.pi*f*(np.arange(w)+.5))
        a[y:y+128]=np.rint(data).clip(0,255).astype('B')
    base=jpeg(a,96)
    src=get(base)
    original=w*h
    files=[('L',src,len(base))]
    for mode in (True,False):
        raw,_,calls=reduce(lib,base,w,h,fine=mode)
        im=get(raw)
        if mode: check_field(src,im,2.5)
        print('  %s x %s, %d bytes, %d batches'%(im.shape[1],im.shape[0],len(raw),calls),flush=True)
        files.append(('50HQ' if mode else '25MP',im,len(raw)))
    data=[['condition','L_sd','50HQ_sd','25MP_sd','50HQ_ratio','25MP_ratio']]
    for i,key in enumerate(conditions):
        vals=[]
        for _,im,_ in files:
            f=im.shape[1]/w
            area=im[round(f*(128*i+12)):round(f*(128*i+116)),24:-24]
            vals.append(area.std())
        assert abs(files[1][1][20:60].astype(float)-128).max()==0.
        ratio=[v/vals[0] if vals[0] else 0. for v in vals[1:]]
        levels[key]=ratio
        row=[key]+['%.6f'%v for v in vals+ratio]
        data.append(row)
        print(','.join(row))
    assert not levels['uniform'][0] and not levels['uniform'][1]
    x,y=levels['white_sd12']
    assert .51<x<.80 and .38<y<.62 and x>y
    assert all(.9<t<1.07 for t in levels['sine_.05'])
    assert all(t>.90 for t in levels['bands_sd12'])
    assert all(t<.3 for t in levels['sine_.47'])
    assert levels['sine_.20'][0]>levels['sine_.20'][1]
    assert all(r>v for r,v in zip(levels['neighbor_sd12'],levels['white_sd12']))
    if out:
        with out.open('x',encoding='utf-8-sig',newline='') as stream: csv.writer(stream).writerows(data)

def regular(lib, tmp, sanitize):
    src=ROOT/'main/payload/src'
    if sanitize:
        opts=['-fsanitize=address,undefined','-fno-sanitize-recover=all','-fno-omit-frame-pointer']
        subprocess.run([os.getenv('HOST_CC','cc'),'-O2','-std=c11','-Wall','-Wextra','-Werror',*opts,
                        '-I'+str(src),str(src/'r31_half.c'),str(Path(__file__).with_name('fine_stream.c')),
                        '-o',str(tmp/'fine-stream')],check=True)
    rng=np.random.default_rng(50)
    for n,w in ((1,5824),(3,11648)):
        h=1456
        x=np.arange(w)/w
        y=np.arange(h)[:,None]/h
        p=128+90*np.sin(x*15+y*25)+20*np.cos(y*200-x*400)
        z=np.rint(p+rng.normal(0,3,(h,w))).clip(0,255).astype('B')
        z[:,:2]=0;z[:,-1]=255;z[:1]=255;z[-2:]=0
        a=z if n==1 else np.stack([z,np.fliplr(z),np.flipud(z)],axis=-1)
        base=jpeg(a,96)
        del p,z,a
        new,_,calls=reduce(lib,base,w,h,fine=True)
        assert reduce(lib,base,w,h,fail=1,fine=True) is None
        dec=get(new)
        assert dec.shape[:2]==(1032,w*129//182)
        assert len(new)<len(base)
        if n==1: check_field(get(base),dec,2.2)
        if sanitize:
            (tmp/'in.jpg').write_bytes(base)
            scan=base.index(b'\xff\xda')
            from struct import unpack_from
            scan+=2+unpack_from('>H',base,scan+2)[0]
            (tmp/'scan.bin').write_bytes(new[scan:])
            subprocess.run([tmp/'fine-stream',tmp/'in.jpg',tmp/'scan.bin',str(w)],check=True)
        print('  %d-plane 50HQ: %d batches, %d -> %d bytes'%(n,calls,len(base),len(new)),flush=True)
    for tone in (0,1,72,128,199,254,255):
        raw=jpeg(np.full((1456,5824),tone,dtype='B'),100)
        result=reduce(lib,raw,5824,1456,fine=True)
        assert result and (get(result[0])==tone).all()

if __name__=='__main__':
    if not __debug__:raise SystemExit('Please enable assertions')
    parser=argparse.ArgumentParser()
    parser.add_argument('--sanitize',action='store_true')
    parser.add_argument('--csv',type=Path)
    args=parser.parse_args()
    with tempfile.TemporaryDirectory() as d:
        work=Path(d)
        engine=library(work,'-Os')
        charts(engine,args.csv)
        regular(engine,work,args.sanitize)
    print('PASS 50HQ and 25MP synthetic chart, level preservation, reference filters and encoder checks.')


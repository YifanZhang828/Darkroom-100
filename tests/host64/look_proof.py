#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compare the portable 61-look generator with the V3.1 release manifests.
Exercise display proofing on synthetic ramps. No device inputs are needed.
"""
import ctypes as c
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import numpy as np
from roll_test import SRC,HERE
ROOT=HERE.parents[1]
REF=HERE/'reference'
sys.path.insert(0,str(ROOT/'lab/looks'))
import styles
import curves

def tones():
    # Display codes use the design curves before any physical sensor response.
    return np.stack([np.rint(curves.neutral(style,np.arange(256)/255.).T*255).astype('u1')
                     for style in styles.LOOKS])

def build(tmp):
    out=Path(tmp)/'proof.so'
    units=[HERE/'finish.c',SRC/'r31_develop.c',SRC/'r5_films.c',*(REF/(f+'.c') for f in ('grain','halation','roll','controls'))]
    subprocess.run([os.environ.get('HOST_CC','cc'),'-std=c11','-DGFX_DESK31','-DGFX_PROOF_ONLY','-ffp-contract=off','-fno-math-errno','-O2',
                    '-fno-strict-aliasing','-I'+str(REF),'-I'+str(SRC),'-fPIC','-shared',*units,'-lm','-o',out],check=True)
    a=c.CDLL(str(out))
    for name in ('sim_paper','sim_nodes','sim_pixels'):
        getattr(a,name).restype=c.c_void_p
    return a


def main():
    if not __debug__:raise SystemExit('Assertions required')
    manifest=json.loads((ROOT/'CHECKSUMS.json').read_text())['generated']
    profiles=json.loads((HERE/'profiles.json').read_text())['profiles']
    with tempfile.TemporaryDirectory() as tmp:
        lib=build(tmp)
        paper=tones()
        assert paper.shape==(61,3,256)
        c.memmove(lib.sim_paper(),paper.tobytes(),paper.nbytes)
        lut=np.empty((61,4096,4),'<u2')
        knots=np.empty((61,3,31),'<u2')
        assert not lib.sim_nodes(0) and not lib.sim_nodes(62)
        for i in range(61):
            assert styles.LOOKS[i].code==profiles[i]['tag'] and profiles[i]['id']==i+1
            lut[i]=np.frombuffer(c.string_at(lib.sim_nodes(i+1),32768),'<u2').reshape(4096,4)
            lib.r5_tone(i,c.c_void_p(knots[i].ctypes.data))
        assert lut.max()==4095 and not lut[:,:,3].any()
        for name,array in [('expected_luts.bin',lut),('expected_knots.bin',knots)]:
            actual=hashlib.sha256(array).hexdigest()
            assert actual==manifest[name],(name,actual)
            print('PASS V3.1 manifest',name,array.nbytes,actual)
        python=np.frombuffer(b''.join(map(styles.lut_bytes,styles.LOOKS)),dtype='<u2').reshape(lut.shape)
        delta=lut.astype('i4')-python
        print('Double precision design vs C LUT:',int(np.count_nonzero(delta)),'differences, max',int(abs(delta).max()),
              'of 4095, indices',[i+1 for i,d in enumerate(delta) if d.any()])
        assert abs(delta).max()<=1
        w,h=401,198
        rgba=np.random.default_rng(213).integers(0,256,size=(h,w,4),dtype='u1')
        rgba[0,0,:3]=0
        rgba[0,1,:3]=255
        buf=lib.sim_pixels()
        def read():return np.frombuffer(c.string_at(buf,rgba.nbytes),dtype='u1').reshape(h,w,4)
        hashes=set()
        assert not lib.sim_finish(1,99,1581,1) and not lib.sim_finish(0,99,w,h) and not lib.sim_finish(12,9,w,h)
        for film in range(1,62):
            c.memmove(buf,rgba.tobytes(),rgba.nbytes)
            assert lib.sim_finish(film,99,w,h)
            pic=read()
            assert np.array_equal(pic[:,:,3],rgba[:,:,3])
            if 25<=film<=32 or film>=49:assert not np.diff(pic[:,:,:3],axis=2).any()
            if film not in (12,46,47):assert np.array_equal(pic[0,:2],rgba[0,:2]),film
            hashes.add(hashlib.sha256(pic).hexdigest())
        assert len(hashes)==61
        print('PASS 61 distinct proof images, 21 neutral B&W proofs, alpha preserved, invalid inputs refused')
        assert not lib.sim_mode(4)
        treated=0
        for film in range(1,62):
            variants=set()
            for process in range(4):
                assert lib.sim_mode(process)
                c.memmove(buf,rgba.tobytes(),rgba.nbytes)
                assert lib.sim_finish(film,99,w,h)
                pic=read()
                if 25<=film<=32 or film>=49:assert not np.diff(pic[:,:,:3],axis=2).any()
                variants.add(hashlib.sha256(pic).hexdigest())
            analog=film not in (1,8,9,10,11,15,16,26,30)
            assert len(variants)==(4 if analog else 1),film
            treated+=analog
        assert treated==52 and lib.sim_mode(0)
        print('PASS four development settings per look, 52 analog and 9 unchanged digital.')
        assert not lib.sim_filter(6)
        assert not lib.sim_emulsion(0,99,1,w,h,1) and not lib.sim_emulsion(2,9,1,w,h,1)
        assert not lib.sim_emulsion(2,99,1,w,h,2) and not lib.sim_emulsion(2,99,1,0,h,1)
        neutral=np.full_like(rgba,124)
        neutral[:,:,3]=rgba[:,:,3]
        counts=[0,0]
        for profile in profiles:
            film=profile['id']
            mono=25<=film<=32 or film>=49
            analog=film not in (1,8,9,10,11,15,16,26,30)
            states=set()
            for f in range(6):
                assert lib.sim_filter(f)
                c.memmove(buf,rgba.tobytes(),rgba.nbytes)
                assert lib.sim_finish(film,99,w,h)
                img=read()
                assert np.array_equal(img[:,:,3],rgba[:,:,3])
                if mono:assert not np.diff(img[:,:,:3],axis=2).any()
                states.add(hashlib.sha256(img).digest())
            assert len(states)==(6 if mono else 1),(film,len(states))
            counts[0]+=mono
            assert lib.sim_filter(0)
            repeats=[]
            for step,seed in ((0,0),(0,1),(0,0),(1,0),(2,0),(3,0)):
                assert lib.sim_mode(step)
                c.memmove(buf,neutral.tobytes(),neutral.nbytes)
                assert bool(lib.sim_emulsion(film,99,seed,w,h,1))==analog
                img=read()
                assert np.array_equal(img[:,:,3],rgba[:,:,3])
                if mono:assert not np.diff(img[:,:,:3],axis=2).any()
                if analog:
                    # Print codes straddle the 128 knot for fast films. The
                    # concave return from the linear plane lowers their mean
                    # slightly. Require less than half a displayed code and
                    # check raw density bias independently in grain31.py.
                    sd=img[:,:,1].std()
                    drift=img[:,:,1].mean()-124
                    assert 0.15<sd<7 and -.5<drift<.08,(film,step,sd,drift)
                    repeats.append(hashlib.sha256(img).digest())
                else:assert np.array_equal(img,neutral)
            assert lib.sim_mode(0)
            if analog:
                assert repeats[0]==repeats[2] and len(set(repeats))==5,film
                counts[1]+=1
        assert counts==[21,52]
        print('PASS 6 filter settings on 21 mono, all 40 colour unchanged, 52 fine textures x 4 process settings, repeatable seeds')
        total=0
        for p in profiles:
            film=p['id']
            for fmt,cap in enumerate([24,36,16,12,10,9,8,6,4]):
                active=cap in p['format135'] if fmt<2 else p['format120']
                assert bool(lib.sim_grain(film,fmt,0,w,h,0))==bool(active)
                if not active:continue
                assert not lib.sim_grain(film,fmt,cap,w,h,0)
                samples=[]
                neutral=np.full_like(rgba,124)
                neutral[:,:,3]=rgba[:,:,3]
                for f in (cap-1,0,cap-1):
                    c.memmove(buf,neutral.tobytes(),rgba.nbytes)
                    assert lib.sim_grain(film,fmt,f,w,h,1)
                    q=read()
                    assert np.array_equal(q[:,:,3],rgba[:,:,3])
                    if 25<=film<=32 or film>=49:assert not np.diff(q[:,:,:3],axis=2).any()
                    samples.append(hashlib.sha256(q).hexdigest())
                assert samples[0]==samples[2] and samples[1]!=samples[0]
                total+=1
        assert total==308
        for fmt in (0,1,2,6,7,8):
            sims=set()
            for process in range(4):
                assert lib.sim_mode(process)
                c.memmove(buf,neutral.tobytes(),neutral.nbytes)
                assert lib.sim_grain(13,fmt,1,w,h,1)
                sims.add(hashlib.sha256(read()).digest())
            assert len(sims)==4
        print('PASS 308 roll grain configurations, distinct frames and deterministic repeat playback')
if __name__=='__main__':main()

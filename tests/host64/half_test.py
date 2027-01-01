#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""V3.1 direct JPEG reduction and independent, decoded box reference."""
import ctypes as c
import hashlib
import io
from pathlib import Path
import struct
import os
import argparse
import time
import subprocess
import tempfile
import numpy as np
from PIL import Image
ROOT = Path(__file__).resolve().parents[2]
Image.MAX_IMAGE_PIXELS = None
WRITER = c.CFUNCTYPE(c.c_uint32, c.c_void_p, c.c_void_p, c.c_uint32)


def library(dest, opt='-O3'):
    f = dest / 'half.so'
    subprocess.run([os.getenv('HOST_CC', 'clang'), '-Wall', '-Wextra', '-Werror', '-fPIC', '-shared', opt,
                    str(ROOT/'main/payload/src/r31_half.c'), '-o', str(f)], check=True)
    lib = c.CDLL(str(f))
    lib.gfx_r31_half.argtypes = (c.c_char_p, c.c_uint32, c.c_uint32, c.c_uint32, c.c_void_p, WRITER, c.c_void_p, c.c_void_p)
    lib.gfx_r31_half.restype = c.c_uint32
    lib.gfx_r31_resize.argtypes = (*lib.gfx_r31_half.argtypes, c.c_uint32)
    lib.gfx_r31_resize.restype = c.c_uint32
    return lib


def reduce(lib, raw, w, h, fail=0, fine=False):
    out = bytearray()
    calls = 0

    @WRITER
    def write(_, p, n):
        nonlocal calls
        calls += 1
        if n == 0 or n > 32768: raise ValueError(n)
        if calls == fail: return 0
        out.extend(c.string_at(p, n))
        return 1

    got = (c.c_uint32*2)()
    scratch = c.create_string_buffer(b'\xa5'*(0x11000+128))
    before = hashlib.sha256(raw).digest()
    t = time.monotonic()
    ok = lib.gfx_r31_resize(raw, len(raw), w, h, c.byref(scratch,64), write, None, got, int(fine))
    elapsed = time.monotonic()-t
    assert hashlib.sha256(raw).digest() == before
    assert scratch[:64] == scratch[-65:-1] == b'\xa5'*64
    if not ok: return None
    scan, sof = got
    head = bytearray(raw[:scan])
    assert struct.unpack_from('>HH',head,sof) == (h,w)
    size = (h//182*129,w//182*129) if fine else (h//2,w//2)
    struct.pack_into('>HH',head,sof,*size)
    return bytes(head+out), elapsed, calls


def jpeg(x, q=96, sub=1, restart=4, progressive=False):
    f = io.BytesIO()
    Image.fromarray(x).save(f,'JPEG',quality=q,subsampling=sub,restart_marker_blocks=restart,progressive=progressive)
    return f.getvalue()


def get(data):
    with Image.open(io.BytesIO(data)) as im:
        im.load()
        return np.array(im)


def check(lib, a, q=96, name=''):
    h,w = a.shape[:2]
    raw = jpeg(a,q)
    result = reduce(lib,raw,w,h)
    assert result is not None, (a.shape,q,name)
    out, elapsed, calls = result
    old, actual = get(raw), get(out)
    assert actual.shape[:2] == (h//2,w//2)
    err, n = 0, 0
    for y in range(0,h,128):
        part = old[y:y+128].astype('f')
        target = (part[::2,::2]+part[1::2,::2]+part[::2,1::2]+part[1::2,1::2])*.25
        diff = target-actual[y//2:(y+128)//2]
        err += (diff*diff).sum(dtype='d')
        n += diff.size
    rms = np.sqrt(err/n)
    print(f'{name:<15} {w}x{h} q{q} {len(raw):>9} -> {len(out):>9}, rms={rms:.3f}, {elapsed:.3f}s host, {calls} batches, {hashlib.sha256(out).hexdigest()[:16]}',flush=True)
    return rms,raw,out


def cases(lib, full=False):
    rng = np.random.default_rng(31)
    for grey in (True,False):
        for q in (100, 98, 96, 87, 50):
            a = rng.integers(0,256,size=(176,640) if grey else (176,640,3),dtype='B')
            e,raw,out = check(lib,a,q,'grey-noise' if grey else 'rgb-noise')
            assert e < (40 if not grey else max(1.1,(101-q)*.45))
    for tone in (0,1,20,67,127,128,129,188,235,254,255):
        a = np.full((32,128),tone,dtype='B')
        e,_,out = check(lib,a,100,'flat')
        assert e == 0 and (get(out)==tone).all()
    if full:
        shape = 8736,11648
        for kind in ('flat','pattern','chroma'):
            if kind == 'flat':
                a = np.clip(rng.normal(128,12,size=shape),0,255).astype('B')
            elif kind == 'pattern':
                a = np.tile(((np.arange(256)*4)%256).astype('B'), (shape[0],46))[:,:shape[1]].copy()
                a[1::2] //= 2
            else:
                y,x = np.mgrid[:shape[0]//8,:shape[1]//8].astype('f')
                scene = np.stack([127 + 72*np.sin(y*.024 + x*.013),110+51*np.cos(x*.04),128+98*np.sin(y*.06)],axis=-1)
                a = np.array(Image.fromarray(scene.astype('B')).resize(shape[::-1],Image.Resampling.BICUBIC))
                for y in range(0,shape[0],256):
                    strip = a[y:y+256]
                    strip[:] = np.clip(strip + rng.integers(-6,7,size=strip.shape,dtype=np.int16),0,255)
            e,raw,out = check(lib,a,96,kind)
            assert e < 2.6 and len(out)<0x1000000
            del raw,out,a
    print('Direct reductions passed.')


def streams(tmp, sanitize):
    src = ROOT/'main/payload/src'
    opts = ['-fsanitize=address,undefined', '-fno-sanitize-recover=all', '-fno-omit-frame-pointer'] if sanitize else []
    exe = tmp/'half-stream'
    subprocess.run([os.getenv('HOST_CC','cc'),'-O2','-std=c11','-Wall','-Wextra','-Werror',*opts,
                    '-I'+str(src),str(src/'r31_half.c'),str(Path(__file__).with_name('half_stream.c')),
                    '-o',str(exe)],check=True)
    file = tmp/'chart.jpg'
    rng = np.random.default_rng(400)
    for dims in [(32,256),(32,256,3)]:
        file.write_bytes(jpeg(rng.integers(80,176,size=dims,dtype='B'),q=90))
        subprocess.run([exe,file],check=True)


if __name__ == '__main__':
    if not __debug__: raise RuntimeError('Assertions required')
    parser=argparse.ArgumentParser()
    parser.add_argument('--full',action='store_true')
    parser.add_argument('--sanitize',action='store_true')
    parser.add_argument('--opt',default='-O3')
    args=parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        streams(Path(tmp),args.sanitize)
        cases(library(Path(tmp),args.opt),args.full)

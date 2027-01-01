#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise only the add-on's compiled sampling code. No vendor image.
Compare ARM and portable scans byte-for-byte. Optional operation counter
uses the SAME Unicorn 2 shared object as its Python bindings. It counts
translated ARM instructions, not CPU cycles or actual camera time.
"""
from arm_math import Arm, C, SP, STOP, WORK, OUT, UC_ARM_REG_R0, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R4
from unicorn import UC_HOOK_CODE, UC_HOOK_BLOCK
from half_test import jpeg, library, reduce
import argparse
import hashlib
import os
from pathlib import Path
import struct
import sys
import subprocess
import tempfile
import numpy as np

def counter(a,tmp):
    from unicorn.unicorn_py3.unicorn import uclib
    code=tmp/'extra31.c'
    code.write_text('#include <stdint.h>\nuint64_t count; void add(void *p,uint64_t at,uint32_t n,void *ctx){count+=n/4;}\n')
    dst=tmp/'extra31.so'
    subprocess.run([os.getenv('HOST_CC','cc'),'-O2','-shared','-fPIC',str(code),'-o',str(dst)],check=True)
    lib=C.CDLL(str(dst))
    c=C.c_uint64.in_dll(lib,'count')
    id=C.c_size_t()
    assert uclib.uc_hook_add(a.cpu._uch,C.byref(id),UC_HOOK_BLOCK,C.cast(lib.add,C.c_void_p),None,1,0)==0
    return c,id,lib

def run(build,slot,tmp,args):
    a=Arm(build/'_build',slot)
    u=a.cpu
    root=0x4000000
    cb=STOP+0x100
    u.mem_write(cb,bytes.fromhex('1eff2fe1'))  # bx lr
    data=bytearray()
    calls=[]
    def sink(cpu,address,size,context):
        unused,p,n=[cpu.reg_read(UC_ARM_REG_R0+i) for i in range(3)]
        assert unused==0 and 0<n<=32768 and WORK<=p<=WORK+0x11000-n
        calls.append(n)
        data.extend(cpu.mem_read(p,n))
        cpu.reg_write(UC_ARM_REG_R0,int(len(calls)!=stop))
    u.hook_add(UC_HOOK_CODE,sink,begin=cb,end=cb)
    if args.count: count,hook,helper=counter(a,tmp)
    native=library(tmp,'-Os')
    w,h=11648,1456
    u.mem_map(root,32<<20)
    rng=np.random.default_rng(311)
    x=np.arange(w,dtype=np.float32)[None]
    y=np.arange(h,dtype=np.float32)[:,None]
    value=(128 + 72*np.cos(.015*x+.021*y)+31*np.cos(.039*x-.095*y)).astype('B')
    if args.noise:
        value=np.clip(value.astype(np.int16)+rng.integers(-args.noise,args.noise+1,(h,w),np.int16),0,255).astype('B')
    pic=value if args.gray else np.stack((value,value[:,::-1],value[::-1,:]),axis=-1)
    raw=jpeg(pic,96)
    del pic,value
    u.mem_write(root,raw)
    guard=bytes([0xB9])*64
    for fine in [False,True]:
        encoded,_,batches=reduce(native,raw,w,h,fine=fine)
        pos=encoded.index(b'\xff\xda')+2
        scan=pos+struct.unpack_from('>H',encoded,pos)[0]
        ref=encoded[scan:]
        for stop in [5] if args.short else (5,0):
            data.clear()
            calls.clear()
            if args.count:count.value=0
            u.mem_write(WORK-64,guard+bytes([0xCA])*0x11000+guard)
            u.mem_write(SP-0x4000,bytes([0xEE])*0x4000)
            u.mem_write(SP,struct.pack('<5I',WORK,cb,0,OUT,int(fine)))
            for i,v in enumerate((root,len(raw),w,h)):u.reg_write(UC_ARM_REG_R0+i,v)
            for i in range(8):u.reg_write(UC_ARM_REG_R4+i,0x53AC00+i)
            u.reg_write(UC_ARM_REG_SP,SP)
            u.reg_write(UC_ARM_REG_LR,STOP)
            u.emu_start(a.sym['gfx_r31_resize'],STOP)
            assert u.reg_read(UC_ARM_REG_R0)==int(not stop)
            assert u.reg_read(UC_ARM_REG_PC)==STOP and u.reg_read(UC_ARM_REG_SP)==SP
            assert all(u.reg_read(UC_ARM_REG_R4+i)==0x53AC00+i for i in range(8))
            assert u.mem_read(WORK-64,64)==guard and u.mem_read(WORK+0x11000,64)==guard
            assert u.mem_read(root,len(raw))==raw
            assert len(calls)==(stop or batches)
            assert data==ref[:len(data)] and (stop or len(data)==len(ref))
            area=u.mem_read(SP-0x4000,0x4000)
            stack=0x4000-next(i for i,b in enumerate(area) if b!=0xEE)
            assert stack<2048
            assert struct.unpack('<I',u.mem_read(OUT,4))[0]==scan
            extra=' translated %.2f M'%(count.value/1e6) if args.count else ''
            print('PASS slot %s, %s, %d calls, %d bytes %s, stack touched %d B%s'%
                  (slot,'50HQ' if fine else '25MP',len(calls),len(data),hashlib.sha256(data).hexdigest()[:12],stack,extra),flush=True)
    if args.count:
        from unicorn.unicorn_py3.unicorn import uclib
        assert uclib.uc_hook_del(u._uch,hook)==0

if __name__=='__main__':
    if not __debug__: raise SystemExit('Please enable assertions')
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('card',type=Path)
    p.add_argument('--slot',default='ab')
    p.add_argument('--noise',type=int,default=0,choices=range(21))
    p.add_argument('--gray',action='store_true')
    p.add_argument('--count',action='store_true')
    p.add_argument('--short',action='store_true')
    args=p.parse_args()
    for slot in args.slot:
        with tempfile.TemporaryDirectory() as tmp:run(args.card,slot,Path(tmp),args)

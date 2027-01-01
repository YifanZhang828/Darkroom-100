#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Independent still-crop oracle and application-only ARM checks for the V3.30 extension.

Only our application's named A/B ELF files are loaded in blank simulated memory.
No card, firmware, raw dump, manifest, stored profiles or external calls are used.
"""
from __future__ import annotations

import argparse
import ctypes as C
import hashlib
import itertools
import os
from pathlib import Path
import struct
import sys
from collections import Counter
from typing import NamedTuple

sys.dont_write_bytecode = True
FULL, HEIGHT = 11648, 8736
STEP = (0,10592,9712,9312,8960,8320,7760,7296,6464,5824,5664,5184,4656,3888,2912)
ZOOM = (0,110,120,125,130,140,150,160,180,200,206,225,250,300,400)
FLOORS = (25,36,50,12)
FOCAL = (20,23,30,45,50,55,63,80,110,120,250,500)
EQUIV = (16,18,21,24,28,35,40,50,58,65,75,85,100,105,120,135,150,180,200,240,
         280,300,350,400,450,500,600,700,800,900,1000,1200,1400,1600)
GATES = ((11648,8736),(11648,7768),(11648,6552),(8736,8736),
         (11648,4304),(10928,8736),(10192,8736),(11648,4992))
LENS = 0x0552803A     # same synthetic field as tests/replay_v31.py
JOB, RECT = 0x06002000, 0x06004000
SRC = (16,12,FULL,HEIGHT)
PACK = struct.Struct("<4I")
WIDTH_2X = FULL//2

class State(NamedTuple):
    mode: int = 1        # 0 disabled, 1 conventional, 2..5 virtual
    step: int = 9
    size: int = 0
    shape: int = 0       # index 7 is processed as 16:9 + 21:9 use
    raw: int = 0         # 0 JPEG, 1 RAF only, 2 RAF + JPEG
    gear: int = 1
    surround: int = 0
    focal: int = 0       # 0 for zoom/unknown
    index: int = 0       # one-based nominal equivalent or fallback step
    saved: int = -1      # different from focal if a different lens was attached
    stock35: int = 0     # bit 0 explicit or bit 1 active 35 mm
    applied: int = 0     # 1..3 special full-field outputs
    roll: int = 0        # 1..8 film format
    still: int = 0x21    # PSAM
    lens: bytes = b''    # optional unrecognized name

def quantized(focal, equivalent):
    # Exact rational arithmetic, round the 16-pixel block count half up.
    blocks, rem = divmod(FULL*focal*79, equivalent*1600)
    return 16*(blocks + (2*rem >= equivalent*1600))

def window(s):
    if s.roll:
        return 9552 if s.roll == 1 else 0
    if not (0x21 <= s.still <= 0x24) or not s.mode or s.stock35 or s.applied:
        return 0
    limit = (12,13,14)[s.size] if s.size < 3 else 12
    if s.mode == 1:
        return STEP[min(s.step,limit)]
    if s.saved not in (-1,s.focal) or not s.index:
        return 0
    if s.focal:
        if s.index > len(EQUIV):
            return 0
        w = quantized(s.focal,EQUIV[s.index-1])
    else:
        if s.index >= len(STEP):
            return 0
        w = STEP[s.index]
    if not STEP[limit] <= w <= FULL - FULL//100:
        return 0
    x, y = GATES[s.shape]
    area = (w*x//FULL)*(w*y//FULL)
    return w if area >= FLOORS[s.mode-2]*1_000_000 else 0

def expected(s):
    own = window(s)
    if not own or s.roll:
        label = 0
    elif s.mode == 1:
        label = ZOOM[STEP.index(own)]
    else:
        label = (100*FULL + own//2)//own
    # Legacy SURROUND affects the source only when the newer crop does not
    # own it. Guides 9..11 and a zero-width virtual lens have no such crop.
    legacy = (s.mode in (0,1) and not s.applied and not s.roll and not own
              and not s.stock35 and not s.shape and not s.size
              and 0x21 <= s.still <= 0x24)
    src = own or ({12:8960,13:7296,14:5664}.get(s.surround, FULL) if legacy else FULL)
    jpeg = (s.raw in (0,2) and s.size <= 2 and not s.stock35 and 0x21 <= s.still <= 0x24)
    # An output width measured in sensor coordinates. Neither a display
    # label, the saved target nor an aspect ratio is a crop measurement.
    tele = int(jpeg and 2*src <= FULL and not s.roll and not s.applied)
    return own, label, src if jpeg else None, tele

def matrix():
    product = itertools.product
    for k,size,shape,raw,gear,old in product(range(15),range(3),range(8),range(3),range(2),(0,14)):
        yield 'dial',State(step=k,size=size,shape=shape,raw=raw,gear=gear,surround=old)
    for old,size,shape,raw,(mode,step) in product(range(15),range(3),range(8),range(3),
                                ((0,9),(1,0),(1,8),(1,9),(2,9))):
        yield 'surround',State(mode=mode,step=step,size=size,shape=shape,raw=raw,surround=old)
    for f,i,mode,size,shape in product(FOCAL,range(35),range(2,6),range(3),range(8)):
        yield 'prime',State(mode=mode,size=size,shape=shape,focal=f,index=i,surround=14)
    for i,mode,size,shape,raw in product(range(16),range(2,6),range(3),range(8),range(3)):
        yield 'zoom',State(mode=mode,size=size,shape=shape,raw=raw,index=i,surround=14)
    # Synthetic GF strings include all f and target combinations within
    # two 16-px quanta of the boundary, plus one example for each width.
    seen = set()
    for f,(i,t) in product(range(10,1001), enumerate(EQUIV,1)):
        w = quantized(f,t)
        if not STEP[-1] <= w <= FULL:
            continue
        near = abs(w-WIDTH_2X) <= 32
        if w in seen and not near:
            continue
        seen.add(w)
        for raw in ((0,1,2) if near else (0,)):
            yield 'boundary' if near else 'distinct',State(mode=5,focal=f,index=i,size=2,raw=raw)
    for name in (b'',b'GF32-64mmF4',b'GF9mm',b'GF1001mm',b'GF63mX',b'Unknown',b'gf45mm',b'GF63.0mm'):
        for saved in (0,63):
            yield 'lens',State(mode=2,lens=name,index=9,saved=saved,surround=14)
    for f,saved,i,raw,shape in product((45,63),(0,45,63),(0,13,35),range(3),range(8)):
        yield 'swap',State(mode=2,focal=f,saved=saved,index=i,raw=raw,shape=shape,surround=14)
    # Include stale crop selections in an applied output, on film rolls,
    # under either 35 mm flag and outside ordinary still-photo modes.
    for preset in (State(surround=14),State(step=0,surround=14),State(mode=2,focal=63,index=13),
                 State(mode=0,surround=14),State(mode=5,index=10),State(mode=1,step=8)):
        for raw,stock35,still in product(range(3), range(4),(0,0x20,0x21,0x22,0x23,0x24,0x25,0xff)):
            yield 'guards',preset._replace(raw=raw,stock35=stock35,still=still)
        for size in (3,4,255):
            yield 'size',preset._replace(size=size)
        for output,raw in product(range(1,4),(0,2)):
            yield 'output',preset._replace(applied=output,size=int(output==1),raw=raw)
        for fmt in range(1,9):
            yield 'roll',preset._replace(roll=fmt)

def run_slot(build, slot, lib, baseline):
    from packer.menu_builder import Elf32Image, PRO_MENU_STATE_MAGIC
    from tests.isp_guest import Guest, STOP
    from tests.roll_guest import INPUT, STATE, DIAL, MODE, RAW, SIZE, SHAPE

    file = build / f"gfx100s_pro_slot_{slot}.elf"
    elf = Elf32Image(file)
    sym = elf.syms
    if ("gfx_r323_tele" in sym) == baseline:
        raise RuntimeError(f"Wrong build {slot}: --baseline322 requires NO gfx_r323_tele; "
                           "normal runs require gfx_r323_tele")
    print(f"slot {slot}  {file.name}  sha256 {hashlib.sha256(elf.raw).hexdigest()}",flush=True)
    guest = Guest(lib,b"\0",b"\0",card=None,hooks=False)
    try:
        # After Guest's tiny bootstrap, allow execution only on pages
        # containing the application's allocated executable sections.
        lib.uc_mem_protect.argtypes = [C.c_void_p,C.c_uint64,C.c_size_t,C.c_uint32]
        guest.ok(lib.uc_mem_protect(guest.uc,0,0x10000000,3))
        exec_pages = set()
        for sec in elf._sections:
            if sec[1] == 1 and sec[2] & 6 == 6 and sec[5]:
                exec_pages.update(range(sec[3]&~4095,sec[3]+sec[5],4096))
        if not exec_pages:
            raise RuntimeError("missing application code")
        for page in sorted(exec_pages):
            if page-4096 not in exec_pages:
                last = page+4096
                while last in exec_pages:
                    last += 4096
                guest.ok(lib.uc_mem_protect(guest.uc,page,last-page,7))
        for lo, hi, off in elf._alloc:
            guest.put(lo,elf.read_va(lo,hi-lo))
        guest.sym = sym
        base = sym[STATE]
        guest.u32(base,PRO_MENU_STATE_MAGIC)
        guest.u8(MODE,3)
        def call(name,*args):
            if sym[name]&~4095 not in exec_pages:
                raise RuntimeError(f"non-executable symbol {name}")
            return guest.run(sym[name],STOP,args,30000)
        # One app-only stub: freeze unrelated menu commits at full press.
        # This does not replace any crop, zoom, lens, geometry or tele code.
        guest.on(sym["gfx_r64_quiet"],lambda *_: 0)
        protect = [guest.watch_writes(a,n) for a,n in
                   [(INPUT,0x5d8),(base,elf.sym_sizes[STATE]),(LENS,32)]
                   + [(sym[k],4) for k in ("s_step","s_prime","s_applied","s_gear","g_r64_roll")]]
        results = Counter()
        digest = hashlib.sha256()
        group_counts = Counter()
        marks = Counter()
        example = {}
        prior = {}
        def put(a,data):
            if prior.get(a) != data:
                guest.put(a,data)
                prior[a] = data
        def u8(a,v):
            put(a,bytes((v,)))
        def u32(a,v):
            put(a,struct.pack("<I",v))
        def check(label,value,target):
            if value != target:
                raise AssertionError(f"{slot} #{results['states']} {group} {state}\n"
                                     f"{label}: actual {value!r}, expected {target!r}")
        def feed(s):
            u8(base+20+DIAL,s.mode)
            u8(base+20+41,s.surround)
            u8(INPUT,s.still)
            u8(INPUT+SIZE,s.size)
            u8(INPUT+RAW,s.raw)
            u8(INPUT+SHAPE,2 if s.shape == 7 else s.shape)
            u8(INPUT+0x52c,s.stock35 & 1)
            u8(INPUT+0x58d,s.stock35 >> 1)
            u32(sym['s_step'],s.step)
            u32(sym['s_gear'],s.gear)
            u32(sym['s_applied'],s.applied)
            u32(sym['s_prime'],((s.focal if s.saved < 0 else s.saved)<<16)|s.index)
            n = (0,36,16,12,10,9,8,6,4)[s.roll]
            u32(sym['g_r64_roll'],(2|(min(s.roll,7)<<6)|(n<<24)) if s.roll else 0)
            name = s.lens or (f"GF{s.focal}mmF2.8 R".encode() if s.focal else b"GF32-64mmF4 R")
            if prior.get(LENS) != name.ljust(32,b'\0'):
                put(LENS,name.ljust(32,b'\0'))
                check('focal',call("gfx_r31_focal"),s.focal)
            wide = (s.roll-5 if s.roll>=7 else int(s.shape==7 and s.raw!=1))
            if prior.get("wide") != wide:
                call("gfx_r64_wide_use",wide)
                check('wide',call("gfx_r64_wide_used"),wide)
                prior["wide"] = wide

        for group,state in matrix():
            s = state
            results["states"] += 1
            group_counts[group] += 1
            feed(s)
            # The wide option pauses in RAW-only settings. The JPEG tests
            # exercise the actual wide use. A paused view uses the base 16:9.
            ref = s._replace(shape=2) if s.shape==7 and s.raw==1 else s
            want, label, width, expected_tele = expected(ref)
            own = call("gfx_r64_frame")
            check("frame",own,want)
            zoom = call("gfx_r64_zoom100")
            check("zoom",zoom,label)
            if not baseline:
                tele = call("gfx_r323_tele")
                check("tele",tele,expected_tele)
                results["tele_true"] += tele
                if s.raw == 1:
                    results["raw_only_checked"] += 1
                if s.raw == 2 and tele:
                    results["raw_plus_jpeg_true"] += 1
            # Compute the actual source only for modeled still JPEG geometry.
            # No synthetic full-geometry JPEG in 35 mm, RAF-only or invalid sizes.
            actual_width = 0
            if width is not None:
                u8(JOB+0x8d8,s.size)
                call("gfx_r64_crop_event",1)
                check("press",guest.w32(sym["s_next"]),want)
                call("gfx_r64_photo",JOB)
                check("shot",call("gfx_r64_window",JOB),want)
                guest.put(RECT,PACK.pack(*SRC))
                call("r5_window",RECT,JOB,0)
                rect = PACK.unpack(guest.get(RECT,PACK.size))
                actual_width = rect[2]
                h = width*3//4
                check("JPEG source",rect,(SRC[0]+FULL-width,SRC[1]+HEIGHT-h,width,h))
                if not baseline:
                    check("tele versus measured source",tele,int(2*actual_width<=FULL))
                results["jpeg_windows"] += 1
                if not own and actual_width != FULL:
                    results["legacy_windows"] += 1
                if group=="boundary":
                    marks[actual_width] += 1
                if group=="prime" and s.focal==63 and s.index==13 and not s.size:
                    example[(s.shape,s.mode)] = actual_width
            elif expected_tele:
                raise AssertionError("invalid crop oracle")
            if any(protect):
                raise AssertionError(f"unexpected guest setting write during {group} {s}")
            digest.update(PACK.pack(own,zoom,actual_width,expected_tele))
        if set(marks) != {5792,5808,5824,5840,5856}:
            raise AssertionError(f"missing boundary witnesses {marks}")
        check("GF63 100mm equivalents",(example[0,2],example[1,2],example[1,5]),(5792,11648,5792))
        print(" groups",dict(group_counts))
        print(" measured near-2x JPEG sources",dict(sorted(marks.items())))
        print(" GF63 -> 100mm equivalent, 4:3/25MP, 3:2/25MP, 3:2/12MP =",
              example[0,2],example[1,2],example[1,5])
        print(" checks",dict(results))
        print(" geometry + reference-class digest",digest.hexdigest(),flush=True)
        return dict(results),digest.hexdigest()
    finally:
        guest.ok(lib.uc_close(guest.uc))

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build",type=Path,help="build directory or its _build subdirectory")
    parser.add_argument("--source",required=True,type=Path,help="project root, work or main")
    parser.add_argument("--lib",type=Path,default=os.environ.get("GFX_UNICORN_LIB"),
                        help="Unicorn 2 shared library (defaults to GFX_UNICORN_LIB)")
    parser.add_argument("--baseline322",action="store_true",help="no V3.30 classifier; V3.22 geometry only")
    args = parser.parse_args()
    root = args.source.resolve()
    candidates = (root,root/"main",root/"work"/"main")
    source = next((p for p in candidates if (p/"tests"/"isp_guest.py").is_file()),None)
    if not source:
        parser.error("source must contain main/tests/isp_guest.py or tests/isp_guest.py")
    if not args.lib or args.lib.suffix == ".a" or not args.lib.is_file():
        parser.error("specify a local Unicorn 2 shared library")
    sys.path.insert(0,str(source))
    for key in ("GFX_STOCK_RAM","GFX_DAT","GFX_CFGDATA","GFX_ROOM_NOISE"):
        os.environ.pop(key,None)
    from tests.isp_guest import library
    lib = library(args.lib.resolve(),Path.cwd())
    lib.uc_close.argtypes = [C.c_void_p]
    build = args.build.resolve()
    if (build/"_build").is_dir():
        build /= "_build"
    print("GEOMETRY BASELINE V3.22 (NO tele test)" if args.baseline322 else
          "V3.30 APP TELE TEST (no hardware, AE or menu-storage checks)")
    a,b = [run_slot(build,s,lib,args.baseline322) for s in "ab"]
    if a != b:
        raise AssertionError("A/B classifications or geometry differed")
    print("PASS A/B", "V3.22 geometry only" if args.baseline322 else "V3.30 geometry and gfx_r323_tele")

if __name__ == "__main__":
    main()

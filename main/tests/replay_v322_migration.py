#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise real builds of V3.21, V3.22 or V3.23 and V3.30 against the same simulated card.
The old and new replay libraries run in separate Python processes. Only pairs
of synthetic 512-byte records cross the process boundary. No camera I/O.
"""
import argparse
from contextlib import contextmanager
import ctypes as C
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zlib

SOURCE = Path(__file__).resolve().parents[2]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('card',type=Path)
parser.add_argument('--legacy-work',type=Path,required=True)
parser.add_argument('--legacy-card',type=Path,required=True)
parser.add_argument('--exchange',type=Path,help=argparse.SUPPRESS)
parser.add_argument('--write',action='store_true',help=argparse.SUPPRESS)
args = parser.parse_args()
if not __debug__: parser.error('enable assertions')
if not args.exchange:
    with tempfile.TemporaryDirectory() as folder:
        for side in (['--write'],[]):
            subprocess.run([sys.executable,'-Bu',str(Path(__file__).resolve()),*sys.argv[1:],
                            '--exchange',folder,*side],check=True)
    raise SystemExit(0)
old = args.write
project = args.legacy_work if old else SOURCE
card = args.legacy_card if old else args.card
version = json.loads((card / 'manifest.json').read_bytes())['version']
prev = json.loads((args.legacy_card / 'manifest.json').read_bytes())['version']
assert prev in ('3.21', '3.22','3.23') and version == (prev if old else '3.30'), (prev, version)
sys.path.insert(0,str((project/'main').resolve()))
from tests import replay_v30 as t
if version != '3.21':
    from tests import replay_v322_dates as cur
root = args.exchange
ram = Path(os.environ['GFX_STOCK_RAM']).read_bytes()
cases=[((z,0,0,0),p,n) for (z,p,n) in
       ((0,0,0),(1,0,1),(12,0,7),(13,3,1),(18,1,7),(27,2,0))]
if prev in ('3.22','3.23'):
    # Each date-back pattern, information set and daylight-saving option,
    # all 27 printable zones. The closing job exercises both paths.
    cases.extend((((i%27)+1,i,(i*7+3)%10,(i//2)%3),i%4,(i*5+1)%8) for i in range(30))
with tempfile.TemporaryDirectory() as tmp:
    uc=t.library(os.environ['GFX_UNICORN_LIB'],tmp)
    uc.uc_close.argtypes=[C.c_void_p]
    @contextmanager
    def camera(slot,files=()):
        c=(t.Stock if version=='3.21' else cur.Camera)(uc,ram,card,slot,files)
        try:
            c.start()
            c.pump(t.SETTLE)
            yield c
        finally: c.g.ok(c.release_guest())
    def snap(c):
        parts=[c.files[t.A],c.files[t.B]]
        for x in parts:
            assert len(x)==512 and not any(x[80:])
            assert struct.unpack_from('<I',x,76)[0]==zlib.crc32(x[:76])
        return b''.join(parts)
    def unpack(buf):
        assert len(buf)==1024
        return {t.A:buf[:512],t.B:buf[512:]}
    def continue_roll(c,style,p,used):
        assert c.roll() and c.frames()==used
        if not old:
            cur.locked(c,style)
            assert cur.saved(c)==cur.NONE
            assert c.g.call(c.g.sym['gfx_r31_process'],12)==p
        assert c.photo() and t.of_roll(c.taken[-1])
        if not old:
            cur.note(c,t.JOB,style)
        if used<7:
            t.menu(c,(t.ROLL,t.EXIT))
            t.menu(c,(t.ROLL,t.CONFIRM))
        assert not c.roll()
        return snap(c)
    for slot in 'ab':
        for i,(style,p,used) in enumerate(cases):
            file=root/(slot+str(i)+'.pair')
            if old:
                with camera(slot) as c:
                    if version=='3.21':
                        t.menu(c,(t.FILM,5),(t.FORMAT,6),(t.DATE,style[0]),(50,p),(t.ROLL,t.LOAD))
                    else:
                        cur.start(c,style,p)
                        cur.locked(c,style)
                    for j in range(used): assert c.photo()
                    active=snap(c)
                    closed=continue_roll(c,style,p,used)
                    with file.open('xb') as out:
                        out.write(active+closed)
            else:
                data=file.read_bytes()
                assert len(data)==2048
                with camera(slot,unpack(data[:1024])) as c:
                    got=continue_roll(c,style,p,used)
                    assert got==data[1024:],[(a,b,j) for j,(a,b) in enumerate(zip(got,data[1024:])) if a!=b][:12]
                with camera(slot,unpack(data[1024:])) as c:
                    assert not c.roll() and not c.writes() and c.key(t.PLAY)==t.PLAY
            print('PASS',card.name,slot,'date',style,'development',p,'start',used)
    print('PASS', f'{prev} simulated 512-byte SD record pairs produced' if old else f'3.30 restored original {prev} SD pairs across both ARM slots, exact persistence and no stale restart')

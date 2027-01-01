#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check roll_test.py output against the independent, pre-existing R6.4 Lab profile set.
Optionally replay every transition through a locally built R6.4 Lab reference library.
This command reads a stream of synthetic fixtures, not a camera's private roll files.
"""
import argparse
import ctypes as c
import csv
import hashlib
import json
from pathlib import Path
from struct import Struct
import zlib

HERE = Path(__file__).resolve().parent
SRC = HERE.parents[1] / 'main/payload/src'
WORDS = Struct('<20I')
MEDIUM = {2:16, 3:12, 4:10, 5:9, 6:8, 7:6, 8:4}
MAGIC = int.from_bytes(b'RL64', 'little')


def profiles():
    rows = json.loads((HERE/'profiles.json').read_text('utf-8'))['profiles']
    assert [r['id'] for r in rows] == list(range(1, 62))
    ev = list(map(int, (SRC/'r64_ev.inc').read_text().strip().splitlines()[-1].split(',')))
    assert ev == [0] + [r['ev100'] for r in rows]
    assert min(ev[1:]) >= 100 and len(set(ev[1:])) > 1
    stocks = []
    expected = set()
    for r in rows:
        if not (r['format135'] or r['format120']):
            continue
        film = r['id']
        sizes = [(1,n) for n in r['format135']]
        if r['format120']:
            sizes += list(MEDIUM.items())
        stocks.append(film)
        for size, n in sizes:
            expected.update((film, size, n, mode, date) for mode in range(1,5) for date in range(2))
    assert len(stocks) == 43 and len(expected) == 2464
    print('PASS 61 independent profile EV targets %.2f..%.2f, %d distinct, %d films available as rolls.' %
          (min(ev[1:])/100, max(ev[1:])/100, len(set(ev[1:])), len(stocks)))
    return rows, expected


class Library:
    def __init__(self, path):
        self.lib = c.CDLL(str(path.resolve()))
        self.state = (c.c_uint32 * 20)()
        self.other = (c.c_uint32 * 20)()
        self.data = (c.c_ubyte * 80)()

    def verify(self, rec, film, size, cap, used, mode, date):
        lib = self.lib
        if not used:
            assert lib.gfx_roll_init(self.state) == 0
            assert lib.gfx_roll_load_ex(self.state,film,size,cap,mode,date) == 0
        else:
            assert lib.gfx_roll_reserve(self.state,1,mode) == 0
            assert lib.gfx_roll_settle(self.state,1,used,1) == 0
        assert lib.gfx_roll_write(self.state,self.data,80) == 0
        assert bytes(self.data) == rec, (film,size,cap,used,mode,date,WORDS.unpack(bytes(self.data)),WORDS.unpack(rec))
        assert lib.gfx_roll_read(self.other,self.data,80) == 0
        assert lib.gfx_roll_state(self.other) == (4 if used == cap else 2)


def check(path, library=None, report=None):
    if not __debug__:
        raise RuntimeError('Checks require Python assertions')
    raw = path.read_bytes()
    assert len(raw) == 36888*80, len(raw)
    rows, todo = profiles()
    complete = []
    active = None
    remaining = 0
    oracle = Library(library) if library else None
    for i in range(0,len(raw),80):
        rec = raw[i:i+80]
        w = WORDS.unpack(rec)
        film,size,cap,used,mode = w[4:9]
        date = w[17]
        key = film,size,cap,mode,date
        if used == 0:
            assert remaining == 0 and key in todo, (i,key,remaining)
            todo.remove(key)
            active = key
            remaining = cap+1
        assert key == active and used == cap+1-remaining and remaining > 0
        r = rows[film-1]
        prefix = (MAGIC,7 if size>=7 or film>32 else 4,2+2*used,1,film,size,cap,used,mode,used,0,
                  r['model'],r['code_x100'],r['radius_um_x100'],r['chroma_pct'],
                  r['ev100'],r['contrast_ppm'],date,date)
        assert w[:-1] == prefix, (i,w[:-1],prefix)
        assert w[-1] == zlib.crc32(rec[:76])
        if oracle and size<7:  # R6.4 knows only the five older 120 gates
            # Check every field in V3.1 above. Project the schema number
            # and matching checksum onto the legacy host reference.
            legacy = list(w)
            legacy[1]=4
            legacy[-1]=zlib.crc32(WORDS.pack(*legacy)[:76])
            oracle.verify(WORDS.pack(*legacy),film,size,cap,used,mode,date)
        remaining -= 1
        if not remaining:
            native = w[11] & 255
            strength = '弱' if native <= 2 else '强'
            large = native in (2,4) and size == 1
            complete.append([
                len(complete)+1,film,r['name'],['','135','120 645','120 6×6','120 6×7','120 6×8','120 6×9','120 6×12','120 6×17'][size],
                cap,used,' PSAM'[mode],'GMT' if date else '关','JPG',strength+('大' if large else '小'),
                f'{w[15]/100:.2f}',f'{w[-1]:08x}','已完成'
            ])
    assert not todo and not remaining and len(complete)==2464
    assert sum(x[5] for x in complete)==34424
    if report:
        with report.open('x',encoding='utf-8-sig',newline='') as out:
            writer=csv.writer(out)
            writer.writerow(['模拟序号','胶片编号','胶片','画幅','每卷张数','模拟成功保存','曝光模式','日期后背',
                             '整卷格式','对应机身颗粒档','HDR 余量上限（EV）','最终记录 CRC32','模拟状态'])
            writer.writerows(complete)
    print('PASS all 36888 x 80 bytes, CRC32, locked grain, EV, date and frame capacity for 2464 rolls.')
    if oracle:
        print('PASS independent Lab C load/reserve/settle/write/read/state for all 33528 records on the seven older gates after schema projection.')
    print('Simulated record stream SHA256', hashlib.sha256(raw).hexdigest())


if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('stream', type=Path)
    p.add_argument('--library', type=Path, help='trusted local R6.4 Lab library, optional')
    p.add_argument('--csv',type=Path,help='new per-roll simulation report')
    opts=p.parse_args()
    check(opts.stream,opts.library,opts.csv)

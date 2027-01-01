#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Measure the red layer and the spill outside each synthetic emitter.

Comparisons pair inputs and kernels before and after the V3.1 adjustment.
This is a numerical probe of the operator, not a measure of film density.
"""
from pathlib import Path
import argparse
import csv
import io
import os
import subprocess
import tempfile

ROOT=Path(__file__).resolve().parent
if not __debug__:
    raise SystemExit('Requires assertions')

STOCKS={46:'CineStill 50D',47:'CineStill 400D',12:'CineStill 800T'}
GATES=('普通全画面','135','645','6×6','6×7','6×8','6×9','6×12','6×17')
LIGHTS=('白灯','暖灯','红色光条','绿色光条','中等亮斑','纯蓝亮斑','暗灰亮斑','均匀亮面')


def acquire(sanitize):
    with tempfile.TemporaryDirectory() as td:
        exe=Path(td)/'lamps'
        command=[os.environ.get('HOST_CC','cc'),'-std=gnu11','-O2','-Wall','-Wextra',
                 '-Werror','-Wno-unused-function','-fno-strict-aliasing']
        if sanitize:
            command+=['-fsanitize=address,undefined','-fno-sanitize-recover=all','-fno-omit-frame-pointer','-no-pie']
        subprocess.run([*command,'-I',ROOT.parents[1]/'main/tests',ROOT/'halation31.c','-lm','-o',exe],check=True)
        return subprocess.check_output([exe],text=True)


def check(raw):
    records=[tuple(map(int,r)) for r in csv.reader(io.StringIO(raw))]
    data={r[:5]:r[5:] for r in records}
    assert len(data)==len(records)==2592
    header=['编号','模拟胶片','画幅','合成光源','条件数','调整前红通道增量和','调整后红通道增量和',
            '红通道变化（%）','调整前光源外红通道增量和','调整后光源外红通道增量和',
            '光源外变化（%）','最小外围变化（%）','最大外围变化（%）',
            '调整前绿通道增量和','调整后绿通道增量和','调整前红通道影响点数','调整后红通道影响点数']
    rows=[header]
    for film,name in STOCKS.items():
        old=new=0
        changes=[]
        for gate,kind in enumerate(GATES):
            for field,lamp in enumerate(LIGHTS):
                series=[data[film,gate,dr,wb,field] for dr in range(4) for wb in range(3)]
                assert all(len(v)==10 for v in series)
                a,b,c,d,e,f,g,h,_,_=map(sum,zip(*series,strict=True))
                if field<5:
                    assert all(0<ext<ext2<=1.10*ext and 0<u<v<=1.10*u and 0<p<q<=1.10*p
                               and ext<=u and ext2<=v and 0<x<=y<=1.10*x and 0<s<=t<=1.10*s
                               for u,v,ext,ext2,p,q,x,y,s,t in series)
                    values=[v[3]/v[2] for v in series]
                    ratios=[b/a,d/c,min(values),max(values)]
                    delta,spill,lo,hi=(f'{(v-1)*100:.5f}' for v in ratios)
                    old+=c
                    new+=d
                    changes.extend(values)
                else:
                    assert not any(any(v) for v in series)
                    delta=spill=lo=hi=''
                rows.append([film,name,kind,lamp,12,a,b,delta,c,d,spill,lo,hi,e,f,g,h])
        assert len(changes)==540
        print(f'{name} relative exterior red sum {new/old:.8f}, range {min(changes):.8f}..{max(changes):.8f}')
    assert len(rows)==217 and all(len(r)==len(header) for r in rows)
    return rows


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--csv',type=Path,required=True)
    ap.add_argument('--raw',type=Path,help='also save the 2592 numerical records')
    ap.add_argument('--sanitize',action='store_true')
    opt=ap.parse_args()
    raw=acquire(opt.sanitize)
    if opt.raw:
        opt.raw.write_text(raw,encoding='ascii')
    rows=check(raw)
    with opt.csv.open('w',encoding='utf-8-sig',newline='') as out:
        csv.writer(out).writerows(rows)
    print('PASS 1620 light pairs, 972 non-glowing controls. Native red and spill, three stocks, nine gates, four gains, three balance ratios, eight fields')


if __name__=='__main__':
    main()

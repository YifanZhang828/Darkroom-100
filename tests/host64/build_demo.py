#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compile the standalone desktop demo source exported by export_demo.py."""
import argparse
import base64
import json
import os
from pathlib import Path
import subprocess
import tempfile

HERE=Path(__file__).resolve().parent

def build(output,check=False):
    if not (HERE/'desk.c').is_file():
        raise SystemExit('请在导出的试用页源码目录中运行。项目中请用 make_desk.py。')
    with tempfile.TemporaryDirectory() as tmp:
        if check:
            case=Path(tmp)/'test'
            subprocess.run([os.environ.get('HOST_CC','cc'),'-O2','-DDESK_CHECK=1','-std=c11',
                            '-fno-strict-aliasing','desk.c','r31_develop.c','-o',case],cwd=HERE,check=True)
            subprocess.run([case],cwd=tmp,check=True)
        wasm=Path(tmp)/'photo.wasm'
        sources=['desk.c','r31_develop.c','finish.c','r5_films.c','grain.c','halation.c','roll.c','controls.c']
        subprocess.run([os.environ.get('WASM_CC','clang'),'-std=c11','-fno-strict-aliasing','-I.',
                        '-Werror','-Wall','-Wextra','-Wno-unused-function','-Wno-unused-variable',
                        '--target=wasm32','-DGFX_DESK31','-O3','-ffp-contract=off','-fno-math-errno','-nostdlib',
                        '-ffreestanding','-fno-builtin','-Wl,--no-entry,--export-memory,--strip-all,'+
                        '--initial-memory=8912896,--max-memory=8912896',*sources,'-o',wasm],
                       cwd=HERE,check=True)
        data=json.loads((HERE/'tables.json').read_text('utf-8'))
        data['WASM']=base64.b64encode(wasm.read_bytes()).decode('ascii')
    page=(HERE/'desk.html.in').read_text('utf-8')
    for key in ('WASM','PAPER','PROFILES','ZONES'):
        tag='__'+key+'__'
        if page.count(tag)!=1: raise ValueError(tag)
        page=page.replace(tag,json.dumps(data[key],ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c'))
    with output.open('x',encoding='utf-8',newline='\n') as f:
        f.write(page)
    print('Created',output.name,output.stat().st_size,'bytes.')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('output',type=Path)
    p.add_argument('--check',action='store_true',help='also run native control and date tests')
    a=p.parse_args()
    build(a.output,a.check)

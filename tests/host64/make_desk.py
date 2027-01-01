#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Create a single, offline HTML test bench. No server, privileges or device."""
import argparse
import base64
import json
from pathlib import Path
import re
import tempfile
import sys
from desk import compile_engine,HERE,SRC
from look_proof import tones,styles

def tables():
    data=json.loads((HERE/'profiles.json').read_text('utf-8'))['profiles']
    profiles=[{k:v for k,v in r.items() if k in ('id','name','tag','format135','format120','ev100','native')}
              for r in data]
    assert [r['tag'] for r in profiles]==[s.code for s in styles.LOOKS]
    for r,s in zip(profiles,styles.LOOKS):
        r['note']=s.chinese[1]
    names=re.findall(r'^ZONE\("([^"]+)",\s*"([^"]+)"', (SRC/'r64_zones.inc').read_text(),re.M)
    sys.path.insert(0,str(SRC.parents[1]))
    from packer.zh_menu import ZH
    cities=['GMT' if key=='GMT' else ZH[key] for key,caption in names]
    assert len(names)==len(cities)==27
    zones=['关闭']+[f'{city} · {re.search(r"[A-Z]{3,4}(?: / [A-Z]{3,4})?$",caption)[0]}' if i else '固定 GMT · 全年不变'
                    for i,(city,(_,caption)) in enumerate(zip(cities,names))]
    paper=base64.b64encode(tones().tobytes()).decode('ascii')
    return {'PAPER':paper,'PROFILES':profiles,'ZONES':zones}


def build(out):
    data=tables()
    with tempfile.TemporaryDirectory() as d:
        wasm=Path(d)/'photo.wasm'
        compile_engine(wasm,True)
        b64=base64.b64encode(wasm.read_bytes()).decode('ascii')
    page=(HERE/'desk.html.in').read_text('utf-8')
    for key,val in {'WASM':b64,**data}.items():
        tag='__'+key+'__'
        assert page.count(tag)==1
        page=page.replace(tag,json.dumps(val,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c'))
    with out.open('x',encoding='utf-8') as f:
        f.write(page)
    print('Created',out.name,out.stat().st_size,'bytes, 0 linked assets.')

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('output',type=Path)
    build(ap.parse_args().output)

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Build a self-contained, two-stock print comparison without camera files."""
import argparse,base64,json,tempfile
from pathlib import Path
from make_desk import HERE,compile_engine,tables,styles
from catalog import LABELS

def catalogue():
    source=json.loads((HERE/'profiles.json').read_text('utf8'))['profiles']
    for p,f,labels in zip(source,styles.LOOKS,LABELS,strict=True):
        i=p['id']
        assert p['tag']==f.code==labels[0]
        p.update(note=labels[4],hint=labels[6],paper='#'+f.paper,ink='#'+f.ink,accent='#'+f.accent,
                 mono=f.is_bw,kind='digital' if not p.get('model') else 'bw' if f.is_bw else
                 'cine' if not p.get('native') else 'slide' if i in (4,6,41,42,43,44,45) else 'negative')
    assert len(source)==61 and sum(r['kind']=='digital' for r in source)==9
    assert sum(r['mono'] for r in source)==21
    return source

def build(out):
    data=tables()
    with tempfile.TemporaryDirectory() as d:
        file=Path(d)/'compare.wasm'
        compile_engine(file,True)
        b64=base64.b64encode(file.read_bytes()).decode('ascii')
    page=(HERE/'atlas.html.in').read_text('utf8')
    for key,item in [('PROFILES',catalogue()),('PAPER',data['PAPER']),('WASM',b64)]:
        token='__'+key+'__'
        assert page.count(token)==1
        page=page.replace(token,json.dumps(item,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c'))
    with out.open('x',encoding='utf8') as f:f.write(page)
    print('Created',out.name,out.stat().st_size,'bytes, no linked assets.')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('out',type=Path)
    build(p.parse_args().out)

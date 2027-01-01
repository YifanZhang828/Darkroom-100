#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compare the native noise operator in synthetic flat fields.
Each pair uses identical scene, coordinates, and fixed seed. Coverage is
a count of 2x2 cells above half the original standard deviation. No JPEG,
automatic white balance, sensor noise or optical measurements are implied.
"""
from pathlib import Path
import argparse,tempfile,csv,json,os,subprocess
V=Path(__file__).resolve().parent
if not __debug__: raise SystemExit('Assertions required')
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--csv',type=Path,required=True)
parser.add_argument('--sanitize',action='store_true')
options=parser.parse_args()
OUT=options.csv
stocks=json.loads((V/'profiles.json').read_text())['profiles']
with tempfile.TemporaryDirectory() as d:
    exe=Path(d)/'probe'
    args=[os.environ.get('HOST_CC','cc'),'-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-function','-O2','-fno-strict-aliasing']
    if options.sanitize:args+=['-fsanitize=address,undefined','-fno-sanitize-recover=all','-fno-omit-frame-pointer','-no-pie']
    subprocess.run([*args,'-I',V.parents[1]/'main/tests',V/'scene31.c','-lm','-o',exe],check=True)
    records='\n'.join(' '.join(map(str,[s['id'],s['code_x100'],s['radius_um_x100'],s['chroma_pct'],s['model']>>8&255,s['level_delta']])) for s in stocks if s.get('model'))
    values=subprocess.check_output([exe],input=records+'\n',text=True)
fields='film process scene seed before after threshold sd0 sd1 mean red0 red1 blue0 blue1 h v'.split()
rows=[{k:float(x) if j>=7 else int(x) for j,(k,x) in enumerate(zip(fields,r,strict=True))}for r in csv.reader(values.splitlines())]
assert len(rows)==len(set((t['film'],t['process'],t['scene'],t['seed']) for t in rows))==5824
for t in rows:
    for key in ('sd','red','blue'):t[key]=t[key+'1']/t[key+'0']
    t['count']=t['after']/t['before']
    t['bias']=abs(t['mean'])/t['sd1']
    t['isotropy']=abs(t['h']-t['v'])
with OUT.open('x',newline='') as f:
    handle=csv.DictWriter(f,list(rows[0]));handle.writeheader();handle.writerows(rows)
for key in ('sd','red','blue','count','bias','isotropy'):
    values=[(r[key],r['film'],r['process'],r['scene'],r['seed'])for r in rows]
    print(key,min(values),max(values))
for r in rows:
    assert all(.90<=r[k]<=1.10 for k in ('sd','red','blue','count')),r
    assert r['bias']<.07 and r['isotropy']<.06,r
print('PASS 5824 paired synthetic flat-field runs, 32768 cells each. 7 fields x 4 treatments x 4 seeds x 52 emulsions')

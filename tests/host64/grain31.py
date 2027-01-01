#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Synthetic grain response, bias, density correlation, bounds and interrupted writes."""
import argparse,csv,os,json,subprocess,tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
KEYS='film format treatment spread dye mean sd horizontal vertical between dye_sd signature'.split()

def main():
    if not __debug__: raise SystemExit('Assertions required')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--csv',type=Path)
    parser.add_argument('--sanitize',action='store_true')
    opts=parser.parse_args()
    films={p['id']:p for p in json.loads((HERE/'profiles.json').read_text())['profiles'] if p.get('model')}
    assert len(films)==52
    inputs=[]
    for i,p in films.items():
        mask=(1 if 24 in p['format135'] else 0)|(2 if 36 in p['format135'] else 0)|(4 if p['format120'] else 0)
        fields=i,p['code_x100'],p['radius_um_x100'],p['chroma_pct'],p['model']>>8&255,mask
        inputs.append(' '.join(map(str,fields))+'\n')
    with tempfile.TemporaryDirectory() as path:
        exe=Path(path)/'probe'
        flags=['-std=gnu11','-O2','-fno-strict-aliasing','-Wall','-Wextra','-Werror','-Wno-unused-function']
        if opts.sanitize:
            flags+=['-O1','-g','-fno-omit-frame-pointer','-fsanitize=address,undefined','-fno-sanitize-recover=all','-no-pie']
        subprocess.run([os.environ.get('HOST_CC','cc'),*flags,HERE/'grain31.c','-lm','-o',exe],check=True)
        lines=subprocess.check_output([exe],text=True,input=''.join(inputs)).splitlines()
    assert lines[:2]==['LEASE OK','LIMITS OK 1310720']
    print('PASS every 16-bit level x 4 DR gains x 5 families, clipped channels, strip continuity, missing rows, refused or lost ownership')
    by={}
    rows=list(csv.DictReader(lines[2:],fieldnames=KEYS))
    for v in rows:
        i,j,k=key=tuple(int(v[z]) for z in KEYS[:3])
        assert key not in by and i in films and 0<=j<=8 and 0<=k<4
        data={z:float(v[z]) for z in KEYS[3:]}
        by[key]=data
        assert .01<data['sd']<1200
        assert -.02<data['horizontal']<.70 and -.02<data['vertical']<.70,(key,data)
        assert bool(data['dye_sd'])==(i<25 or 33<=i<=48)
    for i,p in films.items():
        for j in range(9):
            if not (not j or (p['format135'] if j==1 else p['format120'])):
                assert (i,j,0) not in by
                continue
            s=[by[i,j,k]['sd'] for k in (1,0,2,3)]
            assert all(a<b for a,b in zip(s,s[1:])),(i,j,s)
        if p['format120']:
            for k in range(4):
                assert by[i,8,k]['sd']<by[i,2,k]['sd']<by[i,0,k]['sd']
                assert by[i,8,k]['spread']<=by[i,2,k]['spread']<=by[i,0,k]['spread']
    for low,high in ((54,56),(49,51),(33,34),(46,12),(59,60),(57,58),(28,55),(41,44)):
        assert by[low,0,0]['sd']<by[high,0,0]['sd']
        assert by[low,0,0]['horizontal']<by[high,0,0]['horizontal']
    assert len(by)==(52+43+35*7)*4,len(by)
    print('PASS',len(by),'grain responses at gray 128, 98304 cells per configuration.')
    print('Max absolute linear mean / sd %.6f, largest inter-frame correlation %.6f.'%(
        max(abs(d['mean']/d['sd']) for d in by.values()),max(abs(d['between']) for d in by.values())))
    if opts.csv:
        with opts.csv.open('x',newline='') as f:
            out=csv.DictWriter(f,fieldnames=KEYS)
            out.writeheader()
            out.writerows(rows)
if __name__=='__main__':main()

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Paired V3.1 emulsion checks on synthetic Bayer values."""
import argparse,csv,hashlib,json,os,subprocess,tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
FIELDS=('film gate treatment brightness threshold old_count new_count old_sd new_sd '
        'old_mean new_mean old_h new_h old_v new_v old_chroma new_chroma '
        'old_signature new_signature').split()


def main():
    if not __debug__: raise SystemExit('Assertions required')
    parser=argparse.ArgumentParser()
    parser.add_argument('--csv',type=Path)
    parser.add_argument('--emulsion',type=Path)
    opts=parser.parse_args()
    stock=[i for i in json.loads((HERE/'profiles.json').read_text())['profiles'] if i.get('model')]
    assert len(stock)==52
    probes=[]
    for s in stock:
        mask=bool(s['format135'])+4*s['format120']
        row=s['id'],s['code_x100'],s['radius_um_x100'],s['chroma_pct'],s['model']>>8&255,mask,s['level_delta'],s['radius_delta'],s['activity_q10']
        probes.append(' '.join(map(str,row))+'\n')
    with tempfile.TemporaryDirectory() as path:
        exe=Path(path)/'test'
        flags=['-std=gnu11','-O2','-fno-strict-aliasing','-Wall','-Wextra','-Werror','-Wno-unused-function']
        subprocess.run([os.environ.get('HOST_CC','cc'),*flags,HERE/'grain_pairs.c','-lm','-o',exe],check=True)
        lines=subprocess.check_output([exe],text=True,input=''.join(probes)).splitlines()
    rows=list(csv.DictReader(lines,fieldnames=FIELDS))
    assert len(rows)==2088
    keys=set()
    control=[]
    native=[]
    for z in rows:
        key=tuple(map(int,(z['film'],z['gate'],z['treatment'],z['brightness'])))
        assert key not in keys
        keys.add(key)
        if key[-1]==128:
            control.append(z['old_signature'])
            native.append(z['new_signature'])
        for name in ('count','sd','chroma'):
            a,b=float(z['old_'+name]),float(z['new_'+name])
            assert a and b or not a and not b
            z['relative_'+name]=round(b/a,7) if a else 1.
        assert abs(float(z['new_mean']))<=float(z['new_sd'])*.02
    assert len(native)==len(control)==1360
    digest=hashlib.sha256(('\n'.join(control)+'\n').encode('ascii')).hexdigest()
    assert digest=='cf0d2df9ed1e0c6e9156f1118f3c615597ccf26149ac720d273ba16e7e84ba80',digest
    print('PASS 1360 recovered texture signatures match the frozen originals')
    if opts.emulsion:
        other=list(csv.DictReader(opts.emulsion.open()))
        assert [z['signature'] for z in other]==native
        print('PASS 1360 native emulsion fingerprints match the current single-pass test')
    if opts.csv:
        with opts.csv.open('x',newline='') as file:
            out=csv.DictWriter(file,fieldnames=list(rows[0]))
            out.writeheader()
            out.writerows(rows)
    for name in ('count','sd','chroma'):
        v=[(z['relative_'+name],z['film'],z['gate'],z['treatment'],z['brightness']) for z in rows]
        print(name,min(v),max(v))
    for z in rows:
        for name in ('count','sd','chroma'):
            assert .9<=z['relative_'+name]<=1.10,z
        if z['brightness']=='128':
            assert z['relative_count']>=1. and z['relative_sd']>1.,z
    print('PASS 2088 paired linear texture comparisons, 98304 positions each, 52 stocks and a 15-step exposure sweep')


if __name__=='__main__':
    main()

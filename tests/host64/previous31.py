#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Direct comparison with the 32 original V3.0 reference print models."""
from pathlib import Path
import argparse,sys,os,subprocess,hashlib,csv,json,tempfile,zipfile
import numpy as np

p=argparse.ArgumentParser()
p.set_defaults(src=Path(__file__).resolve().parents[2])
p.add_argument('old',type=Path,help='V3.0 source archive')
p.add_argument('--csv',type=Path,required=True,dest='out')
args=p.parse_args()
sys.path.insert(0,str(args.src/'tests/host64'))
from calibrate31 import styles,curves,TRIM,table,measured,ratio,lab,SKIN,AXIS,REF
oldsha='703b25660774b27506657a33ca1258e203431eeff297b703cc35925eb309ca7f'
if not __debug__ or hashlib.sha256(args.old.read_bytes()).hexdigest()!=oldsha:
    raise SystemExit('This optional check needs the original project V3.0 source archive and enabled assertions')
original=r"""
import styles,curves,numpy as np,hashlib,json
m=hashlib.sha256();n=hashlib.sha256()
for q in styles.LOOKS:
    m.update(styles.lut_bytes(q))
    m.update(curves.knots(q,np.asarray(curves.HN_X)).tobytes())
    n.update(curves.neutral(q,np.linspace(0.,1.,4097)).astype('<f8').tobytes())
print(m.hexdigest(),n.hexdigest())
"""
with tempfile.TemporaryDirectory() as folder,zipfile.ZipFile(args.old) as z:
    for f in ('anchors.json','styles.py','curves.py','catalog.py','natural.py'):
        Path(folder,f).write_bytes(z.read('GFX100S-V3.0-Source/lab/looks/'+f))
    legacy=json.loads(z.read('GFX100S-V3.0-Source/tests/host64/profiles.json'))['profiles']
    wanted=subprocess.check_output([sys.executable,'-EB','-c',original],cwd=folder,text=True).strip().split()
profiles=json.loads((args.src/'tests/host64/profiles.json').read_text())['profiles']
frozen=json.loads((args.src/'lab/looks/legacy31.json').read_text())
assert len(legacy)==len(frozen)==32
# Original look constructor + no V3.1 shoulder. Explicitly check against the
# original archive: all 4096 LUT entries, RGB control points, and 4097 samples.
assert all(f.code not in curves.BASE_SHOULDER for f in styles.UNTRIMMED[:32])
m=hashlib.sha256();n=hashlib.sha256()
out=[]
for i,(old,basis,before,after,now) in enumerate(zip(legacy,frozen,styles.UNTRIMMED[:32],styles.LOOKS[:32],profiles[:32],strict=True),1):
    assert old.items()<=basis.items()
    assert before.code==after.code==old['tag']==now['tag']
    assert old['id']==now['id']==i
    blob,knots=table(before,True)
    m.update(blob);m.update(knots);n.update(curves.neutral(before,AXIS,original=True).astype('<f8').tobytes())
    new,levels=table(after,False)
    a=measured(before,True,blob); b=measured(after,False,new)
    comp=[ratio(a[k],b[k]) for k in ('paper','dye','wb')]
    strength=np.sqrt(np.mean(np.square(comp[:2 if after.is_bw else 3])))
    de=np.linalg.norm(lab(a['plate'])-lab(b['plate']),axis=-1)
    gray_change=255*(b['neutral']-a['neutral'])
    skin=de[:,11**3:11**3+len(SKIN)]
    cast=np.max(abs(b['wb_axis']-a['wb_axis']))*255
    white=np.ptp(b['wb_axis'][-32:],axis=1).max()*255
    sat=[np.mean(np.any((q['plate']<=0)|(q['plate']>=1),axis=-1))*100 for q in (a,b)]
    gmask=old.get('model',0)
    physical=int(after.code in TRIM)
    if not physical:
        assert blob==new and knots==levels and strength==1 and not de.any()
    if gmask:assert now['chroma_pct']==old['chroma_pct']
    def percent(k):return 100*(k-1)
    out.append(dict(id=i,tag=after.code,name=now['name'],physical=physical,strength=percent(strength),paper=percent(comp[0]),
       dye=percent(comp[1]),tint=percent(comp[2]),contrast=percent(b['contrast']/a['contrast']),
       shadow=gray_change[410],mid=gray_change[2048],high80=gray_change[3277],high90=gray_change[3686],high95=gray_change[3891],
       tone=np.max(abs(gray_change)),gray_bias=cast,white_spread=white,skin=skin.max(),p95=np.quantile(de,.95),
       peak=de.max(),clip=sat[1]-sat[0],ev0=old['ev100']/100,ev1=now['ev100']/100,
       radius=percent(now['radius_um_x100']/old['radius_um_x100']) if gmask else '',
       gain=percent(now['code_x100']/old['code_x100']) if gmask else ''))
assert [m.hexdigest(),n.hexdigest()]==wanted,(wanted,m.hexdigest(),n.hexdigest())
print('PASS V3.0 archive compared, all 32 LUTs, RGB curves and grey ramps matched:',*wanted)
films=[r for r in out if r['physical']]
assert len(films)==23 and sum(r['radius']!='' for r in films)==14
for r in films:
    assert 0<r['strength']<=10 and 0<r['paper']<=10 and 0<r['dye']<=10
    assert abs(r['contrast'])<=10 and abs(r['tint'])<=10 and r['tone']<1.5
    assert r['white_spread']<1. and r['skin']<2. and r['peak']<4. and r['clip']<.5
for k in ('strength','paper','dye','tint','contrast','tone','gray_bias','skin','p95','peak','clip'):
    u=[(round(float(r[k]),5),r['tag']) for r in films]
    print(k,min(u),max(u))
with args.out.open('x',newline='',encoding='utf-8') as f:
    writer=csv.DictWriter(f,fieldnames=list(out[0]))
    writer.writeheader();writer.writerows(out)
print('PASS 23 legacy films, 9 unchanged digital controls, 7990 synthetic samples each, no real camera images')

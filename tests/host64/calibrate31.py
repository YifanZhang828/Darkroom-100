#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Reconstruct and compare the original and adjusted V3.1 print models.
No camera files. All quantities describe relative models or synthetic
display proofs. No lab measurement of a physical emulsion is implied.
"""
import argparse, csv, hashlib, json, math, sys
from dataclasses import replace
from pathlib import Path

import numpy as np
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT/'lab/looks'))
import styles,curves
from tune31 import TRIM,HALATION,grain
from catalog import cal,TONE_X
from emulsions31 import STOCK

# Original V3.0 controls (01-32) checked against the release archive.
# For the 29 new stocks, use each initial V3.1 pre-trim print response.
# All 61 are included in these hashes.
LUT0="a9d617b9af777e7520a152c535e4b8a9f86798b03cc6ab7e2ecdd8da83e0cc1f"
KNOTS0="965819c2f784ccd9a49f6b94044139b24c2f761126eb7b0f57b62d747a7c1ced"
LUMA=np.array([.26,.64,.10])
GRID=styles.lattice()
AXIS=np.linspace(0.,1.,4097)
REF=np.array(curves.HN_X)/16383.


def rms(x):
    return float(np.sqrt(np.mean(np.square(x))))


def table(look,old):
    cube=styles.lut_bytes(look)
    k=np.rint(curves.neutral(look,REF,original=old).T*16383).astype('<u2')
    assert np.all(np.diff(k.astype('i4'),axis=1)>0)
    assert np.all(k[:,0]==0) and np.all(k[:,-1]==16383)
    return cube,k.tobytes()


def render_nodes(q,data,old):
    # Tone and final chroma are applied to the actual lattice nodes. The
    # same projection is used for both models. Sensor spectral response,
    # camera CCM pipeline and AWB are deliberately not assumed.
    raw=np.frombuffer(data,'<u2').reshape(-1,4)[:,:3]/4095.
    ink=curves.neutral(q,raw,original=old)
    plate=np.stack([ink[:,i,i] for i in range(3)],axis=1)
    sat=0 if q.is_bw else q.chroma()[0]/1109.
    y=(plate@LUMA)[:,None]
    return np.clip(y+(plate-y)*sat,0.,1.)


def lab(rgb):
    # D65/sRGB for a display comparison only. Euclidean distance is CIE76.
    v=np.where(rgb<=.04045,rgb/12.92,((rgb+.055)/1.055)**2.4)
    b=v@np.array([[.4124564,.2126729,.0193339],
                  [.3575761,.7151522,.1191920],
                  [.1804375,.0721750,.9503041]])/np.array([.95047,1,1.08883])
    f=np.where(b>216/24389,np.cbrt(b),b*841/108+4/29)
    x,y,z=np.moveaxis(f,-1,0)
    return np.stack([116*y-16,500*(x-y),200*(y-z)],-1)


# A balanced chart plus residual warm, cool, green and magenta illumination.
# Code-domain multipliers, not simulated spectral illuminants.
CAST=np.array([[1,1,1],[1.065,1.,.895],[.91,1.,1.068],
               [.963,1.041,.977],[1.035,.951,1.018]])
SKIN=np.array([[63,45,37],[91,57,44],[123,81,62],[158,109,82],[190,132,95],
               [211,147,115],[218,162,141],[227,172,151],[232,183,161],[240,205,187]])/255.
SCENE=np.r_[styles.lattice(11),SKIN,np.repeat(np.linspace(0,1,257)[:,None],3,axis=1)]
SHAPES=np.clip(CAST[:,None,:]*SCENE[None,:,:],0,1)
SAMPLES=SHAPES.reshape(-1,3)


def measured(q,old,cube):
    gray=curves.neutral(q,AXIS,original=old)
    y=gray@LUMA
    tint=gray-y[:,None]
    paper=rms(y-AXIS)
    assert np.all(np.diff(gray,axis=0)>0)
    contrast=(y[3072]-y[1024])*2.
    mid=gray[2048]
    wb=rms(tint)
    wb3=np.array([rms(t) for t in np.array_split(tint,3)])
    if q.is_bw:
        assert np.all(gray==gray[:,:1]) and wb<1e-12
        dye=rms(np.array(q.bw)-LUMA)
        wb=0.
    elif q.code=='HN':
        dye=0.
        assert wb<1e-12
        wb=0.
    else:
        raw=np.frombuffer(cube,'<u2').reshape(-1,4)[:,:3]/4095.
        # Remove the common, stock-independent highlight and gamut knee.
        sat=q.chroma()[0]/1109.
        dye=rms((raw-(raw@LUMA)[:,None])*sat-BASE_DYE)
    native=render_nodes(q,cube,old)
    treated=np.stack([np.interp(SAMPLES[:,j],np.linspace(0,1,4097),gray[:,j]) for j in range(3)],axis=1)
    data=styles.apply(q,treated)
    bright=(data@LUMA)[:,None]
    output=np.clip(bright+(data-bright)*(0 if q.is_bw else q.chroma()[0]/1109.),0.,1.)
    # Also measure opposite processing order on a dense independent set.
    direct=styles.apply(q,SAMPLES)
    img=np.stack([np.interp(direct[:,j],AXIS,gray[:,j]) for j in range(3)],axis=1)
    z=(img@LUMA)[:,None]
    rendered=np.clip(z+(img-z)*(0 if q.is_bw else q.chroma()[0]/1109.),0.,1.).reshape(SHAPES.shape)
    assert np.isfinite(rendered).all() and np.isfinite(output).all()
    if q.is_bw:
        assert np.ptp(rendered,axis=-1).max()==0 and np.ptp(native,axis=-1).max()==0
    return dict(paper=paper,wb=wb,dye=dye,contrast=contrast,mid=mid,cast=wb3,
                wb_axis=tint,neutral=y,plate=rendered,alternate=output,native=native)


def flat_dye():
    f=styles.UNTRIMMED[1]
    plain=replace(f,gain=(1.,)*7,turn=(0.,)*7,portrait=(0.,)*4,
                  light=(0.,)*7,dye=(0.,)*4,protect=0.)
    keep=styles.apply(plain,GRID)
    return keep-(keep@LUMA)[:,None]


BASE_DYE=flat_dye()


def ratio(a,b):
    if abs(a)<1e-12:
        assert abs(b)<1e-12
        return 1.
    return b/a


def report():
    rows=[]
    original=hashlib.sha256()
    basis=hashlib.sha256()
    legacy=hashlib.sha256()
    current=hashlib.sha256()
    reference=hashlib.sha256()
    p=json.loads((HERE/'profiles.json').read_text())['profiles']
    oldgrain={s['tag']:s for s in json.loads((ROOT/'lab/looks/legacy31.json').read_text())}
    oldgrain.update({a[0]:dict(tag=a[0],code_x100=a[4],radius_um_x100=a[5],chroma_pct=a[6]) for a in STOCK})
    for i,(b,f,v) in enumerate(zip(styles.UNTRIMMED,styles.LOOKS,p,strict=True),1):
        code=f.code
        assert i==v['id'] and code==b.code==v['tag']
        q=TRIM.get(code)
        l0,k0=table(b,True)
        l1,k1=table(f,False)
        original.update(l0);basis.update(k0)
        current.update(l1);reference.update(k1)
        if i<=32:
            legacy.update(l0);legacy.update(k0)
            if i==32:
                assert legacy.hexdigest()=="05ef280ee57a9c921f18930edd2cff36c0e76aeca46b5d53a72f462321164e59"
        if q:
            assert b!=f and l0!=l1 and k0!=k1
            assert np.allclose(np.array(b.bw).sum(),np.array(f.bw).sum())
            if code in cal['anchors']:
                assert q.illuminant==cal['anchors'][code].get('referenceK',0)
            if f.is_bw:
                assert not q.illuminant and not v['chroma_pct'] and not f.tint
                assert max(abs(a/d-1) for a,d in zip(f.bw,b.bw,strict=True))<=.06
            else:
                assert q.illuminant in (3200,5500)
                assert f.mix==b.mix and f.protect==b.protect and f.portrait[:3]==b.portrait[:3]
                assert 1<=ratio(b.portrait[3],f.portrait[3])<=1.09
                for old,new in zip((b.gain,b.turn,b.tint),(f.gain,f.turn,f.tint),strict=True):
                    x,y=np.array(old),np.array(new)
                    if old is b.gain:
                        x=x-1.
                        y=y-1.
                    assert (abs(y-x)<=.06*abs(x)+1e-12).all()
            initial=oldgrain[code]
            assert grain(initial).items()<=v.items()
            assert initial['chroma_pct']==v['chroma_pct']
            size=v['radius_um_x100']/initial['radius_um_x100']
            amplitude=v['code_x100']/initial['code_x100']
            halo=HALATION.get(code,(1,1))
            assert halo[1]==v.get('halation',1)
            assert max(size,amplitude,1.+v['activity_q10']/1024.,halo[1]/halo[0])<=1.10
        else:
            assert f==b and k0==k1 and l0==l1 and not v.get('model')
            size=amplitude=1.
            halo=(1,1)
        a=measured(b,True,l0)
        c=measured(f,False,l1)
        base=[ratio(a[k],c[k]) for k in ('paper','dye','wb')]
        strength=math.sqrt(np.mean(np.square(base[:2 if f.is_bw else 3])))
        cast=[ratio(a['cast'][j],c['cast'][j]) for j in range(3)]
        de=np.linalg.norm(lab(a['plate'])-lab(c['plate']),axis=-1)
        delta=np.max(abs(c['neutral']-a['neutral']))*255
        whites=np.ptp(c['wb_axis'][-32:],axis=1).max()*255
        skin=de[:,11**3:11**3+len(SKIN)]
        alt=np.linalg.norm(lab(a['alternate'])-lab(c['alternate']),axis=-1)
        nodes=np.linalg.norm(lab(a['native'])-lab(c['native']),axis=-1)
        clipped=round(np.mean(np.any((c['plate']<=0)|(c['plate']>=1),axis=-1))*100,4)
        oldclip=round(np.mean(np.any((a['plate']<=0)|(a['plate']>=1),axis=-1))*100,4)
        r=dict(film=i,tag=code,physical=int(bool(q)),strength=strength,paper=base[0],
               dye=base[1],balance=base[2],cast_peak=max(cast),max_tone_code=delta,
               contrast_before=a['contrast'],contrast_after=c['contrast'],contrast_ratio=c['contrast']/a['contrast'],
               wb_rb_before=(a['mid'][0]-a['mid'][2])*255,wb_rb_after=(c['mid'][0]-c['mid'][2])*255,
               wb_g_before=(a['mid'][1]-np.mean(a['mid'][::2]))*255,wb_g_after=(c['mid'][1]-np.mean(c['mid'][::2]))*255,
               white_spread=whites,delta76_p95=np.quantile(de,.95),delta76_max=de.max(),skin_max=skin.max(),
               reverse_max=alt.max(),nodes_max=nodes.max(),clip_delta=clipped-oldclip,
               radius=size,grain_gain=amplitude,halo=halo[1]/halo[0])
        rows.append({k:(round(float(t),8) if isinstance(t,(float,np.floating)) else t) for k,t in r.items()})
    assert original.hexdigest()==LUT0 and basis.hexdigest()==KNOTS0,(original.hexdigest(),basis.hexdigest())
    print('PASS original 61 tables recovered and matched to both frozen SHA-256 values')
    sums=json.loads((ROOT/'CHECKSUMS.json').read_text())['generated']
    print('Current hashes',current.hexdigest(),reference.hexdigest(),flush=True)
    assert current.hexdigest()==sums['expected_luts.bin'] and reference.hexdigest()==sums['expected_knots.bin']
    return rows


def main():
    if not __debug__:raise SystemExit('Assertions must be enabled')
    parser=argparse.ArgumentParser()
    parser.add_argument('--csv',type=Path)
    opts=parser.parse_args()
    rows=report()
    assert len(rows)==61
    active=[r for r in rows if r['physical']]
    assert len(active)==52
    if opts.csv:
        with opts.csv.open('x',newline='') as out:
            w=csv.DictWriter(out,fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    for key in ('strength','paper','dye','balance','cast_peak','contrast_ratio','max_tone_code','white_spread',
                'delta76_p95','delta76_max','skin_max','reverse_max','nodes_max','clip_delta','radius','grain_gain','halo'):
        data=[(r[key],r['tag']) for r in active]
        print(key,min(data),max(data))
    for row in rows:
        if not row['physical']:
            assert row['strength']==1 and row['delta76_max']==0 and row['max_tone_code']==0
            continue
        assert 1. < row['strength'] <= 1.1,row
        assert min(row['paper'],row['dye'])>1 and row['balance']>=1,row
        assert all(.9<=row[k]<=1.1 for k in ('paper','dye','balance','cast_peak','contrast_ratio','radius','grain_gain','halo')),row
        assert row['white_spread']<1. and row['max_tone_code']<1.5,row
        assert row['delta76_p95']<2.0 and row['skin_max']<2. and row['clip_delta']<.5,row
        assert row['delta76_max']<4. and row['reverse_max']<4. and row['nodes_max']<4.,row
    print('PASS bounded print calibration, 52 adjusted film pairs, 9 unchanged digital controls')
    print('Chart samples per look',len(SAMPLES),'including',len(SKIN)*len(CAST),'warm skin patches in five residual casts')
    print('Independent neutral steps per look',len(AXIS),'and deployed lattice nodes per look',len(GRID))


if __name__=='__main__':
    main()

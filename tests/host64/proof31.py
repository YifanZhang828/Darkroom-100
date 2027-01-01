#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Generate an offline Chinese before/after proof from the pinned photo models."""
import argparse, base64, csv, io, json, os, struct, subprocess, tempfile
from pathlib import Path
import numpy as np
from PIL import Image
from calibrate31 import (styles, SHAPES, HERE, table, measured, lab, TRIM)
from make_atlas import catalogue
from tune31 import HALATION

# Neutral steps, skin and six hue references are direct indices in the test.
PATCH=[11**3+10+i for i in (18,64,128,242)]+[11**3+i for i in (1,4,7)]
PATCH += [r+11*g+121*b for r,g,b in ((8,1,1),(10,7,2),(2,6,3),(2,7,8),(1,3,8),(7,2,6))]
LABELS=['暗灰','深灰','中灰','亮白','深肤','中肤','浅肤','红','金黄','绿','青','蓝','紫红']
CLASSES={'cine':'电影负片','negative':'彩色负片','slide':'反转片','bw':'黑白片','digital':'数字风格'}
GATES=['普通单张','135','645','6×6','6×7','6×8','6×9','6×12','6×17']
DEVS=['标准','减 1','增 1','增 2']


def tables(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))


def write(path,header,rows):
    with path.open('x',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f)
        w.writerow(header)
        for line in rows:
            assert len(line)==len(header)
            w.writerow(line)


def textures(stocks,rows):
    probes=[]
    for s in stocks:
        if not s.get('model'):
            continue
        item=(s['id'],s['code_x100'],s['radius_um_x100'],s['chroma_pct'],s['model']>>8&255,
              s['level_delta'],s['radius_delta'],s['activity_q10'])
        probes.append(' '.join(map(str,item))+'\n')
    with tempfile.TemporaryDirectory() as d:
        exe=Path(d)/'proof'
        flags=['-std=gnu11','-O2','-fno-strict-aliasing','-Wall','-Wextra','-Werror','-Wno-unused-function']
        subprocess.run([os.environ.get('HOST_CC','cc'),*flags,HERE/'proof_grain.c','-lm','-o',exe],check=True)
        raw=io.BytesIO(subprocess.check_output([exe],input=''.join(probes).encode('ascii')))
    pairs={}
    for s in stocks:
        i=s['id']
        if not s.get('model'):
            continue
        pair=[]
        for which in ('old','new'):
            sig,=struct.unpack('=I',raw.read(4))
            assert sig==int(rows[i][which+'_signature'])
            cells=np.frombuffer(raw.read(96*192*2),'=i2').reshape((96,192))
            # One fixed presentation gain across every film and version.
            level=np.clip(np.rint(cells.astype(float)/10+128),0,255).astype('uint8')
            with io.BytesIO() as sink:
                Image.fromarray(level).save(sink,format='PNG')
                pair.append('data:image/png;base64,'+base64.b64encode(sink.getvalue()).decode('ascii'))
        assert pair[0]!=pair[1]
        pairs[i]=pair
    assert raw.tell()==52*2*(96*192*2+4) and not raw.read()
    return pairs


def patch(rgb):
    return [['#%02x%02x%02x'%tuple(x) for x in q] for q in np.rint(rgb*255).astype(int)]


def diff(x):
    return round(100*(float(x)-1.),5)


def build(qa,dest):
    dest.mkdir(exist_ok=True,parents=True)
    stock=catalogue()
    checks=tables(qa/'calibration.csv')
    grain=tables(qa/'grain-pairs.csv')
    rows={int(x['film']):x for x in grain if (x['gate'],x['treatment'],x['brightness'])==('0','0','128')}
    rolloff={int(x['id']):x for x in tables(qa/'shoulders.csv')}
    assert len(checks)==61 and len(rows)==len(rolloff)==52 and len(grain)==2088
    patterns=textures(stock,rows)
    entries=[]
    points=np.arange(0,4097,32)
    for p,r,old,new in zip(stock,checks,styles.UNTRIMMED,styles.LOOKS,strict=True):
        i=p['id']
        tag=p['tag']
        active=tag in TRIM
        assert i==int(r['film']) and tag==r['tag']==new.code==old.code and int(r['physical'])==int(active)
        fields={k:float(v) for k,v in r.items() if k not in ('film','tag','physical')}
        a,b=[measured(q,original,table(q,original)[0]) for original,q in ((True,old),(False,new))]
        difference=np.linalg.norm(lab(a['plate'])-lab(b['plate']),axis=-1)
        assert abs(float(difference.max())-fields['delta76_max'])<1e-7
        measurements=dict(curves=[np.round(x['neutral'][points]*255,4).tolist() for x in (a,b)],
                          patches=[patch(x['plate'][:,PATCH]) for x in (a,b)],
                          delta=np.round(difference[:,PATCH],3).tolist())
        if active:
            info=TRIM[tag].description
            radius=p['radius_um_x100']
            g=rows[i]
            assert 1<float(r['strength'])<=1.1
            assert round((b['neutral'][3072]-b['neutral'][1024])*2.,8)==fields['contrast_after']
            assert abs(1e6*fields['contrast_after']-p['contrast_ppm'])<.51
            measurements.update(
                texture=patterns[i],sd=[float(g[s+'_sd']) for s in ('old','new')],
                count=[int(g[s+'_count']) for s in ('old','new')],threshold=int(g['threshold']),
                radius=[(radius-p['radius_delta'])/100.,radius/100.],halo=HALATION.get(tag),
                shoulder=float(rolloff[i]['terminal_ratio']),chroma=p['chroma_pct'],
                kelvin=p['light_k'])
            assert abs((radius-p['radius_delta'])*fields['radius']-radius)<1e-4
        else:
            info='保留旧数字风格，用来核对升级前后输出。'
            assert r['strength']=='1.0' and difference.max()==0.
        entries.append(dict(id=i,tag=tag,name=p['name'],kind=CLASSES[p['kind']],mono=p['mono'],ev=p['ev100']/100,
                            text=info,hint=p['hint'],real=active,paper=p['paper'],ink=p['ink'],accent=p['accent'],
                            data=fields,**measurements))
    release=dict(names=LABELS,reference=patch(SHAPES[:,PATCH]),stocks=entries)
    doc=(HERE/'proof31.html.in').read_text(encoding='utf-8')
    assert doc.count('__DATA__')==1 and len(PATCH)==len(LABELS)==13
    data=json.dumps(release,ensure_ascii=False,separators=(',',':'),allow_nan=False).replace('<',r'\u003c')
    with (dest/'GFX100S-V3.1-Proof.html').open('x',encoding='utf-8') as handle:
        handle.write(doc.replace('__DATA__',data))
    header='编号 胶片 代号 分类 校准重点 设计光源K 标准HDR上限EV 综合强度变化% 阶调特征变化% 色彩或感色特征变化% 灰轴偏色变化% 中间调对比度原值 中间调对比度现值 对比度变化% 中灰红蓝差原值 中灰红蓝差现值 中灰绿品红差原值 中灰绿品红差现值 中性阶调最大变化码值 色差P95 最大色差 肤色色差峰值 三维表节点色差峰值 反向流程色差峰值 触边率变化百分点 近白最大通道差 末段斜率比 颗粒尺度原值μm 颗粒尺度现值μm 颗粒尺度变化% 中灰颗粒标准差原值 中灰颗粒标准差现值 中灰颗粒标准差变化% 可见采样点原数 可见采样点现数 可见点变化% 颜色颗粒系数% 红晕系数变化%'.split()
    export=[]
    for e in entries:
        m=e['data']
        g=rows.get(e['id'],{})
        detail=[e['shoulder'],*e['radius'],diff(m['radius']),*e['sd'],diff(g['relative_sd']),*e['count'],
                diff(g['relative_count']),e['chroma'],diff(m['halo']) if e['halo'] else ''] if e['real'] else ['']*12
        export.append([e['id'],e['name'],e['tag'],e['kind'],e['text'],e.get('kelvin') or '',e['ev'],
                       diff(m['strength']),diff(m['paper']),diff(m['dye']),'' if e['mono'] else diff(m['balance']),
                       m['contrast_before'],m['contrast_after'],diff(m['contrast_ratio']),
                       m['wb_rb_before'],m['wb_rb_after'],m['wb_g_before'],m['wb_g_after'],
                       m['max_tone_code'],m['delta76_p95'],m['delta76_max'],m['skin_max'],m['nodes_max'],
                       m['reverse_max'],m['clip_delta'],m['white_spread'],*detail])
    write(dest/'胶片校准明细.csv',header,export)
    header='编号 胶片 画幅 冲洗 灰阶档位 同一可见阈值 采样数 原可见点 现可见点 可见点变化% 原标准差 现标准差 标准差变化% 原色差波动 现色差波动 色差波动变化% 原均值 现均值 原水平相关 现水平相关 原垂直相关 现垂直相关 原纹理签名 现纹理签名'.split()
    export=[]
    for g in grain:
        i=int(g['film'])
        export.append([i,stock[i-1]['name'],GATES[int(g['gate'])],DEVS[int(g['treatment'])],g['brightness'],g['threshold'],98304,
                       g['old_count'],g['new_count'],diff(g['relative_count']),g['old_sd'],g['new_sd'],diff(g['relative_sd']),
                       g['old_chroma'],g['new_chroma'],diff(g['relative_chroma']),g['old_mean'],g['new_mean'],g['old_h'],
                       g['new_h'],g['old_v'],g['new_v'],g['old_signature'],g['new_signature']])
    write(dest/'颗粒校准明细.csv',header,export)
    print('PASS 61 comparisons, 104 native texture windows, 5 casts, 13 colour targets, 2088 texture records')


if __name__=='__main__':
    if not __debug__:raise SystemExit('Assertions required')
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('qa',type=Path,help='host64 run directory with calibration, grain-pairs and shoulders CSV files')
    p.add_argument('dest',type=Path)
    a=p.parse_args()
    build(a.qa,a.dest)

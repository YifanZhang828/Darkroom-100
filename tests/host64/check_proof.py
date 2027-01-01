#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check independent calibration controls, CSVs, colour codes and native patches."""
from pathlib import Path
import argparse, base64, csv, io, json, shutil, re
from PIL import Image
from playwright.sync_api import sync_playwright
HERE=Path(__file__).resolve().parent


def csv_file(path,n,m):
    rows=list(csv.reader(path.open(newline='',encoding='utf-8-sig')))
    assert len(rows)==n+1 and all(len(r)==m for r in rows)
    return rows[1:]


def run(folder):
    proofs=csv_file(folder/'胶片校准明细.csv',61,38)
    grain=csv_file(folder/'颗粒校准明细.csv',2088,24)
    facts=json.loads((HERE/'profiles.json').read_text(encoding='utf-8'))['profiles']
    html=(folder/'GFX100S-V3.1-Proof.html').read_text(encoding='utf-8')
    library=json.loads(re.search(r'^const lib=(.+)$',html,re.M)[1])
    patches=set()
    assert len(library['stocks'])==61
    for p,s,row in zip(facts,library['stocks'],proofs,strict=True):
        i=p['id']
        assert str(i)==row[0] and i==s['id'] and p['name']==s['name']==row[1]
        assert p['ev100']==round(float(row[6])*100)==round(s['ev']*100)
        assert row[2]==p['tag']==s['tag']
        assert bool(p.get('model'))==s['real']
        assert len(s['curves'])==len(s['patches'])==2
        assert all(c[0]==0 and c[-1]==255 and all(a<b for a,b in zip(c,c[1:])) for c in s['curves'])
        assert len(s['delta'])==5 and all(len(x)==13 for x in s['delta'])
        if s['real']:
            assert 0<float(row[7])<=10 and 0<float(row[29])<=10
            assert 0<float(row[32])<=10 and 0<float(row[35])<=10
            assert float(row[28])==p['radius_um_x100']/100
            assert float(row[30])==s['sd'][0] and float(row[31])==s['sd'][1]
            this=[x for x in grain if x[0]==row[0] and x[2:5]==['普通单张','标准','128']]
            assert len(this)==1
            assert [int(this[0][k]) for k in (7,8)]==s['count']
            for patch in s['texture']:
                assert patch not in patches
                patches.add(patch)
                frame=Image.open(io.BytesIO(base64.b64decode(patch.split(',')[1],validate=True)))
                frame.load()
                assert frame.size==(192,96) and frame.mode=='L'
        else:
            assert 'texture' not in s and not float(row[7])
            assert s['curves'][0]==s['curves'][1] and s['patches'][0]==s['patches'][1]
        for pair in s['patches']:
            for grid in pair:
                for item in grid:
                    assert re.fullmatch(r'#[0-9a-f]{6}',item)
                    if s['mono']:
                        assert item[1:3]==item[3:5]==item[5:]
    assert len(patches)==104
    print('PASS proof numbers, curves, neutral monochrome, 104 unique native crops and two CSVs')
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=shutil.which('chromium'))
        errors=[]
        try:
            page=b.new_page(offline=True,locale='zh-CN')
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.on('request',lambda e:errors.append(str(e.url)[:128]))
            page.set_default_timeout(30000)
            page.set_content(html)
            assert not errors,errors
            for width in (1250,1024,840,750,661,660,422,381,375,320):
                page.set_viewport_size(dict(width=width,height=1024))
                page.wait_for_function("document.querySelectorAll('#tiles button').length===39")
                page.evaluate('()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))')
                data=page.evaluate('''[innerWidth,document.documentElement.scrollWidth,
                    ...Array.from(document.querySelectorAll('#tiles button')).map(n=>n.offsetWidth)]''')
                assert data[0]>=data[1] and min(data[2:])>=23,data
            page.locator('#tiles button').first.click()
            assert '暗灰' in page.locator('#reading').inner_text()
            page.locator('#prev').click()
            assert page.locator('#stock').input_value()=='61'
            page.locator('#next').click()
            assert page.locator('#stock').input_value()=='2'
            page.set_viewport_size(dict(width=1230,height=990))
            results=page.evaluate('''async ()=>{
                const node=id=>document.getElementById(id)
                const change=(k,v)=>{node(k).value=v;node(k).dispatchEvent(new Event('change'))}
                const counts=[],results=[]
                for(const kind of ['color','bw','legacy','added','real','digital']){
                    change('group',kind)
                    counts.push(node('stock').length)
                    if(!['real','digital'].includes(kind))continue
                    for(const o of Array.from(node('stock').options)){
                        change('stock',o.value)
                        let readings=[],real=!node('grainArea').hidden
                        if(real)await Promise.all([node('leftGrain').decode(),node('rightGrain').decode()])
                        for(let i=0;i<5;i++){
                            node('cast').selectedIndex=i;node('cast').onchange()
                            const btns=node('tiles').querySelectorAll('button')
                            if(btns.length!==39)throw new Error('tiles')
                            const list=[]
                            for(let j=0;j<13;j++){
                                btns[j].click()
                                list.push(node('reading').textContent)
                            }
                            readings.push(list)
                        }
                        results.push([+o.value,node('name').textContent,real,readings,node('scores').textContent,
                             node('plot').querySelector('polyline').getAttribute('points').split(' ').length])
                    }
                }
                return [counts,results]
            }''')
            assert results[0]==[33,19,23,29,52,9] and len(results[1])==61
            assert sorted(r[0] for r in results[1])==list(range(1,62))
            for i,name,real,readings,scores,n in results[1]:
                stock=library['stocks'][i-1]
                assert (stock['name'],stock['real'])==(name,real) and n==129
                assert f"{float(proofs[i-1][7]):.2f}%" in scores
                for c,cast in enumerate(readings):
                    for j,line in enumerate(cast):
                        assert all(code in line for code in (library['reference'][c][j],*[q[c][j] for q in stock['patches']]))
                        assert f"{stock['delta'][c][j]:.3f}" in line
            assert not errors,errors
            print('PASS 3965 selections on 61 profiles, 6 groups, 5 casts, 10 widths, no external requests')
        finally:
            b.close()


if __name__=='__main__':
    if not __debug__:raise SystemExit('Assertions required')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    run(parser.parse_args().folder)

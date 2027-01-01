#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Offline visual controls, true colour/mono differences, gates, metadata and responsive layout."""
import argparse,json,shutil,sys
from pathlib import Path
from playwright.sync_api import sync_playwright
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]/'main'))
from tests.film31 import BW,EV,REAL,DELTA,SPEED,FILMS

def test(page,html):
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.on('request',lambda e:errors.append(str(e.url)))
    page.set_default_timeout(20000)
    page.set_content(html)
    assert not errors,errors
    click=lambda key:page.locator('#'+key).click()
    def amount(n):
        assert page.locator('#cards .film').count()==n
        assert page.locator('#count').inner_text()==str(n)+' 款'
    for width in [1440,1024,911,768,701,700,430,375,320]:
        page.set_viewport_size({'width':width,'height':1040})
        geometry=page.evaluate("""[innerWidth,document.documentElement.scrollWidth,
        ...['A','B'].map(key=>document.querySelector('#'+key+' canvas').getBoundingClientRect().y)]""")
        assert geometry[1]<=width and (width<=700 or geometry[2]==geometry[3]),geometry
    page.set_viewport_size({'width':1260,'height':960})
    amount(52)
    for kind,n in [('negative',17),('slide',7),('cine',9),('bw',19),('digital',9),('all',52)]:
        page.locator('[data-kind="'+kind+'"]').click();amount(n)
    for value,n in [(135,43),(120,35),(24,sum(bool(m&1) for _,m in FILMS)),(36,sum(bool(m&2) for _,m in FILMS)),('single',9)]:
        page.locator('#size').select_option(str(value));amount(n)
    page.locator('#search').fill('Tri-X');amount(0)
    click('clear')
    page.locator('#search').fill('RPX');amount(1)
    page.locator('#size').select_option('120')
    page.locator('.ops button').last.click()
    assert page.locator('#B .stock').input_value()=='61' and page.locator('#B .format').input_value()=='2'
    click('clear')
    print('PASS search, categories, stock lengths and comparison panels at nine widths')
    click('pair2')
    assert page.locator('#B .filter').input_value()=='3'
    click('same')
    assert page.locator('#B .filter').input_value()=='0'
    click('pair3');click('swap')
    assert page.locator('#A .ei').inner_text()=='EI 1600'
    click('pair4')
    assert page.locator('#A .format').input_value()=='1' and page.locator('#B .format').input_value()=='8'
    click('pair5')
    assert page.locator('#A .stock').input_value()=='46' and page.locator('#B .stock').input_value()=='12'
    click('zoom')
    assert page.locator('#B .texture').get_attribute('width')=='144'
    click('reset')
    assert page.locator('#B .texture').get_attribute('width')=='432'

    states=page.evaluate("""()=>{
        const q=s=>document.querySelector('#A .'+s);
        const choose=(e,n)=>{const t=q(e);t.value=String(n);t.dispatchEvent(new Event('change'))};
        const digest=()=>{
           const c=document.querySelector('#A canvas'),ctx=c.getContext('2d');
           const pixels=ctx.getImageData(0,0,c.width,c.height).data;
           let sig=2166136261;
           for(const px of new Uint32Array(pixels.buffer))sig=Math.imul(sig^px,16777619);
           return sig
        };
        const a=[];
        for(let i=1;i<=61;++i){
            choose('stock',i);choose('format',99);
            const real=!q('process').disabled,bw=!q('filter').disabled;
            if(real)choose('process',0);if(bw)choose('filter',0);
            const t={id:+q('stock').value,forms:[...q('format').options].map(o=>+o.value),
                     digital:!real,mono:bw,texture:!q('texture-view').hidden,steps:[],plain:digest(),filters:[]};
            if(real)for(let p=0;p<4;p++){
                choose('process',p);
                t.steps.push([q('ei').textContent,q('ev').textContent])
            }
            if(bw)for(let f=0;f<6;f++){
                choose('filter',f);t.filters.push(digest())
            }
            a.push(t);
        }
        return a
    }""")
    assert len({s['plain'] for s in states})==61
    for i,s in enumerate(states,1):
        assert s['id']==i and s['digital']==(i not in REAL) and s['texture']==(i in REAL)
        assert s['mono']==(i in BW) and len(set(s['filters']))==(6 if i in BW else 0),(i,s)
        m=dict(FILMS).get(i,0)
        assert s['forms']==[99]+[j for j in range(9) if m&(1 if j==0 else 2 if j==1 else 4)]
        if i in REAL:
            iso,v,d=SPEED[i],EV[i],DELTA[i]
            want=[[f'EI {rate}',f'+{max(100,min(300,ev))/100:.2f} EV']
                  for rate,ev in [(iso,v),(iso//2,v+d),(iso*2,v-d),(iso*4,v-d*7//4)]]
            assert s['steps']==want,(s,want)
    assert not errors,errors
    print('PASS 61 unique stock outputs, 126 mono filter proofs, 208 development/EI pairs, 308 formats, no network')

if __name__=='__main__':
    if not __debug__:raise SystemExit('Assertions required')
    p=argparse.ArgumentParser()
    p.add_argument('page',type=Path)
    a=p.parse_args()
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=shutil.which('chromium'))
        context=b.new_context(offline=True,locale='zh-CN')
        context.route('**/*',lambda r:r.abort())
        try:test(context.new_page(),a.page.read_text('utf8'))
        finally: b.close()

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Load local bytes into an isolated, offline headless page, with all requests blocked."""
import argparse
from pathlib import Path
import shutil
from playwright.sync_api import sync_playwright

def test(page,w,save):
    errors=[];requests=[]
    page.on('pageerror',lambda e: errors.append(str(e)))
    page.on('request',lambda request: requests.append(request.url))
    page.set_default_timeout(15000)
    page.set_content(HTML,wait_until='load')
    page.wait_for_function('document.querySelector("#clock").textContent.includes(" GMT")')
    click=lambda name:page.locator('#'+name).click()
    text=lambda name:page.locator('#'+name).text_content()
    shown=lambda name:page.locator('#'+name).is_visible()
    pick=lambda name,i:page.locator('#'+name).select_option(str(i))
    def geometry():
        assert not errors,errors
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),w
        bad=page.evaluate("""[...document.querySelectorAll('select,button,input,canvas,summary')].filter(el=>{
          let r=el.getBoundingClientRect();return r.width>0 && (r.left<-.5||r.right>innerWidth+.5)
        }).map(e=>e.id)""")
        assert not bad,(w,bad)
    assert not shown('error')
    assert page.locator('#film option').count()==43 and page.locator('#zone option').count()==28
    for key, count in (("pattern",30),("imprint",10),("dst",3)):
        assert page.locator('#'+key+' option').count()==count
    assert '8 张' in text('load')
    geometry()
    if save: page.screenshot(path=save/('desk-%d.jpg'%w),full_page=True,quality=92)
    click('magnify');assert shown('large')
    page.locator('#test summary').click()
    click('summer'); assert text('clock')=='2026.03.29 00:59 GMT'
    click('summer'); assert text('clock')=='2026.03.29 02:00 BST'
    page.locator('#dateControls summary').click()
    pick('dst',1);assert text('clock')=='2026.03.29 01:00 GMT'
    pick('zone',13);assert text('clock')=='2026.03.29 02:00 CET'
    pick('dst',2);assert text('clock')=='2026.03.29 03:00 CEST'
    pick('pattern',6);assert text('clock')=='29/03/2026 03:00 CEST'
    assert page.locator('#large canvas').evaluate("c=>c.width") == 1266
    pick('imprint',3);assert text('clock')=='29/03 03:00'
    pick('pattern',27);assert text('clock')=='03-29 03:00'
    pick('imprint',1);assert text('clock')=='03-29-26'
    pick('imprint',5);assert text('clock')=='03:00'
    assert page.locator('#large canvas').evaluate("c=>c.width") < 350
    pick('pattern',0);pick('imprint',0)
    pick('zone',1);assert text('clock')=='2026.03.29 01:00 GMT'
    pick('dst',0);pick('zone',13);assert text('clock')=='2026.03.29 03:00 CEST'

    geometry()
    if save: page.locator('#large').screenshot(path=save/('mask-%d.png'%w))
    pick('zone',2); assert text('clock')=='2026.03.29 09:00 CST'
    click('load');assert not shown('load') and not shown('large') and '锁定' in text('viewTitle')
    for id in ['film','format','length','mode','zone','pattern','imprint','dst','normal','size','proof','process','dial','lens','output']:
        assert page.locator('#'+id).is_disabled(),id
    geometry()
    assert not shown('albumRow')
    for _ in range(2):
        assert '光圈' in text('gear')
        click('gear');assert 'ISO' in text('gear')
        click('more');assert 'ISO 800' in text('exposure')
        click('less');assert 'ISO 400' in text('exposure')
        click('gear');assert '光圈' in text('gear') and text('used')=='00 / 08'
    click('play');assert '锁定' in text('msg') and not text('frames')
    click('sleep');assert shown('blind')
    click('half'); assert not shown('blind') and text('used')=='00 / 08'
    click('fail');assert '失败' in text('msg') and text('used')=='00 / 08'
    click('shutter');assert text('used')=='01 / 08'
    click('exit');assert shown('confirm') and '保留' in text('exitText')
    click('keep');assert not shown('confirm') and shown('exit')
    click('exit');click('end');assert shown('load') and '保留 1' in text('msg')
    click('play');assert 'CineStill' in text('viewTitle') and text('exposure')=='2026.03.29 09:00 CST'
    assert shown('texture') and '亮部红晕' in text('msg')
    page.locator('#grainTitle').click()
    assert shown('grain')
    geometry()
    if save:page.screenshot(path=save/('played-%d.jpg'%w),full_page=True,quality=93)
    click('play');pick('normal',2);assert shown('load') and not shown('texture')
    pick('pattern',29);pick('imprint',9);pick('dst',2)
    assert text('clock')=='0329 CST'  # No seasonal shift in Shanghai.
    click('load');assert text('used')=='00 / 08'
    for _ in range(8):click('shutter')
    assert shown('load') and '拍满' in text('msg')
    for i in [2,3,12,28,32,0]:
        pick('normal',i); assert shown('load') and not shown('progress')
    pick('pattern',0);pick('imprint',0);pick('dst',0)
    click('play');assert page.locator('#frames button').count()==8
    assert text('exposure')=='0329 CST'
    grain=lambda:page.evaluate("document.querySelector('#grain').toDataURL()")
    last=grain()
    page.locator('#frames button').nth(2).click()
    assert text('counter')=='PLAY 03 / 08' and last!=grain()
    page.locator('#frames button').nth(7).click()
    assert last==grain() and shown('albumRow') and page.locator('#album option').count()==2
    pick('album',0);assert text('counter')=='PLAY 01 / 01' and '第 1 卷' in text('info')
    assert text('exposure')=='2026.03.29 09:00 CST'
    pick('album',1);assert text('counter')=='PLAY 08 / 08' and last==grain()
    click('play');click('shutter');click('play')
    assert '普通拍摄' in text('info') and page.locator('#album option').count()==3
    pick('album',1);assert '第 2 卷' in text('info') and last==grain()
    click('play');page.locator('#framePlan summary').click()
    assert page.locator('#wide').count()==0 and page.locator('#size option').count()==6
    for i in (97,98,99):
        pick('size',i);assert '21:9' in text('counter')
    assert '21:9' in text('counter')
    click('gear');assert 'ISO' in text('gear')
    click('gear');assert '裁切' in text('gear')
    page.locator('#gear').dispatch_event('wheel',{'deltaY':-10})
    assert '1.10×' in text('counter')
    page.locator('#gear').press('ArrowLeft')
    assert '1.00×' in text('counter')
    page.evaluate("for(let i=0;i<17;++i)document.querySelector('#more').click()")
    assert '4.00×' in text('counter')
    pick('size',97);assert '2.50×' in text('counter')
    pick('film',6);pick('format',0)
    assert page.locator('#length option').count()==2
    pick('length',1);pick('zone',0);click('load');click('bulk')
    assert shown('load') and '36 张' in text('msg')
    click('play');assert page.locator('#frames button').count()==36 and text('exposure')=='DATE OFF'
    geometry()
    click('play');pick('film',2);assert page.locator('#format option').count()==1
    click('load');assert not shown('albumRow') and page.locator('#album option').count()==0
    click('exit');click('end');assert '保留 0' in text('msg')
    click('play');assert text('counter')=='PLAY 36 / 36' and page.locator('#album option').count()==4
    click('play')
    if w>=1000:
        # Normal playback exercises every synthetic style independently of roll choices.
        result=page.evaluate("""()=>{
          const q=id=>document.getElementById(id);
          const seen=new Map();let mono=0,fixed=0;
          for(let v=1;v<=61;v++){
            q('normal').value=String(v);q('normal').dispatchEvent(new Event('change'));
            q('shutter').click();q('play').click();
            if(!q('viewTitle').textContent.includes(q('normal').selectedOptions[0].textContent))throw Error('wrong film '+v);
            const retail=![1,8,9,10,11,15,16,26,30].includes(v);
            if(q('load').hidden||q('normal').disabled||q('progress').hidden===false)throw Error('ordinary selection started a roll');
            if((!q('texture').hidden)!==retail || (!q('ordinaryFilm').hidden)!==retail)throw Error('wrong ordinary grain '+v);
            if(['filter','emulsion','process'].some(k=>q(k).disabled!==retail))throw Error('wrong controls '+v);
            if(retail){
              if(!q('msg').textContent.includes('Ultra HDR'))throw Error('wrong HDR '+v);
              fixed++;
            }
            const c=q('scene'),ctx=c.getContext('2d');
            const frame=ctx.getImageData(0,0,c.width,c.height).data;
            let sig=2166136261;
            for(const px of new Uint32Array(frame.buffer))sig=Math.imul(sig^px,16777619);
            const patch=ctx.getImageData(200,240,1180,520).data;
            if(v>=25&&v<=32||v>=49){
              for(let i=0;i<patch.length;i+=4)if(patch[i]!==patch[i+1]||patch[i+1]!==patch[i+2])throw Error('B&W');
              mono++;
            }
            if(seen.has(sig))throw Error('Identical full-frame preview '+v+' and '+seen.get(sig));
            seen.set(sig,v);
            q('play').click();
          }
          return [seen.size,mono,fixed]
        }""")
        assert result==[61,21,52],result
        print("PASS 61 switchable offline looks, 21 monochrome, 52 ordinary physical-film presets with locked treatment")
    pick('size',0);pick('dial',1)
    for i in range(3):
        if '裁切' in text('gear'): break
        click('gear')
    for i in range(13): click('less')
    pick('ownerMeter',3)
    for i in range(8): click('more')
    assert '平均测光' in text('meterLine') and not page.locator('#ownerMeter').is_disabled()
    click('more')
    assert 'SPOT' in text('meterLine') and page.locator('#ownerMeter').is_disabled()
    pick('faceAE',1)
    assert '脸眼识别优先' in text('meterLine') and 'SPOT' not in text('meterLine')
    pick('faceAE',0)
    assert 'SPOT' in text('meterLine')
    click('less')
    assert '平均测光' in text('meterLine') and not page.locator('#ownerMeter').is_disabled()
    pick('ownerMeter',0)
    for i in range(8): click('less')
    pick('dial',2)
    assert '36mm' in text('counter') and '102MP' in text('counter')
    for i in range(3):
        if '定焦' in text('gear'):break
        click('gear')
    click('more');click('more')
    assert '50mm' in text('counter') and '52MP' in text('counter'),text('counter')
    pick('dial',4);click('more')
    assert '52MP' in text('counter')
    pick('lens',0);click('more');assert '1.10×' in text('counter')
    for selected,pix in [(1,'8256'),(2,'5824'),(3,'8256')]:
        pick('output',selected)
        assert pix in text('primeText') and page.locator('#dial').is_disabled()
        assert page.locator('#size').is_disabled()
    pick('normal',0)
    pick('film',5);pick('format',7);pick('process',2);pick('zone',1)
    assert '4 张' in text('load') and '1.65 EV' in text('props') and '1600' in text('procInfo')
    click('load');assert '6×17' in text('counter') and '锁定' in text('applied')
    click('shutter');click('play');assert not shown('albumRow')
    click('bulk');assert '4 张' in text('msg') and 'HQ' in text('applied')
    pick('process',1);click('play')
    assert '增感 +1' in text('viewTitle') and '1.65 EV' in text('msg')
    assert '6×17' in text('info') and ' GMT' in text('exposure')
    click('play');pick('format',6);click('load');click('bulk')
    click('play');assert '减感' in text('viewTitle') and '6×12' in text('info') and '06 / 06' in text('counter')
    click('play');pick('normal',2);click('shutter');click('play')
    assert 'Portra' in text('viewTitle') and '减感' not in text('viewTitle') and '2.04 EV' in text('msg')
    assert 'Ultra HDR' in text('msg') and '精细乳剂' in text('grainTitle') and not page.locator('#normal').is_disabled()
    assert page.locator('#process').is_disabled()
    click('play');pick('normal',1);click('shutter');click('play')
    assert '减感' not in text('viewTitle') and 'Hasselblad' in text('viewTitle')
    click('play')
    pick('film',42);pick('format',7);pick('filter',3);pick('emulsion',1);pick('process',3)
    assert '红镜' in text('detailText') and '精细乳剂' in text('props')
    click('load')
    for key in ('filter','emulsion','normal','process','film'):
        assert page.locator('#'+key).is_disabled()
    assert '自然取景' in text('viewTitle') and not shown('texture')
    click('shutter');click('bulk')
    assert '4 张' in text('msg') and not page.locator('#filter').is_disabled()
    pick('film',27);pick('filter',4);pick('process',0);pick('emulsion',0)
    assert '50D' in text('props') and '彩色片不使用' in text('detailText')
    click('play')
    for word in ('RPX','红镜','增感 +2'):assert word in text('viewTitle'),text('viewTitle')
    assert shown('texture') and '精细乳剂' in text('grainTitle')
    click('play');pick('normal',56)
    assert all(page.locator('#'+key).is_disabled() for key in ('filter','emulsion','process'))
    click('shutter');click('play')
    assert '绿镜' not in text('viewTitle') and '3200' in text('viewTitle')
    assert shown('texture') and '精细乳剂' in text('grainTitle')
    click('play');pick('normal',47);click('shutter');click('play')
    assert '400D' in text('viewTitle') and '蓝镜' not in text('viewTitle')
    assert shown('texture')
    click('play');pick('normal',1);click('shutter');click('play')
    assert not shown('texture') and '蓝镜' not in text('viewTitle')
    assert not page.locator('#filter').is_disabled() and page.locator('#filter').input_value()=='4'
    assert not page.locator('#emulsion').is_disabled() and page.locator('#emulsion').input_value()=='0'
    geometry()
    print('PASS new retail rolls and single shots, filter / grain lock and review after changes')
    print('PASS V3.23 dates, DST, per-roll imprint playback, prime thresholds, fallback, all four size choices, 6x17/6x12 and latched roll and normal looks')
    assert not requests and not errors,(errors,requests)
    print('PASS',w,'px, no network or page errors. London switch, proof, shoot, locks, failure, sleep, half, KEEP, early exit, 8/36 complete, normal, archive playback, aperture/ISO, front wheel, keyboard and aspect.')

if __name__=='__main__':
    if not __debug__:raise SystemExit('Assertions required')
    ap=argparse.ArgumentParser()
    ap.add_argument('page',type=Path)
    ap.add_argument('--shots',type=Path)
    ap.add_argument('--widths',default='1240,393,320')
    opts=ap.parse_args()
    HTML=opts.page.read_text('utf-8')
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=shutil.which('chromium'))
        for w in map(int,opts.widths.split(',')):
            context=browser.new_context(viewport={'width':w,'height':900},offline=True,locale='zh-CN',timezone_id='Asia/Shanghai')
            context.route('**/*',lambda r:r.abort())
            try:test(context.new_page(),w,opts.shots)
            finally:context.close()
        browser.close()

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Offline regression for the 2x spot worksheet. Run from the source tree.
Only synthetic JPEG headers, simulated form inputs and a local HTML string.
No camera or user photographs. Pass --static to skip Playwright.
"""
import argparse
from pathlib import Path
import re
import shutil

from check_meter_page322 import Inspector, MAIN, fixture, upload

PAGE = MAIN.parent / 'release/GFX100S-V3.23-Spot.html'
NORMAL = (200, 50, 50, 200, 50)


def static(html):
    inspector = Inspector()
    inspector.feed(html)
    inspector.close()
    assert not inspector.resources
    assert {"target", "project", "batch", "clear", "count", "base", "ack", "results", "metrics", "report"} <= inspector.ids
    assert all(x in inspector.policy for x in ("default-src 'none'", "connect-src 'none'", "form-action 'none'"))
    assert not re.search(r'https?://|fetch\s*\(|XMLHttpRequest|WebSocket|sendBeacon|localStorage|'
                         r'indexedDB|sessionStorage|@import|eval\s*\(|\.insertAdjacentHTML\b', html, re.I)
    assert 'file.slice(0,2*1024*1024)' in html
    # The page has one template with fixed text and numbers. Names are assigned via textContent.
    assert html.count('.innerHTML') == 1 and 'nodes.name.textContent=' in html
    assert all(word in html for word in ('FACE AE','STD AE','AE WAIT','1/3 EV','1 EV','原厂点测','2%', '互锁','脸部识别'))
    src = (MAIN/'payload/src/r64_crop.c').read_text()
    steps = re.findall(r'\{\s*(\d+),\s*(\d+)\s*\}', src.split("k_step[] = {")[1].split("};")[0])
    assert steps[8:11] == [('180','6464'),('200','5824'),('206','5664')]
    assert re.findall(r'<div class="frame"></div><b>([^<]+)</b>',html)==[
        '1.80×','2.00×','2.06×','1.80×','1.80×']
    print('PASS local policy, fixed 1.80/2.00/2.06 window correspondence and five instructions')


def samples(den=NORMAL, base=1, width=4000, **changes):
    # Custom options for 2.0x only, to inject bad measurements, file headers and tags.
    files = []
    for i,d in enumerate(den):
        opts = dict(meter=base if i in (0,3) else 3,order='>' if i%2 else '<',width=width,height=width*3//4)
        if i == 1:
            opts.update(changes)
        files.append(fixture(d, **opts))
    rows = upload(files)
    for i,r in enumerate(rows): r['name']=f'DSCF{i+8}.JPG'
    return rows


def exercise(p,screens):
    l = p.locator
    def text(id_):
        return l('#'+id_).inner_text()
    def result(kind,contains=''):
        got = (l('#results').get_attribute('data-status'), text('verdict'))
        assert got[0]==kind and contains in got[1], (got,text('why'),text('meta'),text('notice'))
    def batch(group, ok=True):
        l('#batch').set_input_files(group)
        l('#base:enabled').wait_for(state='attached')
        assert bool(text('notice')) != ok, text('notice')
        assert not l('#ack').is_checked()
    def levels():
        return l('.time').evaluate_all('rows=>rows.map(r=>r.value)')
    def confirm():
        l('#ack').check()
    def fit(width):
        p.set_viewport_size({'width':width,'height':920})
        box = p.evaluate('''() => [document.documentElement.scrollWidth,
            ...Array.from(document.querySelectorAll(".shot,.flow,.metrics,.ack,.head,.bar")).map(
            e=>e.scrollWidth>e.clientWidth+1 ? e.className : null).filter(Boolean)]''')
        assert box == [width], (box,width)
    result('wait','等待')
    assert l('#ack').is_disabled()
    assert l('.time').count()==5
    l('#project').click()
    assert l('#target').is_visible() and p.evaluate('document.getElementById("desk").inert')
    target = l('.middle')
    assert abs(target.bounding_box()['width']/target.bounding_box()['height']-4/3)<.001
    p.keyboard.press('Space')
    assert 'reverse' in l('#target').get_attribute('class')
    p.keyboard.press('Escape')
    l('#target').wait_for(state="hidden")
    assert not p.evaluate('document.getElementById("desk").inert')
    for base,width in ((1,11648),(5,8256),(2,4000)):
        l('#base').select_option(str(base))
        group = samples(base=base,width=width)
        batch(group[::-1])
        result('wait','确认')
        assert levels()==['1/'+str(i) for i in NORMAL]
        assert l('.filetag').all_text_contents()==[r['name'] for r in group]
        assert p.evaluate('Array.from(document.querySelectorAll(".time")).every(x=>x.readOnly)')
        confirm()
        result('match')
        assert l('#metrics b').all_text_contents()==['2.00 EV']+['0.00 EV']*3
        assert '均符合预期' in text('meta')
    l('#base').select_option('1')
    assert not l('#ack').is_checked()
    confirm()
    result('check','标记')
    batch(samples())
    confirm()
    l('#showReport').click()
    report=l('#report').input_value()
    assert 'DSCF' not in report and '1/200 s' in report and '2.06×' in report
    l('#showReport').click()
    for width in (320,375,393,600,740,741,800,960,1024,1240):
        fit(width)
        if screens and width in (320,393,1240):
            p.evaluate('window.scrollTo(0,0)')
            p.screenshot(path=str(screens/f'spot{width}.png'))
            l('#results').screenshot(path=str(screens/f'metrics{width}.png'))
            p.evaluate('document.getElementById("shots").scrollIntoView()')
            p.screenshot(path=str(screens/f'shots{width}.png'))
    l('.minis button').nth(1).click()
    assert not l('#ack').is_checked()
    assert levels()[:2]==['1/50','1/200']
    assert '1、2 张' in text('meta')
    l('.minis button').nth(2).click()
    confirm()
    result('match')
    print('PASS full-screen target, three base choices, L/M/S, natural file order, reorder, report and ten viewport widths')

    # A bad batch or a duplicate must leave the earlier five rows intact
    # while invalidating their confirmation.
    cases = [samples(**args) for args in (
        dict(program=1),dict(flash=1),dict(model='GFX100S II'),dict(iso=0),dict(meter=4),
        dict(missing=(0x829A,)),dict(missing=(0x829D,)),dict(missing=(0x8827,)),
        dict(numerator=0),dict(height=2000))]
    cases.extend(samples(bad=bad) for bad in ('double','ptr','count','duplicate','segment','markup','nocontent'))
    cases += [samples()[:4],samples()+samples()[:1],[samples()[0]]*5]
    for group in cases:
        before=levels()
        batch(group,False)
        assert levels()==before and '未载入' in text('notice')
        result('wait')
    group=samples()
    group[0]['name']='<img src=x onerror=alert(1)>DSCF8.JPG'
    picks=l('.source input')
    picks.nth(0).set_input_files(group[0])
    l('#base:enabled').wait_for(state='attached')
    assert not l('img').count() and '<img' in l('.filetag').first.text_content()
    confirm()
    result('match')
    picks.nth(1).set_input_files(group[0])
    l('#base:enabled').wait_for(state='attached')
    assert '重复' in text('notice') and not l('#ack').is_checked()
    l('.del').first.click()
    assert l('#ack').is_disabled()
    l('.time').first.fill('.005')
    confirm()
    result('partial')
    for opts in (dict(iso=640),dict(focal=50),dict(aperture=50),dict(bias=3)):
        batch(samples(**opts))
        result('check','条件')
    group=samples()
    group[2]=samples(width=8256)[2]
    batch(group)
    result('check','条件')
    batch(samples(missing=(0x9207,)))
    confirm()
    result('partial')
    group=upload([fixture(d,missing=(0x9207,)) for d in NORMAL])
    batch(group)
    confirm()
    result('partial')
    assert '没有可核对' in text('meta')
    batch(samples(meter=1))
    confirm()
    result('check','标记')
    assert '第 2 张' in text('meta')
    print('PASS',len(cases),'invalid selections, per-file change, names as text, absent or conflicting EXIF, changed exposure and size')
    for den,expect,caption in (
        ((200,200,200,200,200),'check','反差'),
        ((200,200,50,200,50),'check','复查'),
        ((200,50,50,100,50),'check','恢复'),
        ((200,50,50,200,100),'check','复查'),
        ((200,40,62,200,50),'check','复查'),
        ((100,50,50,100,50),'match','符合'),
        ((50,200,200,50,200),'match','符合'),
        ((200,50,62,200,50),'match','符合'),
        ((200,50,63,200,50),'check','复查')):
        batch(samples(den))
        confirm()
        result(expect,caption)
    l('#clear').click()
    assert levels()==['']*5 and l('#report').is_hidden()
    for i,entry in enumerate(('1/200','0.02',' 1 / 50 ','1 /200','.02')):
        l('.time').nth(i).fill(entry)
    confirm()
    result('partial')
    assert p.evaluate('EV(Math.log2(2))')=='1.00 EV'
    for bad in ('NaN','++0.02','<b>', '1/0','1/70000','61','-0.02','1..5','1/50/2','1e-4','0'):
        l('.time').last.fill(bad)
        assert l('#ack').is_disabled() and l('.time').last.get_attribute('aria-invalid')=='true'
        result('wait','还差')
    # Clearing while a read is in progress must cancel the delayed commit.
    p.evaluate("""() => {
        const source=photo;
        window.pendingPhoto=new Promise(done=>{window.unblock=done});
        photo=async file=>{await window.pendingPhoto;return source(file)};
    }""")
    l('#batch').set_input_files(samples())
    l('#base:disabled').wait_for(state='attached')
    l('#clear').click()
    p.evaluate("""async () => {
        window.unblock();
        await window.pendingPhoto;
        await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
    }""")
    assert levels()==['']*5
    result('wait','等待')
    print('PASS 9 EV controls including the sign reversal, threshold and hold, manual input, 11 invalid formats and cancellation')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--page',type=Path,default=PAGE)
    parser.add_argument('--static',action='store_true')
    parser.add_argument('--screens',type=Path)
    args=parser.parse_args()
    if not __debug__:parser.error('assertions must be enabled')
    html=args.page.read_text(encoding='utf-8')
    static(html)
    if args.static:return
    from playwright.sync_api import sync_playwright
    if args.screens:args.screens.mkdir(exist_ok=True,parents=True)
    with sync_playwright() as pw:
        chrome=pw.chromium.launch(executable_path=shutil.which('chromium') or shutil.which('google-chrome'))
        try:
            p=chrome.new_page(viewport=dict(width=1240,height=920),service_workers='block')
            p.set_default_timeout(20000)
            errors=[]
            p.on('pageerror',lambda err:errors.append(str(err)))
            p.on('request',lambda r:errors.append(r.url))
            p.set_content(html)
            exercise(p,args.screens)
            assert not errors,errors
            print('PASS offline, no browser requests, no uncaught errors')
        finally:chrome.close()


if __name__=='__main__':
    main()

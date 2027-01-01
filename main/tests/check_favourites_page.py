# SPDX-License-Identifier: GPL-2.0-only
import json, shutil, sys, tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright
root=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(root/'main/tools'))
import film_order as cli
assert __debug__
saved=cli.ORDER.read_bytes()
for bad in [[1,2,3,4,5],[1,1,2,3],[0,1,2,3],[2,12,25,62],[]]:
    try: cli.arrange(bad)
    except ValueError: continue
    raise AssertionError(bad)
for i in range(1,62):
    ids=[(i+j-1)%61+1 for j in range(4)]
    order=cli.arrange(ids)
    assert sorted(order)==list(range(1,62)) and order[:4]==ids
pagefile=root/'release/GFX100S-V3.30-Favourites.html'
films=json.loads(cli.PROFILES.read_text())['profiles']
errors=[]
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=shutil.which('chromium'),args=['--disable-dev-shm-usage'])
    p=browser.new_page(offline=True)
    p.on('pageerror',lambda e:errors.append(str(e)))
    p.on('request',lambda request:errors.append(request.url))
    p.set_content(pagefile.read_text())
    assert not errors,errors
    def read():
        slots=list(map(int,p.eval_on_selector_all('#slots button','items=>items.map(b=>b.dataset.film)')))
        assert len(set(slots))==4
        assert p.locator('#cmd').text_content()=='python3 main/tools/film_order.py '+' '.join(map(str,slots))+' --apply'
        return slots
    assert read()==[2,12,25,6]
    data=p.evaluate('()=>data')
    for f,d in zip(films,data,strict=True):
        assert f['id']==d['id'] and f['name']==d['name'] and f['ev100']==round(100*d['ev'])
        assert ('120' in d['roll'])==bool(f['format120'])
        assert ('135' in d['roll'])==bool(f['format135'])
    for w in [320,360,375,390,414,760,810,1050,1366]:
        p.set_viewport_size({'width':w,'height':830})
        assert p.evaluate('document.documentElement.scrollWidth<=innerWidth'),w
    for value,count in [('彩色',33),('黑白',19),('数字参照',9),('120',sum(bool(f['format120']) for f in films)),('135',sum(bool(f['format135']) for f in films)),('全部',61)]:
        p.select_option('#filter',label=value)
        assert p.locator('#list button').count()==count,value
    p.fill('#query','800T')
    p.click('#list button')
    assert read()==[12,2,25,6]
    p.fill('#query','no matching film')
    assert not p.locator('#list button').count()
    p.fill('#query','')
    for i in range(1,62):
        p.locator(f'#list [data-film="{i}"]').evaluate('b=>b.click()')
        assert i in read()
    p.click('#reset')
    assert read()==[2,12,25,6]
    p.emulate_media(media='print')
    assert p.locator('#slots').is_visible() and not p.locator('#picker').is_visible()
    assert not errors and cli.ORDER.read_bytes()==saved
    print('PASS 61 profiles, CLI validation, swap, replace, reset, search, 6 filters, 9 widths, print, no requests')
    browser.close()

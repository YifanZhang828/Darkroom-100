# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the two local V3.23 handouts against an unchanged release ZIP.
Run from the source root with Python, Playwright and Chromium installed.
All writes to a card tree target a new temporary directory.
"""
from hashlib import sha256
from pathlib import Path
import argparse, json, re, shutil, struct, sys, tempfile, zipfile, zlib
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'main'))
from tests.film31 import FILMS, BW


def local_page(page,path):
    # In-memory localhost origin is a secure context for WebCrypto.
    # No local server, file URL navigation or internet is required.
    url='http://localhost/handbook-test/'+path.name
    page.route(url,lambda r:r.fulfill(body=path.read_text(),content_type='text/html; charset=utf-8'),times=1)
    page.goto(url)
    assert page.evaluate("window.isSecureContext")

def checkwidth(p,width):
    p.set_viewport_size(dict(width=width,height=835))
    assert p.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), (p.url,width)

def check_card(page,base,card,tmp):
    path=base/'GFX100S-V3.23-Card-Check.html'
    data=path.read_text()
    expected=json.loads(re.search(r'const expected=(.+?),zip=',data)[1])
    identity=json.loads(re.search(r',zip=(.+?),ids=id',data)[1])
    stocks=json.loads(re.search(r'const stocks=(.+)\n',data)[1])
    assert len(stocks)==43 and len(expected)==11
    for film,m in FILMS:
        s=stocks[str(film)]
        assert s['counts']==[n for flag,n in [(1,24),(2,36)] if m&flag]
        assert s['medium']==bool(m&4) and s['bw']==(film in BW)
    payload=card.read_bytes()
    assert identity==dict(size=len(payload),hash=sha256(payload).hexdigest())
    root=tmp/'card'
    with zipfile.ZipFile(card) as z:
        assert not z.testzip() and len(z.infolist())==11 and set(z.namelist())==set(expected)
        for name,v in expected.items():
            assert not Path(name).is_absolute() and '..' not in Path(name).parts and '\\' not in name
            item=z.read(name)
            assert dict(size=len(item),hash=sha256(item).hexdigest())==v
        z.extractall(root)
    local_page(page,path)
    for width in [320,390,768,1280]:checkwidth(page,width)
    def upload(id_,target,state,fragment):
        field={'zip':'zipFile','dir':'dirFiles','progress':'progressFiles'}[id_]
        page.locator('#'+field).set_input_files(target)
        label=page.locator('#'+id_+'State')
        expect(label).to_have_attribute('data-status',state)
        expect(page.locator('#progressCheck') if id_=='progress' else label).to_contain_text(fragment)
    def damage(data):
        return data[:315]+bytes([data[315]^1])+data[316:]
    upload('zip',card,'pass','V3.23')
    other=tmp/'damage.zip'
    other.write_bytes(damage(payload))
    upload('zip',other,'fail','SHA-256')
    other=tmp/'short.zip'
    other.write_bytes(payload[:-1])
    upload('zip',other,'fail','大小不符')
    upload('dir',root,'pass','11 / 11')
    expect(page.locator('#fileRows [data-status="pass"]')).to_have_count(11)
    boot=root/'ffboot.bin'
    saved=boot.read_bytes()
    boot.write_bytes(damage(saved))
    upload('dir',root,'fail','10 / 11')
    expect(page.locator('#fileRows')).to_contain_text('SHA-256 不一致')
    boot.unlink()
    upload('dir',root,'fail','10 / 11')
    expect(page.locator('#fileRows')).to_contain_text('缺少文件')
    boot.write_bytes(saved)
    extra=root/'old.DAT'
    extra.write_bytes(b'empty')
    upload('dir',root,'fail','11 / 11')
    extra.unlink()
    extra=root/'ROLLA.R64'
    extra.write_bytes(b'empty')
    upload('dir',root,'wait','11 / 11')
    expect(page.locator('#notes')).to_contain_text('自动续卷')
    extra.unlink()
    upload('dir',root,'pass','11 / 11')
    outer=tmp/'outer'
    outer.mkdir()
    root.rename(outer/'nested')
    upload('dir',outer,'fail','0 / 11')
    expect(page.locator('#notes')).to_contain_text('额外的子目录')
    page.evaluate("document.getElementById('progressCheck').open=true")
    # Synthetic 800T 645 records. Only the viewer reads them, never a camera.
    def record(rev,used,kind=4,zone=0,pending=0,style=0,texture=0):
        h=[0x34364c52,kind,2+rev,1,12,2,16,used,1,used+pending,pending]+[0]*6+[int(bool(zone)),zone | (style<<12) | (texture<<11)]
        b=struct.pack('<19I',*h)
        return b+struct.pack('<I',zlib.crc32(b))+bytes(432)
    a,b=tmp/'ROLLA.R64',tmp/'ROLLB.R64'
    a.write_bytes(record(4,3));b.write_bytes(record(5,4))
    upload('progress',[a,b],'pass','4 / 16')
    expect(page.locator('#progressFocus')).to_contain_text('800T')
    b.write_bytes(record(5,4,pending=1))
    upload('progress',[a,b],'wait','一次保存未确认')
    b.write_bytes(record(4,2))
    upload('progress',[a,b],'wait','修订号相同')
    b.write_bytes(record(5,4,5))
    upload('progress',[a,b],'pass','已提前退卷')
    b.write_bytes(record(19,16))
    upload('progress',[a,b],'pass','已拍满')
    # Golden records for every generation, including a styled London roll.
    for kind,zone,texture,style in ((6,12,0,0),(7,12,1,0),(8,12,1,0),(9,12,0,6|2<<5|2<<9),(10,12,1,29|9<<5|1<<9)):
        b.write_bytes(record(9,4,kind,zone,style=style,texture=texture))
        upload('progress',[a,b],'pass','已提前退卷' if kind in (8,10) else '4 / 16')
        focus=page.locator('#progressFocus')
        expect(focus).to_contain_text('伦敦')
        expect(focus).to_contain_text('精细乳剂' if texture else '标准颗粒')
        if kind==9:
            for word in ('DD/MM/YYYY','日期和时间','夏令时 · 开启'):expect(focus).to_contain_text(word)
        elif kind==10:
            for word in ('MMDDYY','月日和时区','夏令时 · 关闭'):expect(focus).to_contain_text(word)
        else:expect(focus).to_contain_text('夏令时 · 按城市自动')
    b.write_bytes(record(10,4,9,1,style=2<<9))
    upload('progress',[a,b],'pass','固定时区不调钟')
    for kind,zone,style in ((9,12,30),(9,12,31),(9,12,10<<5),(9,12,3<<9),(9,0,2),(9,1,0),(7,12,1),(10,1,1<<19)):
        b.write_bytes(record(9,4,kind,zone,style=style))
        upload('progress',[a,b],'wait','日期格式、内容或夏令时不符')
    b.write_bytes(record(4,3)[:3])
    upload('progress',[a,b],'wait','长度不足')
    a.write_bytes(record(4,3)[:74]+bytes(438))
    upload('progress',[a,b],'fail','记录校验不通过')
    page.locator('#forgetProgress').click()
    expect(page.locator('#progressResult')).to_be_hidden()
    assert card.read_bytes()==payload
    print('PASS ZIP and card tree, all 11 file hashes, 43 film records, schemas 4 through 10, 8 malformed style records, corruption, extra DAT, nested directory, roll conflicts, end, pending and invalid progress')

def check_guide(page,base,screens):
    from tests.replay_v32_navigation import ROWS,LABELS,CROP,ORDER,DATE_CHOICES,Q_CHOICES,BUTTON_NAMES
    from packer.zh_menu import ZH
    file=base/'GFX100S-V3.23-Guide.html'
    local_page(page,file)
    model=page.evaluate('guideData')
    assert model['pages']=={
        'iq':['size',*map(str,ROWS[0]+ROWS[2]+ROWS[1])],
        'screen':list(map(str,ROWS[3]+ROWS[4])),
        'buttons':['33','53','47'],'user':['about']}
    for ids,labels in zip(ROWS,LABELS,strict=True):
        for ident,actual in zip(ids,labels,strict=True):
            assert model['opt'][str(ident)][0]==[ZH[actual],actual]
    for ident,name in BUTTON_NAMES.items():
        assert model['opt'][str(ident)][0]==[ZH[name],name]
    for ident,choices in [*DATE_CHOICES.items(),(53,Q_CHOICES)]:
        assert model['opt'][str(ident)][1]==[[ZH.get(name,name),name] for _,name in choices]
    assert len(model['opt']['47'][1])==6
    assert model['stock']==[m for ident,m in FILMS]
    wide=model['opt']['size'][1]
    assert len(wide)==24 and [entry[1] for i,entry in enumerate(wide) if ORDER[i]>=97]==list(CROP)
    assert '.txt' not in json.dumps(model).casefold()
    assert sum(len(model['opt'][str(item)][1]) for ids in ROWS for item in ids)==218
    if screens:screens.mkdir(parents=True,exist_ok=True)
    def active():return page.locator('#menu button[aria-current=true] span').inner_text()
    def go(where):page.locator(f'[data-jump="{where}"]').click()
    def do(act):page.locator(f'[data-act="{act}"]').click()
    def tap(i):page.locator(f'#menu button[data-id="{i}"]').click()
    def check(state): assert state==active(),(state,active(),page.locator('#path').inner_text())
    for w in [1280,875,725,390,320]:
        checkwidth(page,w)
        if screens and w in (1280,390):
            page.screenshot(path=screens/f'menu-{w}.png')
    page.set_viewport_size(dict(width=1280,height=925))
    check('Q 键短按')
    do('ok');check('关闭屏幕和取景器')
    do('down');check('原厂按键功能');do('back');do('ok');check('关闭屏幕和取景器')
    do('back');do('down');check('F2 快捷功能')
    do('ok');do('up');check('关闭屏幕和取景器');do('back')
    go('58');do('ok');check('按城市自动')
    expect(page.locator('#resultClock')).to_have_text('2026.07.18 19:05 BST')
    do('down');do('ok')
    expect(page.locator('#resultClock')).to_have_text('2026.07.18 18:05 GMT')
    def set_time(s):
        date,h,m=s[:10],s[11:13],s[14:16]
        page.locator('#moment').fill(date)
        page.locator('#hours').select_option(h)
        page.locator('#minutes').select_option(m)
    expect(page.locator('#hours option')).to_have_count(24)
    expect(page.locator('#minutes option')).to_have_count(60)
    page.locator('#f58').select_option('0')
    set_time('2026-03-29T00:59')
    expect(page.locator('#resultClock')).to_have_text('2026.03.29 00:59 GMT')
    set_time('2026-03-29T01:00')
    expect(page.locator('#resultClock')).to_have_text('2026.03.29 02:00 BST')
    set_time('2026-10-25T01:00')
    expect(page.locator('#resultClock')).to_have_text('2026.10.25 01:00 GMT')
    page.locator('#f58').select_option('2')
    expect(page.locator('#resultClock')).to_have_text('2026.10.25 02:00 BST')
    page.locator('[data-city="2"]').click()
    expect(page.locator('#resultClock')).to_have_text('2026.10.25 09:00 CST')
    page.locator('#f56').select_option('11')
    page.locator('#f57').select_option('3')
    expect(page.locator('#resultClock')).to_have_text('10/25 09:00')
    page.locator('#f56').select_option('7')
    expect(page.locator('#resultClock')).to_have_text('25-10 09:00')
    page.locator('#f57').select_option('7')
    expect(page.locator('#resultClock')).to_have_text('09:00 CST')
    page.locator('#f57').select_option('0')
    set_time('2026-12-31T23:59')
    page.locator('[data-city="26"]').click()
    expect(page.locator('#resultClock')).to_have_text('01-01-2027 10:59 AEDT')
    assert page.evaluate("engine.mask_w()>0&&engine.mask_w()<=el('letters').width")
    worst=page.evaluate("""() => {
      const sample='2026-07-18T18:05'
      let max=0
      for (let f=0;f<30;f++)for(let i=0;i<10;i++)for(let s=0;s<3;s++)for(let z=1;z<=27;z++){
        const t=stamp(z|(f<<8)|(i<<13)|(s<<17),sample)
        const w=engine.mask_w()
        if(!t||t.length>21||w<1||w>el('letters').width)throw Error('bad imprint '+t+' '+w)
        max=Math.max(max,w)
      }
      preview()
      return max
    }""")
    assert 1260<worst<=1280,worst
    print('PASS 24,300 calendar and imprint widths, largest',worst)
    assert page.evaluate("el('letters').getContext('2d').getImageData(0,0,1280,96).data.some(x=>x)")
    page.locator('#stampMono').check()
    assert page.evaluate("Array.from(el('letters').getContext('2d').getImageData(0,0,1280,96).data).every((x,i,a)=>i%4!==0||x===a[i+1]&&x===a[i+2])")
    if screens:
        for width in (1280,390):
            checkwidth(page,width)
            page.locator('#date').screenshot(path=screens/f'date-{width}.png')
    page.locator('#stampMono').uncheck()
    page.locator('#f28').select_option('0')
    expect(page.locator('#resultClock')).to_have_text('不印日期')
    assert page.evaluate("!el('letters').getContext('2d').getImageData(0,0,1280,96).data.some(x=>x)")
    page.set_viewport_size(dict(width=1280,height=925))
    go('31')
    check('输出尺寸与超采样')
    assert page.locator('#menu button span').all_inner_texts()[:3]==['图像尺寸','输出尺寸与超采样','前拨轮与虚拟定焦']
    do('ok');check('跟随图像尺寸')
    expect(page.locator('#menu button')).to_have_count(4)
    do('down');do('back');do('ok');check('跟随图像尺寸')
    do('down');do('ok');check('输出尺寸与超采样')
    assert page.locator('#menu button:disabled').count()==2
    go('alias');check('输出尺寸与超采样')
    expect(page.locator('#picked')).to_contain_text('先把')
    do('ok');check(model['opt']['31'][1][1][0])
    do('up');do('ok');do('down');check('前拨轮与虚拟定焦')
    page.keyboard.press('ArrowRight')
    check('按倍率裁切')
    expect(page.locator('#menu button')).to_have_count(6)
    do('down');do('ok');go('alias');check('前拨轮与虚拟定焦')
    do('ok');check(model['opt']['33'][1][2][0])
    do('back');check('前拨轮与虚拟定焦')
    expect(page.locator('#path')).to_contain_text('按钮/拨盘设置')
    go('31');tap(5);check('自定义配方');tap(5);check('关')
    expect(page.locator('#menu')).to_contain_text('从存储卡载入')
    do('down');do('ok');check('自定义配方')
    do('ok');check('柔和暖调')
    do('down');check('清透冷调')
    do('back');check('自定义配方')
    do('ok');check('柔和暖调')
    page.locator('#lang').click();check('WARM SOFT')
    page.keyboard.press('ArrowDown');check('COOL CRISP')
    page.keyboard.press('Escape');check('CUSTOM RECIPES')
    page.keyboard.press('ArrowRight');check('WARM SOFT')
    page.keyboard.press('ArrowDown');page.keyboard.press('ArrowLeft')
    check('CUSTOM RECIPES')
    page.keyboard.press('Enter');check('COOL CRISP')
    tap(3);check('CUSTOM RECIPES')
    expect(page.locator('#picked')).to_contain_text('without loading')
    go('size');do('ok')
    for i in range(24):
        check(wide[i][1])
        do('down')
    check(wide[0][1])
    do('up');check(wide[23][1])
    for i in [3,11,19]:
        go('size');do('ok')
        for _ in range(24):
            if active()==wide[i][1]:break
            do('down')
        check(wide[i][1]);do('ok');check('IMAGE SIZE');do('ok');check(wide[i][1])
    go('about');do('ok');check('BACK')
    expect(page.locator('#menu button:disabled')).to_have_count(3)
    for phrase in ['AUTHOR Y.Zhang','FREE & OPEN SOURCE','GPL-2.0-only']:
        expect(page.locator('#menu')).to_contain_text(phrase)
    page.locator('#lang').click();check('返回')
    expect(page.locator('#menu')).to_contain_text('免费开源固件')
    expect(page.locator('#menu')).to_contain_text('作者 Y.Zhang')
    do('back');check('关于固件 V3.23')
    expect(page.locator('#tasks input')).to_have_count(13)
    expect(page.locator('#tasks')).to_contain_text('中间两张应为点测')
    for mark in ('SPOT', 'FACE AE', 'STD AE', 'AE WAIT'):
        expect(page.locator('[data-s="aeLimit"]')).to_contain_text(mark)
    page.locator('#tasks input').first.check()
    page.locator('#lang').click()
    expect(page.locator('#count')).to_have_text('Done 1 / 13')
    expect(page.locator('#tasks')).to_contain_text('spot for the middle pair')
    page.locator('#clear').click()
    expect(page.locator('#count')).to_have_text('Done 0 / 13')
    for loc in (1,0):
        for tab,shortcut in [('iq','size'),('screen',41),('buttons','alias'),('user','about')]:
            go(shortcut)
            for i,ident in enumerate(model['pages'][tab]):
                title=model['opt'][ident][0][loc]
                if i:do('down')
                check(title)
                do('ok')
                expect(page.locator('#topic')).to_have_text(title)
                assert page.locator('#help').inner_text().strip()
                before=active()
                page.locator('#lang').click()
                page.locator('#lang').click()
                check(before)
                do('back');check(title)
        page.locator('#lang').click()
    count=page.evaluate("""() => {
      let n=0
      for(let i=0;i<stock.length;i++){
        jump('25');act('ok');act('ok',i);act('down');act('ok')
        const offered=rows().map(q=>q.id)
        if(which!=='26'||!offered.includes(value))throw Error('missing current choice')
        const expected=[0,1,2,3,4,5,6,7,8].filter(j=>stock[i]&(j<2?1<<j:4))
        if(expected.join()!==offered.join())throw Error('wrong stock availability')
        for(const fmt of offered){
          act('ok',fmt)
          if(choices[26]!==fmt)throw Error('bad format')
          act('ok')
          if(value!==fmt)throw Error('format not retained')
          n++
        }
      }
      reset()
      return n
    }""")
    assert count==308
    for w in [320,390,760,1280]:
        checkwidth(page,w)
        for _ in range(2):
            result=page.evaluate("""() => {
            const bad=[];const test=(where)=>{
              const b=document.querySelector('.lcd')
              if(b.scrollWidth>b.clientWidth+1||document.documentElement.scrollWidth>innerWidth)bad.push(where)
              for(const k of document.querySelectorAll('#menu button'))if(k.scrollWidth>k.clientWidth+1)bad.push(where)
              if(document.querySelectorAll('#menu [aria-current="true"]').length!==1)bad.push(where)
            }
            for(const [parent,items] of Object.entries(pages)){
              for(const id of items){
                jump(parent==='buttons'&&id==='33'?'alias':id);test(id)
                act('ok')
                for(let n=0;n<rows().length;n++){
                  test(id)
                  act('down')
                }
                act('back');test(id)
              }
            }
            reset()
            return bad
            }""")
            assert not result,(w,result)
            page.locator('#lang').click()
    if screens:
        go('size');do('ok')
        for _ in range(3):do('down')
        page.evaluate('window.scrollTo(0,0)')
        page.screenshot(path=screens/'size-en.png')
    page.locator('#reset').click()
    assert active()=='FULL FRAME OUTPUT'
    print('PASS 2 languages, 4 native pages, 29 settings plus dial alias, Q/F2, date/time fields and both London transitions, 24 sizes, 43 stocks / 308 format pairs, About, locks, values, cancel, keyboard, focus and responsive layout')

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('card',type=Path)
    ap.add_argument('--dir',type=Path,default=ROOT/'release')
    ap.add_argument('--only',choices=['card','guide'])
    ap.add_argument('--screens',type=Path)
    a=ap.parse_args()
    if not __debug__: raise SystemExit('Enable assertions')
    errors=[]
    with tempfile.TemporaryDirectory() as folder,sync_playwright() as pw:
        engine=pw.chromium.launch(executable_path=shutil.which('chromium') or shutil.which('google-chrome'),
                                  headless=True,args=['--disable-background-networking','--disable-dev-shm-usage'])
        ctx=engine.new_context(offline=True)
        page=ctx.new_page()
        page.set_default_timeout(10000)
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('request',lambda r:errors.append(r.url) if r.url.startswith(('http:','https:')) and not (r.is_navigation_request() and r.url.startswith('http://localhost/handbook-test/')) else None)
        if a.only!='guide':check_card(page,a.dir.resolve(),a.card.resolve(),Path(folder))
        if a.only!='card':check_guide(page,a.dir.resolve(),a.screens)
        assert not errors,errors
        engine.close()
        print('PASS no network requests or script errors')
if __name__=='__main__':main()

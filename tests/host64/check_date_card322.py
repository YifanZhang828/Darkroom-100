#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Offline checks for the V3.30 EXIF and date-back comparison page.

Uses synthetic EXIF and a two-colour coordinate chart made by the browser.
No photos, device or network are needed. A local Chromium is required.
"""
import argparse
from base64 import b64decode
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2] / 'release'


def segment(order='<', orient=1, date='2026:07:14 23:05:00', zone='+08:00',
            bad=None):
    """Produce a minimal TIFF with an Exif IFD and a single orientation."""
    def form(fmt, *args):
        return struct.pack(order + fmt, *args)
    buf = bytearray(b'II' if order == '<' else b'MM')
    buf += form('HIH', 42, 8, 2)
    buf += form('HHIHH', 0x112, 3, 1, orient, 0)
    buf += form('HHIII', 0x8769, 4, 1, 8 if bad == 'self' else 38, 0)
    assert len(buf) == 38
    fields = [(0x9003, date), (0x9011, zone)]
    if bad == 'double':
        fields.append(fields[0])
    fields = [(k, (v+'\0').encode('ascii')) for k, v in fields if v is not None]
    buf += form('H', len(fields))
    off = len(buf)+len(fields)*12+4
    for k, raw in fields:
        pos = 0xfffffff0 if bad == 'offset' else off
        buf += form('HHII', k, 2, len(raw), pos)
        off += len(raw)
    buf += bytes(4)+b''.join(v for _, v in fields)
    tag = b'Exif\0\0'+bytes(buf)
    return b'\xff\xe1'+struct.pack('>H', len(tag)+2)+tag


def check(page, screens):
    def text(q):
        return page.locator('#'+q).text_content()

    def change(**values):
        page.evaluate("""values=>{
          for(const [key,value] of Object.entries(values)){
            const e=document.getElementById(key)
            e.value=value
            e.dispatchEvent(new Event(e.nodeName==='INPUT'?'input':'change'))
          }
        }""", values)

    def triple(*expected):
        assert page.locator('#modes button span:last-child').all_text_contents() == list(expected)
        assert page.locator('#modes button.active').count() == 1

    assert text('result') == '2026.07.14 16:05 BST'
    triple('2026.07.14 16:05 BST','2026.07.14 15:05 GMT','2026.07.14 16:05 BST')
    for width in (1280, 820, 768, 390, 320):
        page.set_viewport_size({'width': width,'height': 900})
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), width
        if screens and width in (1280,390):
            page.screenshot(path=screens/f'date-check-{width}.png', full_page=True)
    page.set_viewport_size({'width': 1100, 'height': 920})
    page.locator('#modes button').nth(1).click()
    assert text('result') == '2026.07.14 15:05 GMT'
    change(zone=1)
    triple(*['2026.07.14 15:05 GMT']*3)
    change(zone=2, dst=2)
    triple(*['2026.07.14 23:05 CST']*3)
    change(zone=6, info=1, order=27)
    assert text('result') == '07-15-26'
    change(zone=0)
    triple(*['不印字']*3)
    change(zone=18, info=7, order=0, dst=0, offset='+00:00', day='2026-11-01', time='05:59')
    assert text('result') == '01:59 EDT'
    change(time='06:00:00')
    assert text('result') == '01:00 EST'
    change(zone=12, info=0, day='2026-03-29', time='00:59:59')
    assert text('result') == '2026.03.29 00:59 GMT'
    change(time='01:00')
    assert text('result') == '2026.03.29 02:00 BST'
    change(day='2025-02-29')
    assert '请核对' in text('result')
    change(day='2024-02-29',offset='+14:01')
    assert '请核对' in text('result')
    change(offset='-03:30',zone=11,info=2)
    assert text('result') == '2024.02.29 08:30', text('result')  # Dubai
    change(zone=10)
    assert text('result') == '2024.02.29 10:15', text('result')  # Kathmandu
    page.locator('#reset').click()
    print('PASS selections, 5 viewport widths, repeated hour, London switch, leap day, half-hour, fixed zones and invalid data')
    raw = page.evaluate("""()=>{
      const c=document.createElement('canvas'),ctx=c.getContext('2d')
      c.width=1152;c.height=720
      ctx.fillStyle='#10364b';ctx.fillRect(0,0,c.width,c.height)
      ctx.fillStyle='#f8c384';ctx.fillRect(760,585,360,125)
      return c.toDataURL('image/jpeg',0.88).split(',')[1]
    }""")
    jpeg = b64decode(raw,validate=True)
    assert jpeg[:2] == b'\xff\xd8'
    def inject(data):
        return jpeg[:2]+data+jpeg[2:]

    def load(data):
        page.locator('#file').set_input_files({'name': 'TEST.JPG', 'mimeType':'image/jpeg', 'buffer':data})
        page.wait_for_function("""()=>!['范例','读取中'].includes(document.getElementById('source').textContent)
            && document.getElementById('empty').textContent!=='正在读取原片…' ||
            !document.getElementById('actual').hidden""")

    for order in '<>':
        for orient in range(1,9):
            data = inject(segment(order,orient))
            load(data)
            assert text('source') == '原片 EXIF' and text('result') == '2026.07.14 16:05 BST'
            assert text('dims') == '1152 × 720' and page.locator('#actual').is_visible()
            pixel = page.evaluate("""()=>{
                const c=document.getElementById('actual')
                return [...c.getContext('2d').getImageData(c.width/2,c.height/2,1,1).data]
            }""")
            assert pixel[0]>235 and pixel[1]>170 and 115<pixel[2]<150, (orient,pixel)
    print('PASS both TIFF byte orders and 8 EXIF orientations, sensor-relative corner sampled independently')

    for d,field in ((jpeg,'day'),(inject(segment(zone=None)),'offset'),(inject(segment(date=None)),'day')):
        load(d)
        assert text('source')=='缺少字段' and '请核对' in text('result')
        assert page.locator('#'+field).input_value() == ''
    load(inject(segment(zone=None)))
    change(offset='+08:00')
    assert text('source')=='手动试算' and text('result') == '2026.07.14 16:05 BST'
    for d in (segment(date='2024:02:30 01:00:00'),segment(zone='+14:01')):
        load(inject(d))
        assert text('source')=='字段异常' and '请核对' in text('result')
    malformed = [b'not an image', b'\xff\xd8\xff\xe1\xff\xff', jpeg[:6], inject(segment()+segment())]
    malformed += [inject(segment(bad=case)) for case in ('self','offset','double')]
    malformed += [inject(segment(orient=0)),inject(segment(zone='ZZ'))]
    for d in malformed:
        load(d)
        assert text('source')=='未读入', d[:15]
        assert page.locator('#actual').is_hidden() and page.locator('#offset').input_value()==''
        assert page.evaluate("""()=>{
            const c=document.getElementById('ideal')
            return !c.getContext('2d').getImageData(0,0,c.width,c.height).data.some(Boolean)
        }""")
    # A large SOF only exercises the preview opt-in. No oversized map is allocated.
    big=bytearray(inject(segment()))
    p=big.index(b'\xff\xc0')
    big[p+5:p+9]=struct.pack('>HH',8736,11648)
    load(bytes(big))
    assert text('dims')=='11648 × 8736' and page.locator('#show').is_visible()
    assert page.locator('#actual').is_hidden() and text('result')=='2026.07.14 16:05 BST'
    change(zone=0)
    load(inject(segment(zone='+14:01')))
    assert text('source')=='字段异常' and text('result')=='不印字'
    assert page.locator('#show').is_hidden()
    print('PASS large image waits for preview request, date validation still runs with imprint off')
    # Choosing the example or a new photo must invalidate old async decodes.
    assert page.evaluate("""async()=>{
        let finish
        const delay=new Promise(resolve=>finish=resolve)
        const p=loadPhoto({name:'slow.jpg',size:16,slice:()=>({arrayBuffer:()=>delay})})
        example()
        finish(new Uint8Array([255,216,255,0]).buffer)
        await p
        return el('source').textContent==='范例'&&el('result').textContent==='2026.07.14 16:05 BST'&&el('actual').hidden
    }""")
    print('PASS missing metadata, manual fallback, invalid fields, 9 malformed inputs, stale image and stale label rejection')


def check_stills(page, folder, peer, screens):
    """Proof with the independent JPEG decoder used by the browser.

    Loading a full-sized synthetic file tests preview opt-in, the actual
    lower-right crop and the EXIF converter together. This does not attempt
    OCR. Text targets are fixed in replay_v322_datestills.py.
    """
    data = (folder / 'expected.json').read_bytes()
    if peer:
        assert (peer / 'expected.json').read_bytes() == data
    samples = json.loads(data)
    assert len(samples) == 6 and len({r['name'] for r in samples}) == 6
    page.set_default_timeout(90000)
    page.set_viewport_size({'width': 1220, 'height': 940})
    signs = []
    for i, row in enumerate(samples):
        name = row['name']
        assert re.fullmatch(r'[A-Za-z0-9-]+[.]JPG', name)
        path = folder / name
        raw = path.read_bytes()
        assert hashlib.sha256(raw).hexdigest() == row['sha256']
        if peer:
            assert (peer / name).read_bytes() == raw
        page.locator('#reset').click()
        page.locator('#file').set_input_files(path.resolve())
        page.locator('#show').wait_for(state='visible')
        assert not page.locator('#actual').is_visible()
        assert page.locator('#source').text_content() == '原片 EXIF'
        assert page.locator('#dims').text_content() == '11648 × 7768'
        assert page.locator('#offset').input_value() == row['offset']
        assert page.locator('#day').input_value() == row['time'][:10].replace(':','-')
        assert page.locator('#time').input_value() == row['time'][11:]
        for field, choice in zip(('zone', 'order', 'info', 'dst'), row['style']):
            page.locator('#'+field).select_option(str(choice))
        page.locator('#mono').set_checked(row['film']==25)
        assert page.locator('#result').text_content() == row['expected']
        page.locator('#show').click()
        page.locator('#actual').wait_for(state='visible')
        proof=page.evaluate("""()=>{
          const c=document.getElementById('actual')
          const bytes=c.getContext('2d').getImageData(0,0,c.width,c.height).data
          let light=0,red=0,x0=c.width,x1=0,y0=c.height,y1=0
          for (let i=0;i<bytes.length;i+=4){
            if (bytes[i] < 100) continue
            light++
            if(bytes[i]-bytes[i+2]>25)red++
            const x=(i/4)%c.width, y=Math.floor(i/4/c.width)
            x0=Math.min(x0,x); x1=Math.max(x1,x)
            y0=Math.min(y0,y); y1=Math.max(y1,y)
          }
          return [light,red,x0,x1,y0,y1,c.width,c.height]
        }""")
        light, red, x0, x1, y0, y1, w, h = proof
        assert light > 2000 and 0 < x0 < x1 < w-1 and 0 < y0 < y1 < h-1, (name,proof)
        assert red < .01*light if row['film']==25 else red > .25*light, (name,proof)
        signs.append(tuple(proof))
        if screens:
            page.screenshot(path=screens/('imprint-%02d.png'%(i+1)), full_page=True)
            # Export only the synthetic sample canvas for the offline example sheet.
            picture=page.locator('#actual').evaluate("c => c.toDataURL('image/png').split(',')[1]")
            (screens/('imprint-canvas-%02d.png'%(i+1))).write_bytes(b64decode(picture,validate=True))
        print('PASS',name,row['expected'],'lit, red, bounds and canvas',proof,flush=True)
    assert signs[0] != signs[1] and signs[3] != signs[4]
    print('PASS six full-size synthetic JPGs, EXIF, opt-in, visible unclipped marks' +
          (' and byte-identical paired files' if peer else ''))


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--dir',type=Path,default=ROOT)
    ap.add_argument('--screens',type=Path)
    ap.add_argument('--samples',type=Path,help='synthetic files from replay_v322_datestills.py')
    ap.add_argument('--pair',type=Path,help='check byte identity with the second simulation')
    opts=ap.parse_args()
    if opts.pair and not opts.samples:
        ap.error('--pair requires --samples')
    if not __debug__:
        raise SystemExit('Run with Python assertions on')
    if opts.screens:
        opts.screens.mkdir(parents=True,exist_ok=True)
    doc=(opts.dir/'GFX100S-V3.30-Date-Check.html').read_text(encoding='utf-8')
    guide=(opts.dir/'GFX100S-V3.30-Guide.html').read_text(encoding='utf-8')
    get_wasm=lambda s:re.findall(r"const clockBytes='([A-Za-z0-9+/=]+)'",s)
    assert len(get_wasm(doc))==1 and get_wasm(doc)==get_wasm(guide)
    menu=json.loads(re.search(r'const guideData=(.*)',guide).group(1))['opt']
    expected=[[item[0] for item in menu[key][1]] for key in ('28','56','57','58')]
    assert json.loads(re.search(r'const choices=(.*)',doc).group(1))==expected
    errors=[]
    with sync_playwright() as pw:
        chrome=pw.chromium.launch(executable_path=shutil.which('chromium') or shutil.which('google-chrome'),
                                  headless=True,args=['--disable-background-networking','--disable-dev-shm-usage'])
        ctx=chrome.new_context(offline=True)
        page=ctx.new_page()
        page.set_default_timeout(30000)
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('request',lambda r:errors.append(r.url))
        page.set_content(doc)
        check(page,opts.screens)
        if opts.samples:
            check_stills(page,opts.samples,opts.pair,opts.screens)
        assert not errors, errors
        print('PASS guide and checker have identical menu labels and calendar, no network requests or script errors')
        chrome.close()


if __name__=='__main__':
    main()

#!/usr/bin/env python3
"""Exercise the local timestamp preflight. Synthetic headers only, not body output.
SPDX-License-Identifier: GPL-2.0-only
"""
import argparse
import io
import json
from pathlib import Path
import shutil
import struct
from unittest.mock import patch
import zipfile
from playwright.sync_api import sync_playwright

SECRET = 'private-person-42'
UTC = '+05:45'
TIME = '2028:02:29 00:01:02'
HERE = Path(__file__).resolve()
PAGE = HERE.parents[2] / 'release/GFX100S-V3.23-Exif-Time.html'


def jpg(*, byte='<', day=TIME, zone=UTC, body='GFX100S', version='2.13',
        edited=False, repeated=False, repeated_tag=False, trailing=True, shift=False):
    """EXIF IFD0 and EXIF subdirectory. The final image scan is intentionally absent."""
    def pack(fmt, *values):
        return struct.pack(byte + fmt, *values)
    def field(tag, order, pos):
        return pack('HHII', tag, 2, len(order), pos)
    def fmt(text):
        return text.encode() + (b'\0' if trailing else b'')
    name = f'Digital Camera {body} Ver{version}' if not edited else 'Editor v2.13'
    attrs = [(0x110, body), (0x131, name), (0x13b, SECRET)]
    extra = [(0x9003, day), (0x9011, zone), (0x9010, '+14:00'), (0x9012, '-12:00')]
    if repeated_tag:
        extra.append((0x9011, '-02:30'))
    extra = [(tag, val) for tag, val in extra if val is not None]
    sub = 8 + 2 + (len(attrs) + 1)*12 + 4
    strings = sub + 2 + 12*len(extra) + 4
    content = bytearray()
    def item(tag, value):
        pos = strings + len(content)
        raw = fmt(value)
        content.extend(raw)
        return field(tag, raw, 0xffffffff if shift and tag == 0x9011 else pos)
    tiff = (b'II' if byte == '<' else b'MM') + pack('HIH', 42, 8, len(attrs)+1)
    tiff += b''.join(item(*e) for e in attrs)
    tiff += pack('HHIIIH', 0x8769, 4, 1, sub, 0, len(extra))
    tiff += b''.join(item(*e) for e in extra) + bytes(4) + content
    app = b'Exif\0\0' + tiff
    segment = b'\xff\xe1' + struct.pack('>H', len(app)+2) + app
    frame = bytes.fromhex('ffc0000b080020004001011100ffda0008010100003f00')
    return b'\xff\xd8' + segment * (2 if repeated else 1) + frame


def raf(**kw):
    preview = jpg(**kw)
    head = bytearray(148)
    head[:16] = b'FUJIFILMCCD-RAW '
    head[84:92] = struct.pack('>II', len(head), len(preview))
    return head + preview + bytes(32)


def zipdata(entries, *, stored=False, zip64=False, descriptor=False):
    class Pipe(io.BytesIO):
        def seek(self, *args):
            raise io.UnsupportedOperation
    buf = Pipe() if descriptor else io.BytesIO()
    method = zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED
    limit = 128 if zip64 else zipfile.ZIP64_LIMIT
    with patch.object(zipfile, 'ZIP64_LIMIT', limit):
        with zipfile.ZipFile(buf, 'w', method) as z:
            z.comment = b'Archive Zip CK'
            for name, payload in entries:
                z.writestr(name, payload)
    return buf.getvalue()


def run(page, screenshots):
    counts = 0
    def choose(rows):
        nonlocal counts
        files = [dict(name=name, mimeType='application/octet-stream', buffer=bytes(raw)) for name,raw in rows]
        page.locator('#files').set_input_files(files)
        page.locator('#pick:enabled').wait_for()
        page.locator('#drop:not([aria-busy])').wait_for()
        counts += 1

    def result(rows, size):
        choose(rows)
        assert page.locator('#panel').is_visible()
        entries = page.locator('#list .entry:not(.head)')
        assert entries.count() == size, (counts, size, entries.all_inner_texts()[:3])
        assert page.locator('#list .file').count() == 0
        with page.expect_download() as dl:
            page.locator('#save').click()
        text = dl.value.path().read_text(encoding='utf-8')
        assert all(needle not in text for needle in (SECRET, UTC, TIME, '00:01', '2028', 'A.RAF', '.zip', 'hello'))
        data = json.loads(text)
        assert data['schema'] == 'gfx-exif-time/1' and data['cameraImprintVerified'] is False
        assert set(data) == {'schema','scope','cameraImprintVerified','counts','items'}
        assert len(data['items']) == size == sum(data['counts'].values())
        for row in data['items']:
            assert set(row) == {'type','gfx100s','version','date','offset','state'}
        for k,v in data['counts'].items():
            assert int(page.locator('#'+k).inner_text()) == v
        return data

    def layouts(stem):
        for width in (1280,1000,768,740,560,390,320):
            page.set_viewport_size(dict(width=width, height=935))
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), (stem,width)
            if screenshots and width in (390,1280):
                page.screenshot(path=screenshots/f'time-{stem}-{width}.png')
    layouts('start')
    good = [('./hello/A.RAF',raf()), ('hello/中文.B.raf',raf(byte='>',trailing=False)),
            ('hello/C.jpg',jpg()), ('hello/D.JPEG',jpg(zone='-14:00',byte='>'))]
    expected = result([(n.split('/')[-1],img) for n,img in good],4)
    assert expected['counts'] == {'good':4,'lack':0,'other':0}
    assert [r['type'] for r in expected['items']] == ['RAF','RAF','JPG','JPG']
    extras = [('__MACOSX/hello/._A.RAF',b'AppleDouble'), ('._DSCF.JPG',b'double'), ('.DS_Store',b'x'),('note.txt',b'test')]
    for stored in (True,False):
        for zip64 in (True,False):
            for descriptor in (True,False):
                payload = zipdata(good+extras,stored=stored,zip64=zip64,descriptor=descriptor)
                assert result([('Archive.zip',payload)],4) == expected
    print('PASS two TIFF byte orders, JPG and RAF, 8 ZIP variants including deflate, data descriptors and ZIP64')
    badrow = [
        ('foo.RAF',raf(zone=None)), ('baz.jpg',jpg(day=None)), ('two.jpg',jpg(zone=None, day=None)),
        ('jan.jpg',jpg(day='2026:02:29 00:01:00')), ('clock.jpg',jpg(day='2026:11:30 24:00:00')),
        ('mins.jpg',jpg(zone='+08:60')), ('range.jpg',jpg(zone='+14:01')),
        ('bad.jpg',jpg(zone='08:00')), ('seconds.jpg',jpg(day='2026:11:30 23:59:60')),
        ('sign.jpg',jpg(zone='?08:00'))]
    errors = result(badrow, len(badrow))
    assert errors['counts']['lack'] == len(badrow)
    assert [(r['date'],r['offset']) for r in errors['items']][:3] == [('ok','missing'),('missing','ok'),('missing','missing')]
    assert all('bad' in (r['date'],r['offset']) for r in errors['items'][3:])
    models=[('i.jpg',jpg(body='GFX100S II')),('ii.raf',raf(body='GFX100')),('edit.jpg',jpg(edited=True)),
            ('old.jpg',jpg(version='2.11')),('new.jpg',jpg(version='2.130'))]
    check = result(models, len(models))
    assert check['counts']['other'] == len(models)
    assert [item['version'] for item in check['items']] == ['','','','2.11','']
    assert [item['gfx100s'] for item in check['items']] == [False,False,True,True,True]
    print('PASS 10 missing/invalid fields, no fallback to modification/digitization times, 5 body and software controls')
    unsafe='<img src=x onerror=alert(1)>'+SECRET+'.RAF'
    full=result([(unsafe,raf()),('bbb.jpg',jpg(zone=None)),('ccc.jpeg',jpg(version='1.00')),('bad.raf',b'?')],4)
    assert full['counts'] == {'good':1,'lack':1,'other':2}
    layouts('mixed')
    page.locator('#names').check()
    assert page.locator('.file').first.inner_text()==unsafe
    assert not page.locator('img').count()
    with page.expect_download() as dl:
        page.locator('#save').click()
    assert json.loads(dl.value.path().read_text())==full
    layouts('name')
    page.locator('#reset').click()
    assert page.locator('#panel').is_hidden() and page.locator('#list').inner_text()==''
    assert not page.locator('#names').is_checked() and page.locator('#good').inner_text()=='—'
    print('PASS anonymous JSON also with filenames shown, reset, seven viewport widths, inert local strings')
    damaged = [
        ('tiny.raf',b'abc'),('out.raf',raf()[:84]+bytes.fromhex('ffffffff')+raf()[88:]),
        ('twice.jpg',jpg(repeated=True)),('twice2.jpg',jpg(repeated_tag=True)),
        ('ptr.jpg',jpg(shift=True)),('scan.jpg',jpg()[:-3]),('other.jpg',b'not-a-JPEG'),
        ('files.zip',b'missing'),('empty.zip',zipdata(extras)),
        ('many.zip',zipdata([(str(i)+'.RAF',raf()) for i in range(65)])),
        ('partial.zip',zipdata(good)[:-4])]
    original=zipdata(good[:1])
    c=original.index(b'PK\1\2')
    for n,where,repl in [('name',30,b'!?'),('method',8,b'\5\0'),('flag',6,b'\1\0'),
                         ('offset',c+42,b'\xfe\xff\xff\xff'),('size',22,b'\0\0\0\0')]:
        blob=bytearray(original);blob[where:where+len(repl)] = repl
        damaged.append((n+'.zip',blob))
    damaged_result=result(damaged,len(damaged))
    assert damaged_result['counts']['other']==len(damaged)
    assert all(r['date']=='unknown' and not r['version'] for r in damaged_result['items'])
    mixed=zipdata([('bad.raf',b'x'),('foo.JPG',jpg())])
    assert result([('mixed.zip',mixed)],2)['counts']=={'good':1,'lack':0,'other':1}
    choose([(f'{i}.jpg',jpg()) for i in range(65)])
    assert page.locator('#panel').is_hidden() and '64' in page.locator('#caption').inner_text()
    assert result([('test.zip',zipdata(good))],4)==expected
    print('PASS',len(damaged),'unreadable structures, mixed archives, batch limit and clean retry,',counts,'selections')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--page', type=Path,default=PAGE)
    ap.add_argument('--screens',type=Path)
    ap.add_argument('--browser',default=shutil.which('chromium'))
    args=ap.parse_args()
    if args.screens:
        args.screens.mkdir(parents=True, exist_ok=True)
    faults=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=args.browser,args=['--disable-background-networking','--disable-dev-shm-usage'])
        page=browser.new_page(offline=True,accept_downloads=True)
        page.set_default_timeout(90000)
        page.on('request',lambda r:faults.append('unexpected request'))
        page.on('pageerror',lambda exc:faults.append(str(exc)))
        page.set_content(args.page.read_text(encoding='utf-8'))
        run(page,args.screens)
        browser.close()
    assert not faults, faults[:3]
    print('PASS offline, no script errors or requests. This checks fields only, not camera-side capture.')

if __name__=='__main__':
    main()

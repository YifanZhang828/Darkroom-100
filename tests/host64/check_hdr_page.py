#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Offline UI regression. The browser receives only locally generated test bytes."""
import argparse
from pathlib import Path
import shutil
from playwright.sync_api import sync_playwright

def check(paths,expected=None):
    html=Path(__file__).resolve().parents[2]/'release/check.html'
    errors=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=shutil.which('chromium'))
        ctx=browser.new_context(offline=True,locale='zh-CN',viewport={'width':1040,'height':960})
        ctx.route('**/*',lambda r:r.abort())
        page=ctx.new_page()
        page.on('request',lambda request:errors.append(request.url))
        page.on('pageerror',lambda error:errors.append(str(error)))
        page.set_content(html.read_text('utf-8'))
        assert not errors,errors
        page.locator('#files').set_input_files([str(p.resolve()) for p in paths])
        page.wait_for_function("n=>document.querySelectorAll('article[data-outcome]').length===n",arg=len(paths),timeout=120000)
        rows=page.locator('article').evaluate_all("els=>els.map(el=>[el.dataset.outcome,el.innerText])")
        for f,(status,txt) in zip(paths,rows,strict=True):
            print(f.name,status,' / '.join(txt.splitlines()[2:])[:155],flush=True)
        assert not errors,errors
        assert len(rows)==len(paths)
        if expected is None:assert all(x[0]=='on' and '胶片余量已核对' in x[1] and 'V3.23' in x[1] for x in rows)
        else:
            for f,row,want in zip(paths,rows,expected,strict=True):
                assert row[0]==want[0] and want[1] in row[1],(f,row,want)
        page.locator('#reset').click()
        assert page.locator('article').count()==0
        browser.close()
        print('PASS offline browser verdicts, no external requests and clear action.')

if __name__=='__main__':
    if not __debug__:raise SystemExit('Assertions required')
    p=argparse.ArgumentParser()
    p.add_argument('samples',type=Path)
    check(sorted(p.parse_args().samples.glob('*.jpg')))

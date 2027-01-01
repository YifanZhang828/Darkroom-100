# SPDX-License-Identifier: GPL-2.0-only
"""Round-trip the V3.30 field checklist in a browser without camera results."""
import argparse,json,shutil
from pathlib import Path
from playwright.sync_api import sync_playwright
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--screens',type=Path)
args=parser.parse_args()
if not __debug__:parser.error("keep Python assertions on")
if args.screens:args.screens.mkdir(exist_ok=True,parents=True)
file=Path(__file__).resolve().parents[2]/'release/GFX100S-V3.30-Field.html'
assert '5 张' in file.read_text() and 'FACE AE' in file.read_text() and 'SPOT' in file.read_text()
errors=[]
with sync_playwright() as pw:
 b=pw.chromium.launch(executable_path=shutil.which('chromium'),args=['--disable-background-networking','--disable-dev-shm-usage'])
 page=b.new_page(offline=True,accept_downloads=True)
 page.set_default_timeout(90000)
 page.on('pageerror',lambda e: errors.append(str(e)))
 page.on('request',lambda r: errors.append(r.url[:64]))
 page.set_content(file.read_text())
 assert page.locator('details').count()==5 and page.locator('.unit').count()==22
 assert page.locator('#done').text_content()=='已实测 0 / 22 项'
 assert page.locator('select').count()==22
 for w in (1280,820,560,390,320):
  page.set_viewport_size({'width':w,'height':930})
  page.evaluate("document.querySelectorAll('details').forEach(d=>d.open=true)")
  assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"),w
  if args.screens and w in (390,1280):page.screenshot(path=str(args.screens/f'field-{w}.png'))
 page.set_viewport_size({'width':1100,'height':880})
 def advance(selector,txt):page.locator(selector).fill(txt)
 advance('#setup','GF 50 mm + 上海')
 advance('#memo','1/250 与 1/200\n固定 ISO 200')
 advance('#note-blank','复核 DST <strong>01:30</strong>\n第二行')
 for i in range(22):page.locator('select').nth(i).select_option(('ok','bad','skip','todo')[i%4])
 assert page.locator('#done').text_content()=='已实测 12 / 22 项'
 assert page.locator('#counts').text_content()=='符合 6　异常 6　未测或待测 10'
 def export(btn):
  with page.expect_download() as dl:page.locator('#'+btn).click()
  return dl.value.path().read_bytes()
 saved=export('save'); record=json.loads(saved)
 assert record['schema']=='GFX100S/2.13/photos/3.30/field/1'
 assert len(record['rows'])==22 and record['rows'][1]['result']=='bad'
 assert record['setup']=='GF 50 mm + 上海'
 s=export('send').decode('utf-8-sig')
 assert s.count('[遇到异常]')==6 and '1/250 与 1/200' in s and '<strong>01:30</strong>' in s
 def restore(buf):
  page.locator('#load').set_input_files({'name':'test.json','mimeType':'application/json','buffer':buf})
 def message(t):
  page.locator('#message').filter(has_text=t).wait_for(state='visible')
 for bad in (b'{}',b'x'*170000,b'{l',json.dumps({**record,'schema':'GFX100S/2.13/photos/3.22/field/1'}).encode(),json.dumps({**record,'rows':record['rows'][:-1]}).encode(),json.dumps({**record,'rows':[record['rows'][1]]*22}).encode()):
  page.evaluate("document.getElementById('message').textContent=''")
  restore(bad);message('无法读入')
  assert page.evaluate('data()')==record
 advance('#setup','已修改')
 page.once('dialog',lambda d:d.dismiss())
 restore(saved);message('已取消')
 assert page.locator('#setup').input_value()=='已修改'
 page.once('dialog',lambda d:d.accept())
 restore(saved);message('已从本机恢复')
 assert page.evaluate('data()')==record
 assert page.locator('#note-blank + .printValue strong').count()==0
 page.evaluate("document.querySelectorAll('details').forEach(d=>d.open=false)")
 page.evaluate("dispatchEvent(new Event('beforeprint'))")
 assert page.locator('details[open]').count()==5
 page.evaluate("dispatchEvent(new Event('afterprint'))")
 assert not page.locator('details[open]').count()
 assert not errors,errors
 b.close()
print('PASS 22 unmarked field checks. Five viewport widths, JSON and text, six bad imports, cancel, resume, print states and zero network requests.')

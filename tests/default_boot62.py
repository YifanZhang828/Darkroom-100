# SPDX-License-Identifier: GPL-2.0-only
"""Check the cold boot JPEG setting and in-session choices on both compiled slots."""
import json,sys,struct,hashlib
from guest5 import Guest,read_card,root,record,pack32
from pathlib import Path
def verify(tag,original=False):
 image=read_card(tag)
 rows=[]
 for slot in ('a','b'):
  g=Guest(tag,image,slot)
  get='gfx_pro_native_menus_get_jpeg_hdr'
  addr=g.opts+2
  expected=0 if original else 3
  state=g.sym['g_pro_menu_state']
  size = 84 if original else 88  # V3.22 adds three date selectors, then padding.
  extent = size + 4  # include the theme
  # A menu reset does not own any bytes beyond these two structures.
  assert g.sym['g_pro_ui_theme']==state+size
  pre=g.r(state,extent+30)
  if not original: assert pre[84:88]==bytes(4)
  assert pre[22]==expected
  assert g.r(g.sym['k_pro_menus']+48+2,1)==bytes([expected])
  print('initial',tag,slot,hex(state),pre[:24].hex(),hex(g.sym.get('k_pro_menus',0)),flush=True)
  assert g.start(get)==expected and g.r(addr,1)==bytes([expected])
  hdr=g.r(state,extent+30)
  assert g.i(state)==0x47465839 and hdr[22]==expected
  # Change the volatile menu byte exactly as a menu edit. Multiple queries must
  # keep the chosen JPEG quality, without refreshing the boot value.
  for val in (0,2,1,3,0):
   g.b(addr,val);current=g.r(state,extent+30)
   assert current[:22]==hdr[:22] and current[23:]==hdr[23:]
   for i in range(16):
    assert g.start(get)==val and g.r(state,extent+30)==current
   other='b'if slot=='a'else'a'
   spare=Guest(tag,image,other)
   assert spare.opts==g.opts
   spare.w(state,current)
   assert spare.start(get)==val and spare.r(state,extent+30)==current
   del spare
  # Exercise the first-use path with an invalid menu magic and nonzero values.
  for fill in (0,0xa5,0xff):
   guard=g.r(state+extent,30)
   g.w(state,bytes([fill])*extent)
   assert g.start(get)==expected
   assert g.r(state,extent)==hdr[:extent] and g.r(state+extent,30)==guard,(slot,fill)
  cold=Guest(tag,image,slot)
  assert cold.start(get)==expected and cold.r(state,100)==hdr[:100]
  rows.append(dict(slot=slot,default=expected,address=addr,initial_hex=pre.hex(),menu_hex=hdr.hex(),checks=80))
 print('PASS',tag,'cold and reinitialised defaults, A/B in-session choice and fresh boot',expected,flush=True)
 (root/'experiments'/(tag+'-defaultboot.json')).write_text(json.dumps(rows,indent=2))
 return rows
if __name__=='__main__':verify(sys.argv[1],len(sys.argv)>2 and sys.argv[2]=='previous')

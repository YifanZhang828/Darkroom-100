# SPDX-License-Identifier: GPL-2.0-only
"""A frame enters the optional extended curve only after the camera's triple-stop metering and dual tagging."""
from guest5 import Guest,read_card,D,C,root,record,pack32
import struct,itertools,sys
img=sys.argv[1];blob=read_card(img);out={}
for slot in 'ab':
 g=Guest(img,blob,slot)
 assert g.i(0x02314eec)==0xea960da7  # stock STRB is replaced by a B, not a BL
 state=g.sym['g_pro_menu_state']
 g.start('gfx_pro_native_menus_get_jpeg_hdr')
 INFO,KEYS=0x1c97eb8,0x1cbf518
 count=0;sync=0
 for iso,movie,choice,priority,hh in itertools.product((0,3,17,19,20,21,35,36),(0,1),(0,0x20,0x21),(0,1),(0,1)):
  g.b(INFO+0x78,iso);g.w(KEYS,pack32(movie<<26));g.b(state+79,choice)
  ready=20<=iso<=35 and not movie
  assert g.start('pro_picture_dr_ready')==int(ready)
  for n in range(3):
   ev=g.start('pro_picture_dr_offset',n,priority,hh,100*n)
   expected=300 if ready and choice==0x20 and not (priority or hh) and n==2 else 100*n
   assert ev==expected,(iso,movie,choice,n,priority,hh,ev,expected)
   count+=1
 # AE, frame and dedicated tone record must agree. Confirm the original
 # DR400 value is retained by the stock writer on a tagged photograph.
 spbase=C+0x400
 for fn,ae,marker,offset in itertools.product((1,2,3,4),(1,2,3,4),(1,2,3,4),(-1,0,100,200,299,300,301)):
  f=bytearray(0x6000);f[0xe1c]=fn;f[0x401d]=marker;f[0x8e7]=fn
  x=bytearray(0x60);x[0x1e]=ae;struct.pack_into('<h',x,0x1c,offset)
  g.w(D,f);g.w(C,x);g.set(4,D);g.set(11,spbase);g.w(spbase+8,pack32(C))
  g.start(0x02314eec,fn,stop=0x02314ef0,limit=4000)
  if fn==ae==marker==3 and offset==300:f[0xe1c]=f[0x401d]=4
  f[0xee4]=fn
  assert g.r(D,len(f))==f and g.r(C,len(x))==x,(slot,fn,ae,marker,offset)
  assert g.reg(4)==D and g.reg(11)==spbase
  sync+=1
 out[slot]=dict(policy=count,frame=sync)
 print('PASS',slot,count,'metering limits and',sync,'captured AE tag checks, preserved EXIF class',flush=True)
record(img,'dynamic62',out)

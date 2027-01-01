# SPDX-License-Identifier: GPL-2.0-only
"""Run 2.13's correction decision with the actual release dispatcher and slot binaries."""
import sys, itertools, struct
from guest5 import Guest,read_card,D,root,record
tag=sys.argv[1]
img=read_card(tag)
ref=bytearray(0x7680)
for o,v in ((0x2c,1),(0x34,4),(0x8cc,0x24),(0x959,1),(0xd45,1),(0xe8c,1),(0xe90,0x15)):ref[o]=v
counts={}
for slot in 'ab':
 g=Guest(tag,img,slot)
 assert 'gfx_pro_tramp_uhdr_render' in g.sym
 assert g.i(0x22a6edc)>>24==0xeb
 assert g.i(0x22a6ec4)==0xe5d43906
 assert g.i(0x229c1d4)==0xe5d53906
 assert g.start('gfx_pro_native_menus_get_jpeg_hdr')==3
 g.stub(0x12e4138,0)
 n=0
 for menu in (3,0,1,2):
  g.b(g.opts+2,menu)
  assert g.start('gfx_pro_native_menus_get_jpeg_hdr')==menu
  for kind,drive,depth,dr,original in itertools.product([0,1,2],[0x21,0x22,0x23,0x24,0x1d,0x1f,0x20,0x19,0x1a],[1,0x15,0x29],[0,1,2,3,4],[0,1,2]):
   ref[0x906]=kind;ref[0x8cc]=drive;ref[0xe90]=depth;ref[0xe1c]=dr
   ref[0xd45]=4 if original==1 else 1
   ref[0xee3]=int(original==2)
   g.w(D,ref)
   wanted=int(bool(kind or original or (menu==3 and 0x21<=drive<=0x24 and depth in (1,0x15))))
   for k in range(4,12):g.set(k,0xda0000+k)
   got=g.start(0x22a6eac,D,limit=8000)
   assert got==wanted,(slot,menu,kind,drive,depth,dr,original,got,wanted)
   assert all(g.reg(k)==0xda0000+k for k in range(4,12))
   assert g.r(D,len(ref))==ref and g.r(g.opts+2,1)==bytes([menu])
   n+=1
 g.b(g.opts+2,3)
 ref[0x906]=0;ref[0xe90]=0x15;ref[0x8cc]=0x24;ref[0xd45]=1;ref[0xee3]=0
 sizes=[[(11648, 8736), (11648, 7768), (11648, 6552), (8736, 8736), (11648, 4304), (10928, 8736), (10192, 8736)], [(8256, 6192), (8256, 5504), (8256, 4640), (6192, 6192), (8256, 3048), (7744, 6192), (7232, 6192)], [(4000, 3000), (4000, 2664), (4000, 2248), (2992, 2992), (4000, 1480), (3744, 3000), (3504, 3000)]]
 for size,ss in enumerate(sizes):
  for ar,expected in enumerate(ss):
   assert (g.start(0x12daed4,size,ar),g.start(0x12db044,size,ar))==expected
 g.b(0x1c97eb8,0x24);g.b(0x1c97eb8+0x70,0);g.b(0x1c97eb8+0x58d,0)
 for v in (0,9,11,12,13,14):
  g.b(g.opts+41,v)
  for sz,final,ar,crop in itertools.product(range(5),range(5),range(9),range(2)):
   ref[0x8d8]=sz;ref[0xd46]=final;ref[0x8da]=ar;ref[0x947]=crop
   g.w(D,ref)
   wanted=int(sz<3 and sz==final and ar<7 and crop==0 and (sz>0 or v<12))
   ok=g.start(0x22a6eac,D,limit=8000)
   assert ok==wanted,(slot,v,sz,final,ar,crop,ok,wanted)
   assert g.r(D,len(ref))==ref and g.r(g.opts+41,1)==bytes([v])
   n+=1
 g.b(g.opts+41,0)
 for i in [0x8d8,0xd46,0x8da,0x947]:ref[i]=0
 g.w(D,ref)
 for m in [0xa5,0xa6,0xa7,0xa9]:
  g.stub(0x12e4138,1);g.stub(0x12e41ac,m)
  assert g.start(0x22a6eac,D,limit=8000)==0
  n+=1
 counts[slot]=n
 print('PASS',slot,n,'render decision calls, job, quality policy and r4-r11 unchanged',flush=True)
record(tag,'render62',counts)

# SPDX-License-Identifier: GPL-2.0-only
"""Verify JPEG scan, MPF, ISO, XMP, decode main and gain, and measure registration.
Read-only analysis for trusted, full-field GFX100S L, M and S frames.
"""
from pathlib import Path
from io import BytesIO
import numpy as np
from PIL import Image
import json,sys,hashlib,re,struct
Image.MAX_IMAGE_PIXELS=120000000
def digest(d):return hashlib.sha256(d).hexdigest()
def markers(d):
 i=2
 assert d[:2]==b'\xff\xd8'
 while d[i:i+2]!=b'\xff\xda':
  assert d[i]==255
  n=int.from_bytes(d[i+2:i+4],'big')
  assert n>=2
  yield i+4,d[i+1],d[i+4:i+n+2]
  i+=n+2
 yield i,218,None
def map_size(shape):
 w,h=shape
 assert min(shape)>0
 assert any((w==x and h<=y)or(h==y and w<=x)for x,y in ((11648,8736),(8256,6192),(4000,3000))) or (w,h)==(2992,2992),shape
 return (1456,(1456*h+w//2)//w) if w*3>=h*4 else ((1092*w+h//2)//h,1092)
def check(file,decode=True):
 d=file.read_bytes()
 im=Image.open(BytesIO(d))
 e=im.getexif().get_ifd(34665)
 m=e[37500]
 def tag(key):
  for j in range(struct.unpack_from('<H',m,12)[0]):
   k,ty,n,o=struct.unpack_from('<HHII',m,14+12*j)
   if k==key:return m[o:o+n].split(b'\0')[0].decode().strip() if ty==2 else o
 ss=list(markers(d))
 scan=ss[-1][0]
 end=d.index(b'\xff\xd9',scan)+2
 rec=dict(name=file.name,shape=im.size,bytes=len(d),file_sha=digest(d),quality=tag(0x1000),iso=e[34855],DR=tag(0x1403),drmode=tag(0x1402),autoDR=tag(0x140b),seconds=float(e[33434]),sdr_scan=digest(d[scan:end]),hdr=False)
 if decode:
  im.load()
 if end==len(d):
  assert not b'hdrgm:' in d
  return rec
 assert d[end:end+2]==b'\xff\xd8' and d.endswith(b'\xff\xd9')
 extra=d[end:]
 gg=list(markers(extra))
 mpfo,mpf=next((i+4,b[4:])for i,n,b in ss if n==226 and b.startswith(b'MPF\0'))
 assert mpf[:2]==b'MM'
 mp=struct.unpack_from('>IIHH',mpf,len(mpf)-12)
 assert mp[0]==len(extra) and mp[1]+mpfo==end
 assert int(re.search(rb'Item:Length="(\d+)"',d[:scan])[1])==len(extra)
 iso=b'urn:iso:std:iso:ts:21496:-1\0'
 assert d[:scan].count(iso)==extra.count(iso)==1
 assert extra.count(b'hdrgm:GainMapMax="3.0"')==1
 assert d[scan:end].endswith(b'\xff\xd9')
 gm=Image.open(BytesIO(extra))
 assert gm.mode=='L' and gm.size==map_size(im.size)
 g=np.asarray(gm)
 rec.update(unit_gain=bool(g.max()==0),changed=int((g>0).sum()),average_code=round(float(g.mean()),4),low=int(g.min()))
 rec.update(hdr=True,map_shape=gm.size,map_bytes=len(extra),map_sha=digest(extra),peak=int(g.max()),active=int((g>8).sum()),top_ev=round(g.max()/85,4))
 if decode:
  base=np.asarray(im.resize(gm.size,Image.Resampling.BOX).convert('L'),dtype=float)
  rec.update(corr=round(float(np.corrcoef(g.flat,base.flat)[0,1]),5) if np.ptp(g) and np.ptp(base) else None,sdrAtGain=np.round(base[g>8].mean(),3).item() if (g>8).any() else None,avg=round(float(base.mean()),3))
 return rec
if __name__=='__main__':
 for path in sys.argv[1:]:
  print(json.dumps(check(Path(path))),flush=True)

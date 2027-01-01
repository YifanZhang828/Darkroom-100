"""Synthetic intensity charts for offline camera tests. All values created analytically."""
import numpy as np
from pathlib import Path
from PIL import Image
out=Path('linux/share')
out.mkdir(parents=True,exist_ok=True)
w,h=1536,1152
y,x=np.mgrid[0:h,0:w]
for name,base,side in [('lampL',25,0),('lampR',25,1),('mid',86,0),('verylow',7,0)]:
 a=np.full((h,w),base,dtype=np.float32)
 a*=.6+.4*y/h
 if name.startswith('lamp'):
  dist=((x-w*(.25+.5*side))**2+(y-.425*h)**2)**.5
  a+=np.minimum(255,370*np.exp(-(dist/(h*.149))**2))
  a=np.maximum(a,np.where((y>h*.79)&(y<h*.87),np.floor((x/w)*10)*28.3,0))
 a=np.uint8(a.clip(0,255))
 Image.fromarray(np.stack([a]*3,-1)).save(out/(name+'.png'))

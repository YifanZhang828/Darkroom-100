# SPDX-License-Identifier: GPL-2.0-only
"""Tables of r64_light.inc: light that is added to a photo's RAW picture, for R6.4.

NET is the net RAW value of a white balanced sample (16-bit scale, DR100) and COD the JPEG code stock makes of it. The pairs are an
estimate, read from one public GFX100S picture (raw.pixls.us 1433, CC0): the RAF against the JPEG inside it. They only set how
strong the date and the glow look, and they are not a measurement of the camera.
The kernels are those of make_kernel in host64/src/halation.c, one pair for each width of a cell of 8 samples on the film. The far
one works on cells twice as wide. Making those and reading between them widens the light by one cell squared, which is taken off."""
from pathlib import Path
import math,sys
import numpy as np
from scipy.interpolate import PchipInterpolator
NET=[0,300,718,1296,1920,2846,4217,6249,9261,13725,20340,30000,42000,61439]
COD=[0,8,20,32,44,62,88,118,145,174,208,235,250,255]
CORE=45000                              # the light of a lit segment, and code 255
tone=PchipInterpolator(np.log2(np.array(NET)+200.),COD)
back=PchipInterpolator(COD,np.log2(np.array(NET)+200.))
def net(code):
    return 0 if code<=0 else min(CORE,2.**float(back(min(code,255.)))-200.) if code<250 else 42000+(code-250)*(CORE-42000)/5.
def falloff(x):
    a=1./(1.+x/1024.)
    return a**1024
def kernel(sigma,kmax):
    sigma=max(sigma,.58)
    r=min(kmax,int(3.2*sigma+1))
    raw=[falloff(i*i*.5/sigma**2) for i in range(1,r+1)]
    s=1+2*sum(raw)
    w=[int(v*16384/s+.5) for v in raw]
    return [16384-2*sum(w)]+w
KMAX=15
PITCH=[24.7,27.2,30.15,34.0,38.5,44.5,51.3,57.7,70.,90.,115.]          # um on the film per cell
def tables():
    c2n=[round(net(c if c<256 else 255)) for c in range(0,257,16)]
    n2c=[int(round(float(tone(math.log2((i+.5)*512+200))))) for i in range(128)]
    ks=[(p,kernel(64./p,KMAX),kernel(math.sqrt((191./p)**2-1.)/2.,KMAX)) for p in PITCH]
    return c2n,n2c,ks
def text():
    c2n,n2c,ks=tables()
    assert all(a<b for a,b in zip(c2n,c2n[1:])) and c2n[-1]==CORE and all(a<=b for a,b in zip(n2c,n2c[1:]))
    out=['/* SPDX-License-Identifier: GPL-2.0-only\n * Generated with lab/light64.py. */',
         '/* net RAW value of code 0, 16, 32 .. 256 */','static const uint16_t k_net[17]={'+','.join(map(str,c2n))+'};',
         '/* code of a net RAW value, in steps of 512 */','static const uint8_t k_code[128]={'+','.join(map(str,n2c))+'};']
    flat=[];rows=[]
    for p,a,b in ks:
        rows.append('{%d,%d,%d,%d}'%(round(p*100),len(flat),len(a)-1,len(b)-1))
        flat+=a+b
    out+=['/* width of a cell on the film in 1/100 um, where its two kernels start, their radii */',
          'static const struct { uint16_t pitch, at; uint8_t near, far; } k_glow[%d]={'%len(rows)+','.join(rows)+'};',
          'static const uint16_t k_weight[%d]={'%len(flat)+','.join(map(str,flat))+'};']
    return '\n'.join(out)+'\n'
if __name__=='__main__':
    p=Path(__file__).resolve().parents[1]/'main/payload/src/r64_light.inc'
    p.write_text(text()); print(len(p.read_text()),'bytes of text'); print(text()[:900])

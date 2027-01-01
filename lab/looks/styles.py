# SPDX-License-Identifier: GPL-2.0-only
"""R6. Original interpretations, no vendor profiles or measured film scans.
RGB LUT nodes are in the camera's 12-bit code domain, red fastest. Keep neutral extremes.
"""
from dataclasses import dataclass
import numpy as np
from scipy.interpolate import PchipInterpolator
import struct
@dataclass(frozen=True)
class Look:
    code:str
    title:str
    zh:str
    english:tuple
    chinese:tuple
    paper:str
    ink:str
    accent:str
    # output levels on the 12-point design axis in anchors.json (percent)
    y:tuple
    # Shadow, centre and highlight offsets in log-like RGB codes at 8-bit scale
    tint:tuple
    # Local chroma gain and hue rotations for R, orange, yellow, G, C, B, M
    gain:tuple
    turn:tuple
    # Relative saturation at the final colour processing stage.
    density:float
    # Gentle six cross-channel offsets vs the v34 FC matrix. Each row sums to 1024.
    mix:tuple
    bw:tuple=()
    protect:float=0.
    dye:tuple=()
    light:tuple=()
    portrait:tuple=()
    @property
    def is_bw(self):
        return bool(self.bw)
    def matrix(self):
        rg,rb,gr,gb,br,bg=self.mix
        rg-=72;rb+=45;gr-=59;gb-=53;br+=73;bg-=202
        m=[1024-rg-rb,rg,rb,gr,1024-gr-gb,gb,br,bg,1024-br-bg]
        if self.is_bw:
            # Map part of the filter weighting into the colour matrix. This
            # also distinguishes red and blue filters in the native monochrome path.
            strength={'SF':.71,'O8':.65,'TX':.44,'MM':.38,'D1':.36,'XS':.34,'H5':.37,'MH':.46,'AC':.44,'TP':.39,'PF':.42,'D4':.35,'F4':.48}.get(self.code,.4)
            for k in range(0,9,3):
                for j in (0,2):m[k+j]=round((1-strength)*m[k+j]+strength*1024*self.bw[j])
                m[k+1]=1024-m[k]-m[k+2]
        return m
    def chroma(self):
        # 1 Q10 unit keeps the processing block live on engines that skip all-zero transforms.
        if self.code=='HN':return [1093,-24,90,1431]
        return [1,0,0,1] if self.is_bw else [round(k*self.density) for k in (1109,-31,111,1454)]
    def coefficients(self):
        a=self.matrix()
        c=self.chroma()
        assert all(-4096<=i<=4095 for i in a+c)
        assert all(sum(a[3*j:3*j+3])==1024 for j in range(3))
        # Four-parameter path in the v34 bridge uses diagonal entries first.
        return struct.pack('<16H',*(x&8191 for x in [*a,0,c[0],c[3],c[1],c[2],0,0]))


from catalog import build,TONE_X
from tune31 import TRIM,trim_look
from natural import natural,balance_diagonal
UNTRIMMED=build(Look)
LOOKS=tuple(trim_look(s,TONE_X) for s in UNTRIMMED)
assert len(LOOKS)==61 and {s.code for s in LOOKS if s in UNTRIMMED}==set(s.code for s in LOOKS)-TRIM.keys()
ORDER=tuple(x.code for x in LOOKS)
BY_CODE={x.code:x for x in LOOKS}
def apply(style,rgb):
    """Density varies with exposure. Hue-dependent luminance uses a separate paper aim."""
    rgb=np.asarray(rgb,dtype=np.float64)
    assert np.isfinite(rgb).all() and rgb.shape[-1]==3 and rgb.min()>=0 and rgb.max()<=1
    if style.code=="HN":return natural(style,rgb)
    w=np.array(style.bw or (.26,.64,.10))
    l=np.clip(rgb @ w,0.,1.)
    if style.is_bw:
        return np.stack([l]*3,-1)
    r,g,b=np.moveaxis(rgb,-1,0)
    u=r-.5*(g+b)
    v=(g-b)*(.75**.5)
    h=np.arctan2(v,u)
    mag=np.hypot(u,v)
    sectors=np.radians([0,31,61,122,181,239,304])
    k=np.exp((np.cos(h[...,None]-sectors)-1.)*13)
    k=k/k.sum(-1,keepdims=True)
    sat=mag/(mag+.018)
    skin=np.exp(8*(np.cos(h-np.deg2rad(29))-1))*np.exp(-((mag-.212)/.244)**2)*np.sin(np.pi*l)
    keep=1.-style.protect*skin
    gain=1.+((k@style.gain)-1.)*sat*keep
    a,b,c,shift=style.dye
    ramp=4*l*(1.-l)
    gain*=1.+.01*(a*(1.-l)**2+b*ramp+c*l**2)*sat*(.5+.5*keep)
    angle=h+np.radians(k@style.turn+(l-.5)*shift)*sat*keep
    tone,hue,slope,shoulder=style.portrait
    gain*=1.+.01*tone*skin*sat
    gain*=1.-.01*shoulder*mag*mag
    angle+=np.radians(hue+slope*(l-.5))*skin*sat
    t=l+.01*ramp*mag*(k@style.light)*keep
    fade=1.-.065*mag**3-.110*(l**6)
    gain*=fade
    u=mag*np.cos(angle)*gain
    v=mag*np.sin(angle)*gain
    change=np.stack([2*u/3,-u/3+v/(3**.5),-u/3-v/(3**.5)],-1)
    change-=(change@w)[...,None]
    # Graduated tint is already present in the channel curves, so there is
    # no second application in the 3D table. Keep bright chromatic details.
    # Keep hue continuous in strong colours. Retain dynamic range near the gamut limit.
    pos=change.max(-1)/np.maximum(1-t,1e-9)
    neg=-change.min(-1)/np.maximum(t,1e-9)
    radius=np.maximum(pos,neg)
    start=.75
    compressed=start+(1-start)*(1-np.exp(-np.maximum(radius-start,0)/(1-start)))
    factor=np.where(radius>start,compressed/np.maximum(radius,1e-9),1.)
    # Compress the most saturated vectors gently, then roll each channel into
    # gamut. Width vanishes at black and white, keeping both endpoints exact.
    result=t[...,None]+change*(1.-.08*(1.-factor))[...,None]
    width=.36*(t*(1.-t))[...,None]
    safe=np.maximum(width,1e-8)
    low=width*np.exp(np.minimum((result-width)/safe,0.))
    high=1.-width*np.exp(np.minimum((1.-result-width)/safe,0.))
    return np.where(result<width,low,np.where(result>1.-width,high,result))
def lattice(n=16):
    return np.indices((n,n,n),dtype=np.float64)[::-1].reshape(3,-1).T/(n-1)
def lut_bytes(style):
    out=np.zeros((4096,4),dtype='<u2')
    grid=lattice()
    codes=apply(style,grid)*4095
    if style.is_bw:
        # BLAS implementations can pick different dot-product orders. At
        # half-code ties reproduce the original fused R, B, G accumulation
        # in binary64, even with Python versions that lack math.fma.
        from decimal import Decimal, localcontext
        near=np.flatnonzero(np.abs(codes[:,0]%1-.5)<1e-10)
        with localcontext() as ctx:
            ctx.prec=150
            for i in near:
                y=0.
                for channel in (0,2,1):
                    a=Decimal.from_float(float(grid[i,channel]))
                    b=Decimal.from_float(float(style.bw[channel]))
                    y=float(a.fma(b,Decimal.from_float(y)))
                codes[i]=y*4095
    out[:,:3]=np.rint(codes).astype('<u2')
    if style.code=='HN':balance_diagonal(out)
    return out.tobytes()
if __name__=='__main__':
    from hashlib import sha256
    for s in LOOKS:print(s.code,sha256(lut_bytes(s)).hexdigest()[:10],s.chroma())

# SPDX-License-Identifier: GPL-2.0-only
"""Check the shipped meter on generated signal inputs (no real autofocus claims)."""
from guest5 import *
import numpy as np
from scipy.ndimage import gaussian_filter
def oracle(Y):
    a=Y.astype(np.int32)
    p=a[:,0:96:2]+a[:,1:96:2]
    dx=abs(p[2:66:4,2:48:2]-p[2:66:4,0:46:2])
    dy=abs(p[4:68:4,1:47:2]-p[0:64:4,1:47:2])
    d=np.maximum(np.maximum(dx,dy)-16,0)//2
    return int((d*(d+16)).sum())
def test(g):
    rng=np.random.default_rng(235)
    y,x=np.mgrid[:66,:96]
    y0=np.full((66,96),113,np.uint8)
    n=0
    def measure(Y):
        nonlocal n
        stride=[192,320,1024,2048,4096,8192][n%6]
        p=rng.integers(256,size=(66,stride),dtype=np.uint8)
        p[:,:192:4]=Y[:,0::2]
        p[:,1:192:4]=Y[:,1::2]
        b=p.tobytes();g.w(D,b)
        score=g.start('r5_focus_score',D,stride,limit=120000)
        assert g.r(D,len(b))==b
        expected=oracle(Y)
        assert score==expected,(score,expected)
        n+=1
        return score
    assert measure(y0)==0
    assert measure((y0+rng.integers(-3,4,size=y0.shape)).astype(np.uint8))==0
    curves=[]
    for angle in range(0,180,15):
        a=np.deg2rad(angle)
        target=127+104*np.sign(np.sin(.35*(np.cos(a)*x+np.sin(a)*y)+.3))
        raw=[measure(np.rint(gaussian_filter(target,q)).astype(np.uint8))for q in [0,.6,1.4,2.2,3.5,5]]
        assert raw[0]>raw[-1]*3 and raw[0]>24000,(angle,raw)
        assert all(j<k for j,k in zip(raw[2:],raw[1:-1])),(angle,raw)
        curves.append(raw)
    for i in range(12):measure(rng.integers(0,256,size=y0.shape,dtype=np.uint8))
    cells=[g.sym['r5_meter.'+str(k)]for k in range(5)]
    def advance(val,t):
        g.start('r5_focus_update',val,t)
        return [g.i(a) for a in cells]
    first=advance(70000,500)
    assert first==[70000,70000,500,500,1],first
    assert advance(50000,510)==[55000,70000,510,500,2]
    for i in range(520,721,10):assert advance(40000,i)[1]==70000
    assert 60000<advance(40000,730)[1]<70000
    assert advance(0,850)[:2]==[0,0]
    assert advance(80000,0xfffffff8)[:2]==[80000,80000]
    assert advance(40000,3)[:2]==[50000,80000]
    return dict(cases=n,angles=12,blurSigma=[0,.6,1.4,2.2,3.5,5],scores=curves,tracker=True)
if __name__=='__main__':
    tag=sys.argv[1];img=read_card(tag)
    out={s:test(Guest(tag,img,s)) for s in 'ab'}
    assert out['a']==out['b']
    record(tag,'meter',out)
    print('signal cases each slot',out['a']['cases'],'sample',out['a']['scores'][0])

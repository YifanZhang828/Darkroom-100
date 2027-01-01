# SPDX-License-Identifier: GPL-2.0-only
"""An original natural-colour interpretation, evaluated in CIELAB under D50.

A display-encoded RGB proxy is used to design the table, not a characterisation
of the camera's raw colour space. The separate neutral curve uses observed preview data. No vendor profiles.
"""
import numpy as np

# sRGB primaries, Bradford chromatic adaptation to D50. Use the exact matrix
# row sums for the adopted white so an achromatic vector stays achromatic.
D50=np.array([[.4360747,.3850649,.1430804],
              [.2225045,.7168786,.0606169],
              [.0139322,.0971045,.7141733]])
M=D50/D50.sum(axis=1,keepdims=True)
MINV=np.linalg.inv(M)
delta=6/29

def lab_from_codes(x):
    v=np.asarray(x,dtype=float)
    rgb=np.where(v>.04045,((v+.055)/1.055)**2.4,v/12.92)
    xyz=rgb@M.T
    f=np.where(xyz>delta**3,np.cbrt(xyz),xyz/(3*delta**2)+4/29)
    X,Y,Z=np.moveaxis(f,-1,0)
    return np.stack((116*Y-16,500*(X-Y),200*(Y-Z)),-1)

def codes_from_lab(x):
    L,a,b=np.moveaxis(x,-1,0)
    y=(L+16)/116
    f=np.stack((y+a/500,y,y-b/200),-1)
    xyz=np.where(f>delta,f**3,3*delta**2*(f-4/29))
    linear=xyz@MINV.T
    return np.where(linear>.0031308,1.055*np.maximum(linear,0.)**(1/2.4)-.055,linear*12.92)

def natural(style,x):
    L,a,b=np.moveaxis(lab_from_codes(x),-1,0)
    C=np.hypot(a,b)
    h=np.arctan2(b,a)
    bell=lambda x,centre,sig:np.exp(-.5*((x-centre)/sig)**2)
    # Smooth angular weights are periodic at the red axis. Fade toward the
    # grey line and both ends of the scale, where hue is poorly determined.
    def sector(angle,width):
        return np.exp((np.cos(h-np.deg2rad(angle))-1.)/np.deg2rad(width)**2)
    toned=L  # neutral response is in the guarded native RGB stage
    chromatic=C*C/(C*C+8**2)
    window=(1-np.exp(-np.maximum(L,0)/13))*(1-np.exp(-np.maximum(100-L,0)/12))
    protect=sector(47,24)*bell(C,23,15.5)*bell(L,56,31)
    sky=sector(258,23)*bell(C,25,24)
    leaf=sector(129,26)
    # Follow measured directions conservatively. In particular, do not
    # over-saturate or darken the low-chroma red-to-yellow transition.
    blue=sector(293,21)
    cyan=sector(230,21)
    red=sector(29,24)*bell(C,57,26)
    rose=sector(343,25)
    gold=sector(92,26)
    mid=bell(L,51,30)
    # Separate low-colour skin from very saturated scarlet. Use a smaller
    # move close to paper white, with extra separation of sky and foliage.
    warm=sector(64,24)*bell(C,31,18)
    white=bell(L,94,9)*bell(C,16,18)
    adjusted=toned+chromatic*window*(.76*protect-.88*sky-.40*blue+.42*leaf-.44*red+.18*warm-.12*rose)
    gain=(.010+.080*red+.079*rose+.032*sector(177,22)-.061*blue-.042*leaf-.020*gold-.032*protect-.021*sky-.037*white)
    gain*=.81+.19*mid
    gain-=.040*(C/89.)**5/(1+(C/89.)**5)
    cp=C*(1+window*chromatic*gain)
    turn=(1.67*protect+1.70*red-.87*gold-.71*leaf-4.40*sky-6.44*cyan-.81*blue+1.03*rose+.21*warm)
    hp=h+np.deg2rad(turn)*chromatic*window
    v=codes_from_lab(np.stack([adjusted,cp*np.cos(hp),cp*np.sin(hp)],-1))
    # Form a soft toe and shoulder for channels near their limits. Blend the
    # perturbation back toward the input at a saturated gamut edge, avoiding
    # negative excursions of out-of-gamut CIELAB values at the blue corner.
    diff=v-x
    room=np.where(diff>0,1-x,x)
    weight=np.abs(diff)/np.maximum(1e-8,room)
    k=np.maximum(weight-.38,0)
    mult=np.where(weight>.38,(.38+.62*(-np.expm1(-k/.62)))/np.maximum(weight,1.e-12),1)
    # Attenuate the transform smoothly only near extreme input channels to
    # avoid large jumps on very saturated colours. Neutral tones follow the
    # unattenuated curve. A common weight keeps the chromatic direction.
    edge=np.prod((1-np.exp(-x/.078))*(1-np.exp(-(1-x)/.078)),axis=-1)
    guard=1-.48*chromatic*(1-edge)
    out=x+diff*mult*guard[...,None]
    return np.clip(out,0.,1.)

def balance_diagonal(q):
    """Constrain trilinear interpolation to R=G=B on the entire grey axis.
    For a grey input, weights within a Hamming-weight orbit of a cell are
    identical. Equalise its three column sums in integer 12-bit units.
    All operations are local to the 15 cells touching the neutral axis.
    """
    t=q.reshape(16,16,16,4)
    for i in range(16):
        t[i,i,i,:3]=int(np.rint(t[i,i,i,:3].mean()))
    for i in range(15):
        for orbit in (np.eye(3,dtype=int),1-np.eye(3,dtype=int)):
            pos=tuple((orbit+i).T)
            samples=t[pos][:,:3].astype(int)
            sums=samples.sum(0)
            target=int(np.rint(sums.mean()))
            for j in range(3):
                d=target-sums[j]
                if not d:continue
                sign=int(np.sign(d))
                left=abs(d)
                while left:
                    available=4095-samples[:,j] if d>0 else samples[:,j]
                    ix=np.where(available>0)[0]
                    assert len(ix)
                    steps=np.minimum(available[ix],left//len(ix)+(np.arange(len(ix))<left%len(ix)))
                    samples[ix,j]+=sign*steps
                    left-=int(steps.sum())
            assert np.ptp(samples.sum(0))==0
            t[(*pos,slice(0,3))]=samples
    assert np.max(q)<=4095

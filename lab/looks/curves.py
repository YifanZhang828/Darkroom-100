# SPDX-License-Identifier: GPL-2.0-only
"""31-knot 14-bit RGB tone controls. No change to metering, raw readout or DR settings."""
import numpy as np
from scipy.interpolate import PchipInterpolator
from functools import lru_cache
BASE_31=0x17e16a4+14
CURVES=0x4880000
STRIDE=192
CBASE=0x895500
JOIN=0x219b1c4
from catalog import HN_X,HN_Y,TONE_X
from emulsions31 import SHOULDER as AIMS,STOCK
from tune31 import shoulder
# The released V3.0 print model supplies the old 32 references. New
# stocks use their own initial V3.1 interpretations, including the knee.
BASE_SHOULDER={row[0]:AIMS[row[0]] for row in STOCK}
SHOULDER={code:shoulder(code,v) for code,v in AIMS.items()}
def base31(blob):
    get=lambda off:np.frombuffer(blob,dtype='<u2',count=31,offset=BASE_31+off).copy()
    t=get(0)
    assert np.array_equal(t,get(76)) and t[0]==0 and t[-1]==16383 and np.all(np.diff(t.astype(int))>0)
    return t
@lru_cache(None)
def shaping(q):
    if q.code=='HN':
        return PchipInterpolator(np.asarray(HN_X)/16383,np.asarray(HN_Y)/16383)
    return PchipInterpolator(np.array([0,*TONE_X,100])/100.,
                        np.array([0,*q.y,100])/100.)
# Per-stock caps on the product of shoulder width and level. Near-white
# negative stocks with a pronounced colour crossover need an independent
# taper before white. Source is the original V3.0 RGB response in each case.
LEGACY_LIMIT=dict.fromkeys(('P4','K6','V3','E0','N6','G2','2T','5T','47','F5','FV','SF'),.013)
LEGACY_LIMIT.update({'8T':.012,'XS':.017})
LEGACY_FADE={'V3':(.977,.003),'47':(.977,.003),'2T':(.983,.003),
             '8T':(.983,.008),'LT':(.986,.003)}
@lru_cache(None)
def legacy_width(q):
    # A little over two percent of the input ramp plus a minimum width
    # in output light. Broader for a steep, less compressive print.
    slope=float(shaping(q).derivative()(1.))
    # Limit the reach into highly saturated colours in vivid and
    # reversal stocks. This preserves gamut headroom in the old LUT.
    scale=.60 if q.code in ('K6','E0','E1','FV') else 1.
    return scale*max(.036,min(.065,.014+.020*slope))
def neutral(q,x,*,original=False):
    """Output on the neutral axis. Map all RGB channels at once, align luma with the main curve."""
    levels=BASE_SHOULDER if original else SHOULDER
    x=np.asarray(x,dtype=float)
    y=shaping(q)(x).clip(0,1)
    if q.code in levels and q.code not in BASE_SHOULDER:
        # The early prints kept a near-linear upper midrange. Protect
        # that range and use a compact C2 shoulder. With d=1-y, the
        # maximum of (d/w)*(1-(d/w)^2)^3 is 216/(343*sqrt(7)).
        # This limits the shoulder lift to 1.04/255, with no hard clip.
        w=legacy_width(q)
        amount=min(.009*levels[q.code]*.36/.46,LEGACY_LIMIT.get(q.code,.015)/w)
        d=1.-y
        y=y+amount*d*np.maximum(0.,1.-(d/w)**2)**3
    elif q.code in levels:
        # C2 at the join. Keep grey and paper white, gently separate
        # upper midtones, then lower the derivative toward white. The
        # strongest negative stock still has positive slope at the end.
        t=np.clip((y-.54)/.46,0.,1.)
        y=y+(.009*levels[q.code])*t**3*(1-t)*(t-.64)
    if q.is_bw or q.code=='HN':
        return np.stack([y]*3,-1)
    luma=np.array([.26,.64,.1])
    # A soft three-layer crossover. Keep the majority of the colour in
    # each layer confined to its own printing range and protect paper white.
    h=x*x*(3.-2.*x)
    blend=np.stack([(1-h)**2,2*h*(1-h),h*h],-1)
    weights=np.asarray(q.tint)/255.
    mix=blend@weights
    mix-=(mix@luma)[...,None]
    # Bound the split tone by distance to the gamut edge. Symmetric saturation at
    # the two extremes keeps whites white and ensures strict channel monotonicity.
    width=(y*(1.-y))[...,None]
    s=(1.-np.exp(-16*width)) * (1.-.47*np.square(np.clip((x-.81)/.19,0,1))**2)[...,None]
    if q.code in levels:
        # Off-white speculars lose the last dye tint gradually.
        if q.code in BASE_SHOULDER:
            z=np.clip((x-.7)/.3,0.,1.)
            atten=.003
        else:
            low,atten=LEGACY_FADE.get(q.code,(.91,.001))
            z=np.clip((x-low)/(1.-low),0.,1.)
        s=s*(1.-atten*levels[q.code]*(z*z*(3-2*z)))[...,None]
    span=np.maximum(.84*width,1e-7)
    v=y[...,None]+span*np.tanh(mix*s/span)
    return np.clip(v,0,1)
def channels(q,x):
    x=np.asarray(x,float)
    return np.stack([neutral(q,x[...,k])[...,k] for k in range(3)],-1)
def knots(q,src):
    k=np.rint(neutral(q,np.asarray(src)/16383.).T*16383).astype(int)
    assert k.shape==(3,31) and np.all(k[:,0]==0) and np.all(k[:,-1]==16383)
    assert np.all(np.diff(k,axis=1)>0),(q.code,k)
    return k.astype('<u2')
def records(blob,looks):
    x=base31(blob)
    return b''.join(knots(q,x).tobytes().ljust(STRIDE,b'\0')for q in looks)
def install(ext):
    from engine import lit,FLAG,COUNT,LOOKS,movie_guard,arm
    assert COUNT==32
    ext.put(CURVES,records(ext.raw,LOOKS),name='RGB gamma, 3 x 31 knots per look')
    # Preserve the existing final blue-channel call. This branch is specific
    # to the ordinary per-channel path. No global gamma table is modified.
    # Re-check R, G and B before writing: unusual source curves are left alone.
    saved='bl #0x219a4c0'
    assert ext.read(JOIN-44,44)==arm(
        'mov r2,r4;mov r1,#0;ldrb r0,[fp,#-0x60];bl #0x219a4c0;'
        'add r2,r4,#0x3e;add r1,r4,#0xba;ldrb r0,[fp,#-0x5f];bl #0x219a4c0;'
        'add r2,r4,#0x7c;mov r1,#0;ldrb r0,[fp,#-0x5e]',JOIN-44)
    assert ext.read(JOIN+4,8)==arm('sub sp,fp,#24;pop {r4-r8,fp,pc}',JOIN+4)
    code=f"""
    {saved}
    push {{r0-r3,r6,r7,ip,lr}}
    ldrb r3,[r5,#0x5a]
    cmp r3,#14
    bne exit
    ldrb r3,[r5,#0x59]
    cmp r3,#1
    bne exit
    ldrb r3,[r5,#0x4b]
    cmp r3,#0
    bne exit
    ldrb r3,[r5,#0x142]
    cmp r3,#0
    bne exit
    {movie_guard('ip','exit')}
    {lit('r0',FLAG)}
    ldr r0,[r0]
    sub r0,r0,#1
    cmp r0,#{COUNT-1}
    bhi exit
    mov r1,r4
    mov lr,#3
    channel:
    {lit('r2',BASE_31)}
    mov ip,#31
    check:
    ldrh r3,[r1],#2
    ldrh r6,[r2],#2
    cmp r6,r3
    bne exit
    subs ip,ip,#1
    bne check
    subs lr,lr,#1
    bne channel
    {lit('r1',CURVES)}
    add r0,r0,r0,lsl #1
    add r1,r1,r0,lsl #6
    mov r2,r4
    mov ip,#93
    transfer:
    ldrh r3,[r1],#2
    strh r3,[r2],#2
    subs ip,ip,#1
    bne transfer
    exit:
    pop {{r0-r3,r6,r7,ip,lr}}
    {lit("lr",JOIN+4)}"""
    ext.bridge(JOIN,CBASE,saved,code,'Guarded per-look RGB curves',limit=0x300)

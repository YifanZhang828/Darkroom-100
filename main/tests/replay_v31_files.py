"""V3.23 stills. Exercise the packaged ARM saver on complete synthetic photographs.

No sensor or real camera. Scene, stock development and stock memory services
are modelled as in replay_files. Compare independently decoded pixels, JPEG
metadata, ancillary map and XMP/ISO values. None of the simulated JPEG files
is a colour reference or a performance measurement of a GFX100S.
SPDX-License-Identifier: GPL-2.0-only
"""
import argparse
from pathlib import Path
import io
import struct
import sys
import tempfile

from PIL import Image
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.photo_guest import Camera, JOB, TICK, roll_word
from tests.isp_guest import library
from tests.film31 import BW, REAL, EV
from tests.replay_files import street, raw_of, developed, lies_on, select_still
from tests.replay_wide import CUT, head, cut, down
from tests.replay_gain import XMP, gain_part, ordinary
from tests.replay_name import tiff

# Added gates are independently specified in JPEG rows. 12 samples high and
# 8 low relative to the exact optical centre respectively.
CUT.update({3: (11648,6552,44,728),4: (11648,6552,168,485)})
FS = (11111, 5789)
FULL, HALF, MED = (11648,8736), (5824,4368), (8256,6192)
STAGE=0x5F
LOOK = (b'', b' / PULL -1', b' / PUSH +1', b' / PUSH +2')
CASES = {
    # Film, owner/roll development, output, wide gate, expected file EV.
    # Owner settings deliberately conflict with fixed single-film treatment.
    # A zero EV on a physical preset below injects an unavailable map in the
    # host save fixture. It is not a claim that its HDR menu can be switched off.
    '25-hdr': (2,2,2,0,204),
    '25-sdr': (25,3,2,0,0),
    '50-m': (3,1,1,0,192),
    '50-hq': (3,1,3,0,192),
    '50-mono': (25,2,3,0,0),
    '50-timeout': (2,0,3,0,204),
    '6x12': (12,2,0,2,165),
    '6x17': (25,3,0,3,100),
    'prime-50': (13,1,0,0,122),
    '25-busy': (2,0,2,0,204),
    '25-unsupported': (2,0,2,0,0),
    '25-timeout': (2,0,2,0,0),
    '25-large': (2,0,2,0,204),
    '25-pair': (3,2,2,0,192),
    '25-lock': (2,0,2,0,0),
    '25-vanish': (2,0,2,0,204),
    '25-tethered': (2,0,2,0,0),
    '25-pieces': (2,0,2,0,0),
    'emulsion-SDR': (61,1,0,0,0),
    'emulsion-HDR': (49,2,0,0,143),
    '400D-612': (47,2,0,2,189),
    '50D-617': (46,1,0,3,204),
    'RPX-617': (61,3,0,3,100),
    'TMax-rawpair': (51,0,0,0,230),
    'Portra-25': (33,0,2,0,217),
    'TMax-single': (51,3,0,0,230),
    'digital-25': (26,3,2,0,0),
    'digital-50-pair': (30,1,3,0,192),
    'digital-colour-pair': (8,2,2,0,190),
}


# Owner filter/fine settings or, for a roll, its saved immutable fields.
# Faults bypass the settings engine to test preservation of a conflicting
# RAW job. Only the digital controls are selectable paired configurations.
RAW_FAULT = {'25-pair', 'TMax-rawpair'}
PAIRED = RAW_FAULT | {'digital-50-pair', 'digital-colour-pair'}
DETAIL={'emulsion-SDR':(3,1),'emulsion-HDR':(4,1),'RPX-617':(5,1),
        'TMax-rawpair':(1,1),'TMax-single':(1,0),'Portra-25':(2,1),'400D-612':(0,1),
        'digital-25':(3,1),'digital-50-pair':(4,1),'digital-colour-pair':(2,1)}


def check_half(old, photo):
    """2x2 area mean, calculated after libjpeg decoding, a separate implementation."""
    img = Image.open(io.BytesIO(old))
    ref = img.reduce(2) if photo.size==HALF else img.resize(MED,Image.Resampling.LANCZOS)
    sq, n, counts = 0., 0, np.zeros(256, np.int64)
    for y in range(0, photo.height, 64):
        area = (0, y, photo.width, min(photo.height,y+64))
        # Compare brightness. Chroma resampling differs between camera and reader.
        a = np.asarray(photo.crop(area).convert('L'), np.int16)
        b = np.asarray(ref.crop(area).convert('L'), np.int16)
        e = np.abs(a-b)
        sq += np.square(e, dtype=np.float32).sum(dtype=np.float64)
        n += e.size
        counts += np.bincount(e.ravel(),minlength=256)
    rms, p99 = (sq/n)**.5, np.searchsorted(counts.cumsum(),n*.99)
    print('  luma vs independent '+('2x2 decoded mean' if photo.size==HALF else 'decoded Lanczos3')+' RMS %.3f levels p99 %d' % (rms,p99),flush=True)
    assert rms < 4.2 and p99 < 13


def pack(pic, quality, subsampling, restart):
    stream=io.BytesIO()
    pic.save(stream, 'JPEG', quality=quality, subsampling=subsampling,restart_marker_blocks=restart)
    d=stream.getvalue()
    return d[d.index(b'\xff\xdb'):]


def masks(g, pan):
    """The exposed sensor gate, independent of the menu after the shutter."""
    b,bar=JOB+0x12000,JOB+0x14000
    top,nrows=((352,5824) if pan==2 else (1344,3880))
    def pair(width):
        return tuple((q*width+5824)//11648 for q in (3276-top,top+nrows-3276))
    for w in (360,512,720,768,800,960,1024,1144,1280,1600,1920,2048):
        g.call(g.sym['gfx_r64_wide_view'],w,bar,bar+4)
        assert (g.w32(bar),g.w32(bar+4))==pair(w)
    assert g.call(g.sym['gfx_r64_wide_height'],JOB,bar)==nrows
    assert struct.unpack('<i',g.get(bar,4))[0]==top+nrows//2-3276
    g.call(g.sym['r64_review_last'],JOB)
    g.call(g.sym['gfx_r64_wide_use'],0)
    g.u8(0x02A32DE8,0)
    g.put(b,bytes(0x900))
    g.u32(b+0x6E4,b)
    g.u8(b+0x5EA,2)
    for job in (JOB,0):
        g.u32(b+0x660,job)
        for w,h,stride in ((1024,768,1024),(1280,960,1280),(960,720,1024),(1920,1080,2048)):
            up,down=pair(w)
            g.put(b+0x6B4,struct.pack('<3I',stride*2,w*2,h))
            g.put(bar,struct.pack('<4I',24,24,0,stride-w))
            g.call(g.sym['r64_review_bars'],b,bar)
            assert struct.unpack('<4I',g.get(bar,16))==(h//2-up,h//2-down,0,stride-w)
    g.call(g.sym['gfx_r64_wide_use'],pan)
    print('  live gate at 12 widths and review masks at 4 sizes, both active and kept')


def one(g, case, plane, lamps, out, repeat_jpeg=None):
    over_limit = repeat_jpeg is not None
    film,preset,mode,pan,ev=CASES[case]
    p=preset if pan else 0
    assert not over_limit or (case=='25-large' and out is None)
    print('running',case,'over-limit control' if over_limit else '',flush=True)
    w=7760 if case=='prime-50' else 0
    shape=2 if pan else 0
    size=int(mode==1)
    failed=case in ('50-timeout','25-busy','25-unsupported','25-timeout','25-lock','25-vanish','25-tethered','25-pieces')
    roll=roll_word(film,7,date=1,frames=6 if pan==2 else 4) | (p<<22) | (1<<10) if pan else 0
    g.hdr=3 if ev else 0
    g.none=case=='25-busy'
    fixed=not roll and film in REAL
    paired=2 if case in PAIRED else 0
    assert bool(fixed and paired)==(case in RAW_FAULT)
    if fixed and ev: assert ev==EV[film]
    if case in RAW_FAULT: print('  injected conflicting RAW job, bypassed menu and shutter guard')
    if fixed and not ev: print('  injected missing HDR service, not an owner menu setting')
    choice,owner_fine=DETAIL.get(case,(0,0))
    fine=owner_fine if roll else int(fixed)
    bw=choice if film in BW and not fixed else 0
    done=int(bool(pan)) | (2 if film in (12,46,47) else 0) | (4 if fine and not paired else 0)
    raw=g.expose(plane,shape=shape,size=size,raw=paired,time="2026:12:26 18:46:39")
    g.u8(JOB+0xD46,size)
    if case=='25-large':
        # With fine grain this fixture can exceed the quality-0 (32 MiB)
        # job's capacity. Use the actual quality-1 JPEG capacity for the
        # positive case and also submit exactly the same bytes with index 0.
        # Preserve stock's limits and the HDR request in both cases.
        g.u8(JOB+0x8E1, int(not over_limit))
    g.u8(JOB+0xCD9,1)
    select_still(g,film,roll)
    g.u32(g.sym['s_applied'],mode)
    g.u8(g.sym['g_pro_menu_state']+20+50, preset if not roll else (p+1)%4)
    menu=g.sym['g_pro_menu_state']+20
    g.u8(menu+48,choice if not roll else (choice+1)%6)
    g.u8(menu+24,owner_fine if not roll else 1-fine)
    if roll:
        # Only the captive per-roll development word is needed by this fixture.
        # Full menu and save-journal transitions are tested in replay_v31_series.
        g.u32(g.sym['S']+72,2 | p<<6 | bw<<8 | fine<<11)
    g.call(g.sym['gfx_r64_wide_use'],pan)
    g.note(film=film,roll=roll,window=w,card_raw=paired)
    assert g.call(g.sym['gfx_r322_single'])==(film if fixed else 0)
    assert g.call(g.sym['gfx_r31_process'],film)==p
    assert g.call(g.sym['gfx_r31_filter'],film)==bw
    assert g.call(g.sym['gfx_r31_emulsion'],film)==fine
    assert g.kept()==(film,done | bw<<3,0),(case,g.kept(),bw,done)
    if pan: masks(g,pan)
    at=g.call(g.sym['gfx_r64_shot'],JOB)
    flags=lambda: g.r8(at+13)
    assert flags() >> 4 & 3 == p
    assert flags() >> 6 == int(mode>=2)
    g.develop()
    assert flags() >> 4 & 3 == p, (case,hex(flags()))
    assert g.kept()==(film,done | bw<<3,done),(case,g.kept(),bw,done)
    if pan: assert g.r8(at+15)==2
    if done:
        changed=np.count_nonzero(raw!=plane)
        assert changed>0 and (not fine or changed>raw.size//4), (changed,raw.size)
    else:
        assert np.array_equal(raw,plane)
    g.release()
    if mode>=2:
        assert flags()>>6 == (1 if g.none else 2), hex(flags())
    # Changing controls after the exposure must not change the JPEG's marks.
    g.u8(g.sym['g_pro_menu_state']+20+50, (preset+1)%4)
    g.u8(menu+48,(choice+1)%6)
    g.u8(menu+24,1-fine)
    g.u32(g.sym['s_applied'],0)
    g.call(g.sym['gfx_r64_wide_use'],0)
    old,original=developed(raw,size,shape,pan,w,film in BW)
    scan=old[old.index(b'\xff\xdb'):]
    if case=='25-unsupported':
        scan=pack(Image.open(io.BytesIO(old)), 84,2,4)
    if case=='25-large':
        pic=Image.open(io.BytesIO(old))
        y=np.random.default_rng(310).integers(-6,7,size=(8736,11648,1),dtype=np.int16)
        pic=Image.fromarray(np.clip(np.asarray(pic)+y,0,255).astype(np.uint8))
        scan=pack(pic,94,1,4)
        assert 1<<24<len(scan)<62<<20, len(scan)
        del pic, y
    focus=FS if mode>=2 or pan else (120,121)
    old=head(*original,focus)+XMP+scan
    if over_limit:
        # An independent exposure advances the grain seed. Replay the exact
        # bytes captured at the saver input, not its next, differently
        # grained development. The second exposure still exercises all of
        # the controller, scratch and tag bookkeeping.
        old=repeat_jpeg
    if case=='25-large':
        capacity=g.call(0x012DCA44,size,g.r8(JOB+0x8E1),shape)
        assert capacity==(32 if over_limit else 64)<<20
        assert (len(old)>capacity)==over_limit, (len(old),capacity)
        print('  JPEG bytes',len(old),'stock job capacity',capacity,flush=True)
    if case.endswith('-timeout'):
        def skip():
            g.u32(TICK,g.w32(TICK)+2401)
        g.stolen=skip
    if case in ('25-lock','25-vanish'):
        cycles=[0]
        def interrupt():
            cycles[0]+=1
            if cycles[0]==18: # some staged data, no changes permitted to the source
                if case=='25-lock': g.busy=1
                else: g.vanish(g.shot[0],0x2B,STAGE)
        g.stolen=interrupt
    if case=='25-tethered': g.u8(JOB+0x958,1)
    if case=='25-pieces': g.u8(JOB+0x4198,1)
    new=g.store(old)
    if case in ('25-lock','25-vanish'): assert cycles[0]>=18 and not g.busy
    if paired: assert g.r8(JOB+0x906)==paired and np.array_equal(raw,plane)
    g.stolen=None
    g.finish()
    assert not len(g.rows()) and not g.locks and not [k for k in g.windows if k>=0x80000000]
    if over_limit:
        assert flags()>>6==1 and g.r8(JOB+0xCD9)==1
        assert ordinary(old,new,film) and b'hdrgm:' not in new and b'\xff\xd9\xff\xd8' not in new
        with Image.open(io.BytesIO(new)) as intact:
            intact.load()
            assert intact.size==FULL
            info=intact.getexif().get_ifd(0x8769)
            assert (info[0xA002],info[0xA003])==FULL
            assert info[0x927C] in tiff(width=FULL[0],height=FULL[1],focus=focus)
            assert info[0x9286].rstrip(b' \0').endswith(b' / FINE')
        print('PASS over-limit control: full dimensions, intact scan, no map, decoded JPEG',flush=True)
        return old
    assert flags()>>6 == (1 if failed else 3 if mode>=2 else 0), (case,hex(flags()),len(old),len(new))
    assert g.r8(JOB+0xCD9)==int(not pan and (mode<2 or failed))
    expected= (11648,5824 if pan==2 else 3880) if pan else (HALF if mode==2 else MED) if mode>=2 and not failed else original
    pic=Image.open(io.BytesIO(new));pic.load()
    info=pic.getexif().get_ifd(0x8769)
    label=info[0x9286].rstrip(b' \0')
    assert pic.size==expected==(info[0xA002],info[0xA003]),(pic.size,expected)
    dev=LOOK[p]+(b' / BW '+b'-YORGB'[bw:bw+1] if bw else b'')+(b' / FINE' if done&4 else b'')
    assert b'GFX100S V3.23 / Film %02d / '%film in label and label.endswith(dev),label
    assert (b' / BW ' in label)==bool(bw) and (b' / FINE' in label)==bool(done&4)
    if not p: assert b' / PUS' not in label and b' / PUL' not in label
    fref=(focus[0],min(focus[1]-8*CUT[pan+1][2],expected[1]-1)) if pan else tuple(v*d//q for v,d,q in zip(focus,expected,original))
    assert info[0x927C] in tiff(width=expected[0],height=expected[1],focus=fref)
    n=new.index(b'\xff\xd9\xff\xd8')+2 if ev else len(new)
    assert new[n-2:n]==b'\xff\xd9'
    if mode>=2 and not failed:
        assert n<len(old)
        check_half(old,pic)
    else:
        comparison=cut(old,pan+1,focus) if pan else old
        assert n==len(comparison) and new[new.index(b'\xff\xdb'):n]==comparison[comparison.index(b'\xff\xdb'):]
    if ev:
        gain,values=gain_part(new[:n],new)
        m=Image.open(io.BytesIO(gain));m.load()
        for v in (values['GainMapMax'],values['HDRCapacityMax'],*values['iso']):
            assert abs(v-ev/100)<.0001,(v,ev)
        target=(2912,2184) if mode==1 else (1456,1092) if mode>=2 else (2912,expected[1]//4)
        assert m.size==target and np.asarray(m).max()>100,(m.size,target)
        scale=w or 11648*11648/expected[0]
        reg=lies_on(pic,m,lamps,scale,down(pan+1) if pan else 0)
        print(f"  map {m.size}, +{ev/100} EV, {reg[0]} lights: max offset {reg[1]:.3f} cells, vs scene {reg[2]:.3f}",flush=True)
    else:
        assert b'hdrgm:' not in new and b'\xff\xd9\xff\xd8' not in new
    if failed and not ev: assert ordinary(old,new,film)
    if out: (out/f'V31-{case}.JPG').write_bytes(new)
    print(f"PASS {case} {original} {len(old)} -> {expected} {len(new)} bytes, {label[8:].decode()}",flush=True)
    if case=='25-large': return old


def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('card',type=Path)
    a.add_argument('--stock-ram',type=Path,required=True)
    a.add_argument('--lib',required=True)
    a.add_argument('--slot',choices=['a','b'],default='a')
    a.add_argument('--out',type=Path)
    a.add_argument('--part',default=','.join(CASES))
    a=a.parse_args()
    if a.out: a.out.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory() as t:
        g=Camera(library(a.lib,t),a.stock_ram.read_bytes(),a.card,a.slot)
        scene,lamps=street(5); plane=raw_of(scene,5)
        for case in a.part.split(','):
            base=one(g,case,plane,lamps,a.out)
            if case=='25-large':
                control=one(g,case,plane,lamps,None,repeat_jpeg=base)
                assert base==control, 'both capacity tests must use the same JPEG'
                print('PASS equal source bytes, stock limits respected in both cases',flush=True)
                del base, control
    print('PASS slot',a.slot,'V3.23 full-size stills')


if __name__=='__main__': main()

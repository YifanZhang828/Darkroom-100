#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Synthetic V3.30 JPEGs. Real portable metadata, caption and grayscale encoder,
controlled synthetic base and gain fields, no captures, colour profiles or maker serials."""
import argparse
import ctypes as c
import io
from pathlib import Path
import os
import math
import json
import struct
import subprocess
import sys
import tempfile
import numpy as np
from PIL import Image
import jpeg_test as jpeg
from jpeg_test import SRC,ROOT,HERE
sys.path.insert(0,str(ROOT/'tests'))
import verifyhdr64 as reader
from tests.replay_wide import segment
from tests.replay_name import directory

def exif(width,height,comment=bytes(256)):
    # Minimal synthetic IFD. Omit the camera model, serials and MakerNote.
    stamp=b'2026:07:21 00:05:00\0'
    outer=[(0x10E,2,b'SYNTHETIC V3.30 TEST ONLY\0'),(0x131,2,b'GFX100S V3.30 LAB\0')]
    at=8+len(directory(outer+[(0x8769,4,0)],8,0))
    entries=[(0x9003,2,stamp),(0x9011,2,b'+08:00\0'),(0x9286,7,comment),(0xa002,4,width),(0xa003,4,height)]
    tiff=struct.pack('<2sHI',b'II',42,8)+directory(outer+[(0x8769,4,at)],8,0)+directory(entries,at,0)
    return segment(0xe1,b'Exif\0\0'+tiff)

def base_image(w,h,shade=0,mono=False,single=False):
    # Periodic steps and a highlight against a smooth neutral field.
    x=np.arange(w,dtype=np.float32)[None,:]/w
    def tone(y):
        broad=130.*np.exp(-((x-.716)**2+((y-.36)*h/w)**2)/.003)
        stop=np.minimum(1.,np.floor(x*14)/13)
        return np.where(y<.16,stop*232+12,18+36*x+46*(1-y)+broad)
    image=np.empty((h,w) if mono else (h,w,3),dtype=np.uint8)
    for row in range(0,h,192):
        y=np.arange(row,min(row+192,h),dtype=np.float32)[:,None]/h
        t=tone(y)
        if mono:image[row:row+len(y)]=np.clip(t,0,255)
        else:
            for ch in range(3):
                add=np.sin(2*np.pi*x+(ch+shade)*2.094)*16+8
                image[row:row+len(y),:,ch]=np.clip(t+(y>.16)*add,0,255)
    out=io.BytesIO()
    # Keep chroma neutral on B&W, with the three base components expected by libultrahdr 1.5.1.
    Image.fromarray(image).convert("L" if single else "RGB").save(
        out,'JPEG',quality=86,restart_marker_blocks=4,subsampling=1)
    raw=out.getvalue()
    return raw[:2]+exif(w,h)+raw[raw.index(b'\xff\xdb'):]


def gain(hdr,w,h,level):
    x=np.arange(w,dtype=np.float32)[None,:]/w
    y=np.arange(h,dtype=np.float32)[:,None]/h
    ratio=h/w
    field=np.maximum(np.where(y<.16,np.floor(x*14)/13,0),
                     np.exp(-((x-.716)**2+((y-.36)*ratio)**2)/.003))
    plane=np.rint(np.clip(field*level,0,255)).astype('uint8')
    room=c.create_string_buffer(2*1024*1024)
    nb=hdr.gfx_ultrahdr_encode_gray_jpeg(plane.tobytes(),w,h,room,len(room))
    assert 0<nb<len(room)
    return room.raw[:nb]


def encode(lib,names,data,gray,film,ev=None):
    j=c.create_string_buffer(data,len(data))
    if film:assert names.write_label(j,film)==1
    data=j.raw
    extra=c.create_string_buffer(4096)
    at=4+int.from_bytes(data[4:6],'big')
    sizes=(c.c_uint32*2)()
    assert lib.test_segments(extra,len(extra),len(data),len(gray),at,ev or reader.EV[film] or 300,sizes)==1
    n,end=sizes
    out=data[:at]+extra.raw[n:end]+data[at:]+gray[:2]+extra.raw[:n]+gray[2:]
    return out


def setup(tmp):
    lib=Path(tmp)/'hdr.so'
    subprocess.run([os.environ.get('HOST_CC','cc'),'-fPIC','-shared','-O2','-std=c11','-I'+str(SRC),
                    HERE/'hdr_emit.c','-o',lib],check=True)
    return c.CDLL(str(lib)),c.CDLL(str(jpeg.build(tmp)))


def generate(root,lib,names):
    # Synthetic V3.30 gain data. 4, 8, 16, 32 and 64 refer to the full
    # sensor grid, including the rounded pairs of the medium and small cases.
    cases=[
        ('01-800T-21x9-L',11648,4992,2912,1248,12,255),
        ('02-GOLD200-21x9-M',8256,3528,2912,1244,13,214),
        ('03-TRIX400-21x9-S',4000,1712,1456,624,25,186),
        ('04-E100-SQUARE',2992,2992,546,546,6,41),
        ('05-XP2-3x2',4000,2664,364,242,29,24),
        ('06-K64-4x3',4000,3000,182,137,4,0)]
    root.mkdir(parents=True,exist_ok=True)
    results=[]
    for stem,w,h,x,y,i,level in cases:
        assert (x,y) in reader.maps(w,h),(w,h,x,y,reader.maps(w,h))
        pic=base_image(w,h,i%3,i>=25)
        data=encode(lib,names,pic,gain(lib,x,y,level),i)
        p=root/(stem+'.jpg')
        with p.open("xb") as stream:stream.write(data)
        info=reader.check(p)
        assert info['film']==i and info['profile_verified'] and info['extension_version']=='3.30'
        results.append(info)
        print('PASS',stem,info['film_name'],info['map'],'EV',round(info['headroom_ev'],2),len(data),flush=True)
        del pic,data
    with (root/'expected.json').open('x',encoding='utf-8') as out:
        out.write(json.dumps(results,ensure_ascii=False,indent=2)+'\n')
    return results


def controls(root,lib,names,web=False):
    root.mkdir()
    pic=base_image(2992,2992)
    gray=gain(lib,546,546,41)
    ok=encode(lib,names,pic,gray,12)
    _,cut=reader.scan(ok)
    ix=ok.index(b'MPF\0')
    iso=ok.index(reader.ISO,cut)+len(reader.ISO)
    label=reader.PREFIX+b'12 / CineStill 800T\0'
    assert ok.count(label)==1
    def flip(i):
        return ok[:i]+bytes([ok[i]^1])+ok[i+1:]
    def swap(a,b):
        assert ok.count(a)==1 and len(a)==len(b)
        return ok.replace(a,b)
    bad=[
        ('different-EV',encode(lib,names,pic,gray,12,100),'film headroom','预期 +1.85'),
        ('id-name',swap(b'Film 12 /',b'Film 02 /'),'film ID','编号与片名不符'),
        ('id-zero',swap(b'Film 12 /',b'Film 00 /'),'film ID','编号与片名不符'),
        ('truncated-label',flip(ok.index(label)+len(label)-1),'malformed film','备注不完整'),
        ('missing-gain',ok[:cut],'announced but absent','主图索引不匹配'),
        ('missing-end',ok[:-2],'end marker','主图索引不匹配'),
        ('mpf-primary-length',flip(ix+61),'MPF lengths','MPF 主图边界不符'),
        ('mpf-second-offset',flip(ix+81),'MPF lengths','MPF 主图边界不符'),
        ('mpf-version',flip(ix+25),'MPF version','MPF 索引格式异常'),
        ('iso-denominator',flip(iso+12),'denominator','ISO 与 XMP 不一致'),
        ('iso-capacity',flip(iso+16),'disagree','ISO 与 XMP 不一致'),
        ('xmp-gain',swap(b'GainMap"',b'XainMap"'),'primary XMP','主图索引不匹配'),
        ('xmp-gamma',swap(b'Gamma="1.0"',b'Gamma="1.5"'),'disagree','ISO 与 XMP 不一致'),
        ('gain-shape',encode(lib,names,pic,gain(lib,547,546,41),12),'unexpected gain','增益图尺寸'),
        ('trailing-byte',ok+b'\0','bytes after','主图索引不匹配'),
        ('bad-gain-marker',flip(cut),'not a JPEG','非 JPEG'),
    ]
    paths=[];expect=[]
    def add(name,data,verdict,word):
        p=root/(name+'.jpg')
        p.write_bytes(data)
        paths.append(p);expect.append((verdict,word))
        return p
    for name,data,reason,word in bad:
        p=add(name,data,'bad',word)
        try:
            reader.check(p,decode=False)
        except ValueError as exc:
            assert reason in str(exc),(name,reason,str(exc))
        else:
            raise AssertionError('incorrectly accepted '+name)
    print('PASS',len(bad),'invalid pairs rejected for the intended reasons')
    for ver in ('R6.4','V3.0','V3.1','V3.2','V3.21','V3.22','V3.23'):
        shorter=label.replace(b'V3.30',ver.encode('ascii'))
        # Preserve the fixed EXIF field width and the MPF offsets.
        data=swap(label,shorter.ljust(len(label),b'\0'))
        old=add('old-'+ver,data,'on',ver)
        prior=reader.check(old)
        assert prior['profile_verified'] and prior['film']==12 and prior['extension_version']==ver.removeprefix('V')
    print('PASS R6.4, V3.0, V3.1, V3.2, V3.21, V3.22 and V3.23 originals retain the old version and film')
    # Retain the high film IDs and full locked development record in old
    # and current rolls. Use independently specified EV values for RPX 25.
    base=reader.PREFIX+b'61 / '+reader.NAMES[61].encode('ascii')
    for prefix,version in ((reader.V321,'3.21'),(reader.V322,'3.22'),(reader.V323,'3.23'),(reader.PREFIX,'3.30')):
        for process,ev,caption in (('PULL -1',122,'减感 −1 档'),('PUSH +2',100,'增感 +2 档')):
            template=encode(lib,names,pic,gray,61,ev)
            assert template.count(base.ljust(256,b'\0'))==1
            tag=base.replace(reader.PREFIX,prefix)+b' / '+process.encode('ascii')+b' / BW B / FINE'
            data=template.replace(base.ljust(256,b'\0'),tag.ljust(256,b'\0'))
            path=add('roll-'+version+'-'+str(ev),data,'on',caption)
            info=reader.check(path)
            assert info['extension_version']==version and info['profile_verified'] and info['film']==61
            assert info['development']==process and info['bw_filter']=='B' and info['fine_grain']
            assert round(100*info['headroom_ev'])==ev
    print('PASS V3.21, V3.22, V3.23 and V3.30 high film IDs, locked pull/push, texture, filter and EV floor')
    for ver in ('V3.20','V3.24'):
        data=swap(label,label.replace(b'V3.30',ver.encode('ascii')))
        unknown=add('unknown-'+ver,data,'on','未读到完整片名')
        prior=reader.check(unknown)
        assert prior['hdr'] and prior['film'] is None and prior['extension_version'] is None and not prior['profile_verified']
    print('PASS unsupported V3.20 and V3.24 comments never certify a film')
    sdr=add('sdr',pic,'off','未发现本扩展的 HDR 数据')
    assert not reader.check(sdr)['hdr']
    for name,base in [('unlabelled',pic),('comment-only',pic[:2]+segment(0xfe,label)+pic[2:])]:
        unknown=add(name,encode(lib,names,base,gray,0),'on','未读到完整片名')
        report=reader.check(unknown)
        assert report['hdr'] and report['film'] is None and not report['profile_verified']
    black=add('one-channel',encode(lib,names,base_image(2992,2992,mono=True,single=True),gray,25),
              'on','单通道黑白主图')
    assert 'compatibility_warning' in reader.check(black)
    print('PASS plain JPEG, missing and misleading labels, one-channel base warning')
    for film in range(1,62):
        p=add('valid-%02d'%film,encode(lib,names,pic,gray,film),'on',
              '胶片余量已核对 · %s +%.2f EV'%(reader.NAMES[film],reader.EV[film]/100))
        report=reader.check(p,decode=False)
        assert report['profile_verified'] and report['film']==film
    print('PASS all 61 EXIF and profile pairs, %d distinct maxima'%len(set(reader.EV[1:])))
    if web:
        from check_hdr_page import check
        check(paths,expect)


def inspect(folder,decoder=None,web=False):
    rows=json.loads((folder/'expected.json').read_text('utf-8'))
    files=[folder/row['name'] for row in rows]
    assert len(rows)==6 and sorted(files)==sorted(folder.glob('*.jpg'))
    total=0
    for path,row in zip(files,rows):
        report=reader.check(path)
        assert json.loads(json.dumps(report))==row and row['base_channels']==3 and row['profile_verified']
        if decoder:
            d=json.loads(subprocess.check_output([decoder,path,'8'],timeout=180))
            assert [d['width'],d['height']]==row['size'] and [d['gm_w'],d['gm_h']]==row['map']
            assert d['pixels']==d['width']*d['height'] and d['mode']=='linear_fp16'
            assert max(abs(math.log2(d[k])-row['headroom_ev']) for k in ('metadata_max','capacity_max'))<1e-5
            print(json.dumps(d),flush=True)
            total+=d['pixels']
    print('PASS verified six expected JPEGs with both images decoded')
    if decoder:print('PASS independent linear FP16 pixels:',total)
    if web:
        from check_hdr_page import check
        check(files)


def main():
    if not __debug__:raise SystemExit('Assertions required')
    ap=argparse.ArgumentParser(description=__doc__)
    group=ap.add_mutually_exclusive_group()
    group.add_argument('--output',type=Path,help='new directory for the six synthetic HDR files')
    group.add_argument('--verify',type=Path,help='already generated files to verify')
    ap.add_argument('--web',action='store_true',help='run offline Chromium regression tests with Playwright')
    ap.add_argument('--decoder',type=Path,help='optional independent decode64 utility (libultrahdr)')
    opts=ap.parse_args()
    if opts.output and opts.output.exists():ap.error('output must be a new directory')
    with tempfile.TemporaryDirectory() as tmp:
        lib,names=setup(tmp)
        folder=opts.verify or opts.output or Path(tmp)/'good'
        if not opts.verify:generate(folder,lib,names)
        inspect(folder,opts.decoder,opts.web)
        controls(Path(tmp)/'controls',lib,names,opts.web)

if __name__=='__main__':main()

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Use the JPEG/EXIF operations on private byte arrays. Skip all device services.
Only use synthetic fixtures made by jpeg_fixtures.py in this test.
"""
from pathlib import Path
import argparse
import ctypes as c
import io
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import hashlib
from PIL import Image

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
SRC=ROOT/'main/payload/src'
sys.path.insert(0,str(ROOT/'main'))
from tests import replay_name as name, replay_wide as wide


def units(old=None):
    cap=(old or SRC/'r64_name.c').read_text()
    crop=(SRC/'r64_wide.c').read_text()
    def part(s,a,b):
        assert s.count(a)==1,a
        i=s.index(a)
        return s[i:s.index(b,i)]
    names=part(cap,'enum { KIND =','/* ---- Writing')
    write=part(cap,'        uint32_t room = 0u, blank','        live_put(t,')
    write=write.replace('(uint8_t *)(uintptr_t)w.va','j')
    read=part(cap,'enum { SEEN =','/* From the display interrupt')
    show=part(cap,'    for (uint32_t i = 0u; i < SEEN; ++i) {' if old else '    const uint32_t epoch =','    return 0u;\n}')
    patches=part(crop,'static const struct { uint16_t width, height, from, rows;', 'static uint32_t gate(')
    patches+=part(crop,'static uint32_t be(','/* 1: the photo\'s memory')
    patches+=part(crop,'static uint32_t cut(', '#include "r31_save.inc"')
    if not old:
        names = '#include "r64.h"\n' + names
        names += '\n#include "r31_develop.c"\nuint32_t gfx_r64_film_ev100(uint32_t f) { (void)f; return 0u; }\n'
        names += 'static uint32_t label(uint32_t film, uint8_t *s) { return version_label(film,s,0,0); }\n'
    src='''
#include <assert.h>
#include <string.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
typedef uint32_t __attribute__((may_alias)) Word;
const char *const k_r64_film_name[62] = {
#include "r64_film_names.inc"
};
''' + names + '''
uint32_t write_label(uint8_t *j,uint32_t film) {
    assert(film>=1 && film<=61);
    uint8_t text[TEXT]; const uint32_t n=label(film,text);
''' + write + '''
    return blank;
}
''' + read + '''
uint32_t shown(const uint8_t *time) {
    uint32_t when[2];
    if(!moment(time,when)) return 0;
''' + show + '''
    return 0;
}
''' + ('' if old else 'void force_epoch(unsigned v) { s_busy=v; }') + '''
void clear_history(void){ memset(s_seen,0,sizeof s_seen); s_at=0; }
enum { PIECE = 0x8000 };
struct LiveHold { unsigned grant; };
static uint32_t take(struct LiveHold *h) { return h->grant; }
static void live_put(const uint8_t *j,uint32_t n) { (void)j;(void)n; }
''' + patches + '''
uint32_t trim(uint8_t *p,uint32_t n,uint32_t k,uint32_t grant) {
    struct LiveHold h = {grant};
    return cut(p,n,k,&h);
}
#ifdef CHECK_FILES
int main(int argc,char **argv) {
    assert(argc==7);
    for(int j=1;j<argc;j++) {
        FILE *f=fopen(argv[j],"rb"); assert(f && !fseek(f,0,SEEK_END));
        long len=ftell(f);assert(len>=65536 && len<80000000);rewind(f);
        uint8_t *b=malloc(len);assert(b && fread(b,1,len,f)==(size_t)len);fclose(f);
        size_t n=trim(b,len,(j-1)/2,1);
        assert(n && n<(size_t)len);
        assert(write_label(b,12)==1);
        uint32_t t=0; uint8_t *exif=gfx_r64_tiff(b,&t);assert(exif);
        clear_history();gfx_r64_seen(exif,t);assert(shown((const uint8_t *)"2026:12:26 15:04:05")==12);
        printf("PASS input %d: %zu bytes, 800T saved and identified.\\n",j,n);
        free(b);
    }
    return 0;
}
#endif
'''
    assert not re.search(r'\b(?:FN|R8|R32|w\.va|__asm__)\b',src)
    return src


def build(d,old=None,sanitize=False):
    path=Path(d)/'photo.c';path.write_text(units(old))
    exe=Path(d)/('photo' if sanitize else 'photo.so')
    flags=['-std=gnu11','-Wall','-Wextra','-Werror','-fno-strict-aliasing','-I'+str(SRC)]
    if sanitize:
        flags+=['-O1','-g','-fno-omit-frame-pointer','-fsanitize=address,undefined',
                '-fno-sanitize-recover=all','-no-pie','-DCHECK_FILES']
    else:
        flags+=['-O2','-fPIC','-shared']
    subprocess.run([os.environ.get('HOST_CC','cc'),*flags,path,'-o',exe],check=True)
    return exe


def names(h,original):
    time=b'2026:12:26 15:04:05'
    def shown(data,clear=True):
        if clear:h.clear_history()
        h.gfx_r64_seen(data,len(data))
        return h.shown(time)
    version='R6.4' if original else 'V3.30'
    missed=0
    detail_count=invalid_count=0
    for f in json.loads((HERE/'profiles.json').read_text())['profiles']:
        i=f['id']
        if original and i>32: continue
        text=b'ASCII\0\0\0'+('GFX100S %s / Film %02d / %s'%(version,i,f['name'])).encode()+b'\0'
        for size in (len(text)-1,len(text),103,104,256):
            t=name.tiff(comment=b' '*size)
            jpg=b'\xff\xd8'+wide.segment(0xe1,b'Exif\0\0'+t)
            b=c.create_string_buffer(jpg,len(jpg))
            ok=h.write_label(b,i)
            assert ok==(size>=len(text)),(i,size,ok)
            if ok:
                assert b.raw[12:]==name.tiff(comment=text.ljust(size,b'\0'))
                got=shown(b.raw[12:])
                if original and size<104: missed+=int(got==0)
                else: assert got==i,(i,size,got)
                assert h.write_label(b,1)==0
            else: assert b.raw==jpg
        if not original:
            # Readers never wait for an interrupted writer or publish a mixed caption.
            h.force_epoch(1)
            assert h.shown(time)==0
            h.force_epoch(0xfffffffe)
            assert shown(name.tiff(comment=text))==i
            assert h.shown(time)==i
            # The recovered number also includes the two-bit development
            # setting. The remaining two tags are saved in EXIF, not the ID.
            mono=25<=i<=32 or i>=49
            real=i not in (1,8,9,10,11,15,16,26,30)
            for p,process in enumerate((b'',b' / PULL -1',b' / PUSH +1',b' / PUSH +2')):
                for filt in (b'',b' / BW Y',b' / BW O',b' / BW R',b' / BW G',b' / BW B'):
                    for fine in (b'',b' / FINE'):
                        tag=text[:-1]+process+filt+fine+b'\0'
                        assert len(tag)<=104
                        valid=(not (fine or process) or real) and (not filt or mono)
                        got=shown(name.tiff(comment=tag))
                        for prior in (b'V3.1',b'V3.2',b'V3.21',b'V3.22',b'V3.23'):
                            same=tag.replace(b'V3.30',prior)
                            assert shown(name.tiff(comment=same))==got,(prior,tag,got)
                        if valid:
                            assert got==(i|p<<6),(i,p,tag,got)
                            assert not shown(name.tiff(comment=tag[:-1]))
                            detail_count+=1
                        else:
                            assert not got,(i,p,tag,got)
                            invalid_count+=1
            for bad in (b' / BW X',b' / BW',b' / BW Y / BW G',b' / FINE / BW Y',b' / FINE / FINE',
                        b' / PUSH +1 / PUSH +2',b' / PULL -2',b' / PULL -1 / BW y',b' / PUSH +2 / BW R / FIXE'):
                assert not shown(name.tiff(comment=text[:-1]+bad+b'\0'))
                invalid_count+=1
            for previous in (b'V3.1',b'V3.2',b'V3.21',b'V3.22',b'V3.23'):
                assert shown(name.tiff(comment=text.replace(b'V3.30',previous)))==i
            for wrong in (b'V3.20',b'V3.211',b'V3.301',b'V3.24',b'V3.30 ',b'V3.'):
                assert not shown(name.tiff(comment=text.replace(b'V3.30',wrong)))
            for old_version in (b'R6.4',b'V3.0'):
                assert shown(name.tiff(comment=text.replace(b'V3.30',old_version)))==(i if i<=32 else 0)
        for bad in (text[:-1],text.replace(b'Film %02d'%i,b'Film 99'),text[:-1]+b'!',text.replace(version.encode(),b'R6.3')):
            assert not shown(name.tiff(comment=bad))
        for old in (None,b'UNTOUCHED'.ljust(256,b'\0'),bytes(255)+b'X'):
            jpg=b'\xff\xd8'+wide.segment(0xe1,b'Exif\0\0'+name.tiff(comment=old))
            b=c.create_string_buffer(jpg,len(jpg))
            assert h.write_label(b,i)==0 and b.raw==jpg
    if original:
        assert missed==64
        print('P3 reproduced: 64 / 64 complete captions with less than 104 bytes of room were missed.')
    else:
        assert not missed
        assert detail_count==52*8+19*8*5+9+2*5 and detail_count+invalid_count==61*(48+9)
        print('PASS',detail_count,'valid development/filter/texture tags, truncation checks and',invalid_count,'invalid combinations')
        print('PASS 2,928 development, B&W and grain cases for each of V3.30, V3.23, V3.22, V3.21, V3.2 and V3.1')
        print('PASS 61 each for V3.30, V3.23, V3.22, V3.21, V3.2, V3.1 and 64 prior V3.0 and R6.4 names. 305 comment sizes, 244 incomplete/mismatched labels, 183 missing or occupied fields preserved.')
    def rec(i):
        caption=('GFX100S %s / Film %02d / %s'%(version,i,json.loads((HERE/'profiles.json').read_text())['profiles'][i-1]['name'])).encode()
        return name.tiff(comment=(b'ASCII\0\0\0'+caption).ljust(256,b'\0'))
    assert shown(rec(13))==13 and not shown(rec(12),False)
    assert not shown(name.tiff(generation=128)) and not shown(rec(25),False)
    print('PASS same-second conflicting film names and RAW conversions are not mislabelled.')


def paths(base):
    return [base/(x+'-'+kind+'.jpg') for x in 'LMS' for kind in ('RGB','BW')]


def images(h,base):
    pixels=0
    for i,path in enumerate(paths(base)):
        k=i//2
        data=path.read_bytes();wanted=path.with_suffix('.ref').read_bytes()
        a=c.create_string_buffer(data,len(data))
        assert not h.trim(a,len(data),k,0) and a.raw==data
        n=h.trim(a,len(data),k,1)
        assert n==len(wanted) and a.raw[:n]==wanted,(path.name,n,len(wanted))
        assert not h.trim(a,n,k,1) and a.raw[:n]==wanted
        w,ht,top,count=wide.CUT[k]
        with Image.open(io.BytesIO(data)) as before,Image.open(io.BytesIO(a.raw[:n])) as after:
            assert after.size==(w,count*8)
            assert after.getexif().get_ifd(0x8769)[0xA003]==count*8
            for y in range(0,count*8,256):
                v=min(y+256,count*8)
                assert before.crop((0,top*8+y,w,top*8+v)).tobytes()==after.crop((0,y,w,v)).tobytes()
        pixels+=w*count*8
        print('PASS',path.name,w,'x',count*8,'SHA256',hashlib.sha256(wanted).hexdigest())
    print('PASS',pixels,'decoded retained pixels, same compressed data as independent restart-row reference.')
    for k in range(3):
        w,ht,top,count=wide.CUT[k]
        for y in (0,8*top-1,8*top,8*(top+count),ht-1):
            old=wide.marked(k,focus=(7,y)); a=c.create_string_buffer(old,len(old))
            n=h.trim(a,len(old),k,1)
            assert n and a.raw[:n]==wide.cut(old,k,(7,y))
    print('PASS 15 EXIF focus-point edge cases.')


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--original-name',type=Path)
    p.add_argument('--fixtures',type=Path)
    p.add_argument('--sanitize',action='store_true')
    a=p.parse_args()
    if not __debug__: p.error('Assertions required')
    with tempfile.TemporaryDirectory() as d:
        if a.sanitize:
            if not a.fixtures:p.error('--fixtures required with --sanitize')
            subprocess.run([build(d,sanitize=True),*paths(a.fixtures)],check=True)
        else:
            h=c.CDLL(str(build(d,a.original_name)))
            names(h,bool(a.original_name))
            if a.fixtures:images(h,a.fixtures)

if __name__=='__main__':main()

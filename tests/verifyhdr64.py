#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Read-only checks for JPEGs from the V3.30 photo code and the V3.22, V3.21, V3.2, V3.1, V3.0 and R6.4 releases. One JSON line per file.
Input is never modified. No card access, firmware or external services required."""
from io import BytesIO
from pathlib import Path
import argparse
import hashlib
import json
import re
import struct
import sys
from xml.etree import ElementTree as ET
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "main/payload/src"
EV = [int(x) for x in re.findall(r"\b\d+\b", re.sub(r"/\*.*?\*/", "", (SRC/"r64_ev.inc").read_text(), flags=re.S))]
NAMES = [""] + re.findall(r'"([^"]+)"', (SRC/"r64_film_names.inc").read_text())
if len(EV)!=62 or len(NAMES)!=62 or EV[0] or min(EV[1:]) < 100 or max(EV)>300:
    raise ValueError("V3.1 profile tables are missing or inconsistent")
Image.MAX_IMAGE_PIXELS = 120000000
ISO = b"urn:iso:std:iso:ts:21496:-1\0"
XMP = b"http://ns.adobe.com/xap/1.0/\0"
HDR = "{http://ns.adobe.com/hdr-gain-map/1.0/}"
ITEM = "{http://ns.google.com/photos/1.0/container/item/}"
V323 = b"ASCII\0\0\0GFX100S V3.23 / Film "
PREFIX = b"ASCII\0\0\0GFX100S V3.30 / Film "
V322 = b"ASCII\0\0\0GFX100S V3.22 / Film "
V321 = b"ASCII\0\0\0GFX100S V3.21 / Film "
V32 = b"ASCII\0\0\0GFX100S V3.2 / Film "
V31 = b"ASCII\0\0\0GFX100S V3.1 / Film "
PRIOR = b"ASCII\0\0\0GFX100S V3.0 / Film "
# Independent EV deltas (0.01 stop), indexed by the film id.
HEAD = [0,0,21,18,10,17,12,24,0,0,0,0,20,16,13,0,0,17,18,22,17,13,22,19,13,18,0,25,15,17,0,14,16,18,24,20,17,16,18,16,17,9,10,12,14,14,16,20,23,13,16,27,15,17,12,17,28,19,22,16,19,11]


def headroom(film, process):
    v, d = EV[film], HEAD[film]
    return max(100, min(300, v + (d if process == 'PULL -1' else -d if process == 'PUSH +1'
                                  else -(d*7//4) if process == 'PUSH +2' else 0)))
LEGACY = b"ASCII\0\0\0GFX100S R6.4 / Film "


def need(condition, message):
    if not condition:
        raise ValueError(message)


def segments(d):
    need(d[:2]==b"\xff\xd8","not a JPEG")
    i=2
    while i+4<=len(d):
        need(d[i]==255 and d[i+1] not in (0,0xd8,0xd9,255), "invalid JPEG segment")
        tag=d[i+1]
        n=int.from_bytes(d[i+2:i+4],"big")
        end=i+2+n
        need(n>=2 and end<=len(d),"incomplete JPEG segment")
        yield i+4,tag,d[i+4:end]
        if tag==0xda:
            return
        i=end
    raise ValueError("missing JPEG scan")


def scan(d):
    parts=list(segments(d))
    pos=parts[-1][0]+len(parts[-1][2])
    end=d.find(b"\xff\xd9",pos)
    need(end>pos,"missing JPEG end marker")
    return parts,end+2


def caption(im,parts):
    need(sum(kind==225 and b.startswith(b"Exif\0\0") for _,kind,b in parts)<=1,"duplicate EXIF")
    user=im.getexif().get_ifd(0x8769).get(0x9286)
    if not isinstance(user,bytes):
        return None,None,None,None,False
    for prefix, version in ((PREFIX,"3.30"),(V323,"3.23"),(V322,"3.22"),(V321,"3.21"),(V32,"3.2"),(V31,"3.1"),(PRIOR,"3.0"),(LEGACY,"R6.4")):
        if user.startswith(prefix): break
    else:
        return None,None,None,None,False
    m=re.fullmatch(rb"(\d\d) / ([ -~]{1,80}?)(?: / (PULL -1|PUSH \+1|PUSH \+2))?(?: / BW ([YORGB]))?( / FINE)?\0\0*",user[len(prefix):])
    need(m,"malformed film UserComment")
    film=int(m[1])
    extended=version in ("3.1","3.2","3.21","3.22","3.23","3.30")
    need(1<=film<=(61 if extended else 32) and m[2].decode('ascii')==NAMES[film],"film ID/name mismatch")
    process=m[3].decode('ascii') if m[3] else None
    need(not process or (extended and HEAD[film]),"invalid development for film/version")
    need(not m[4] or (extended and (25<=film<=32 or 49<=film<=61)), "invalid B&W filter for film/version")
    need(not m[5] or (extended and HEAD[film]), "invalid grain for film/version")
    return film,version,process,m[4].decode('ascii') if m[4] else None,bool(m[5])


def maps(w,h):
    """Exact shapes from field_of, smaller, the low-memory fallback and live_codes."""
    full=next((x for x in (11648,8256,4000) if 0<w<=x and 0<h<=3*x//4 and
               (w==x or h==3*x//4 or (w,h,x)==(2992,2992,4000))),0)
    out={}
    def chain(x,y,scale):
        while scale<=64:
            out[x,y]=scale
            x,y,scale=(x+1)//2,(y+1)//2,scale*2
    if (w,h)==(5824,4368):
        # Compact 1:8 sensor grid, 1:4 compared to the reduced JPEG.
        chain(1456,1092,8)
        return out
    if not full:return {}
    for scale in (4,8,16,32,64):
        if scale==4 and full==4000: continue
        def cells(q):
            return (((q*11648+full//2)//full+scale)//(scale*2))*2
        chain(cells(w),cells(h),scale)
    if 3*w>=4*h:chain(1456,(1456*h+w//2)//w,8)
    else:chain((1092*w+h//2)//h,1092,8)
    return out


def map_sizes(w,h):
    return iter(maps(w,h))


def xml_fields(parts):
    packets=[p[len(XMP):] for _,kind,p in parts if kind==225 and p.startswith(XMP)]
    need(len(packets)==1 and b"<!DOCTYPE" not in packets[0].upper(),"invalid or missing XMP")
    root=ET.fromstring(packets[0].strip(b"\0 "))
    fields={}
    for e in root.iter():
        for name,value in e.attrib.items():
            if name.startswith(HDR):
                need(name not in fields,"duplicate gain attribute")
                fields[name]=value
    need(fields.get(HDR+'Version')=='1.0',"gain map XMP version")
    return root,fields


def iso_meta(parts,primary):
    items=[b[len(ISO):] for _,kind,b in parts if kind==226 and b.startswith(ISO)]
    need(len(items)==1,"missing or duplicate ISO 21496-1 header")
    p=items[0]
    if primary:
        need(p==bytes(4),"primary ISO 21496-1 version")
        return
    need(len(p)==61 and p[:5]==bytes(4)+b'\x40',"gain ISO 21496-1 flags")
    v=struct.unpack_from('>14I',p,5)
    need(all(d==65536 for d in v[1::2]),"gain ISO rational denominator")
    return v[::2]


def index(parts,end,size):
    entries=[(at+4,b[4:]) for at,kind,b in parts if kind==226 and b.startswith(b'MPF\0')]
    need(len(entries)==1,"missing or duplicate MPF")
    base,p=entries[0]
    need(len(p)==82 and p[:10]==b"MM\0*\0\0\0\x08\0\x03","MPF header")
    need(p[10:22]==bytes.fromhex('b00000070000000430313030') and
         p[46:54]==bytes.fromhex('0000000000030000') and p[62:70]==bytes(8) and p[78:82]==bytes(4),
         "MPF version or image attributes")
    need(struct.unpack_from('>HHII',p,22)==(0xB001,4,1,2) and
         struct.unpack_from('>HHII',p,34)==(0xB002,7,32,50),"MPF entries")
    primary,first=struct.unpack_from('>II',p,54)
    second,offset=struct.unpack_from('>II',p,70)
    need((primary,first,second,base+offset)==(end,0,size,end),"MPF lengths or offsets")
    root,_=xml_fields(parts)
    images=[(e.get(ITEM+'Semantic'),e.get(ITEM+'Mime'),e.get(ITEM+'Length'))
            for e in root.iter() if e.get(ITEM+'Semantic') is not None]
    need(images==[('Primary','image/jpeg',None),('GainMap','image/jpeg',str(size))],
         "primary XMP image order, kind or length")
    iso_meta(parts,True)

def check(path,decode=True):
    path=Path(path)
    need(path.suffix.lower() in ('.jpg','.jpeg'),"select a V3.30, V3.23, V3.22, V3.21, V3.2, V3.1, V3.0 or R6.4 JPEG")
    need(4<=path.stat().st_size<=100*1024**2,"unexpected file size")
    d=path.read_bytes()
    parts,end=scan(d)
    with Image.open(BytesIO(d[:end])) as im:
        need(im.width*im.height<=120000000 and im.format=="JPEG","unexpected base image")
        film,version,process,bw_filter,emulsion=caption(im,parts)
        if decode: im.load()
        dims=im.size
        channels=len(im.getbands())
    out=dict(name=path.name,extension_version=version,development=process,bw_filter=bw_filter,fine_grain=emulsion,size=dims,base_channels=channels,bytes=len(d),film=film,film_name=NAMES[film] if film else None,
             sha256=hashlib.sha256(d).hexdigest(),hdr=end!=len(d))
    if end==len(d):
        need(not any((kind==226 and b.startswith((ISO,b'MPF\0'))) or
                     (kind==225 and b.startswith(XMP) and (b'hdrgm:' in b or b'GainMap' in b))
                     for _,kind,b in parts),"gain map announced but absent")
        return out
    need(channels in (1,3),"unexpected base channels")
    if channels==1:
        out["compatibility_warning"]="Single-channel base JPEG, HDR rendering unsupported in libultrahdr 1.5.1"
    extra=d[end:]
    need(len(extra)<=2*1024**2,"gain map too large")
    gain_parts,stop=scan(extra)
    need(stop==len(extra),"bytes after the gain map")
    need(not any(kind==226 and b.startswith(b'MPF\0') for _,kind,b in gain_parts),
         "unexpected extra MPF")
    index(parts,end,len(extra))
    _,meta=xml_fields(gain_parts)
    rationals=iso_meta(gain_parts,False)
    keys=('HDRCapacityMin','HDRCapacityMax','GainMapMin','GainMapMax','Gamma','OffsetSDR','OffsetHDR')
    for k,value in zip(keys,rationals):
        text=meta.get(HDR+k,'')
        need(re.fullmatch(r'[0-9]\.\d{1,16}',text) and float(text)==value/65536, 'ISO and XMP disagree on '+k)
    maximum=rationals[1]
    need(meta.get(HDR+'BaseRenditionIsHDR')=='False' and
         rationals==(0,maximum,0,maximum,65536,0,0) and 65536<=maximum<=3*65536,"invalid gain parameters")
    if film: need(maximum==(headroom(film,process)*65536+50)//100,"film headroom does not match profile")
    with Image.open(BytesIO(extra)) as gain:
        scale=maps(*dims).get(gain.size)
        need(gain.mode=='L' and scale and gain.width<=2912 and gain.height<=2184,"unexpected gain size or channels")
        g=np.asarray(gain)
        most=maximum/65536
        out.update(map=gain.size,one_cell_for=scale,map_bytes=len(extra),headroom_ev=most,
                   profile_verified=bool(film),brightest_ev=round(int(g.max())/255*most,3),
                   lit_percent=round(100*float((g*most>25.5).mean()),3))
    return out


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('files',nargs='+',type=Path)
    ap.add_argument('--headers',action='store_true',help='skip base image decode, still decode the gain map')
    args=ap.parse_args()
    failed=False
    for file in args.files:
        try: result=check(file,not args.headers)
        except (OSError,ValueError,TypeError,struct.error,IndexError,KeyError,SyntaxError,
                Image.DecompressionBombError,ET.ParseError,OverflowError) as exc:
            failed=True
            result=dict(name=file.name,problem=str(exc) or 'unrecognized JPEG')
        print(json.dumps(result,ensure_ascii=False),flush=True)
    return int(failed)


if __name__=='__main__':
    sys.exit(main())

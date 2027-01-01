# SPDX-License-Identifier: GPL-2.0-only
"""Exercise every menu pointer on the packaged R6.1 ARM image, in both slots."""
import sys, struct, collections, os
from pathlib import Path
base=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(base/'tests'),str(base/'main'),str(base/'lab/looks')]
from guest5 import Guest,root,read_card,D,C,record,pack32
from packer.zh_menu import ZH,KEEP,pack_zh,INDEX_BYTES,TEXT_WORDS,strings
from catalog import LABELS

def decode(g):
    a=g.sym['g_menu_str_pool']
    raw=g.r(a,g.i(g.sym['g_menu_str_used']))
    ptr=struct.unpack('<183I',g.r(g.sym['g_r5_labels'],732))
    bank=g.r(0x860000,0x20000)
    seen=collections.Counter()
    pairs={}
    detail=[]
    off=0
    while off<len(raw):
        p=a+off
        end=raw.index(0,off)
        k=raw[off:end].decode('ascii')
        assert k and k==k.strip() and len(k)<=64
        seen[k]+=1
        t=k
        if p in ptr:
            idx,f=divmod(ptr.index(p),3)
            row=LABELS[idx]
            role=('film','scene','tip')[f]
            t=(row[2],row[4].replace(' ','，'),row[6])[f]
        elif seen[k]==2:
            assert k in ('NATURAL','NATURAL REPRO')
            role='film alias'
            desc='Soft, natural color' if k=='NATURAL' else 'Accurate copy color'
            assert bank.count(pack32(p,a+raw.index(desc.encode()+b'\0')))>=2
        elif k in KEEP:
            role='unchanged'
        else:
            role='control'
            t=ZH[k]
            assert 1<=len(t)<=19
        pairs[p]=(k,t)
        refs=bank.count(pack32(p))
        detail.append(dict(offset=off,source=k,zh=t,role=role,occurrences=refs))
        off=end+1
    assert {k:v for k,v in seen.items() if v!=1}=={'NATURAL':2,'NATURAL REPRO':2}
    assert set(ZH).isdisjoint(KEEP)
    # A build for photos has none of the movie menus and leaves their texts over. All that R6.4 added must be in use.
    used,kept=({t['source']for t in detail if t['role']==role}for role in ('control','unchanged'))
    assert used<=set(ZH) and kept<=set(KEEP)
    from packer.menu_builder import R31_SECTIONS
    retired={c for _,_,c,_ in R31_SECTIONS}
    assert len(retired)==5 and retired.isdisjoint(used)
    assert set(list(ZH)[list(ZH).index('ROLL FILM'):])-retired<=used
    assert sum(t['role']=='scene' for t in detail)==sum(t['role']=='tip' for t in detail)==61
    assert len(pairs)==len(used)+len(kept)+185
    table=g.r(g.sym['g_r61_names'],INDEX_BYTES)
    assert g.r(g.sym["g_r61_text"],TEXT_WORDS*2)==struct.pack(f"<{TEXT_WORDS}H",*strings()[1])
    assert table==pack_zh(a,raw,{a+r['offset']for r in detail if r['role'] in ('film','scene','tip','film alias')},len(table))
    return pairs,detail,bank

def glyphs(rows):
    """Verify the actual stock Simplified Chinese FDL font, not the host font."""
    from packer.dat_unpack import load_ram_from_dat
    data,_,_=load_ram_from_dat(Path(os.environ['GFX_DAT']))
    font=0x2900274
    assert data[font:font+8]==b'FDL Font'
    table=font+struct.unpack_from('<I',data,font+46)[0]
    assert table==font+0x37b
    def offset(i):
        at=table+4*i
        return int.from_bytes(data[at:at+3],'little')
    lengths={c:offset(ord(c)+1)-offset(ord(c)) for c in sorted(set(''.join(r['zh'] for r in rows))) if ord(c)>127}
    assert all(0 < length < 0x1000 for length in lengths.values()),[c for c,n in lengths.items() if n<=0]
    assert all(offset(ord(c)+1)==offset(ord(c)) for c in '鏡國轉')
    return dict(count=len(lengths),glyphs=''.join(lengths),shortest=min(lengths.values()),longest=max(lengths.values()))

def check(tag):
    img=read_card(tag)
    widths=list(map(int,(root/'build'/tag/'_build/font_widths.generated.h').read_text().split('{')[1].split('}')[0].split(',')))
    def wid(s):return sum(widths[ord(c)-32] if ord(c)<127 else 36 for c in s)
    runs=0; inter=0
    first=None
    for slot in 'ab':
        g=Guest(tag,img,slot)
        pairs,detail,arena=decode(g)
        # Language may change between redraws. Test English, either half of
        # a directory signature, Simplified Chinese, and switching back.
        for l1,l2 in [(0,0),(1,0),(1,1),(0,1),(1,1),(0,0)]:
            use_zh=l1 and l2
            g.w(0x8a000c,pack32(0x8b3390 if l1 else 0))
            g.w(0x8a001c,pack32(0x8b3954 if l2 else 0))
            lang=g.r(0x8a0000,0x20000)
            for rec,(p,text) in zip(detail,pairs.items()):
                t=text[use_zh]
                buf=(t+'\0').encode('utf-16le')
                g.reset(D,len(buf))
                n=g.start('gfx_pro_hook_ascii_to_u16',p,D)
                g.fence(D,len(buf))
                assert n==len(t) and g.r(D,len(buf))==buf,(slot,l1,l2,t,n)
                g.reset(C,4)
                assert g.start('gfx_pro_hook_measure_text',p,C)==1
                g.fence(C,4)
                width,height=struct.unpack('<HH',g.r(C,4))
                g.reset(D,4)
                g.start('gfx_pro_hook_text_scale',p,100,D,D+2)
                g.fence(D,4)
                x,y=struct.unpack('<HH',g.r(D,4))
                w=wid(t)
                assert width==min(400,w) and height==48 and x==min(100,40000//w) and y==100,(slot,rec,t,width,height,x,y,w)
                if use_zh:
                    assert rec['role']!='control' or x==100,(t,w)
                    rec.update(width=w,scale=x)
                    if 'r5_localized' in g.sym:
                        assert g.start('r5_localized',p+1)==0,(rec,p)
                        inter+=1
                runs+=1
            assert lang==g.r(0x8a0000,0x20000) and arena==g.r(0x860000,0x20000)
        if first is not None:assert detail==first
        else:first=detail
    if 'r5_localized'in g.sym:assert inter==4*len(detail)
    assert runs==12*len(detail)
    report=dict(font=glyphs(first),runs=runs,interior=inter,per_slot=len(detail),languages=['fallback','first only','zh','second only','zh','fallback'],classes=dict(collections.Counter(t['role']for t in first)),labels=first)
    record(tag,'locale61',report)
    print('PASS',runs,'conversions with measurement, scaling, memory bounds and two language changes per slot.',report['classes'])
if __name__=='__main__':check(sys.argv[1])

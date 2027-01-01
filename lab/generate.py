# SPDX-License-Identifier: GPL-2.0-only
"""Generate the embedded V3.1 resources. R5 symbols retained for binary integration."""
import sys,os,argparse,hashlib,math,struct,json,subprocess,ctypes
from pathlib import Path
import numpy as np
root=Path(__file__).resolve().parents[1];src=root/'main'/'payload'/'src'; build=root/'build'
sys.path.insert(0,str(root/'lab'/'looks'))
import styles,curves
from catalog import LABELS
short=[r[3]for r in LABELS]
detail=[r[5]for r in LABELS]
def write(file,s):
    path=src/('r5_'+file+'.inc')
    text='/* SPDX-License-Identifier: GPL-2.0-only\n * Generated with lab/generate.py. */\n'+s+'\n'
    if not path.exists() or path.read_text()!=text:path.write_text(text)
def floats(arr):return ','.join(float(np.float32(x)).hex()+'f' for x in arr)
def ints(arr):return ','.join(str(int(x))for x in arr)
def gen(stock):
    build.mkdir(exist_ok=True)
    looks=styles.LOOKS
    assert len(looks)==len(short)==len(detail)==61
    rows=[];pack=[];neutral=[];colour=[];data=[];index=[];a=curves.HN_X if stock is None else curves.base31(stock)
    base=curves.BASE_31
    for i,s in enumerate(looks):
        rail=2 if s.is_bw else 1 if s.code in ("K6","E0","V5","V1","R1","R4","A1") else 0
        rows.append('    { "%s", "%s", R5_RAIL+%du, R5_SMALL+%du, R5_TILE+%du },'%(short[i],detail[i],rail,rail,i))
        coeff=s.matrix()+s.chroma()
        k=curves.knots(s,a)
        lut=styles.lut_bytes(s)
        assert s.is_bw==(24<=i<32 or i>=48)
        pack.append('  /* '+s.code+' */ {'+ints(coeff)+'},')
        assert (k[:,0]==0).all() and (k[:,-1]==16383).all()
        if not i or s.is_bw:
            assert np.array_equal(k[0],k[1]) and np.array_equal(k[1],k[2])
            neutral.append(k[0,1:-1])
        else:
            colour.extend(k[:,1:-1])
        data.append(lut)
        index.append(dict(code=s.code,name=s.title,cn=s.zh,short=short[i],desc=detail[i],mono=s.is_bw,badge=s.accent,paper=s.paper,ink=s.ink,phrase=s.chinese,ccm=coeff[:9],chroma=coeff[9:],lut=hashlib.sha256(lut).hexdigest(),curve=hashlib.sha256(k.tobytes()).hexdigest()))
    (build/'expected_luts.bin').write_bytes(b''.join(data))
    (build/'expected_knots.bin').write_bytes(b''.join(curves.knots(s,a).tobytes()for s in looks))
    (build/'styles.json').write_text(json.dumps(index,ensure_ascii=False,indent=2))
    assert looks[0].code=='HN'
    hn=np.frombuffer(data[0],dtype='<u2').reshape(-1,4)[:,:3]
    # Three 1st order differences. Each signed term becomes a nonnegative
    # number with the sign in bit 0, then an Elias gamma code for (n+1).
    d=hn.reshape(16,16,16,3).astype(int)
    for axis in range(3):d=np.diff(d,axis=axis,prepend=0)
    def token(v):
        w=bin(1+(2*int(v) if v>=0 else -2*int(v)-1))[2:]
        return '0'*(len(w)-1)+w
    symbols=''.join(map(token,d.flat))
    print('HN bits',len(symbols),'budget',8*6239)
    assert len(symbols)<=8*6239
    symbols=symbols.ljust(8*6239,'0')
    hn_bytes=bytes(int(symbols[i:i+8],2)for i in range(0,len(symbols),8))
    table='\n'.join('  '+ints(hn_bytes[i:i+20])+','for i in range(0,len(hn_bytes),20))
    def rows_of(items,fmt):
        return '\n'.join('    {'+fmt(row)+'},'for row in items)
    rgb=[s for s in looks[1:] if not s.is_bw]
    params=rows_of([(*s.gain,*map(math.radians,s.turn),s.protect)for s in rgb],floats)
    gray=rows_of([s.bw for s in looks if s.is_bw],floats)
    dyes=rows_of([(*s.dye,*s.light) for s in rgb],ints)
    assert len(neutral)==22 and len(colour)==117
    control=rows_of(neutral+colour,ints)
    write('data','{\n {\n'+'\n },\n {\n'.join(('\n'.join(pack),control,params,gray,dyes))+'\n }\n}')
    write('hn',table)
    assert all(len(s.portrait)==4 and all(-64<=i<=63 for i in s.portrait)for s in rgb)
    # Preserve 3 portrait controls. The last weight now has 1/8 percent
    # precision at the same byte width. Neutral, WB and skin are separate.
    assert all(-64<=s.portrait[3]*8<=191 and int(s.portrait[3]*8)==s.portrait[3]*8 for s in rgb)
    write('portrait',rows_of([[64+n for n in (*s.portrait[:3],8*s.portrait[3])] for s in rgb],ints))
    write('tags',','.join('"'+s.code+'"' for s in looks))
    write('rows','\n'.join(rows))
    write('icons','\n'.join('    { PRO_ICON_DESC_MAGIC, R5_ICON+%du },'%t for t in range(2*32)))
    write('angles','\n'.join('    {'+floats([math.cos(np.deg2rad(v)),math.sin(np.deg2rad(v))])+'},' for v in (0,31,61,122,181,239,304,29)))
    print('V3.1 ready. 61 film descriptors, 249856 reference nodes.',flush=True)
if __name__=='__main__':
    gen(None if len(sys.argv)==1 else Path(sys.argv[1]).read_bytes())

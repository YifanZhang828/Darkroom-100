# SPDX-License-Identifier: GPL-2.0-only
"""Check both film text banks in the actual compiled ARM image."""
from pathlib import Path
import sys,struct
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tests'))
from guest5 import Guest,root,read_card,D,C,record,pack32
sys.path.insert(0,str(root/'lab/looks'))
from catalog import LABELS
def check(tag):
    img=read_card(tag)
    w=list(map(int,(root/'build'/tag/'_build/font_widths.generated.h').read_text().split('{')[1].split('}')[0].split(',')))
    def wid(text):
        return sum(w[ord(c)-32] if ord(c)<127 else 36 for c in text)
    rows=[]
    for slot in 'ab':
        g=Guest(tag,img,slot)
        addr=g.sym['g_r5_labels']
        pointers=list(struct.unpack('<183I',g.r(addr,732)))
        assert len(set(pointers))==183 and all(0x860000<=p<0x880000 for p in pointers)
        for zh in [False,True]:
            g.w(0x8a000c,pack32(0x8b3390 if zh else 0))
            g.w(0x8a001c,pack32(0x8b3954 if zh else 0))
            for i,rec in enumerate(LABELS):
                label=rec[2]
                assert label.isascii() and label.strip()==label and len(label)<64
                contents=[label,rec[4].replace(' ','，'),rec[6]] if zh else [label,rec[5],'Try '+rec[7].lower()]
                # Legacy entries also occur in the two movie lists. V3.1 entries only
                # occur in the two photo lists. Verify matching help fields throughout.
                p,h,u=pointers[3*i:3*i+3]
                arena=g.r(0x860000,0x20000)
                q=pack32(p,h)
                rowsAt=[pos for pos in range(0,len(arena)-40,4) if arena.startswith(q,pos) and arena[pos+32:pos+40]==pack32(h,u)]
                assert len(rowsAt)==(4 if i < 32 else 2),(label,rowsAt)
                heads={struct.unpack_from('<I',arena,a+20)[0] for a in rowsAt}
                assert len(heads)==1
                heading=heads.pop()
                assert 0x860000<=heading<0x880000
                contents.append('Eastman Color Negative II' if rec[0]=='47' else label)
                for j,t in enumerate(contents):
                    src=heading if j==3 else pointers[3*i+j]
                    blob=(t+'\0').encode('utf-16le')
                    g.reset(D,len(blob))
                    n=g.start('gfx_pro_hook_ascii_to_u16',src,D)
                    g.fence(D,len(blob))
                    assert n==len(t) and g.r(D,len(blob))==blob,(slot,zh,i+1,j,t,n,g.r(D,len(blob)))
                    g.reset(C,4)
                    assert g.start('gfx_pro_hook_measure_text',src,C)==1
                    g.fence(C,4)
                    width,height=struct.unpack('<HH',g.r(C,4))
                    g.reset(D,4)
                    g.start('gfx_pro_hook_text_scale',src,100,D,D+2)
                    g.fence(D,4)
                    x,y=struct.unpack('<HH',g.r(D,4))
                    assert 0<width<=400 and height>0 and 60<=x<=100 and y==100
                    assert wid(t)*x<=width*100+100,(t,width,x,y,wid(t))
                    rows.append(dict(slot=slot,language='zh' if zh else 'fallback',film=i+1,role=['name','scene','hint','header'][j],tables=len(rowsAt),text=t,width=width,scale=x))
    assert len(rows)==976
    record(tag,'menu61',rows)
    print('All 976 text conversions, limits and nearby memory checked. Minimum width scale', min(v['scale']for v in rows))
if __name__=='__main__':check(sys.argv[1])

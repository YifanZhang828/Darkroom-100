# SPDX-License-Identifier: GPL-2.0-only
"""2.13 still source-window data and Q-widget dispatch, both card slots.
This tests software input only. The JPEG resizer is not modelled by this test."""
from guest5 import *
def check(g):
    r=0x1c97eb8
    good=(16,12,11648,8736)
    widths=(8960,7296,5664)
    total=applied=0
    for mode,switch,form,job,kind,other,rect in (
       *((m,0,0,0,0,0,good) for m in [0,0x20,0x21,0x22,0x23,0x24,0x25,44,255]),
       (33,1,0,0,0,0,good),(33,0,1,0,0,0,good),(33,0,0,4,0,0,good),
       (33,0,0,1,0,0,good),(33,0,0,0,3,0,good),(33,0,0,0,0,2,good),
       (33,0,0,0,0,0,(0,0,9552,6368)),(33,0,0,0,0,0,(0,0,11648,7768)),
       (33,0,0,0,0,0,(65535,12,11648,8736)),(33,0,0,0,0,0,(16,65,11648,8736))):
        g.b(r,mode);g.b(r+0x70,switch);g.b(r+0x58d,form)
        g.b(C+0x8d8,job);g.b(C+0x947,other)
        before=g.r(C,0x2000)
        for v in [*range(16),16,37,255]:
            g.b(g.opts+41,v)
            g.reset(D,16);g.w(D,pack32(*rect))
            for k in range(13):g.set(k,0x59314+k)
            g.set(5,C);g.set(8,kind);g.set(11,D+0x34);g.set(3,job)
            # The common A/B veneer loads its active address into ip (r12).
            # Both exits reach a BL without consuming ip. All other live
            # registers and the job, LR, SP and neighbouring data must match.
            regs=[g.reg(k) for k in range(12)]+[g.table]
            g.start(0x229faa8,stop=0x229fab0 if job==4 else 0x229f8f0,limit=2400)
            g.fence(D,16)
            assert g.r(C,0x2000)==before
            assert regs==[g.reg(k)for k in range(13)],(mode,switch,form,job,kind,v,[(k,hex(regs[k]),hex(g.reg(k)))for k in range(13)if g.reg(k)!=regs[k]])
            assert g.u.reg_read(UC_ARM_REG_LR)==END
            expect=rect
            if 0x21<=mode<=0x24 and (switch,form,job,kind,other)==(0,0,0,0,0) and rect==good and 12<=v<=14:
                w=widths[v-12];h=w*3//4
                expect=(16+11648-w,12+8736-h,w,h);applied+=1
            result=struct.unpack('<4I',g.r(D,16))
            assert expect==result,(mode,switch,form,job,kind,other,rect,v,result,expect)
            total+=1
    assert applied==12
    widgets=conversions=0
    for addr in [0x403fdc8,0x4040458,0x40404ac,0x4040404,D]:
        for typ in (11,12,13,17,41):
            for key in [0xd6e,0x85ffff,0x860000,0x86a257,0x87ffff,0x880000,0xff000fa6,0]:
                g.w(addr,pack32(0,key,0,typ,0,0,0x400ef))
                orig=g.r(addr,84)
                g.start(0x3bf6170,addr,stop=0x03bf6178,limit=100)
                assert g.r(addr,84)==orig and g.reg(2)==239 and g.reg(0)==addr
                ours=typ==13 and 0x860000<=key<0x880000 and addr in (0x403fdc8,0x4040458,0x40404ac)
                assert g.reg(5)==(0x29 if ours else typ),(addr,typ,key)
                widgets+=1;conversions+=int(ours)
    return dict(geometryCases=total,applied=applied,unchanged=total-applied,qWidgets=widgets,qTyped=conversions)
if __name__=='__main__':
    tag=sys.argv[1];img=read_card(tag)
    out={s:check(Guest(tag,img,s)) for s in 'ab'}
    print(out);record(tag,'frames',out)

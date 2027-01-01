# SPDX-License-Identifier: GPL-2.0-only
from guest5 import *
import numpy as np
sys.path.insert(0,str(root/"main"/"tests"))
from film31 import REAL
def check(tag,img,slot):
    g=Guest(tag,img,slot)
    g.b(0x01c97eb8,0x21)
    print(slot,'resources',hex(g.sym['g_r5_resources']),'boot',hex(g.i(g.sym['g_pro_menu_state'])),flush=True)
    assert g.r(g.mode,1)==b'\0' and g.start('gfx_pro_native_menus_get_film_sim_pro')==0
    expect=(root/'build'/'expected_luts.bin').read_bytes()
    knots=(root/'build'/'expected_knots.bin').read_bytes()
    styles=json.loads((root/'build'/'styles.json').read_text())
    result=[];errs=[]
    # Check independent slot code and literal resources, no stand-in functions.
    for i,f in enumerate(styles):
        g.b(g.mode,38+i)
        assert g.start('gfx_pro_native_menus_get_film_sim_pro')==16+i,(i,'menu mode')
        assert g.start('r5_active',C)==1+i
        g.reset(D,32768)
        for j in range(4,12):g.set(j,0x55010100+j)
        assert g.start('r5_build',i,D)==1
        for j in range(4,12):assert g.reg(j)==0x55010100+j,(j,'AAPCS')
        g.fence(D,32768)
        b=g.r(D,32768)
        e=expect[32768*i:32768*(i+1)]
        if e!=b:
            d=np.frombuffer(e,'<u2').astype(int)-np.frombuffer(b,'<u2')
            errs.append((f['code'],np.count_nonzero(d),int(d.min()),int(d.max()),np.flatnonzero(d)[:4].tolist()))
        g.reset(D+1,20);g.start('r5_ccm',i,D+1);g.fence(D+1,20)
        assert g.r(D+1,20)==b'\x01\xa5'+struct.pack('<9h',*f['ccm'])
        g.reset(D+1,186);g.start('r5_tone',i,D+1);g.fence(D+1,186)
        assert g.r(D+1,186)==knots[i*186:(i+1)*186]
        g.reset(D+1,32);g.start('r5_chroma',i,D+1);g.fence(D+1,32)
        assert g.r(D+1,32)==struct.pack('<4Q',*(x&8191 for x in f['chroma']))
        for marked in (1,2,0x41,0x42,0x80,0x81,0x82):
            g.b(C+0x142,marked)
            assert g.start('r5_active',C)==0
        g.b(C+0x142,0)
        for opt,n in ((4,2),(27,7)):
            for choice in range(1,n+1):
                g.b(g.opts+opt,choice)
                # Fixed still films suppress an earlier custom 3D LUT. Marked
                # input and the original log route remain excluded for all.
                locked=opt==4 and i+1 in REAL
                assert g.start('r5_active',C)==(i+1 if locked else 0),(i,opt,choice)
                assert g.r(g.opts+opt,1)==bytes([choice])
            g.b(g.opts+opt,0)
        assert g.start('r5_active',C)==1+i
        for tc in range(2):
            group = 2 if 24<=i<32 or i>=48 else 1 if i in (3,5) or 40<=i<45 else 0
            ico=0xff000fa6+(3+i if tc else group)
            a=g.start('gfx_pro_hook_icon_desc',ico)
            assert g.r(a,8)==pack32(0x4f434950,ico)
            w=g.start('gfx_pro_hook_icon_width',ico);h=g.start('gfx_pro_hook_icon_height',ico)
            assert (w,h)==[(36,36),(80,48)][tc]
            g.reset(D,w*h*4)
            assert g.start('gfx_pro_raster_icon_abgr',ico,D,w,h,255,255,255,255)==1
            g.fence(D,w*h*4)
            pic=g.r(D,w*h*4)
            assert any(pic)
            result.append({'code':f['code'],'width':w,'icon_sha256':hashlib.sha256(pic).hexdigest(),'lut_sha256':hashlib.sha256(b).hexdigest()})
    assert not errs,errs
    assert len({t['icon_sha256'] for t in result})==64
    assert len({t['lut_sha256'] for t in result})==61
    for i in (61,255,0xffffffff):
        g.reset(D,32768)
        assert not g.start('r5_build',i,D) and not g.start('r5_build',0,0)
        g.fence(D,32768);assert g.r(D,32768)==b'\xa5'*32768
    # Clang 19 inlines all unaligned copies. The unused RTABI helpers
    # are then removed by --gc-sections. In that case test the exact
    # freestanding object in guest scratch space, without changing the image.
    names=('__aeabi_uread4','__aeabi_uwrite4')
    helpers={n:g.sym[n] for n in names if n in g.sym}
    if not helpers:
        with (g.card/'_build'/'unified_r5_unaligned.o').open('rb') as fp:
            obj=ELFFile(fp)
            for i,name in enumerate(names):
                sec=obj.get_section_by_name('.text.'+name)
                sym,=obj.get_section_by_name('.symtab').get_symbol_by_name(name)
                assert sec and sym['st_size']==sec.data_size and sym['st_value']==0
                assert obj.get_section_by_name('.rel.text.'+name) is None
                assert obj.get_section_by_name('.rela.text.'+name) is None
                assert sec.data_size<4096
                helpers[name]=P+0x80000+i*4096
                g.w(helpers[name],sec.data())
        print(slot,'RTABI: standalone object (both helpers unused in the linked slot)')
    assert set(helpers)==set(names)
    # Test both little-endian unaligned helpers at each alignment, including high bit set.
    for off in range(4):
        for v in (0,1,0x7fffffff,0x80000000,0xffffffff,0xaafc9254,0xdeadbeef):
            g.reset(D+off,4)
            assert g.start(helpers['__aeabi_uwrite4'],v,D+off)==v
            assert g.r(D+off,4)==pack32(v)
            assert g.start(helpers['__aeabi_uread4'],D+off)==v
            g.fence(D+off,4)
    print('PASS',slot,'all 61 LUTs, three stages, guards, all 64 icons, 28 unaligned words',flush=True)
    return result
if __name__=='__main__':
    tag=sys.argv[1];img=read_card(tag)
    a=check(tag,img,'a');b=check(tag,img,'b')
    assert a==b
    record(tag,'films',{'slots':2,'unaligned_per_slot':28,'nodes_per_slot':249856,'controls_per_slot':16*61,'look_icon_results':a})

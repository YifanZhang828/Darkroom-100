# SPDX-License-Identifier: GPL-2.0-only
"""Run the shipped, expanded ARM code. ELFs provide symbol addresses only."""
from pathlib import Path
import struct,json,sys,os,hashlib
from elftools.elf.elffile import ELFFile
from unicorn import Uc,UC_ARCH_ARM,UC_MODE_ARM,UC_HOOK_CODE,UC_HOOK_MEM_WRITE,UC_HOOK_MEM_READ
from unicorn.arm_const import *
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'lab'))
from emulate import image
stock_path=Path(os.getenv('GFX_STOCK_RAM',str(root/'build'/'original.ram')))
P=0x6000000; D=P+0x2000; C=P+0x11000
END=0x7f00000;SP=0x7e00000
def symbols(f):
    with open(f,'rb') as fp:
        s=ELFFile(fp).get_section_by_name('.symtab')
        return {z.name:z['st_value'] for z in s.iter_symbols() if z.name}
def s32(data):return struct.unpack('<I',data)[0]
def pack32(*arg):return struct.pack('<%dI'%len(arg),*arg)
def read_card(tag,save=False):
    card=root/'build'/tag
    img=image(stock_path.read_bytes(),card)
    if save:
        p=root/'linux'/'share'/(tag+'.raw')
        p.write_bytes(img)
    return img
class Guest:
    def __init__(self,tag,img,slot='a'):
        self.card=root/'build'/tag;self.img=img
        self.sym=symbols(self.card/'_build'/('gfx100s_pro_slot_'+slot+'.elf'))
        self.u=u=Uc(UC_ARCH_ARM,UC_MODE_ARM)
        u.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_A7)
        u.mem_map(0,0x8000000)
        self.w(0,img)
        assert self.i(0x898ff8)==0x899000
        self.table={'a':0x899000,'b':0x899400}[slot]
        self.w(0x898ff8,pack32(self.table))
        for handler in ('gfx_r5_info_text','gfx_r5_window','gfx_r5_chroma'):
            if handler in self.sym:
                assert pack32(self.sym[handler]) in self.r(self.table,1024),(handler,slot)
        self.mode=self.sym['g_pro_menu_state']+77
        self.opts=self.sym['g_pro_menu_state']+20
        u.reg_write(UC_ARM_REG_CPSR,0x53)
        u.reg_write(UC_ARM_REG_C1_C0_2,0xf00000)
        u.reg_write(UC_ARM_REG_FPEXC,0x40000000)
    def w(self,p,b):self.u.mem_write(p,bytes(b))
    def b(self,p,v):self.w(p,bytes([v]))
    def r(self,p,n):return bytes(self.u.mem_read(p,n))
    def i(self,p):return s32(self.r(p,4))
    def set(self,r,a):self.u.reg_write(UC_ARM_REG_R0+r,a&0xffffffff)
    def pc(self):return self.u.reg_read(UC_ARM_REG_PC)
    def reg(self,r):return self.u.reg_read(UC_ARM_REG_R0+r)
    def start(self,p,*arg,stop=END,limit=6000000,sp=SP,lr=END):
        a=self.sym[p] if isinstance(p,str) else p
        u=self.u
        u.reg_write(UC_ARM_REG_SP,sp);u.reg_write(UC_ARM_REG_LR,lr)
        for j,v in enumerate(arg[:4]):self.set(j,v)
        if len(arg)>4:self.w(sp,pack32(*arg[4:]))
        try:u.emu_start(a,stop,count=limit)
        except Exception as e:raise RuntimeError(f'{p} PC={self.pc():#x}, LR={u.reg_read(UC_ARM_REG_LR):#x}, SP={u.reg_read(UC_ARM_REG_SP):#x}') from e
        assert self.pc()==stop,(p,hex(self.pc()))
        assert u.reg_read(UC_ARM_REG_SP)==sp,(p,'unbalanced stack')
        return self.reg(0)
    def stub(self,address,result=0):
        self.w(address,pack32(0xe3a00000|result,0xe12fff1e))
        self.u.ctl_remove_cache(address,address+8)
    def reset(self,p,n,v=0xa5):self.w(p-32,bytes([v])*(n+64))
    def fence(self,p,n,v=0xa5):
        assert self.r(p-32,32)==self.r(p+n,32)==bytes([v])*32,(hex(p),'guard touched')
def record(tag,name,report):
    file=root/'experiments'/(tag+'-'+name+'.json')
    file.write_text(json.dumps(report,indent=2,ensure_ascii=False))
    print('PASS',file.name,flush=True)

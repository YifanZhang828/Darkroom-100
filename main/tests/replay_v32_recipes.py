# SPDX-License-Identifier: GPL-2.0-only
"""V3.22 card recipes. Run the packaged UI and use the stock list cursor.
Exercise missing and malformed recipes, early and late reads, cancellation,
successful retry and return to OFF from every built-in recipe in both languages.
The mounted file system is in memory. No SD device is opened.
"""
import argparse, ctypes as C, json, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests import replay_menu_cancel as menu
from tests.replay_card_load import NO_FILE, BAD_FILE
from tests.replay_v32_navigation import ROW, IQ, GROUP, entries
from packer.zh_menu import ZH

def run(c,slot):
    # Status values (e.g. NO_FILE) are different from the cursor. When
    # the previous choice was OFF, ask the camera's real list for the
    # selected row instead of treating its file status as the cursor.
    from tests.card_files import mount, MODE, NEXT_MODE, SCREEN, CLIPS
    from tests.replay_v32_navigation import Keys
    g=c.g
    k=Keys(c)
    files=mount(g)
    group,section=GROUP+5,9
    k.root()
    g.u8(MODE,5);g.u8(NEXT_MODE,0);g.put(SCREEN,bytes(2));g.u32(CLIPS,0)
    k.walk(ROW+5)
    parent=k.current()
    assert parent==IQ
    leaf=entries(g,parent)[ROW+5][0]
    recipe='A:\\RECIPES\\RECIPE.TXT'
    accepted=b'WARMTH=10\r\n'
    count=0
    def value():
        return g.r8(g.sym['g_pro_menu_state']+20+5)
    def highlight():
        assert c.cursor()==(section,ROW+5) and k.current()==IQ,(slot,'focus after recipe',c.cursor())
    def label(n,want,zh):
        ptr=entries(g,leaf)[n][1][2]
        assert g.get(ptr,64).split(b'\0')[0]==want.encode()
        word=ZH[want] if zh else want
        assert g.call(g.sym['gfx_pro_hook_ascii_to_u16'],ptr,0x6002000)==len(word)
        assert g.get(0x6002000,2*(1+len(word)))==(word+'\0').encode('utf-16-le')
    def opening(expect):
        highlight()
        k.select(leaf)
        assert c.cursor()==(group,expect),('open',expect,c.cursor())
    def move(target):
        for _ in range(4):
            if c.cursor()==(group,target):return
            k.step()
        assert c.cursor()==(group,target),('motion',target,c.cursor())
    def leave(expect,commit=True):
        k.leave(parent,commit)
        highlight()
        assert value()==expect,('choice',commit,expect,value())
    for zh in (True,False):
        g.u32(0x8A000C,0x8B3390*zh)
        g.u32(0x8A001C,0x8B3954*zh)
        for n,tag in ((3,'LOAD FROM CARD'),(NO_FILE,'NO FILE'),(BAD_FILE,'BAD FILE')):label(n,tag,zh)
        for start in (0,1,2):
            for bad,why in ((None,NO_FILE),(b'WARMTH = not_a_value\r\n',BAD_FILE)):
                for early in (False,True):
                    print('case',slot,zh,start,hex(why),early,flush=True)
                    opening(0);move(start);leave(start)
                    if bad is None:files.pop(recipe,None)
                    else:files[recipe]=bad
                    opening(start);move(3)
                    if early:files.load()
                    leave(start)
                    if not early:files.load()
                    actual=c.mark(group)
                    assert actual==why and value()==start,(slot,start,zh,early,hex(actual),hex(why))
                    opening(start)
                    k.step(-1 if start else 1)
                    assert c.cursor()==(group,start-1 if start else 1)
                    leave(start,False)
                    files[recipe]=accepted
                    opening(start);move(3);files.load()
                    k.leave(parent,True)
                    assert c.mark(group)==3 and value()==3
                    highlight()
                    opening(3);move(0);leave(0)
                    assert not files.due()
                    count+=1
        print('PASS',slot,'zh' if zh else 'en',count,'cumulative failed-read / cancel / retry cycles',flush=True)
    assert count==24

def main():
    p=argparse.ArgumentParser()
    p.add_argument('card',type=Path)
    p.add_argument('--stock-ram',type=Path,required=True)
    p.add_argument('--lib',required=True)
    a=p.parse_args()
    if not __debug__:raise SystemExit('Enable assertions')
    ram=a.stock_ram.read_bytes()
    man=json.loads((a.card/'manifest.json').read_text())
    assert man['profile']=='photos'
    from tests.replay_v32_navigation import camera
    with tempfile.TemporaryDirectory() as tmp:
        lib,regions=menu.library(a.lib,tmp),menu.tables(ram,a.card)
        lib.uc_close.argtypes=[C.c_void_p]
        for slot in 'ab':
            with camera(lib,ram,a.card,slot,regions) as c:run(c,slot)
    print('PASS 48 bilingual recipe error recoveries')
if __name__=='__main__':main()

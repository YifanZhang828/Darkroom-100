# SPDX-License-Identifier: GPL-2.0-only
"""V3.30 regressions. Replay input against the actual packed A & B menu code.

Examples from main/
 python3 tests/replay_v32_navigation.py ../build/card --stock-ram RAM --lib LIB [--baseline ../build/v32]

The camera adapter supplies the display, key messages, scheduler and an
in-memory settings area. It executes the packaged ARM selector, list, gate,
store and cancellation paths. Setup subpages are seeded at their table.
This is not a test of physical keys, LCD drawing or SD hardware.
"""
import argparse
from contextlib import contextmanager
import ctypes as C
from hashlib import sha256
import json
from pathlib import Path
import random
import struct
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests import replay_menu_cancel as mc, replay_own_rows as ui
from tests.isp_guest import library, STACK, STOP
from packer.zh_menu import ZH

UP, IQ, SCREEN, BUTTONS = 0x3A, mc.IQ, 0x017DFA9C, 0x017DCDCC
ENTRY, ROW, GROUP, SECTION, PIXELS = 0x360, 0x300, mc.FIRST, 0x830, 0x435
REFRESH, LEAVE, DIAL, ROLL = 0x01195BA0, 0x0215BC60, 33, 29
VIRTUAL = {97: 2, 98: 9, 99: 16}
LEGACY_ROWS = [[31,33], [25,26,50,48,24,28,29], [2,55,4,5,8], [41,40,45,44,43,42], [38,35,37,39]]
DATE_ROWS = (56,57,58)
ROWS = [LEGACY_ROWS[0], [25,26,50,48,24,28,*DATE_ROWS,29], *LEGACY_ROWS[2:]]
BUTTON_ROWS = (DIAL,53,47)
BUTTON_NAMES = {53:"Q BUTTON", 47:"F2 SHORTCUT"}
STATE_SIZE = 88
VALUE_BYTES = STATE_SIZE - 20
BY_ROLL = 0x40 + 0x3f

# Independent Cartesian product. Format order is part of the stored roll ABI.
DATE_CHOICES = {
    56: [(sep.join(parts[i] for i in order), sep.join(long[i] for i in order))
         for parts,long in ((('Y4','M','D'),('YYYY','MM','DD')), (('Y2','M','D'),('YY','MM','DD')))
         for order in ((0,1,2),(2,1,0),(1,2,0)) for sep in ('.','/','-',' ','')],
    57: [('YMDT Z','DATE TIME ZONE'),('DATE','DATE ONLY'),('DATE T','DATE AND TIME'),
         ('MD T','MONTH DAY AND TIME'),('MD','MONTH AND DAY'),('TIME','TIME ONLY'),
         ('MD T Z','MONTH DAY TIME ZONE'),('TIME Z','TIME AND ZONE'),
         ('DATE Z','DATE AND ZONE'),('MD Z','MONTH DAY AND ZONE')],
    58: [('AUTO','DST BY CITY'),('OFF','STANDARD TIME'),('ON','SUMMER TIME')],
}
Q_CHOICES = [('LCD OFF','Q: DISPLAYS OFF'),('NATIVE','Q: NATIVE ACTION')]

USER=0x017DC984
ANCHORS=(0x64,0x24,0x66,0x143,0x14F)
PHOTO_ROWS={ROW+x for ids in (*ROWS,BUTTON_ROWS) for x in ids}
OUTPUT_LABELS={
    31: ('USE IMAGE SIZE','50MP M / SINGLE 4:3','25MP / SINGLE 4:3 SLOW','50MP HQ / 4:3 SLOW'),
    33: (0xAAE,'CROP BY RATIO','PRIMES / MIN 25MP','PRIMES / MIN 36MP','PRIMES / MIN 50MP','PRIMES / MIN 12MP')
}
LABELS = [
    ("FULL FRAME OUTPUT", "CROP / VIRTUAL LENS"),
    ("ROLL FILM", "ROLL FORMAT", "FILM DEVELOPMENT", "B&W FILTER", "GRAIN MODEL", "ROLL DATE BACK", "DATE FORMAT", "DATE IMPRINT", "DAYLIGHT SAVING", "ROLL MENU"),
    ("JPEG QUALITY", "COLOUR PIPELINE", "CUSTOM 3D LUT", "CUSTOM RECIPES", "CLARITY SPEED"),
    ("SURROUND VIEW", "LEVEL / STATUS", "SHAKE METER", "KEYSTONE GUIDE", "DIRECTORS PIP", "CINEMA SCOPES"),
    ("DISPLAY PROFILE", "DARK MENU", "LCD REFRESH (Hz)", "SUB MONITOR DISP."),
]
SIZE_TABLES = (0x01550330, 0x01550350, 0x015119C8, 0x0152DAD8)
ORDER = [v for base in range(21) for v in ([base, 97+base//7] if base % 7 == 2 else [base])]
CROP = ("L 21:9 11648x4992", "M 21:9 8256x3528", "S 21:9 4000x1712")
STAGED_ROLL = 2 | 1<<6 | 3<<16 | 36<<24


def entries(g, address):
    data, props = g.w32(address+20), g.w32(address+24)
    result = {}
    for i in range(160):
        value, child = struct.unpack('<2I', g.get(data+8*i, 8))
        if value == 0x7ffffffe:
            assert child == 0 and result, hex(address)
            return result
        assert value not in result, ('duplicate', hex(address), hex(value))
        result[value] = child, struct.unpack('<12I', g.get(props+48*i, 48))
    raise AssertionError(('unterminated list', hex(address)))


@contextmanager
def camera(lib, ram, card=None, slot='a', regions=()):
    c = ui.Camera(lib, ram, card, slot, regions)
    g = c.g
    try:
        g.put(mc.STUB, struct.pack('<2I', 0xEE0D0F30, 0xE12FFF1E))
        g.call(mc.STUB, 1)  # UI task
        g.u8(mc.OPEN, 1)
        c.first = c.memory()
        yield c
    finally:
        g.ok(lib.uc_close(g.uc))


class Keys:
    def __init__(self, c):
        self.c, self.g = c, c.g

    def root(self, table=IQ):
        c, g = self.c, self.g
        c.move(1, 93, 0, 0)
        if table != IQ:
            g.u8(mc.OPEN, 1)
            g.u8(0x01CBFC98, 5)
            g.put(0x01CC6424, struct.pack('<H', 0x45E))
            g.u8(0x02D6A89C, 3)
            states = bytes(g.call(mc.ROW,9,v) for v in entries(g,table))
            count = len(states)
            visible = count - states.count(3)
            raw = states.index(0)
            pos = raw - states[:raw].count(3)
            g.u32(mc.LIST, table)
            g.u32(mc.LIST+4,g.w32(table+28))
            g.put(mc.LIST+8, struct.pack('<6I',raw,pos,visible,max(0,pos-7),count,visible)+states)
            g.put(mc.LIST+0xB78, bytes(48))
        assert g.w32(mc.LIST) == table

    def send(self, op, key, event):
        self.g.u32(mc.EVENT, event)
        return self.c.menu(op, self.c.page(), key)

    def step(self, direction=1):
        return self.send(4 if direction > 0 else 5, 1, mc.DOWN if direction > 0 else UP)

    def walk(self, target):
        """Visit the target using stock menu cursor commands only. At a native
        page boundary UP/DOWN changes tabs rather than wrapping in place."""
        parent=self.current()
        rows=list(entries(self.g,parent))
        i=rows.index(self.c.cursor()[1])
        end=rows.index(target)
        direction=1 if i<end else -1
        for distance in range(len(rows)+1):
            if i==end:
                assert self.c.cursor()==(9,target)
                return distance
            step=self.step(direction)
            assert self.current()==parent, ('left tab early',hex(parent),hex(target),self.c.cursor())
            current=self.c.cursor()
            # Stock may emit its own highlighted-row event. A browse must
            # never submit any value to an add-on setting.
            assert not step or (step==[current] and current[0]==9 and current[1]<ROW), (target,current,step)
            next_index=rows.index(current[1])
            assert 0 < direction*(next_index-i) <= direction*(end-i), (target,i,next_index)
            i=next_index
        raise AssertionError(('unreachable row',hex(parent),hex(target),self.c.cursor()))

    def visible(self, table, expected, *, check_states=False):
        """Cross-check the live controller against the shipped list and its display window."""
        g = self.g
        assert self.current() == table
        group = g.w32(table+4) & 0xffff
        rows = entries(g,table)
        raw, pos, count, start, total = struct.unpack('<5I',g.get(mc.LIST+8,20))
        states = tuple(g.get(mc.LIST+32,len(rows)))
        active = [i for i,s in enumerate(states) if s != 3]
        assert total == len(rows) and len(active) == count > 0
        assert raw < total and states[raw] == 0, ('disabled or missing selection',group,raw,states)
        assert start <= pos < min(count,start+8) and active[pos] == raw, (group, raw, pos, count, start)
        assert self.c.cursor() == (group,list(rows)[raw]) == expected, (self.c.cursor(), expected)
        if check_states:
            assert all(p == g.call(mc.ROW,group,v) for p,v in zip(states,rows)), (group,states)
        return [list(rows)[i] for i in active]

    def select(self, table, right=False):
        # A V3.2 test sent the lower-level open command directly from a popup.
        # Make that impossible. The simulated key starts on an enabled native
        # settings row and must use its own non-empty, terminal value list.
        parent, g = self.current(), self.g
        group, value = self.c.cursor()
        if value in PHOTO_ROWS or value == ENTRY+5:
            assert parent in (IQ, SCREEN, BUTTONS, USER) and group == 9
            self.visible(parent,(group,value))
            assert not g.call(mc.ROW,group,value)
            assert entries(g,parent)[value][0] == table
            assert g.w32(table+16) == parent and g.w32(table) == g.w32(parent)
            assert g.w32(table+8) == 8 and g.w32(table+20) != g.w32(parent+20)
            child_group = SECTION+5 if value == ENTRY+5 else GROUP+value-ROW
            assert g.w32(table+4)&65535 == child_group
            opts = entries(g,table)
            assert all(not grandchild and p[2] for grandchild,p in opts.values())
        result = self.send(0x16, 0x23 if right else 0x25, mc.RIGHT if right else mc.OK)
        assert self.current() == table, ('open',hex(table),self.c.cursor(),hex(self.current()))
        if value in PHOTO_ROWS or value == ENTRY+5:
            shown = self.visible(table, (child_group,self.c.cursor()[1]))
            assert any(not g.call(mc.ROW,child_group,r) for r in shown)
            assert all(g.w32(table+24) and opts[r][1][2] for r in shown)
        return result

    def leave(self, table, keep=False):
        self.send(0x17, 0x25 if keep else 0x22, mc.OK if keep else mc.BACK)
        self.g.call(mc.ROW, 9, 0x24)
        assert self.current() == table, ('leave',hex(table),self.c.cursor(),hex(self.current()))

    def current(self):
        return self.g.w32(mc.LIST)

    def wide(self):
        return self.g.r8(self.g.sym['g_pro_menu_state']+20+30)

    def apply(self):
        self.g.u8(mc.OPEN, 0)
        self.g.call(self.g.sym['gfx_r64_crop_event'], 0)
        self.g.call(REFRESH, 0)
        return self.g.call(self.g.sym['gfx_r64_wide_used'])


def structure(c, legacy=False):
    """Inspect both possible routes before simulating an OK. Count the V3.2 hazard
    structurally. This fixture cannot reproduce a physical display or its event dispatcher.
    """
    g=c.g
    direct=nested=0
    for i,ids in enumerate(LEGACY_ROWS if legacy else ROWS):
        page=IQ if i<3 else SCREEN
        root=entries(g,page)
        anchor=list(root).index(ANCHORS[i])+1
        assert ROW+30 not in root
        if legacy:
            parent=root[ENTRY+i][0]
            assert parent==g.sym['g_r31_categories']+i*32
            assert g.w32(parent+16)==page and g.w32(parent)&65535==g.w32(page)&65535
            choices=entries(g,parent)
            assert list(choices)==[ROW+x for x in ids]
            assert not set(root).intersection(choices)
        else:
            parent=page
            choices=root
            assert not set(range(ENTRY,ENTRY+5)).intersection(root)
            assert list(root)[anchor:anchor+len(ids)]==[ROW+x for x in ids]
        for ident in ids:
            leaf=choices[ROW+ident][0]
            assert g.w32(leaf+16)==parent and g.w32(leaf)&65535==g.w32(page)&65535
            assert g.w32(leaf+4)&65535==GROUP+ident
            assert all(not q for q,_ in entries(g,leaf).values())
            if g.w32(parent+4)&65535==9: direct+=1
            else: nested+=1
    front=entries(g,BUTTONS)[ROW+DIAL][0]
    assert g.w32(front+16)==BUTTONS and all(not q for q,_ in entries(g,front).values())
    direct+=1
    if not legacy:
        btn=entries(g,BUTTONS)
        anchor=list(btn).index(0x1F6)+1
        assert list(btn)[anchor:anchor+2]==[ROW+53,ROW+47]
        for ident in BUTTON_NAMES:
            leaf=btn[ROW+ident][0]
            assert g.w32(leaf+16)==BUTTONS and g.w32(leaf+4)&65535==GROUP+ident
            assert all(not q for q,_ in entries(g,leaf).values())
            direct+=1
    assert (direct,nested)==((1,24) if legacy else (30,0))
    return ('V3.2 baseline' if legacy else 'V3.30')+f': {direct} direct paths including dial alias, {nested} nested value popups'


def before(c):
    return structure(c,legacy=True)


def labels(c):
    k, g = Keys(c), c.g
    n = 0
    def check(ptr, expected):
        nonlocal n
        assert 0x00860000 <= ptr < 0x00880000, (hex(ptr), expected)
        assert g.get(ptr, 80).split(b'\0')[0].decode('ascii') == expected
        for zh in (False, True, False):
            g.u32(0x8A000C, 0x8B3390 if zh else 0)
            g.u32(0x8A001C, 0x8B3954 if zh else 0)
            want = ZH.get(expected, expected) if zh else expected
            out = 0x06002000
            blob = (want+'\0').encode('utf-16-le')
            g.put(out-4, b'\x55'*(8+len(blob)))
            cnt = g.call(g.sym['gfx_pro_hook_ascii_to_u16'],ptr,out)
            assert cnt == len(want) and g.get(out-4,len(blob)+8) == b'\x55'*4+blob+b'\x55'*4, (expected,want,cnt)
            assert '.txt' not in want.casefold()
            n += 1
    for i, ids in enumerate(ROWS):
        parent = IQ if i<3 else SCREEN
        top=entries(g,parent)
        for id_,label in zip(ids,LABELS[i],strict=True):
            leaf,props=top[ROW+id_]
            assert g.w32(leaf+16)==parent and g.w32(leaf+4)&65535==GROUP+id_
            check(props[1 if parent==IQ else 2],label)
            choices=entries(g,leaf)
            for _,(child,p) in choices.items():
                assert not child and p[2]
                for ptr in p:
                    if 0x860000<=ptr<0x880000:
                        assert b'.TXT' not in g.get(ptr,100).split(b'\0')[0].upper()
            if id_ in DATE_CHOICES:
                assert list(choices) == list(range(len(DATE_CHOICES[id_])))
                for value,(short,long) in enumerate(DATE_CHOICES[id_]):
                    check(choices[value][1][1],short)
                    check(choices[value][1][2],long)
            if id_==5:
                for r,name in enumerate(('WARM SOFT','COOL CRISP','LOAD FROM CARD'),1):
                    check(choices[r][1][2],name)
                assert ZH['LOAD FROM CARD']=='从存储卡载入'
                assert [r for r in choices if not g.call(mc.ROW,GROUP+5,r)]==[0,1,2,3]
            if id_ in OUTPUT_LABELS:
                for r,name in enumerate(OUTPUT_LABELS[id_]):
                    if isinstance(name,int): assert choices[r][1][2] == name
                    else: check(choices[r][1][2],name)
    assert g.call(mc.ROW,9,ROW+30)==3
    check(entries(g,BUTTONS)[ROW+DIAL][1][2],LABELS[0][1])
    for ident,label in BUTTON_NAMES.items():
        leaf,props=entries(g,BUTTONS)[ROW+ident]
        check(props[2],label)
        choices=entries(g,leaf)
        assert list(choices)==list(range(2 if ident==53 else 6))
        if ident==53:
            for value,(short,long) in enumerate(Q_CHOICES):
                check(choices[value][1][1],short)
                check(choices[value][1][2],long)
    return f'27 settings, dial alias, F2, Q and 43 date choices, {n} conversions with bounds; no .txt UI strings'


def navigation(c):
    k, g, rng=Keys(c),c.g,random.Random(0x3210)
    visits=moves=0
    for i,ids in enumerate(ROWS):
        c.again()
        parent=IQ if i<3 else SCREEN
        k.root(parent)
        top=entries(g,parent)
        native=c.store()
        state=g.sym['g_pro_menu_state']
        saved=g.get(state,STATE_SIZE)
        moves+=k.walk(ROW+ids[0])
        pos=0
        for direction in [1]*(len(ids)-1)+[-1]*(len(ids)-1)+[rng.choice((-1,1)) for _ in range(23)]:
            if pos+direction not in range(len(ids)): direction=-direction
            pos+=direction
            row=ROW+ids[pos]
            assert not k.step(direction)
            k.visible(parent,(9,row))
            # No stale message sent to the old category may edit the next setting.
            neighbor=ROW+ids[(pos+1)%len(ids)]
            assert g.call(mc.ROW,SECTION+i,neighbor)==3
            assert not g.call(mc.GATE,1,SECTION+i,neighbor)
            c.choose(SECTION+i,neighbor)
            c.mark(GROUP+neighbor-ROW)
            assert c.cursor()==(9,row)
            moves+=1
        assert c.store()==native and g.get(state,STATE_SIZE)==saved,('browsing changed state',i)
        for keep in (False,True):
            for ident in (ids if not keep else reversed(ids)):
                row=ROW+ident
                moves+=k.walk(row)
                leaf=top[row][0]
                k.select(leaf)
                for sibling in ids:
                    if sibling!=ident: c.mark(GROUP+sibling)
                k.visible(leaf,(GROUP+ident,c.cursor()[1]),check_states=True)
                k.leave(parent,keep)
                k.visible(parent,(9,row))
                assert not g.w32(g.sym['g_r64_roll'])
                visits+=1
    return f'{visits} OK/BACK returns, {moves} navigation steps, scroll windows and disabled category messages'


def output(c):
    """Both reported entries with every value in both languages. Use no direct
    jump to the submenu, and commit the output and dial choices independently.
    """
    k,g=Keys(c),c.g
    n=commits=0
    for zh in (False,True):
        for ident in (31,DIAL):
            for target in range(len(OUTPUT_LABELS[ident])):
                c.again()
                g.u32(0x8A000C,0x8B3390*zh)
                g.u32(0x8A001C,0x8B3954*zh)
                k.root()
                assert c.cursor()==(9,0x64)
                for row in ((31,) if ident==31 else (31,DIAL)):
                    assert not k.step()
                    k.visible(IQ,(9,ROW+row))
                leaf=entries(g,IQ)[ROW+ident][0]
                initial=c.mark(GROUP+ident)
                other=31 if ident==DIAL else DIAL
                byte=g.sym['g_pro_menu_state']+20
                old=g.get(byte,VALUE_BYTES)
                for keep in (False,True):
                    k.select(leaf,right=bool(zh)^keep)
                    active=k.visible(leaf,(GROUP+ident,initial),check_states=True)
                    assert active==list(range(len(OUTPUT_LABELS[ident]))), (ident,active)
                    direction=-1 if zh else 1
                    for _ in range(len(active)):
                        if c.cursor()[1]==target: break
                        k.step(direction)
                    k.visible(leaf,(GROUP+ident,target))
                    k.leave(IQ,keep)
                    k.visible(IQ,(9,ROW+ident))
                    value=target if keep else initial
                    expected=bytearray(old)
                    expected[ident]=value
                    assert g.get(byte,VALUE_BYTES)==expected and g.r8(byte+other)==old[other], (ident,target,keep)
                    assert c.mark(GROUP+ident)==value
                    k.select(leaf)
                    k.visible(leaf,(GROUP+ident,value),check_states=True)
                    k.leave(IQ)
                    k.visible(IQ,(9,ROW+ident))
                    n+=1
                    commits+=keep and initial!=target
    assert n==40 and commits==16
    return f'{n} edits and reopens, {commits} changed values, 4 output and 6 dial choices, both languages'


def arrows(c):
    k,g=Keys(c),c.g
    def enter(table):
        k.select(table,right=True)
    def leave(table):
        k.send(0x17,0x24,mc.LEFT)
        g.call(mc.ROW,9,0x24)
        assert k.current()==table
    count=0
    for ix,ids in enumerate(ROWS):
        c.again()
        parent=IQ if ix<3 else SCREEN
        k.root(parent)
        leaves=entries(g,parent)
        for ident in reversed(ids):
            k.walk(ROW+ident)
            pair=(9,ROW+ident)
            for _ in range(2):
                enter(leaves[ROW+ident][0])
                assert c.cursor()[0]==GROUP+ident
                leave(parent)
                k.visible(parent,pair)
                assert not g.w32(g.sym['g_r64_roll'])
            count+=1
    # A user can also reach the recipe list without MENU/OK. No
    # setting from an aborted session may bleed into the next one.
    c.again()
    k.root()
    sect, group = k.current(), GROUP+5
    k.walk(ROW+5)
    table = entries(g,sect)[ROW+5][0]
    value = 0
    for key, direction in [(mc.LEFT,1),(mc.BACK,1),(mc.RIGHT,1),(mc.BACK,-1),(mc.OK,-1),(mc.LEFT,-1)]*3:
        enter(table)
        assert c.cursor() == (group,value)
        k.step(direction)
        assert c.cursor() == (group,value+direction)
        if key in (mc.OK,mc.BACK):
            k.leave(sect, key==mc.OK)
        elif key == mc.LEFT:
            leave(sect)
        else:
            k.send(0x17,0x23,mc.RIGHT)
            g.call(mc.ROW,9,0x24)
            assert k.current()==sect
        if key != mc.BACK: value+=direction
        assert c.cursor()==(9, ROW+5) and c.mark(group)==value, (key,value,c.cursor(),c.mark(group))
    return f'{count} RIGHT/LEFT and reverse-order paths, 18 mixed recipe exits and immediate re-entries'


def recipes(c):
    k, g = Keys(c), c.g
    k.root()
    sect, group = k.current(), GROUP+5
    table = entries(g,sect)[ROW+5][0]
    k.walk(ROW+5)
    assert c.cursor() == (9, ROW+5)
    value = 0
    for keep, direction in [(True,1),(False,1),(True,1),(False,-1),(True,-1),(True,-1)]*3:
        k.select(table)
        assert c.cursor() == (group,value), ('reopen', c.cursor(), value)
        k.step(direction)
        assert c.cursor() == (group,value+direction)
        k.leave(sect,keep)
        if keep: value += direction
        assert c.mark(group) == value and c.cursor() == (9, ROW+5)
        k.step(-1)
        k.step()
        k.visible(IQ,(9,ROW+5))
    return '18 consecutive warm/cool/off OK and BACK cycles retaining CUSTOM RECIPES'


def interleaved(c):
    """Open all 27 image and display settings four times in one session. Alternate languages and
    delayed events without reinitializing the settings data or camera.
    """
    k,g,rng=Keys(c),c.g,random.Random(0x3280)
    targets=[(i,ident) for i,ids in enumerate(ROWS) for ident in ids]
    seen=set()
    calls=turns=committed=group_value=0
    saved=c.store()
    base=g.sym['g_pro_menu_state']+20
    def lang(zh):
        g.u32(0x8a000c,0x8b3390 if zh else 0)
        g.u32(0x8a001c,0x8b3954 if zh else 0)
    for cycle in range(4):
        rng.shuffle(targets)
        for i,ident in targets:
            flags=g.get(base,VALUE_BYTES)
            lang((calls+cycle)&1)
            root=IQ if i<3 else SCREEN
            if k.current()!=root or not calls: k.root(root)
            turns+=k.walk(ROW+ident)
            leaf,props=entries(g,root)[ROW+ident]
            k.select(leaf,right=bool((calls^cycle)&1))
            assert c.cursor()[0]==GROUP+ident
            if ident==5:
                assert c.cursor()[1]==group_value
                change=1 if cycle!=3 else -1
                k.step(change)
                assert c.cursor()==(GROUP+5,group_value+change)
            zh=1-((calls+cycle)&1)
            lang(zh)
            label=LABELS[i][ROWS[i].index(ident)]
            display=ZH.get(label,label) if zh else label
            out=0x06002000
            assert g.call(g.sym['gfx_pro_hook_ascii_to_u16'],props[1 if root==IQ else 2],out)==len(display)
            assert g.get(out,2*len(display)+2)==(display+'\0').encode('utf-16-le')
            cursor=c.cursor()
            for j,ids in enumerate(ROWS):
                neighbor=ids[calls%len(ids)]
                c.choose(SECTION+j,ROW+neighbor)
                c.mark(GROUP+neighbor)
            assert c.cursor()==cursor
            keep=cycle%2==0 if ident==5 else False
            k.leave(root,keep)
            if keep:
                group_value+=change
                committed+=1
            k.visible(root,(9,ROW+ident))
            assert c.mark(GROUP+5)==group_value
            assert not g.w32(g.sym['g_r64_roll'])
            expected=bytearray(flags)
            expected[5]=group_value
            assert g.get(base,VALUE_BYTES)==bytes(expected),(i,ident,'changed settings')
            assert c.store()==saved,(i,ident,'changed stock settings')
            seen.add((i,ident,cycle))
            calls+=1
    assert len(seen)==calls==108 and committed==2 and group_value==2
    return f'{calls} interleaved returns, {turns} steps, language changes and ignored retired events, warm/cool retained'


def edit_each(c, direction):
    """Use actual menu key handlers for an edit, BACK, re-open and OK.
    ROLL MENU is a command. Aborting a preview must neither load nor end a roll.
    """
    from tests.card_files import mount, MODE, NEXT_MODE, SCREEN as LCD, CLIPS
    g=c.g
    files=mount(g)
    c.first=c.memory()  # Include mounted storage and its event receiver in each reset.
    files['A:\\LUTS\\USER.CUB']=mc.cube(16,(2,1,0))
    files['A:\\RECIPES\\RECIPE.TXT']=b'WARMTH=10\n'
    def stored(data, ident):
        # COLOUR PIPELINE uses pro_film_sim_mode. CLARITY SPEED still
        # reads legacy data as OFF. Only 3 selects AHEAD.
        if ident in DATE_ROWS:return data[64+DATE_ROWS.index(ident)]
        if ident == 55:return {0x24:1,0x25:2}.get(data[57],0)
        if ident == 8:return int(data[8]==3)
        # STARLIGHT is row 0x11 of DARK MENU. Its setting is the next byte.
        if ident == 35 and data[36]:return 0x11
        return data[ident]
    total=kept=0
    for ix,ids in enumerate((*ROWS,BUTTON_NAMES)):
        for ident in ids:
            c.again()
            k=Keys(c)
            k.root(IQ if ix<3 else BUTTONS if ix==len(ROWS) else SCREEN)
            g.u8(MODE,5);g.u8(NEXT_MODE,0);g.put(LCD,bytes(2));g.u32(CLIPS,0)
            parent=k.current()
            k.walk(ROW+ident)
            leaf=entries(g,parent)[ROW+ident][0]
            gnum=GROUP+ident
            k.select(leaf)
            current=c.cursor()
            assert current[0]==gnum
            initial=current[1]
            old=g.get(g.sym['g_pro_menu_state']+20,VALUE_BYTES)
            assert stored(old,ident)==initial, ('opening',ix,ident,initial,stored(old,ident))
            available=[r for r in entries(g,leaf) if g.call(mc.ROW,gnum,r)==0]
            assert initial in available and len(available)>1,(ix,ident,available,initial)
            target=available[(available.index(initial)+direction)%len(available)]
            for keep in (False,True):
                if keep and ident==ROLL:break
                changed=k.step(direction)
                nxt=c.cursor()[1]
                assert c.cursor()[0]==gnum and nxt==target and nxt!=initial, ('step',ix,ident,c.cursor(),initial,target,changed)
                assert changed==[(gnum,nxt)], ('request',ix,ident,nxt,changed)
                if files.wakes:files.load()
                k.leave(parent,keep)
                assert c.cursor()==(9,ROW+ident), ('parent',ix,ident,keep,c.cursor())
                wanted=nxt if keep else initial
                actual=g.get(g.sym['g_pro_menu_state']+20,VALUE_BYTES)
                assert stored(actual,ident)==wanted,(ix,ident,'saved',keep,initial,nxt,stored(actual,ident))
                get=g.sym['gfx_pro_native_menus_get_val']
                if ident==35:
                    assert g.call(get,36)==int(wanted==0x11)
                    assert g.call(get,35)==int(wanted==1)
                else:
                    assert g.call(get,ident)==wanted,(ix,ident,'in use',wanted)
                assert c.mark(gnum)==wanted, (ix,ident,'displayed',c.mark(gnum),wanted)
                if not keep:assert actual==old, ('BACK',ix,ident)
                if ident in DATE_ROWS or ident in BUTTON_NAMES:
                    expected=bytearray(old)
                    expected[64+DATE_ROWS.index(ident) if ident in DATE_ROWS else ident]=wanted
                    assert actual==expected,('overlapping saved settings',ident,keep)
                assert not g.w32(g.sym['g_r64_roll']), (ix,ident,'accidental roll')
                k.select(leaf)
                assert c.cursor()==(gnum,wanted),(ix,ident,'re-open',keep,c.cursor(),wanted)
                total+=1
                kept+=int(keep)
            k.leave(parent)
            assert c.cursor()==(9,ROW+ident)
            k.visible(parent,(9,ROW+ident))
            assert not files.due()
            print('  edit',ix,ident,initial,nxt,flush=True)
    assert total==57 and kept==28
    return f"direction {direction:+d} / 29 BACK reopens, 28 confirmed changes, roll action safely cancelled"


def about(c):
    user = 0x017DC984
    k, g = Keys(c), c.g
    k.root(user)
    top = entries(g,user)
    assert list(top)[-1] == ENTRY+5
    k.walk(ENTRY+5)
    info, title = top[ENTRY+5]
    assert g.w32(info+16) == user and g.w32(info+4)&65535 == SECTION+5
    before = (c.store(),g.get(g.sym['g_pro_menu_state'],STATE_SIZE))
    lines = entries(g,info)
    assert list(lines) == list(range(4))
    assert [g.call(mc.ROW,SECTION+5,v) for v in range(5)] == [1,1,1,0,3]
    ptrs = [title[2]] + [p[2] for _,p in lines.values()]
    for zh in (0,1):
        g.u32(0x8A000C,0x8B3390*zh)
        g.u32(0x8A001C,0x8B3954*zh)
        expected = (['ABOUT FIRMWARE V3.30','FREE & OPEN SOURCE','AUTHOR Y.Zhang','GPL-2.0-only','BACK'],
                    ['关于固件 V3.30','免费开源固件','作者 Y.Zhang','GPL-2.0-only','返回'])[zh]
        for ptr, text in zip(ptrs,expected,strict=True):
            assert g.call(g.sym['gfx_pro_hook_ascii_to_u16'],ptr,0x6002000) == len(text)
            assert g.get(0x6002000,2*len(text)+2) == (text+'\0').encode('utf-16-le')
        for keep in (0,1):
            assert not k.select(info) and c.cursor() == (SECTION+5,3)
            for row in range(4):
                assert not g.call(mc.GATE,1,SECTION+5,row)
                c.choose(SECTION+5,row)
            k.leave(user,keep)
            assert c.cursor() == (9,ENTRY+5)
            assert (c.store(),g.get(g.sym['g_pro_menu_state'],STATE_SIZE)) == before
    return 'bilingual About / Y.Zhang / licence, no writes, OK and BACK return to USER SETTING'


def display_states(c):
    """All values returned to the parent must exist, even for dimmed rows."""
    k,g=Keys(c),c.g
    seen=gray=0
    panels=((IQ,[*ROWS[0],*ROWS[2],*ROWS[1]]),(SCREEN,[*ROWS[3],*ROWS[4]]),(BUTTONS,BUTTON_ROWS))
    tables={(page,i):entries(g,entries(g,page)[ROW+i][0]) for page,ids in panels for i in ids}
    for mode in ('default','roll-off','roll-ahead','roll-legacy','50M','25HQ','50HQ','wide'):
        c.again()
        if mode.startswith('roll-'):
            saved_speed={'roll-off':0,'roll-ahead':3,'roll-legacy':1}[mode]
            c.value(8,saved_speed)
            assert c.mark(GROUP+8)==int(mode=='roll-ahead'), ('preload speed',mode)
            g.u32(g.sym['g_r64_roll'],STAGED_ROLL)
        if mode in ('50M','25HQ','50HQ'):
            c.value(31,('50M','25HQ','50HQ').index(mode)+1)
        if mode=='wide':
            g.u8(mc.OPEN,0)
            c.choose(PIXELS,97)
            assert k.apply()
        for page,ids in panels:
            k.root(page)
            for i in ids:
                group=GROUP+i
                status=g.call(mc.ROW,9,ROW+i)
                assert status in (0,1),(mode,page,i,status)
                marked=c.mark(group)
                choices=tables[page,i]
                assert marked in choices,('unresolvable value',mode,hex(page),i,marked,list(choices))
                assert choices[marked][1][2]
                seen+=1
                if status:
                    gray+=1
                else:
                    assert g.call(mc.ROW,group,marked)!=3,(mode,i,marked)
                if mode.startswith('roll-') and i in (4,5,31,33,41,55):
                    assert status==1 and marked==BY_ROLL and 122 not in choices, (mode,i,marked)
                if mode.startswith('roll-') and i==8:
                    # V3.30 makes the active roll use OFF for all three saved
                    # modes. The hidden preference must return on release.
                    assert status==1 and marked==0, ('locked speed',mode,status,marked)
                    assert not g.call(g.sym['gfx_pro_native_menus_get_val'],8)
                    old=g.get(g.sym['g_pro_menu_state'],STATE_SIZE)
                    for value in (0,1,122,BY_ROLL):
                        c.choose(group,value)
                        assert c.mark(group)==marked
                        assert g.get(g.sym['g_pro_menu_state'],STATE_SIZE)==old, ('locked speed write',mode,value)
        if mode.startswith('roll-'):
            assert g.w32(g.sym['g_r64_roll'])==STAGED_ROLL
            assert g.get(g.sym['g_pro_menu_state']+20+8,1)==bytes([saved_speed])
            g.u32(g.sym['g_r64_roll'],0)
            assert c.mark(GROUP+8)==int(mode=='roll-ahead'),('restored speed',mode)
    assert seen==240 and gray>=54
    return f'{seen} verified parent selections including {gray} disabled, current and legacy clarity states, no invalid status rows'


def locks(c):
    k,g=Keys(c),c.g
    # Stage an active roll, then open the native menu with all locks already
    # in effect. The physical roll lifecycle has its own SD transaction test.
    g.u32(g.sym['g_r64_roll'],STAGED_ROLL)
    k.root()
    assert [g.call(mc.ROW,9,ENTRY+j) for j in range(5)]==[3]*5
    assert [g.call(mc.ROW,9,ROW+x) for i in (0,2,1) for x in ROWS[i]]==[1]*16+[0]
    for ident in DATE_ROWS:
        state=g.sym['g_pro_menu_state']
        old=g.get(state,STATE_SIZE)
        for value in (0,len(DATE_CHOICES[ident])-1,len(DATE_CHOICES[ident]),122,BY_ROLL):
            assert not g.call(mc.GATE,1,GROUP+ident,value),('locked gate',ident,value)
            c.choose(GROUP+ident,value)
            assert g.get(state,STATE_SIZE)==old, ('locked date write',ident,value)
    assert g.call(mc.ROW,9,0x64) and g.call(mc.ROW,9,ROW+DIAL)
    assert all(g.call(mc.ROW,PIXELS,v)==3 for v in VIRTUAL)
    before=c.store(),k.wide(),g.w32(g.sym['g_r64_roll'])
    for v in ORDER: c.choose(PIXELS,v)
    assert before==(c.store(),k.wide(),g.w32(g.sym['g_r64_roll']))
    k.walk(ROW+ROLL)
    k.select(entries(g,IQ)[ROW+ROLL][0])
    assert c.cursor()[0]==GROUP+ROLL
    k.leave(IQ)
    k.visible(IQ,(9,ROW+ROLL))
    assert g.w32(g.sym['g_r64_roll'])==STAGED_ROLL
    c.again()
    c.value(31,2)
    k.root()
    assert g.call(mc.ROW,9,ROW+DIAL)==1 and all(g.call(mc.ROW,PIXELS,v)==3 for v in VIRTUAL)
    k.walk(ROW+31)
    k.select(entries(g,IQ)[ROW+31][0])
    k.visible(k.current(),(GROUP+31,2))
    k.leave(IQ)
    k.visible(IQ,(9,ROW+31))
    c.value(31,0)
    front=entries(g,BUTTONS)[ROW+DIAL][0]
    twin=entries(g,IQ)[ROW+DIAL][0]
    assert front!=twin and entries(g,front)==entries(g,twin)
    for parent,table in ((BUTTONS,front),(IQ,twin),(BUTTONS,front)):
        k.root(parent)
        k.walk(ROW+DIAL)
        v=c.mark(GROUP+DIAL)
        k.select(table)
        k.visible(table,(GROUP+DIAL,v))
        k.step()
        k.leave(parent,keep=(parent==BUTTONS))
        k.visible(parent,(9,ROW+DIAL))
        assert c.mark(GROUP+DIAL)==v+(parent==BUTTONS)
    c.again()
    k.root()
    k.walk(ROW+5)
    old=g.w32(0x898FF8)
    g.u32(0x898FF8,0x899400 if old==0x899000 else 0x899000)
    k.select(entries(g,IQ)[ROW+5][0])
    k.step()
    k.leave(IQ,keep=True)
    k.visible(IQ,(9,ROW+5))
    g.u32(0x898FF8,old)
    assert c.mark(GROUP+5)==1
    return '16 roll locks, roll control available, output lock, both dial paths and settings across slots'


def size_tables(c):
    g, k = c.g, Keys(c)
    icons = ((0xFF000F96,150,42),(0xFF000F89,72,36),(0xFF000F8D,80,48))
    for table in SIZE_TABLES:
        rows = entries(g,table)
        assert list(rows) == ORDER and len(rows) == 24
        assert not any(child for child,_ in rows.values())
        for v, base in VIRTUAL.items():
            j = v-97
            props = list(rows[base][1])
            if table in SIZE_TABLES[:2]:
                props[1] = icons[0][0]+j
                props[2] = rows[v][1][2]
                assert g.get(props[2],40).split(b'\0')[0].decode('ascii')==CROP[j]
            elif table == SIZE_TABLES[2]:
                props[2] = props[4] = icons[1][0]+j
            else: props[4] = icons[2][0]+j
            assert tuple(props) == rows[v][1]
    assert g.w32(SIZE_TABLES[0]+20) == g.w32(SIZE_TABLES[1]+20)
    dest = 0x6004000
    for base, width, height in icons:
        for color in (0,255):
            seen = set()
            for j in range(3):
                icon = base+j
                w,h,desc = [g.call(g.sym['gfx_pro_hook_icon_'+t],icon) for t in ('width','height','desc')]
                assert (w,h) == (width,height) and g.w32(desc+4)==icon
                size = w*h*4
                g.put(dest-32,b'\xa5'*(size+64))
                g.put(STACK,struct.pack('<4I',color,color,color,255))
                assert g.call(g.sym['gfx_pro_raster_icon_abgr'],icon,dest,w,h) == 1
                assert g.get(dest-32,32) == g.get(dest+size,32) == b'\xa5'*32
                alpha = g.get(dest,size)[::4]
                assert min(alpha) == 0 and max(alpha) == 255
                assert not any(alpha[:w]+alpha[-w:]+alpha[::w]+alpha[w-1::w])
                seen.add(alpha)
            assert len(seen)==3
    return '4 size lists, 24 entries each, 9 distinct L/M/S badges at native dimensions in both themes, guard bytes intact'


def stock_rows(c, stock):
    """A pristine camera must receive exactly the same native size values."""
    k, g = Keys(c), c.g
    for t in SIZE_TABLES:
        rows, orig = entries(g,t), entries(stock.g,t)
        assert list(orig) == list(range(21))
        assert {x:rows[x] for x in orig} == orig
    for group,val in [(9,0x64)] + [(PIXELS,v) for v in range(25)]:
        assert g.call(mc.ROW,group,val) == stock.g.call(mc.ROW,group,val),('native query',group,val)
    assert g.call(mc.ROW,9,0x64)==0, 'IMAGE SIZE disappeared from IQ'
    for v,base in VIRTUAL.items():
        assert g.call(mc.ROW,PIXELS,v) == stock.g.call(mc.ROW,PIXELS,base) == 0
        for mode in (1,2,3):
            assert g.call(mc.GATE,mode,PIXELS,v) == stock.g.call(mc.GATE,mode,PIXELS,base)
    k.g.u8(mc.OPEN,0)
    stock.g.u8(mc.OPEN,0)
    transitions = 0
    for v in ORDER+ORDER[::-1]:
        native = VIRTUAL.get(v,v)
        c.choose(PIXELS,v)
        stock.choose(PIXELS,native)
        applied = k.apply()
        stock.g.call(REFRESH,0)
        assert c.mark(PIXELS)==v and stock.mark(PIXELS)==native, (v,c.mark(PIXELS),stock.mark(PIXELS))
        assert (applied,k.wide()) == (int(v in VIRTUAL),)*2
        assert (c.used(0x6b),c.used(0x70)) == (stock.used(0x6b),stock.used(0x70))
        ui.same(c,stock,('native size',v,native))
        transitions+=1
    for v in (96,100,101,126,127):
        assert g.call(mc.ROW,PIXELS,v)==3 and g.call(mc.GATE,1,PIXELS,v)==0
        c.choose(PIXELS,v)
        assert not k.wide()
        ui.same(c,stock,('unassigned id',v))
    return f'21 stock entries x4 byte-identical, parent enabled, {transitions} transitions vs unmodified body, no virtual size ID stored'

def routes(c,stock):
    def compare_q(native,change,keep):
        """Compare the entire Q store to an unmodified camera. Native Q
        changes one internal byte on OK even without a value change."""
        stock.again()
        b=stock.g
        b.u8(mc.OPEN,0)
        stock.choose(PIXELS,native)
        b.call(REFRESH,0)
        b.u8(mc.OPEN,1)
        ui.slot_of(stock,0x64)
        stock.menu(1,4,0x25)
        stock.menu(4,4,1)
        b.u32(mc.EVENT,mc.OK)
        stock.menu(0x16,4,0x25)
        assert stock.cursor()==(PIXELS,native)
        if change:
            b.u32(mc.EVENT,mc.DOWN)
            stock.menu(4,4,1)
            assert stock.cursor()==(PIXELS,native+1)
        b.u32(mc.EVENT,mc.OK if keep else mc.BACK)
        stock.menu(0x17,4,0x25 if keep else 0x22)
        b.call(mc.ROW,9,0x24)
        b.u8(mc.OPEN,0)
        b.call(REFRESH,0)
        ui.same(c,stock,('Q size',native,change,keep))
    k, g = Keys(c), c.g
    def pick(route):
        g.u8(mc.OPEN,1)
        if route in ('IQ','My'):
            c.move(1,93 if route=='IQ' else 89,0,0)
            if route=='IQ': assert k.current()==IQ
            else: assert k.current()==0x0151F210
            assert c.go(0x64)
            parent=k.current()
            k.select(SIZE_TABLES[route=='My'])
        elif route=='Fn':
            g.u32(mc.EVENT,mc.FN)
            c.menu(1,15,0x25)
            assert k.current()==SIZE_TABLES[2]
            g.run(LEAVE, STOP, (1,15,0,PIXELS),40_000_000)
            g.u32(mc.EVENT,0xA034)
            c.choose(*c.cursor())  # the Fn list stores its starting row
            parent=None
        else:
            ui.slot_of(c,0x64)
            c.menu(1,4,0x25)
            c.menu(4,4,1)
            assert c.cursor()==(9,0x64)
            parent=k.current()
            k.send(0x16,0x25,mc.OK)
            assert list(entries(g,k.current()))==ORDER
        return parent
    n = 0
    for route in ('IQ','My','Fn','Q'):
        for wide, native in VIRTUAL.items():
            for start,direction,end in ((native,1,wide),(wide,-1,native),(wide,1,native+1)):
                for keep in (False,True):
                    c.again()
                    g.u8(mc.OPEN,0)
                    c.choose(PIXELS,start)
                    assert k.apply() == int(start==wide)
                    assert c.mark(PIXELS) == start
                    parent=pick(route)
                    assert c.cursor()==(PIXELS,start), (route,start,c.cursor())
                    prev=c.store()
                    assert k.step(direction) == [(PIXELS,end)]
                    assert c.cursor()==(PIXELS,end) and c.mark(PIXELS)==end
                    if route=='Fn':
                        g.u32(mc.EVENT, mc.OK if keep else mc.BACK)
                        g.run(LEAVE,STOP,(2,15,0x25 if keep else 0x22,PIXELS),40_000_000)
                    else:
                        k.leave(parent,keep)
                        assert c.cursor()==(9,0x64), (route,start,c.cursor())
                    goal=end if keep else start
                    applied=k.apply()
                    assert c.mark(PIXELS)==goal,(route,keep,start,end,c.mark(PIXELS))
                    assert applied == k.wide() == int(goal==wide)
                    assert c.used(0x6b)==native//7 and c.used(0x70)==(3 if goal==native+1 else 2)
                    if route=='Q':
                        compare_q(native,end==native+1,keep)
                    elif not keep or end!=native+1:
                        assert c.store()==prev, (route,keep,start,end,ui.ids(c.store(),prev,c))
                    else: assert c.store()!=prev
                    n+=1
        print('  verified',route,'18 size transitions',flush=True)
    # A single rotation on a tile does not open a popup.
    c.again()
    g.u8(mc.OPEN,0)
    c.choose(PIXELS,2)
    k.apply()
    g.u8(mc.OPEN,1)
    ui.slot_of(c,0x64)
    c.menu(1,4,0x25)
    c.menu(4,4,1)
    assert c.cursor()==(9,0x64)
    pos=ORDER.index(2)
    initial = c.store()
    for op in [8]*24+[9]*24:
        pos=(pos+(1 if op==8 else -1))%24
        assert c.menu(op,4,1)==[(PIXELS,ORDER[pos])]
        assert c.mark(PIXELS)==ORDER[pos] and c.cursor()==(9,0x64)
    assert c.store()==initial and k.apply()==0
    return f'{n} IQ, My Menu, Fn and Q OK/BACK cases; 48 direct Q clicks and wraparound'


def banks(c):
    k,g = Keys(c),c.g
    checks=0
    for auto in (0,1):
        c.again()
        g.u8(mc.OPEN,0)
        g.u8(0x01CC4315,auto)
        g.u8(0x01CC4316,auto)
        mask=0
        goals={}
        for position in range(4,11):
            g.u8(mc.DIAL,position)
            assert g.call(0x01196DAC)==(position-5)%7
            g.call(ui.WRITE,0x508,1,0)
            c.choose(0x43a,1)
            c.choose(PIXELS,2)
            assert not k.apply() and k.wide()==mask
            row=97+(position-4)%3
            c.choose(PIXELS,row)
            mask|=1<<(position-4)
            assert k.apply()==1 and k.wide()==mask, (auto,position,k.wide(),mask)
            assert c.mark(PIXELS)==row
            goals[position]=row
            checks+=1
        for position in range(10,3,-1):
            g.u8(mc.DIAL,position)
            # Change the dial without a menu event: no cross-bank crop.
            g.call(REFRESH,0)
            assert c.mark(PIXELS)==goals[position] and g.call(g.sym['gfx_r64_wide_used'])==1, (auto,position,c.mark(PIXELS))
            assert c.used(0x70)==2
            if position%2:
                # Try to cancel with several bits set; restore the whole mask.
                g.u8(mc.OPEN,1)
                k.root()
                assert c.go(0x64)
                k.select(SIZE_TABLES[0])
                k.step(-1)
                k.leave(IQ,False)
                assert k.apply() and k.wide()==mask and c.mark(PIXELS)==goals[position]
                c.choose(PIXELS,VIRTUAL[goals[position]])
                goals[position]=VIRTUAL[goals[position]]
                mask &= ~(1<<(position-4))
                assert not k.apply() and k.wide()==mask
            checks+=1
        for position in (8,4,6,7,10,9,5):
            g.u8(mc.DIAL,position)
            g.call(REFRESH,0)
            assert c.mark(PIXELS)==goals[position] and g.call(g.sym['gfx_r64_wide_used'])==int(goals[position] in VIRTUAL)
            assert k.wide()==mask
            checks+=1
    # A non-16:9 preset brought back under a saved bit stays as it is.
    g.u8(mc.DIAL,4)
    g.call(REFRESH,0)
    assert c.mark(PIXELS)==97
    for shape in range(7):
        g.call(ui.WRITE,0x439,shape,0)
        g.call(REFRESH,0)
        assert c.used(0x70)==shape and c.mark(PIXELS)==(97 if shape==2 else shape)
        assert bool(g.call(g.sym['gfx_r64_wide_used'])) == (shape==2)
    return f'{checks} dial checks in normal/C1..C6, both auto-update settings; seven restored native aspect ratios'


def availability(c):
    g,k=c.g,Keys(c)
    g.u8(mc.OPEN,0)
    c.choose(PIXELS,97)
    assert k.apply()==1
    for quality in list(range(7))+[1]:
        c.choose(0x43a,quality)
        applied=k.apply()
        expected=quality!=6
        assert bool(applied)==expected and bool(c.used(0x71)==1)==(not expected)
        assert all((g.call(mc.ROW,PIXELS,v)==0)==expected for v in VIRTUAL)
        if expected: assert c.mark(PIXELS)==97
        else:
            assert c.mark(PIXELS) not in VIRTUAL
            before=c.store()
            c.choose(PIXELS,98)
            assert c.store()==before and k.wide()==1
    for mode in (0,1):
        g.call(ui.WRITE,0x508,mode,0)
        assert k.apply()==mode
        assert (c.mark(PIXELS)==97)==bool(mode)
    for output in (1,2,3,0):
        c.value(31,output)
        assert k.apply()==int(not output)
        assert bool(g.call(mc.ROW,9,0x64))==bool(output)
        for v in VIRTUAL:
            assert bool(g.call(mc.ROW,PIXELS,v))==bool(output)
    for at,val in ((0x52c,1),(0x58d,1),(0,0x2c),(0,0x20)):
        prev=c.used(at)
        g.u8(ui.INPUT+at,val)
        pre=c.store()
        for v in VIRTUAL:
            assert g.call(mc.ROW,PIXELS,v)==3 and g.call(mc.GATE,1,PIXELS,v)==0
            c.choose(PIXELS,v)
        assert c.store()==pre and k.wide()==1
        g.u8(ui.INPUT+at,prev)
    return 'JPEG, RAW+JPEG, RAW, 35 mm, video, output priority, disabled stores and recovery'


def english(c):
    g=c.g
    g.u32(0x8A000C,0)
    g.u32(0x8A001C,0)
    g.on(g.sym['gfx_pro_msg_refresh'],lambda *_:0)  # only final hardware drawing
    messages=[]
    out=0x6002000
    for index in range(1,32):
        now=index*500
        g.u32(0x5C104,now)
        g.put(out-8,b'\xcc'*48)
        assert g.call(g.sym['gfx_r64_say'],index)
        assert g.call(g.sym['gfx_r64_note'],out,now)==(now+300)|1
        assert g.get(out-8,8)==g.get(out+32,8)==b'\xcc'*8
        raw=g.get(out,32)
        assert b'\0' in raw
        line=raw.split(b'\0')[0].decode('ascii')
        assert 0<len(line)<=31 and line.isprintable() and '.TXT' not in line
        assert not g.call(g.sym['gfx_r64_note'],out,now+300)
        messages.append(line)
    assert len(set(messages))==31
    assert messages[14]=='ROLL COMPLETE - PRESS PLAY' and 'CONFIRM EXIT' in messages[27]
    return '31 English photo alerts, including result queue, crop, save failures, countdown and exit'

def main():
    if not __debug__: raise SystemExit('Enable assertions')
    tests = {fn.__name__:fn for fn in (structure, labels, output, navigation, arrows, recipes, interleaved, edit_each, about, display_states, locks, size_tables, stock_rows, routes, banks, availability, english)}
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('card', type=Path)
    ap.add_argument('--baseline',type=Path)
    ap.add_argument('--stock-ram',type=Path,required=True)
    ap.add_argument('--lib',required=True)
    ap.add_argument('--slot',choices=('a','b','ab'),default='ab')
    ap.add_argument('--part',default=','.join(tests))
    a=ap.parse_args()
    ram=a.stock_ram.read_bytes()
    man=json.loads((a.card/'manifest.json').read_text())
    assert man['profile']=='photos' and 'r64' in man['features']
    regions=mc.tables(ram,a.card)
    print('Card sha256:',sha256((a.card/'ffboot.bin').read_bytes()).hexdigest(),flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        lib=library(a.lib,tmp)
        lib.uc_close.argtypes=[C.c_void_p]
        for slot in a.slot:
            if a.baseline:
                with camera(lib,ram,a.baseline,slot,mc.shipped_tables(a.baseline)) as old:
                    print('PASS',slot,before(old),flush=True)
            with camera(lib,ram,a.card,slot,regions) as c:
                for part in a.part.split(','):
                    if part=='edit_each':
                        for direction in (1,-1):
                            # SD callbacks and the reset snapshot belong to this test only.
                            with camera(lib,ram,a.card,slot,regions) as test_cam:
                                result=edit_each(test_cam,direction)
                            print('PASS',slot,part,result,flush=True)
                        continue
                    if part in ('stock_rows','routes'):
                        with camera(lib,ram) as stock: result=tests[part](c.again(),stock)
                    else:
                        result=tests[part](c.again())
                    print('PASS',slot,part,result,flush=True)
    print('PASS V3.30 navigation',flush=True)


if __name__ == '__main__': main()

# SPDX-License-Identifier: GPL-2.0-only
"""Offline V3.22 menu topology, value compatibility and negative fixture tests.
Uses only the build metadata and menu payloads. No files are modified.
"""
import argparse
import json
from pathlib import Path
import struct
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from packer import menu_builder as mb
from tests.replay_v32_navigation import ROWS, ROW, ENTRY, IQ, SCREEN, BUTTONS, USER, DIAL, GROUP
from tests.replay_v32_navigation import LEGACY_ROWS, DATE_CHOICES, Q_CHOICES, BUTTON_NAMES, BY_ROLL
from tests import replay_menu_cancel as mc

PAGES = {IQ:'iq',SCREEN:'screen_setup',BUTTONS:'button_dial',USER:'user_setup'}
BASE=mb.MENU_ARENA_BASE
HDR=struct.Struct('<4H6I')
ALL_IDS={x for ids in ROWS for x in ids} | set(BUTTON_NAMES)
assert GROUP==mb.PRO_DGRP_BASE


class Fixture:
    def __init__(self,card,ram):
        self.ram=ram
        self.arena=dict(mc.shipped_tables(card))[BASE]
        info=json.loads((card/'manifest.json').read_text())
        self.headers={}
        for page in PAGES:
            head=bytearray(ram[page:page+32])
            for patch in info['words']:
                offset=int(patch['address'],16)-page
                if 0<=offset<32:
                    assert struct.unpack_from('<I',head,offset)[0]==int(patch['old'],16)
                    struct.pack_into('<I',head,offset,int(patch['new'],16))
            self.headers[page]=head

    def header(self,va):
        if va in PAGES:return HDR.unpack(self.headers[va])
        assert BASE<=va<=BASE+len(self.arena)-32
        return HDR.unpack_from(self.arena,va-BASE)

    def rows(self,table):
        h=self.header(table)
        rows={}
        for i in range(128):
            a,b=h[7]+8*i,h[8]+48*i
            val,child=struct.unpack_from('<II',self.arena,a-BASE)
            if val==mb.FUJI_MENU_SENTINEL_VAL:
                assert rows and not child
                return rows
            assert val not in rows
            rows[val]=(child,a,b)
        raise AssertionError('unterminated rows')

    def plain(self,word):
        if word<0x10000:return word
        start=word-BASE
        assert 0<=start<len(self.arena)
        end=self.arena.index(0,start,start+110)
        return self.arena[start:end].decode('ascii')

    def values(self,table):
        result=[]
        for value,(child,_,prop) in self.rows(table).items():
            assert not child
            short,long=struct.unpack_from('<II',self.arena,prop+4-BASE)
            assert long
            result.append((value,self.plain(short),self.plain(long)))
        return result

    def validate(self,page,mutant=None):
        n=len(self.rows(page))
        mb.check_photo_page(self.arena if mutant is None else mutant,self.headers[page],
                            page,n,n+1,self.ram,ALL_IDS,set(),PAGES[page])


def compare(cur,old):
    count=total=visible=0
    moved=set()
    for j,ids in enumerate(LEGACY_ROWS):
        page=IQ if j<3 else SCREEN
        submenu=old.rows(page)[ENTRY+j][0]
        assert old.header(submenu)[6]==page and old.header(submenu)[2]!=9
        assert list(old.rows(submenu))==[ROW+n for n in ids]
        for n in ids:
            before=old.rows(submenu)[ROW+n][0]
            after=cur.rows(page)[ROW+n][0]
            assert old.header(before)[6]==submenu and cur.header(after)[6]==page
            assert old.header(before)[2]==cur.header(after)[2]==GROUP+n
            expected=old.values(before)
            # Row 58 now holds DST. Only the private "ROLL ON" reason moves,
            # from 0x40 + 58 to 0x40 + 63. Ordinary user values stay unchanged.
            if any(id_ == 0x7a for id_,_,_ in expected):
                assert [row for row in expected if row[0] == 0x7a] == [(0x7a,'ROLL ON','FINISH THE ROLL')]
                moved.add(n)
            expected=[(BY_ROLL if id_==0x7a else id_,s,long) for id_,s,long in expected]
            assert cur.values(after)==expected, (j,n,'stable order, IDs and captions',cur.values(after),expected)
            count+=1
            total+=len(expected)
            visible+=sum(q<0x7a for q,_,_ in expected)
    assert (count,visible)==(24,175)
    assert moved=={4,5,31,33,41,55}, moved
    assert cur.values(cur.rows(BUTTONS)[ROW+47][0]) == old.values(old.rows(BUTTONS)[ROW+47][0])
    print('PASS',count,'legacy settings,',visible,'ordinary choices and all captions,',total,'entries including',
          len(moved),'relocated ROLL ON codes, F2 retains all six former Fn1 choices')


def added(cur):
    # Check both labels and the stored index of every new date and Q option.
    for ident,values in [*DATE_CHOICES.items(), (53,Q_CHOICES)]:
        parent=BUTTONS if ident==53 else IQ
        leaf=cur.rows(parent)[ROW+ident][0]
        assert cur.header(leaf)[6]==parent and cur.header(leaf)[2]==GROUP+ident
        expected=[(i,s,long) for i,(s,long) in enumerate(values)]
        assert cur.values(leaf)==expected,(ident,cur.values(leaf),expected)
    btn=cur.rows(BUTTONS)
    anchor=list(btn).index(0x1F6)+1
    assert list(btn)[anchor:anchor+2]==[ROW+53,ROW+47]
    for ident,label in BUTTON_NAMES.items():
        leaf,_,prop=btn[ROW+ident]
        assert cur.plain(struct.unpack_from('<I',cur.arena,prop+8-BASE)[0])==label
        assert cur.header(leaf)[6]==BUTTONS and cur.header(leaf)[2]==GROUP+ident
    assert len(cur.values(btn[ROW+47][0]))==6
    print('PASS date format, imprint, daylight saving and Q, 45 value IDs and both labels, F2 and Q placement')


def negatives(cur):
    checks=0
    def reject(page,target,v,reason):
        nonlocal checks
        assert BASE<=target<=BASE+len(cur.arena)-4
        copy=bytearray(cur.arena)
        struct.pack_into('<I',copy,target-BASE,v)
        try: cur.validate(page,copy)
        except ValueError as exc:
            assert reason in str(exc), (reason,str(exc))
            checks+=1
            return
        raise AssertionError(('accepted intentionally incorrect menu',PAGES[page],hex(target),reason))
    for page in PAGES: cur.validate(page)
    assert len({cur.rows(page)[ROW+DIAL][0] for page in (IQ,BUTTONS)})==2
    assert cur.values(cur.rows(IQ)[ROW+DIAL][0])==cur.values(cur.rows(BUTTONS)[ROW+DIAL][0])
    routes=[(IQ if k<3 else SCREEN,ROW+i) for k,ids in enumerate(ROWS) for i in ids]
    routes.extend([(BUTTONS,ROW+DIAL),(USER,ENTRY+5)])
    routes.extend((BUTTONS,ROW+id_) for id_ in BUTTON_NAMES)
    for page,row in routes:
        leaf,entry,prop=cur.rows(page)[row]
        first=next(iter(cur.rows(leaf).values()))
        check_field=4 if page==IQ else 8
        reject(page,entry+4,0,'missing or unaligned')
        reject(page,prop+check_field,0,'empty label')
        reject(page,leaf+16,leaf,'wrong display mode')
        reject(page,leaf+4,0x830,'wrong display mode')
        reject(page,leaf+8,0,'wrong display mode')
        reject(page,first[1],mb.FUJI_MENU_SENTINEL_VAL,'bad terminator')
        reject(page,first[1]+4,leaf,'nested or blank choice')
        reject(page,first[2]+8,0,'nested or blank choice')
        reject(page,first[1]+8,next(iter(cur.rows(leaf))),'duplicate row')
        reject(page,leaf+20,cur.header(leaf)[7]+1,'unaligned row data')
    root=cur.rows(IQ)
    reject(IQ,root[ROW+31][1],ENTRY,'obsolete menu entry')
    reject(IQ,root[ROW+31][1],ROW+30,'obsolete menu entry')
    reject(IQ,root[ROW+31][1],ROW+33,'duplicate row')
    reject(IQ,root[0x64][1]+4,0,'stock row changed')
    reject(IQ,root[ROW+31][1],0x7f0,'misplaced photo setting')
    reject(IQ,cur.header(IQ)[7]+8*len(root)+4,1,'bad terminator')
    reject(IQ,cur.header(IQ)[8]+48*len(root),0,'bad terminator')
    reject(BUTTONS,cur.rows(BUTTONS)[ROW+DIAL][1]+4,root[ROW+DIAL][0],'wrong display mode')
    reject(USER,cur.rows(USER)[ENTRY+5][1],0x7ff,'About page missing')
    info=cur.rows(USER)[ENTRY+5][0]
    reject(USER,cur.rows(info)[0][2]+8,struct.unpack_from('<I',cur.arena,cur.rows(info)[1][2]+8-BASE)[0],'identity mismatch')
    for page in PAGES:cur.validate(page)
    assert checks==320  # original 270 plus 10 on each date, Q and F2 row
    print('PASS four intact parent pages, both dial links, date rows, Q, F2 and About, rejected',checks,'damaged copies for expected reasons')


def main():
    if not __debug__:raise SystemExit('Enable assertions')
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('card',type=Path)
    ap.add_argument('--stock-ram',type=Path,required=True)
    ap.add_argument('--baseline',type=Path)
    args=ap.parse_args()
    ram=args.stock_ram.read_bytes()
    cur=Fixture(args.card,ram)
    negatives(cur)
    added(cur)
    if args.baseline: compare(cur,Fixture(args.baseline,ram))


if __name__=='__main__':main()

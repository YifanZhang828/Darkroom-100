#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compile-time accounting of the still-photo menu and a small synthetic IQ list.
Only Clang syntax and data declarations. Never compiles or runs the camera.
"""
import ast
import json
import os
import re
from pathlib import Path
import struct
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch
from roll_test import SRC
MAIN=SRC.parents[1]
sys.path.insert(0,str(MAIN))
from tests import replay_card_news as news, replay_colour_pipeline as colour
from packer import zh_menu

def declarations():
    cc=[os.environ.get('CLANG','clang'),'-target','arm-none-eabi','-mcpu=cortex-a9','-std=gnu11',
        '-ffreestanding','-DPRO_R64','-DPRO_HDR_JPEG','-DPRO_SAVED_SERIES',
        '-Ipayload/src','-Ipayload/include','-fsyntax-only']
    for unit in ('r31_half.c','r31_develop.c','r64_roll.c','r64_crop.c','r64_wide.c','r64_name.c','r64_marks.c','pro_native_menus.c','pro_ui_font_icons.c','r5_locale.c'):
        subprocess.run([*cc,SRC/unit],cwd=MAIN,check=True)
    print('PASS syntax on the 32-bit target for ten photo translation units')
    # Query constant expressions with the same ABI used to check the static asserts.
    menu=(SRC/'pro_native_menus.c').read_text()
    source=menu[menu.index('_Static_assert(sizeof(g_parent_entries)'):menu.index('<= PRO_MENU_ARENA_CAP')]
    symbols=re.findall(r'sizeof\((\w+)\)',source)
    assert len(symbols)==14
    area='+'.join('((sizeof('+s+')+7)/8*8)' for s in symbols)
    src='#include "pro_native_menus.c"\n'
    for name,expr in [('AREA',area),('BUDGET','PRO_MENU_ARENA_CAP'),('LABELS','PRO_MENU_STR_POOL_CAP'),
                      ('R64_FILMS','R64_FILMS'),('R64_FORMATS','R64_FORMATS'),('R64_ACTIONS','R64_ACTIONS'),
                      ('R31_FILTERS','R31_FILTERS'),('R31_OUTPUTS','R31_OUTPUTS'),('R31_PROCESSES','R31_PROCESSES'),('R64_DATE_CHOICES','R64_DATE_CHOICES')]:
        src+='enum { k_pro_test_'+name+' = '+expr+' };\n'
    raw=subprocess.check_output([*cc,'-Xclang','-ast-dump=json','-Xclang','-ast-dump-filter=k_pro_','-x','c','-'],
                                input=src,text=True,cwd=MAIN)
    out={};const={}
    decoder=json.JSONDecoder()
    i=0
    while i<len(raw):
        if raw[i].isspace():i+=1;continue
        node,i=decoder.raw_decode(raw,i)
        name=node.get('name','')
        if node['kind']=='VarDecl' and node.get('inner') and node['inner'][0]['kind']=='InitListExpr':
            out[name]=node['inner'][0]['inner']
        elif name.startswith('k_pro_test_'):
            item=node
            while 'value' not in item:item=item['inner'][0]
            const[name[11:]]=int(item['value'])
    return out,const


def data(n):
    if n['kind']=='StringLiteral':return ast.literal_eval(n['value'])
    if 'value' in n:return int(n['value'])
    if n['kind']=='ImplicitValueInitExpr':return None
    if n['kind']=='BinaryOperator' and n['opcode']=='+':
        values={'R64_DATE_CHOICES':28,'R31_FILTERS':6}
        terms=[values.get(data(t),data(t)) for t in n['inner']]
        if all(isinstance(t,int) for t in terms):return sum(terms)
        return n['kind']
    if n['kind']=='DeclRefExpr':return n['referencedDecl']['name']
    if len(n.get('inner',[]))==1:return data(n['inner'][0])
    return n['kind']

def strings(n):
    if n['kind']=='StringLiteral':yield data(n)
    for m in n.get('inner',[]):yield from strings(m)

def row(n):return [data(k) for k in n['inner']]

def inspect():
    tabs,c=declarations()
    assert c['AREA']<=c['BUDGET']
    menu=[row(x) for x in tabs['k_pro_menus']]
    opts=[row(x) for x in tabs['k_pro_opts']]
    assert len(menu)==59 and len(opts)==369+c['R64_DATE_CHOICES']+30+10+3
    pool=set()
    for name,entries in tabs.items():
        if name not in ('k_pro_menus','k_pro_opts'):
            for x in entries:pool.update(strings(x))
    by_id={}
    for ix,m in enumerate(menu):
        drive=m[0]=='PARENT_DRIVE'
        assert m[5]==0x7d5+ix
        pool.add(m[-1 if drive else -2])
        count=c.get(m[1],m[1])
        start=m[4]
        assert 0<count<=255 and start+count<=len(opts)
        by_id[ix]=opts[start:start+count]
        for item in by_id[ix][int(drive):]:
            if not drive and item[2]:continue
            for t in item[int(drive):2]:
                if t:pool.add(t)
    from packer.menu_builder import R31_SECTIONS,R32_SIZES,R32_INFO
    pool.update(R32_INFO)
    pool.update(label for base,label in R32_SIZES)
    assert [s[3] for s in R31_SECTIONS] == [(31,33),(25,26,50,48,24,28,56,57,58,29),(2,55,4,5,8),(41,40,45,44,43,42),(38,35,37,39)]
    for _,_,caption,_ in R31_SECTIONS:
        assert caption in zh_menu.ZH
        assert caption not in pool
    used=sum(len(word.encode('ascii'))+1 for word in pool)
    assert used<=c['LABELS'], (used,c)
    print('PASS %d descriptors, %d choices, declared menu objects %d/%d bytes. Label upper bound %d/%d bytes.'%
          (len(menu),len(opts),c['AREA'],c['BUDGET'],used,c['LABELS']))
    assert [len(by_id[i]) for i in [24,25,26,28,29,30,31,33,47,48,50,56,57,58]]==[2,43,9,28,4,2,4,6,6,6,4,30,10,3]
    spans=sorted((menu[i][4],menu[i][4]+len(by_id[i])) for i in [24,25,26,28,29,30,31,33,47,48,50,56,57,58])
    assert spans[0][0]==283 and spans[-1][1]==len(opts)
    assert all(x[1]==y[0] for x,y in zip(spans, spans[1:]))
    assert [x[0] for x in by_id[33][1:]]==['STEPS','25MP','36MP','50MP','12MP']
    assert [x[0] for x in by_id[47][1:]]==['SAVE','DARK','NIGHT','FRAME','SCR OFF']
    assert menu[47][-2:] == ['F2 SHORTCUT','F2 ACTION'] and menu[53][-2:] == ['Q BUTTON','Q SHORT PRESS']
    assert len(by_id[53]) == 2
    formats = [sep.join(fields) for year in ['YYYY','YY']
               for fields in ((year,'MM','DD'),('DD','MM',year),('MM','DD',year)) for sep in ('.','/','-',' ','')]
    assert [x[1] for x in by_id[56]] == formats
    assert [x[0] for x in by_id[57]] == ['YMDT Z','DATE','DATE T','MD T','MD','TIME','MD T Z','TIME Z','DATE Z','MD Z']
    assert [x[0] for x in by_id[58]] == ['AUTO','OFF','ON']
    assert [x[0] for x in by_id[29]]==['KEEP','LOAD','EXIT?','EXIT']
    assert by_id[28][0][2] and by_id[28][1][0]=='GMT' and len(set(x[0] for x in by_id[28]))==28
    assert by_id[47][-1][1]=='DISPLAYS OFF' and by_id[30][-1][1]=='ON (21:9, JPEG)'
    names=[data(x) for x in tabs['k_pro_order']]
    assert 'PRO_MENU_FLOG2_GAMUT' not in names
    order=['R64_ROW_FILM','R64_ROW_FORMAT','R31_ROW_PROCESS','R31_ROW_FILTER','R31_ROW_GRAIN','R64_ROW_DATE','R322_ORDER','R322_INFO','R322_DST','R64_ROW_ROLL','R322_ROW_Q','PRO_MENU_COLOUR_PIPELINE']
    assert [x for x in names if x in order]==order
    assert len(tabs['k_pro_fsim_opts'])==67
    extra=[row(x) for x in tabs['k_pro_extra']]
    assert any(r[0]=='PRO_MENU_COLOUR_PIPELINE' and r[-2:]==['ROLL ON','FINISH THE ROLL'] for r in extra)
    for ix,wants,whats in news.news_cases(True):
        assert ix==4 and len(wants)==1
        for i,label in whats.items():
            assert i!=wants[0] and by_id[ix][i][0]==label
    z=zh_menu
    offsets,words=z.strings()
    contents=(SRC/'r61_text.inc').read_text().split('*/',1)[1]
    assert [int(n) for n in re.findall(r'\d+',contents)]==words
    assert f'g_r61_text[{z.TEXT_WORDS}]' in (SRC/'pro_ui_font_icons.c').read_text()
    assert "'V','3','.','3','0',' '" in (SRC/'pro_ui_font_icons.c').read_text()
    assert f'#define ZH_WORDS {z.TEXT_WORDS}u' in (SRC/'r5_locale.c').read_text()
    assert not set(z.ZH)&z.KEEP
    for i in (24,25,26,28,29,30,31,33,47,48,50,53,56,57,58):
        assert menu[i][-2] in z.ZH or (i==30 and menu[i][-2]=="21:9 JPEG" and menu[i][-2] in z.KEEP)
        for item in by_id[i]:
            if not item[2]: assert all(x in z.ZH or x in z.KEEP for x in item[:2]),item
    for short,long,*_ in by_id[28][1:]:
        assert short=='GMT' or z.ZH[long].startswith(z.ZH[short]+' ')
    label_count=len(set(z.ZH)&pool)
    assert label_count<=(z.INDEX_BYTES-8)//4
    end=max(x+len(k)+1 for k,x in offsets.items())
    print('PASS V3.30 Q badge, %d/%d Chinese words, up to %d/%d menu labels using these descriptors.'%
          (end,z.TEXT_WORDS,label_count,(z.INDEX_BYTES-8)//4))
    print('PASS 27 zones plus OFF, explicit roll commands, 61 extended profiles, photo LUT test labels, F2, Q, 30 date formats, 10 imprints, 3 DST policies and 21:9')


def exercise():
    # Independent synthetic rows test the assertions of the inherited replay
    # program with changed page titles, extra roll rows, and a corrupted row.
    names={1:'COLOUR PIPELINE',2:'STOCK',3:'NATURAL',4:'REPRO',5:'NATURAL REPRO',
           6:'ROLL ON',7:'FINISH THE ROLL'}
    def raw(word,short=0,long=0):
        return (word,short,long)+(0,)*9
    def rowlist(obj,at):return obj.tables[at]
    def label(obj,at):return names[at]
    def header(at,n):
        assert at==57 and n==32
        return struct.pack('<3H',93,0,0x80C)+bytes(26)
    stock=SimpleNamespace(g=SimpleNamespace(tables={colour.IQ:[(v,0,raw(77)) for v in (1,0x24,0x26)]}))
    tested=0
    for photo in (False,True):
        base=[(v,0,raw(20)) for v in (1,0x24)]
        if photo:base+=[(0x300+i,0,raw(20)) for i in (25,26,28,29)]
        base.extend([(0x337,57,raw(20,1)),(0x26,0,raw(20))])
        child=[(0,0,raw(0,2,2)),(1,0,raw(0,3,3)),(2,0,raw(0,4,5))]
        if photo: child.append((0x7A,0,raw(0,6,7)))
        for error in (None,'order','label','changed-stock','extra'):
            a,b=base.copy(),child.copy()
            if error=='order':a[1],a[2]=a[2],a[1]
            if error=='label':b[1]=(1,0,raw(0,3,2))
            if error=='changed-stock':a[1]=(a[1][0],100,raw(20))
            if error=='extra':b.append((0x76,0,raw(0,6,7)))
            us=SimpleNamespace(g=SimpleNamespace(tables={colour.IQ:a,57:b},get=header))
            with patch.object(colour,'rows',rowlist),patch.object(colour,'text',label):
                try:colour.tables(us,stock,photo)
                except AssertionError:
                    if not error:raise
                else:assert not error,error
            tested+=1
    print('PASS %d synthetic menu checks including eight intentional differences'%tested)


if __name__=='__main__':
    if not __debug__: raise SystemExit('Assertions required')
    inspect()
    exercise()

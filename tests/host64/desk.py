#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compile only portable photo decisions, clock text, glyphs and simulated inputs.
No camera services, card data, or image of a real device are used.
"""
from pathlib import Path
import argparse
import os
import re
import subprocess
import tempfile
from roll_test import extract, HERE, SRC


def assemble():
    roll = (SRC/'r64_roll.c').read_text()
    dial = (SRC/'r64_crop.c').read_text()
    marks = (SRC/'r64_marks.c').read_text()
    wide = (SRC/'r64_wide.c').read_text()
    def piece(src,a,b):
        assert src.count(a)==1, a
        p=src.index(a)
        return src[p:src.index(b,p)]
    def sub(src,pattern,repl,n=1):
        out,count=re.subn(pattern,repl,src,flags=re.M)
        assert count==n,pattern
        return out
    base=extract(roll).replace('#include "roll_cases.h"', '')
    base=base.replace('#include <stdio.h>\n#include <string.h>\n#include <assert.h>', '#include "desk_base.h"')
    off=piece(roll,'static uint32_t s_lit_by;', '/* What became of a photo')+piece(roll,'static void light(void)','/* ---- Events')
    # Q's native key routing depends on the camera dispatcher. The desk
    # directly invokes its display action, like a granted short tap.
    off=sub(off,r'^#include "r322_q.inc"$','')
    off=sub(off,r'^        \(void\)FN\(away \?.*?;$', '        mock_eye = !away;')
    off=sub(off,r'^        \(void\)FN\(.*?0x679u.*?;$', '        mock_eye_events++;')
    turn=piece(dial,'static const struct { uint16_t zoom, width;', '/* ---- What a photo keeps')
    turn+=piece(dial,'uint32_t gfx_r64_crop_event(', '/* Is there a function')
    turn+=piece(dial,'static uint32_t last(void)', '__attribute__((naked)) void gfx_r64_tramp_dial_press')
    turn+=piece(dial,'__attribute__((used)) uint32_t r64_dial_turn(', '__attribute__((naked)) void gfx_r64_tramp_dial_turn')
    turn=sub(turn,r'R8\(0x01B08A24u\)', 'MENU_OPEN')
    turn=sub(turn,r'FN\(.*?\)\(0x38u\)', 'dial_locked')
    turn=sub(turn,r'R8\(0x01CC27BCu\)', 'mock_exposing')
    mask=piece(marks,'static uint32_t two(', '/* ---- Lens ----')
    mask+=piece(marks,'static uint32_t min(', 'static uint32_t word(')
    mask+=piece(marks,'typedef struct {\n    uint32_t w, h;', 'static void shown(')
    mask+=piece(marks,'static uint32_t date_place(', 'uint32_t gfx_r64_date_box(')
    view=piece(wide,'static const struct { uint16_t width, height, from, rows;', 'static uint32_t gate(')
    view+=piece(wide, 'static void reach(', '/* ---- The two displays')
    view=sub(view, r'R8\(0x01C97F23u\)', 'INPUT[IN_SIZE]')
    wait=piece(roll, '            if (s_dark == DARK_NEXT) { s_dark = DARK;', '            renew();')
    code='\n'.join(('#define ACTIVE_DIAL 1',base,'#include "desk_controls.h"',off,turn,view,mask,
                    'static void accept_displays(void) {',wait,'}', '#include "desk_api.h"'))
    assert not re.search(r'\b(?:FN|R32|R16|R8|__asm__|uintptr_t)\b',code)
    return code


def compile_engine(out, wasm=False, sanitize=False):
    cc=os.environ.get('WASM_CC','clang') if wasm else os.environ.get('HOST_CC','cc')
    flags=['-std=c11','-fno-strict-aliasing','-I'+str(SRC),'-I'+str(HERE),'-Werror','-Wall','-Wextra',
           '-Wno-unused-function','-Wno-unused-variable']
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/'desk.c'
        path.write_text(assemble())
        units=[SRC/'r31_develop.c']
        if wasm:
            ref=HERE/'reference'
            units+=[HERE/'finish.c', SRC/'r5_films.c',*(ref/(name+'.c') for name in ('grain','halation','roll','controls'))]
            flags+=['--target=wasm32','-DGFX_DESK31','-O3','-ffp-contract=off','-fno-math-errno','-nostdlib','-ffreestanding','-fno-builtin',
                    '-I'+str(ref),'-Wl,--no-entry,--export-memory,--strip-all,--initial-memory=8912896,--max-memory=8912896']
        else:
            flags+=['-O2','-DDESK_CHECK=1']
            if sanitize: flags+=['-O1','-g','-fno-omit-frame-pointer','-fsanitize=address,undefined',
                                 '-fno-sanitize-recover=all','-no-pie']
        subprocess.run([cc,*flags,path,*units,'-o',out],check=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--wasm',type=Path)
    p.add_argument('--sanitize',action='store_true')
    opts=p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        if opts.wasm:
            compile_engine(opts.wasm,True)
        else:
            exe=Path(tmp)/'case'
            compile_engine(exe,False,opts.sanitize)
            subprocess.run([exe],check=True)

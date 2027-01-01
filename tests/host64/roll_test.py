#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Native, isolated C test of the exact photo selection, gate, persistence
and count functions in the supplied project. No device image or card.
All external inputs, the setting service and card responses are test doubles.
"""
from pathlib import Path
import argparse
import os
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
SRC = HERE.parents[1] / 'main/payload/src'


def extract(text):
    def part(first, after):
        assert text.count(first) == 1, first
        start = text.index(first)
        return text[start:text.index(after, start)]

    def external(fragment, pattern, replacement, expected=1):
        fragment, n = re.subn(pattern, replacement, fragment, flags=re.M)
        assert n == expected, (pattern, n)
        return fragment

    # The only replacements are calls to the camera service. These are
    # deliberately outside the scope of a native photo test.
    apply = part('void gfx_r64_settings(', '/* ---- Sending them')
    apply = external(apply, r'^    FN\(.*?\)\(why\);$', '    stock_settings(why);')
    changed = part('static void answered(', '/* After everything else of ours.')
    if '0x01CBF180u' in changed:
        changed = external(changed, r'R32\(0x01CBF180u\)', 'mock_handle')
    changed = external(changed, r'R32\(0x01CBF4D8u\)', 'mock_busy')
    changed = external(changed, r'^            \(void\)FN\(.*?;$', '            mock_panel_refresh++;', 2)
    fitness = part('static uint32_t unfit(', '/* Distortion correction')
    fitness = external(fitness, r'FN\(.*?\)\(0x3F6u, 0u\)', 'mock_interval')
    frame = part('static void begun(', '/* ---- Loading')
    frame = external(frame, r'R32\([^)]+\)', 'mock_current_shot')
    body = '\n'.join((
        '#include "r64.h"\n#include <stdio.h>\n#include <string.h>\n#include <assert.h>',
        part('enum {\n    EV_OK', '/* The queue of the UI task'),
        part('enum { LIT,', 'static uint32_t s_lit_by;'),
        '#include "roll_mock.h"',
        part('enum { SCREENS =', '/* IMAGE QUALITY, RAW and IMAGE DISPLAY'),
        part('enum { POLL_MS', '/* Stock\'s marks:'),
        part('static uint32_t stills(', 'static uint32_t held('),
        part('uint32_t gfx_r64_raw_in_use(', '/* With the page'),
        apply, changed, fitness,
        part('static void card(', 'static void begun('),
        frame,
        part('/* ---- Loading', 'void gfx_r64_menu_closing('),
        part('enum { FIRST,', '/* In place of the call of '),
        # Retain the actual cold-resume transition and the V3.22 snapshot
        # accessor. Older baseline sources have no style accessor.
        ('static void host_resume(void) {\n' +
         part('    if (S.back && gfx_r64_quiet())', '    if (gfx_r64_crop_event(0u))') +
         '}\n' if 'uint32_t gfx_r322_style(' in text else ''),
        ('static void host_select(void) {\n' +
         part('    if (!r64_roll() && !MENU_OPEN && shooting() && stills() && !movie())',
              '    /* HDR or the crop went on or off') +
         '}\n' if 'uint32_t gfx_r322_single(' in text else ''),
        part('uint32_t gfx_r322_style(' if 'uint32_t gfx_r322_style(' in text
             else 'uint32_t gfx_r64_menu_value(',
             '/* CLARITY can be opened' if '/* CLARITY can be opened' in text
             else "/* Stock's rows, and the lists behind them,"),
        '#include "roll_cases.h"',
    ))
    if 'static void meter_apply(' in text:
        # Keep the product's selection, priority and retry logic. Substitute
        # the three known camera services individually. Extra calls fail.
        body = '#define HOST_TELE 1\n' + body
        body = external(body, r'FN\(0x01021470u, uint32_t, uint32_t\)\(FUJI_DGRP_FACE_EYE, 0u\)', 'mock_face')
        body = external(body, r'FN\(0x01023538u, uint32_t, uint32_t, uint32_t, uint32_t\)\(METER_GROUP, SPOT_ROW, 0u, 3u\)', 'mock_spot')
        body = external(body, r'FN\(0x02170F44u, uint32_t, uint32_t\)\(9u, METER_ITEM\)', 'mock_meter_pred')
    # Fail rather than porting a new external dependency silently.
    assert not re.search(r'\b(?:FN|R32|R16|R8)\s*\(', body)
    return body


def shots():
    """Portable metadata part of r64_crop.c. No camera I/O or CPU-specific fences."""
    crop = (SRC / 'r64_crop.c').read_text(encoding='utf-8')
    start = crop.index('enum { SHOTS = ')
    body = crop[start:crop.index('/* 0x022D9D30',start)]
    fence = '__asm__ volatile("dmb ish" ::: "memory");'
    assert body.count(fence)==4
    body = body.replace(fence, '__atomic_signal_fence(__ATOMIC_SEQ_CST);')
    body = body.replace('__attribute__((section(".pro_late_state"), aligned(8))) ', '')
    assert not re.search(r'\b(?:FN|R32|R16|R8|__asm__)\b', body)
    refilm = crop[crop.index('void gfx_r64_refilm('):crop.index('uint32_t gfx_r64_window(')]
    assert not re.search(r'\b(?:FN|R32|R16|R8|__asm__)\b', refilm)
    return '''
#define HOST_SHOTS 1
static uint32_t s_next, normal_film, no_custom_base;
uint32_t gfx_r64_frame(void) { return r64_roll_format()==R64_135 ? 9552 : 0; }
uint32_t gfx_r64_film_now(void) { return r64_roll_film() ? r64_roll_film() : normal_film; }
uint32_t gfx_r64_wide_used(void) { return mock_wide_used; }
uint32_t gfx_pro_natcolor_mode(void) { return normal_film!=0 && !no_custom_base; }
''' + body + refilm


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument('--baseline', type=Path, help='roll C source of pre-release 3 for isolated reproduction')
    parser.add_argument('--sanitize', action='store_true')
    parser.add_argument('--records', type=Path, help='optional binary stream of simulated records, new file only')
    args = parser.parse_args()
    if not __debug__:
        parser.error('Assertions must be enabled')
    src = args.baseline or SRC / 'r64_roll.c'
    code = extract(src.read_text(encoding='utf-8'))
    if not args.baseline:
        anchor = '#include "roll_cases.h"'
        assert code.count(anchor)==1
        code = '#define HOST_SHOTS 1\n' + code.replace(anchor, shots() + '\n' + anchor)
    flags = ['-std=c11', '-O2', '-fno-strict-aliasing', '-Wall', '-Wextra', '-Werror',
             '-Wno-unused-variable', '-Wno-unused-function', '-I'+str(SRC), '-I'+str(HERE)]
    if args.sanitize:
        flags += ['-g', '-O1', '-fno-omit-frame-pointer', '-fsanitize=address,undefined',
                  '-fno-sanitize-recover=all', '-no-pie']
    if args.baseline:
        flags.append('-DORIGINAL_GATE=1')
    with tempfile.TemporaryDirectory() as name:
        base = Path(name)
        path = base / 'test.c'
        if args.baseline:
            # The pre-release roll has two 33-entry arrays. Use the matching
            # tables from the pinned archive and the original array length
            # for the extern in the test header. Do not alter the roll logic.
            for table in ('r64_film_names.inc','r64_ev.inc'):
                (base/table).write_bytes((src.parent/table).read_bytes())
            header=(SRC/'r64.h').read_text()
            assert header.count('k_r64_film_name[R31_LOOKS+1]')==1
            (base/'r64.h').write_text(header.replace('k_r64_film_name[R31_LOOKS+1]','k_r64_film_name[33]'))
        path.write_text(code, encoding='utf-8')
        exe = base / 'test'
        subprocess.run([os.environ.get('HOST_CC', 'cc'), *flags, path, SRC/'r31_develop.c', '-o', exe], check=True)
        subprocess.run([exe] + ([str(args.records.resolve())] if args.records else []), check=True, cwd=base)


if __name__ == '__main__':
    run()

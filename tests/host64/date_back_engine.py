#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Rebuild or check just the calendar and imprint in the V3.23 offline guide.
Only portable functions from the still date back and the desktop mask renderer
are included. No camera boot files, stock firmware or device interfaces.
"""
import argparse
import base64
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SRC = ROOT / "main/payload/src"
GUIDE = ROOT / "release/GFX100S-V3.23-Guide.html"


def piece(text, start, end):
    assert text.count(start) == 1
    pos = text.index(start)
    return text[pos:text.index(end, pos)]


def engine_source():
    code = (SRC / "r64_marks.c").read_text()
    api = (HERE / "desk_api.h").read_text()
    result = "\n".join([
        '#include <stdint.h>\n#include "desk_base.h"\n#include "r64.h"',
        piece(code, 'static uint32_t two(', '/* ---- Lens ----'),
        piece(code, 'static uint32_t min(', 'static uint32_t word('),
        piece(code, 'typedef struct {\n    uint32_t w, h;', 'static void shown('),
        piece(code, 'static uint32_t date_place(', 'uint32_t gfx_r64_date_box('),
        piece(api, 'static char stamp[', 'static uint32_t transfers'),
        piece(api, 'API(date_in)', '#ifdef DESK_CHECK'),
    ])
    assert not re.search(r'\b(?:FN|R32|R16|R8|__asm__|uintptr_t)\b', result)
    return result


def build():
    with TemporaryDirectory() as tmp:
        src = Path(tmp) / 'date.c'
        wasm = src.with_suffix('.wasm')
        src.write_text(engine_source())
        cc = os.environ.get('WASM_CC', 'clang')
        subprocess.run([
            cc, '--target=wasm32', '-Oz', '-std=c11', '-ffreestanding', '-nostdlib', '-fno-builtin',
            '-Wall', '-Wextra', '-Werror', '-Wno-unused-function', '-Wno-unused-variable',
            '-I' + str(HERE), '-I' + str(SRC), str(src), '-o', str(wasm),
            '-Wl,--no-entry,--export-memory,--strip-all,--initial-memory=262144,--max-memory=262144'
        ], check=True)
        return base64.b64encode(wasm.read_bytes()).decode('ascii')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--guide', type=Path, default=GUIDE)
    ap.add_argument('--write', action='store_true', help='Embed a fresh module and replace the HTML')
    ap.add_argument('--export', type=Path, help='Write a base64 module without reading the guide')
    opts = ap.parse_args()
    encoded = build()
    if opts.export:
        opts.export.write_text(encoded)
        return
    guide = opts.guide.read_text(encoding='utf-8')
    updated, count = re.subn(r"const clockBytes='[A-Za-z0-9+/=]*'", "const clockBytes='"+encoded+"'", guide)
    if count != 1:
        raise SystemExit('Missing or repeated module in guide')
    if opts.write:
        opts.guide.write_text(updated, encoding='utf-8')
    elif updated != guide:
        raise SystemExit('The compiled calendar differs. Check the toolchain and source.')
    print('PASS offline date back', len(base64.b64decode(encoded)), 'bytes')


if __name__ == '__main__':
    main()

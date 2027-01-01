#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Date back through an entire synthetic JPEG. No photos or device required.

The roll controller and the isolated picture task are two separate test
models. Transfer only the style field between them, as in replay_v322_dates.
The deployed slots stamp the Bayer plane and write the gain map and comment.
A simple chart, the synthetic EXIF, the base JPEG and the memory services
are computer models. They cannot establish how a real camera encodes time.
"""
import argparse
import ctypes as C
import hashlib
import io
import json
from pathlib import Path
import struct
import sys
import tempfile

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from tests.replay_v322_dates import (Camera, SETTLE, FILM, FORMAT, ROWS, ROLL, LOAD,
                                     JOB, menu, library, code)
from tests.photo_guest import Camera as Picture, frame_budget, TOP, HEIGHT, LINE
from tests.replay_files import developed
from tests.replay_name import tiff
from tests.replay_gain import gain_part, EV
sys.path.insert(0, str(HERE.parents[1] / 'tests' / 'host64'))
import date_styles as host

# File stem, roll film index, target city / order / fields / DST,
# camera's own local time and its offset, manually specified result.
SUMMER = '2026:07:15 07:05:00'
WINTER = '2026:01:15 07:05:00'
CASES = (
    ('01-London-Auto', 0, (12, 0, 0, 0), SUMMER, '+08:00', '2026.07.15 00:05 BST'),
    ('02-London-Off', 0, (12, 0, 0, 1), SUMMER, '+08:00', '2026.07.14 23:05 GMT'),
    ('03-London-On', 0, (12, 6, 0, 2), WINTER, '+08:00', '15/01/2026 00:05 BST'),
    ('04-New-York-EDT', 8, (18, 12, 6, 0), '2026:11:01 05:30:00', '+00:00', '11-01 01:30 EDT'),
    ('05-New-York-EST', 8, (18, 12, 6, 0), '2026:11:01 06:30:00', '+00:00', '11-01 01:30 EST'),
    ('06-Beijing-On', 0, (2, 18, 0, 2), '2026:12:31 21:30:00', '+05:45', '26 12 31 23:45 CST'),
)
SHAPE = (11648, 7768)


def chart():
    """Sparse, sharp highlights and a quiet grey field behind the imprint."""
    p = np.full((HEIGHT, LINE), 4176, dtype=np.uint16)
    x = np.arange(11648, dtype=np.float64)
    p[1200:4400, 8:8+11648] = (4096 + 17400 * (x / 11648)**2).astype(np.uint16)
    for i in range(8):
        y = 3660 - 260*i
        x = 1460 + i*1248
        p[y-120:y+120, x-120:x+120] = 24576+i*4096
        p[5100:5870, x-408:x+408] = 4096+96*(1 << i)
    return p


def profile(uc, ram, card, slot, index, style):
    c = Camera(uc, ram, card, slot, ())
    try:
        c.start()
        c.pump(SETTLE)
        menu(c, (FILM, index), (FORMAT, 6), *zip(ROWS, style), (ROLL, LOAD))
        roll = c.roll()
        assert c.photo() and c.frames() == 1
        ptr = c.g.call(c.g.sym['gfx_r64_shot'], JOB)
        f, marks, done, _, wide, city, stamp = struct.unpack('<6BH', c.g.get(ptr + 10, 8))
        assert f == (25 if index else 2) and (marks, done) == (1, 1) and not wide
        assert (city, stamp) == (style[0], code(style))
        return roll, f, city, stamp
    finally:
        c.g.ok(c.release_guest())


def sample(g, plane, handle, profile_data, case, out):
    name, index, style, time, offset, word = case
    roll, film, city, stamp = profile_data
    local, zone = host.converted(time.encode(), offset.encode(), host.ZONES[city-1], style[3])
    assert host.formatted(local, zone, style[1], style[2]) == word
    text, box = host.check(handle, time.encode(), offset.encode(), city | stamp << 8, SHAPE[0], 1)
    assert text.rstrip(b'\0').decode('ascii') == word
    (top, count), rows = host.raster(handle, city | stamp << 8, bool(index), box)
    raw = g.expose(plane, shape=1, time=time, zone=offset)
    g.note(roll=roll)
    ptr = g.call(g.sym['gfx_r64_shot'], JOB)
    assert g.r8(ptr+15) == city and g.kept() == (film, 1, 0)
    g.put(ptr+16, struct.pack('<H', stamp))
    g.develop()
    assert g.kept() == (film, 1, 1)
    # Check uncompressed samples before the mocked stock development.
    expected = np.minimum(plane[top:top+count].astype(np.uint32) + rows, 65535)
    assert np.array_equal(raw[top:top+count], expected)
    assert np.array_equal(raw[:top], plane[:top]) and np.array_equal(raw[top+count:], plane[top+count:])
    assert (g.raw[:TOP] == 0x5A5A).all() and (g.raw[TOP+HEIGHT:] == 0x5A5A).all()
    g.release()
    base, wh = developed(raw, 0, 1, 0, 0, bool(index))
    assert wh == SHAPE
    meta = tiff(time=time, width=wh[0], height=wh[1], offset=offset)
    assert base[6:12] == b'Exif\0\0' and len(meta)+8 == int.from_bytes(base[4:6], 'big')
    base = base[:12] + meta + base[12+len(meta):]
    final = g.store(base)
    g.finish()
    assert not g.locks and not len(g.rows())
    gm, info = gain_part(base, final)
    assert abs(info['GainMapMax'] - EV[film]/100) < .0001
    with Image.open(io.BytesIO(gm)) as m:
        m.load()
        assert m.mode == 'L' and max(m.getextrema()) > 100
    # The simulator sets a dark field under the stamp. Detect the strokes in
    # the actual JPEG as well as comparing the uncompressed Bayer values.
    with Image.open(io.BytesIO(final)) as pic:
        pic.load()
        ex = pic.getexif().get_ifd(0x8769)
        assert pic.size == wh and (ex[0xa002], ex[0xa003]) == wh
        assert ex[0x9003] == time and ex[0x9011] == offset
        assert b'GFX100S V3.30 / Film %02d / ' % film in ex[0x9286]
        # Full frame 11648x8736, top 6 and left 8 RAW guard samples.
        iy = top - 6 - (8736 - wh[1])//2
        assert 0 <= iy <= wh[1] - count
        luma = np.asarray(pic.crop((0, iy, wh[0], iy+count)).convert('L'), np.float32)
        src = rows[:, 8:8+wh[0]].reshape(count//2, 2, wh[0]//2, 2).mean((1,3))
        dst = luma.reshape(count//2, 2, wh[0]//2, 2).mean((1,3))
        assert src.max() > 0 and dst.max() > 70
        core = src > src.max() * .55
        dark = src == 0
        assert core.sum() > 100 and dark.sum() > 10000
        contrast = float(np.median(dst[core]) - np.median(dst[dark]))
        assert contrast > 25, contrast
    path = out / (name + '.JPG')
    path.write_bytes(final)
    print('PASS', path.name, word, wh, len(final), 'bytes, contrast %.1f' % contrast, flush=True)
    return dict(name=path.name, style=style, film=film, time=time, offset=offset, expected=word,
                size=wh, contrast=round(contrast, 2), sha256=hashlib.sha256(final).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('card', type=Path)
    parser.add_argument('--lib', required=True)
    parser.add_argument('--stock-ram', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--slot', choices=('a', 'b'), required=True)
    a = parser.parse_args()
    if not __debug__:
        parser.error('Enable assertions')
    a.out.mkdir(parents=True, exist_ok=True)
    ram = a.stock_ram.read_bytes()
    assert hashlib.sha256(ram).hexdigest() == '126cddb9e752e3c59fe5cf28435f3b89c4b0913d3006f90e4ba9b778f119fd5b'
    with tempfile.TemporaryDirectory() as temp, frame_budget():
        uc = library(a.lib, temp)
        uc.uc_close.argtypes = [C.c_void_p]
        handle = host.build(temp)
        prof = [profile(uc, ram, a.card, a.slot, i, style) for _, i, style, *_ in CASES]
        plane = chart()
        g = Picture(uc, ram, a.card, a.slot)
        try:
            rows = [sample(g, plane, handle, pr, case, a.out) for pr, case in zip(prof, CASES)]
        finally:
            g.ok(uc.uc_close(g.uc))
    (a.out/'expected.json').write_text(json.dumps(rows, indent=2)+'\n', encoding='utf-8')
    print('PASS slot', a.slot, 'six synthetic date-back JPEGs and gain maps')


if __name__ == '__main__':
    main()

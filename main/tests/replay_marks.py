"""V3.1 date back, emulsion and red glow as packaged: from stock's call that develops a photo to the changed RAW picture.

  python3 tests/replay_marks.py CARD_DIR --stock-ram RAM --lib LIBUNICORN --library LIBROLL64 [--slot a] [--part dates,...]

LIBROLL64 is the shared library built from tests/host64/reference. Its date and its glow are the reference: they change a finished
8-bit picture, ours changes the RAW, so both are compared as codes of the JPEG on black.
SPDX-License-Identifier: GPL-2.0-only
"""
import argparse
import gc
import os
import ctypes as C
import datetime
import hashlib
import random
import json
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from tests.isp_guest import STACK, library  # noqa: E402
from tests.mark_strips import strips  # noqa: E402
from tests.film31 import FILMS as RETAIL, BW
from tests.photo_guest import INPUT, HEIGHT, JOB, LINE, PARAMETERS, SAVING, SIZES, TICK, Camera, roll_word  # noqa: E402

DATE, GLOW, GRAIN, CX, CY, BLACK = 1, 2, 4, 8 + 5824, 6 + 4368, 4096
FILMS = dict(RETAIL)
SHAPE_OF = {1: 1, 2: 0, 3: 3, 4: 6, 5: 0, 6: 1}


class Roll(C.Structure):
    _fields_ = [("w", C.c_uint32 * 20)]


def host(tmp):
    out = Path(tmp) / "marks.dylib"
    subprocess.run([os.environ.get("HOST_CC", "clang"), "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror",
                    "-Wno-unused-function", "-fPIC", "-dynamiclib" if sys.platform == "darwin" else "-shared",
                    "-I", HERE.parent / "payload/src", HERE / "marks_host.c",
                    HERE.parents[1] / "tests/host64/stamp_ref.c", "-o", out], check=True)
    return C.CDLL(str(out))


def ptr(a): return a.ctypes.data_as(C.c_void_p)


def loaded(lib, film, fmt, date=1):
    """A roll of the library with this film, one frame reserved."""
    r = Roll()
    assert lib.gfx_roll_init(C.byref(r)) == 0
    length = 36 if FILMS[film] & 2 else 24
    assert lib.gfx_roll_load_ex(C.byref(r), film, fmt, length if fmt == 1 else 0, 1, date) == 0
    serial = r.w[3]
    assert lib.gfx_roll_reserve(C.byref(r), serial, 1) == 0
    return r, serial, r.w[9]


def dates(h, lib):
    """The label for every kind of time and time difference, against Python and against the library."""
    if lib: r, serial, token = loaded(lib, 2, 2)
    text = C.create_string_buffer(21); theirs = C.create_string_buffer(16)

    def label(time, zone):
        job = bytearray(0x7000)
        job[0x3384:0x3384 + 20] = time.encode() + b"\0"; job[0x5E36:0x5E36 + 7] = zone.encode() + b"\0"
        return text.value.decode() if h.host_label(bytes(job), text, len(text)) else None
    rnd, n = random.Random(64), 0
    times = [datetime.datetime(y, m, d, hh, mm) for y in (1999, 2000, 2024, 2025, 2026, 2099, 2100) for m, d in ((1, 1), (2, 28), (3, 1), (12, 31))
             for hh, mm in ((0, 0), (0, 59), (8, 0), (15, 4), (23, 59))]
    times += [datetime.datetime(y, 2, 29, hh, 30) for y in (2000, 2024, 2028) for hh in (0, 23)]
    times += [datetime.datetime(2000, 1, 1) + datetime.timedelta(minutes=rnd.randrange(60 * 24 * 36500)) for _ in range(6000)]
    zones = [s + z for s in "+-" for z in ("00:00", "01:00", "05:45", "08:00", "09:30", "12:00", "14:00")]
    for t in times:
        for z in zones if n < 4000 else rnd.sample(zones, 2):
            shift = (int(z[1:3]) * 60 + int(z[4:])) * (-1 if z[0] == "-" else 1)
            utc = t - datetime.timedelta(minutes=shift)
            want = utc.strftime("%Y.%m.%d %H:%M GMT")
            assert label(t.strftime("%Y:%m:%d %H:%M:%S"), z) == want, (t, z)
            minute = int((utc - datetime.datetime(1970, 1, 1)).total_seconds()) // 60
            if lib:  # original Lab library checks the Gregorian date only
                assert lib.gfx_date_label(C.byref(r), serial, token, minute, theirs, 16) == 0
                assert theirs.value.decode() == utc.strftime("%Y.%m.%d GMT")
            n += 1
    bad = [("0000:00:00 00:00:00", "+00:00"), ("    :  :     :  :  ", "+00:00"), ("2026:13:01 10:00:00", "+00:00"), ("2026:02:29 10:00:00", "+00:00"),
           ("2026:12:32 10:00:00", "+00:00"), ("2026:12:26 24:00:00", "+00:00"), ("2026:12:26 10:60:00", "+00:00"), ("2026-12-26 10:00:00", "+00:00"),
           ("2026:12:26 10:00:00", ""), ("2026:12:26 10:00:00", "   :  "), ("2026:12:26 10:00:00", "00:00"), ("2026:12:26 10:00:00", "+24:00"),
           ("2026:12:26 10:00:00", "+0800"), ("", "+00:00"), ("1960:01:01 10:00:00", "+00:00")]
    bad += [("2026:01:01 10:00:60", "+00:00"), ("2026:01:01 10:00:00", "-14:01"),
            ("9999:12:31 23:59:59", "-05:00"), ("2026:01:01T10:00:00", "+01:00")]
    for t, z in bad: assert label(t, z) is None, (t, z)
    print(f"Date: {n} times in 14 time differences, 1999 to 2100, match the GMT date and 24-hour time from Python. {len(bad)} implausible ones give none")


def box_of(diff):
    y, x = np.nonzero(diff.any(axis=1))[0], np.nonzero(diff.any(axis=0))[0]
    return (x[0], y[0], x[-1] + 1, y[-1] + 1) if len(y) else None


def quads(diff, top, left, h, w):
    """Added light of R, G and B for each group of 2 x 2 samples that starts at an even place."""
    d = diff[top:top + h, left:left + w].astype(np.float64)
    return d[1::2, 0::2], (d[0::2, 0::2] + d[1::2, 1::2]) / 2, d[0::2, 1::2]


def to_code(h):
    """Code of a net RAW value: the inverse of net() in the card."""
    nets = np.array([h.host_net(c) for c in range(4097)], float)
    return lambda v: np.interp(v, nets, np.arange(4097) / 16)


def record(shape=0, dr=1, more=100):
    """The bytes of a photo record that the date looks at, for the source on the computer."""
    job = bytearray(0x7000)
    job[0x8DA], job[0xE1C], job[0x401D] = shape, dr, 4 if dr == 4 else 0
    struct.pack_into("<3H", job, 0x1B3E, 302, 516, 574)
    struct.pack_into("<I", job, 0x4150, more)
    job[0x3384:0x3384 + 20] = b"2026:12:26 15:04:05\0"; job[0x5E36:0x5E36 + 7] = b"+00:00\0"
    return bytes(job)


def dated(g, h, film, fmt, dr=1, lens=None, more=100):
    """The light the date adds to a black photo, by the packaged code. The same source on the computer gives the same."""
    shape, dark = SHAPE_OF[fmt], np.full((HEIGHT, LINE), BLACK, np.uint16)
    roll, window = roll_word(film, fmt), 9552 if fmt == 1 else 0
    host_raw = dark.copy()
    h.host_lens(lens[0] if lens else 0, (C.c_uint32 * 31)(*(lens[1] if lens else [0] * 31)))
    assert h.host_date(ptr(host_raw), record(shape, dr, more), roll, window, BLACK, film in BW) == 1
    if g:
        raw = g.expose(dark, shape=shape, dr=dr, dr800=4 if dr == 4 else 0, more=more, **({"lens": lens} if lens else {}))
        g.note(roll=roll)
        assert g.kept() == (film, DATE, 0)
        g.develop()
        assert g.kept() == (film, DATE, DATE) and not g.call(g.sym["gfx_r64_unmarked"], JOB)
        assert (g.raw[:71] == 0x5A5A).all() and (g.raw[71 + HEIGHT:] == 0x5A5A).all()
        assert (raw == host_raw).all(), "ARM and computer differ"
        g.finish()
    diff = host_raw.astype(np.int32) - BLACK
    assert diff.min() == 0
    return diff


def printed(g, h, lib):
    """The date in the RAW against the library's date in a black picture, for every format, both kinds of film and DR200 to 800."""
    code = to_code(h)
    cases = [(film, fmt, 1) for film in (2, 25) for fmt in range(1, 7)] + [(13, 1, 1), (14, 1, 1), (2, 2, 2), (2, 2, 3), (2, 2, 4), (28, 2, 4), (33, 2, 1), (45, 1, 1), (54, 2, 1), (61, 3, 1)]
    for film, fmt, dr in cases:
        if not FILMS[film] & (3 if fmt == 1 else 4): continue
        shape, mono = SHAPE_OF[fmt], film in BW
        diff = dated(g, h, film, fmt, dr)
        w, hh = SIZES[shape]
        if fmt == 1: w, hh = w * 9552 // 11648, hh * 9552 // 11648
        # the library prints the same photo as a finished picture
        tall = 700
        pic = np.zeros((tall, w, 4), np.uint8)
        label = b"2026.12.26 15:04 GMT"
        assert h.reference_tile(label, len(label), int(not mono), 1, w, hh, 0, hh - tall - 300,
                                w, tall, ptr(pic), C.c_size_t(pic.size), w * 4) == 0
        left, top = CX - w // 2, CY - hh // 2 + hh - tall - 300
        x0, y0, x1, y1 = box_of(diff)
        ly, lx = np.nonzero(pic[..., 0].any(axis=1))[0], np.nonzero(pic[..., 0].any(axis=0))[0]
        want = (left + lx[0], top + ly[0], left + lx[-1] + 1, top + ly[-1] + 1)
        assert max(abs(a - b) for a, b in zip((x0, y0, x1, y1), want)) <= 4, ((x0, y0, x1, y1), want)
        pad = [left & 1, top & 1]                                   # R samples are in even columns of odd rows, counted from the plane
        R, G, B = quads(diff, top + pad[1], left + pad[0], tall - 2, w - 2)
        stops = dr - 1
        ours = code(R * 516 / 302 * 2 ** stops)
        p = pic[pad[1]:, pad[0]:, 0].astype(float)
        theirs = ((p[:-1, :-1] + p[1:, :-1] + p[:-1, 1:] + p[1:, 1:]) / 4)[0::2, 0::2][:R.shape[0], :R.shape[1]]
        # Both depend on nothing but the distance to the strokes. So one curve has to lead from their codes to ours, over all samples
        level = theirs.astype(int); ink = level > 0
        order = np.argsort(level[ink], kind="stable"); lv, ov = level[ink][order], ours[ink][order]
        cut = np.searchsorted(lv, np.arange(257))
        mid = np.array([np.median(ov[a:b]) if b > a else np.nan for a, b in zip(cut[:-1], cut[1:])])
        many = (np.diff(cut) > 300) & ~np.isnan(mid)
        spill = many & (np.arange(256) < 60)                        # up to the steep rim of a stroke
        # The dots of the date stand still against the samples, so a step of the curve has few distances and its middle moves a little
        assert spill.sum() > 15 and (np.diff(mid[spill]) >= -2.5).all(), ("not one curve", mid[spill].round(1))
        off = np.abs(ours[ink] - mid[level[ink]])
        # Few samples lie on the steep rim of a stroke, where a quarter of a pixel is 10 codes and more
        assert off.mean() < 2.5 and np.percentile(off, 90) < 4, (film, fmt, dr, off.mean(), np.percentile(off, 90))
        for level_at in (12, 60, 128, 200):                         # and the outlines are the same
            a, b = ours > np.interp(level_at, np.flatnonzero(many), mid[many]), theirs > level_at
            assert (a & b).sum() / (a | b).sum() > .93, (film, fmt, level_at, (a & b).sum() / (a | b).sum())
        core = theirs >= theirs.max() - 1                           # inside the strokes
        assert core.sum() > 200 and abs(ours[core] - (250 if mono else 255)).max() < 9, (core.sum(), ours[core].min(), ours[core].max())
        r_, g_, b_ = (R * 516 / 302)[core].mean(), G[core].mean(), (B * 574 / 302)[core].mean()
        if mono: assert abs(g_ / r_ - 1) < .01 and abs(b_ / r_ - 1) < .01
        else: assert abs(g_ / r_ - 17 / 64) < .003 and B.max() == 0
        print(f"  film {film:2}, format {fmt}, DR {100 << stops}: {x1 - x0} x {y1 - y0} samples, {off.mean():.1f} codes from the curve on average, "
              f"{np.percentile(off, 90):.0f} for 90 %, light G/R {g_ / r_:.3f} B/R {b_ / r_:.3f}")
    print("Date in the photo: right place, form and light in every format, nothing else touched." + (" ARM equals the source on the computer" if g else ""))


def stock_view(diff, lens, x0, y0, w, h_):
    """The part of the JPEG that begins at x0, y0 from its centre, R light only: stock takes each place from `m` times as far out."""
    scale, table = lens
    from scipy.ndimage import map_coordinates
    y, x = np.mgrid[y0:y0 + h_, x0:x0 + w].astype(float) + .5
    def at(r2): return np.interp(r2 / 16 * 31119 / 65536 / 65536, np.arange(31), table)
    m = at(x * x + y * y) / 65536 * scale / 4096
    red = diff[1::2, 0::2].astype(float)                            # centres at plane x = 2 i + 1, y = 2 j + 1 as groups of 2 x 2
    return map_coordinates(red, [(CY + y * m - 1) / 2, (CX + x * m - 1) / 2], order=1)


def lenses(g, h):
    """Stock corrects distortion after us. In the JPEG the date has to stand where it does without any, straight and as large."""
    flat = 4096, [65536] * 31
    barrel = 4149, [65536, 65536, 65500, 65410, 65280, 65110, 64900, 64650, 64370, 64060, 63720] + [63720 - 330 * i for i in range(1, 21)]
    pincushion = 4040, [round(65536 * (1 + .03 * (i / 30))) for i in range(31)]
    for fmt in (1, 2, 6):
        w, hh = SIZES[SHAPE_OF[fmt]]
        if fmt == 1: w, hh = w * 9552 // 11648, hh * 9552 // 11648
        size = (min(w, hh) + 24) // 48
        x0, y0 = w - w * 8 // 100 - 19 * size - w // 2, hh - hh * 8 // 100 - 2 * size - hh // 2
        plain = stock_view(dated(g, h, 2, fmt), flat, x0, y0, 20 * size, 3 * size)
        for name, lens in (("barrel", barrel), ("pincushion", pincushion), ("implausible", (4096, [0] * 31))):
            seen = stock_view(dated(g, h, 2, fmt, lens=lens), lens if any(lens[1]) else flat, x0, y0, 20 * size, 3 * size)
            worst = 0
            for part in np.array_split(np.arange(20 * size), 10):    # one piece after the other, so a tilt would show
                a, b = plain[:, part], seen[:, part]
                if a.max() == 0: continue
                fa, fb = np.fft.rfft2(a - a.mean(), [512, 512]), np.fft.rfft2(b - b.mean(), [512, 512])
                c = np.fft.irfft2(np.conj(fa) * fb); k = np.unravel_index(c.argmax(), c.shape)
                worst = max(worst, *(abs((v + 256) % 512 - 256) for v in k))
            close = np.corrcoef(plain.ravel(), seen.ravel())[0, 1]
            assert worst <= 1 and close > .985, (fmt, name, worst, close)
            print(f"  format {fmt}, {name}: at most {worst} pixel off in ten pieces of the JPEG's date, correlation {close:.4f}")
    print("Date and lens correction: passed")


def table(g):
    """The table of distortion that we ask stock for is the one that its scaler gets for the same photo, whatever the lens, its zoom
    position and distance, the adapter and stock's parameters."""
    rnd, seen, tables = random.Random(64), {}, set()
    job, source, regs, out = 0x8220000, 0x8230000, 0x8240000, 0x8250000

    def factors():
        v, d, all_ = 65536 + rnd.randrange(-900, 900), rnd.randrange(-300, 300), b""
        for _ in range(31):
            all_ += struct.pack("<I", min(max(v, 55706), 75366))[:3]; v += d
        scale = rnd.randrange(3600, 4600)
        return all_ + struct.pack("<4H", scale, scale, 162, 162)
    for n in range(600):
        if not n % 100:                                     # another camera
            g.put(PARAMETERS + 0x720000, rnd.randbytes(0x21800))
            g.put(PARAMETERS + 0x760000, b"".join(factors() for _ in range(45)) + b"\1")
            g.put(PARAMETERS + 0x763600, b"".join(factors() for _ in range(6)))
            g.u8(PARAMETERS + 0xC0, 0x80); g.u8(PARAMETERS + 0x1A46, 0xFF)
        g.put(job, bytes(0x7000)); g.put(source, bytes(0x100)); g.put(regs, bytes(0x100)); g.put(out, bytes(0x100))
        for at, v in {0x8CC: 0x21 + n % 4, 0x8D8: n % 3, 0x944: rnd.choice((0, 0, 0, 1)), 0x5D68: rnd.choice((0, 0, 1)), 0x5D69: rnd.randrange(8),
                      0xE10: rnd.randrange(1, 60), 0x4165: rnd.choice((0, 0, 0, 0, 1)), 0x906: rnd.choice((0, 2))}.items(): g.u8(job + at, v)
        g.u32(job + 0xE14, rnd.choice((0, rnd.randrange(3200) << 16, rnd.randrange(1 << 32))))
        g.put(job + 0x4024, struct.pack("<h", rnd.choice((0, rnd.randrange(-400, 4000)))))
        g.put(STACK, struct.pack("<2I", out, 0)); g.call(0x0229D458, job, source, 0, 0)
        used = g.r8(out + 8)
        if used: g.call(0x022AD700, out, source, regs, 0)
        theirs = struct.unpack("<8H32I", g.get(0x02A2C970, 0x90)) if used else None
        g.call(g.sym["gfx_r64_lens"], out + 0x80, job)
        step, scale = struct.unpack("<2I", g.get(out + 0x80, 8))
        if not used: assert not step and not scale; kind = "no correction"
        else:
            ours = struct.unpack("<31I", g.get(step, 124))
            good = 3482 <= theirs[0] <= 4710 and all(55706 <= v <= 75366 for v in theirs[9:])
            assert ours == theirs[9:] and scale == (theirs[0] if good else 0) and theirs[0] == theirs[1], (n, scale, theirs[:2])
            tables.add(theirs)
            kind = ("an adapter's preset" if g.r8(job + 0x5D68) else "a lens's own table") + ("" if good else ", implausible")
        seen[kind] = seen.get(kind, 0) + 1
    assert seen["a lens's own table"] >= 40 and seen["an adapter's preset"] >= 40 and seen["no correction"] >= 40 and len(tables) > 60, (seen, len(tables))
    print(f"Table of the lens: the same as stock's scaler gets, {len(tables)} different ones. " + ", ".join(f"{n} x {k}" for k, n in sorted(seen.items())))


def iso(g, h):
    """At the highest ISO stock multiplies the picture after us. The date and the glow get as much less light, as they do for less exposure."""
    for film, less, more in ((2, 2, 200), (2, 3, 400), (28, 4, 800)):
        assert (dated(g, h, film, 2, dr=less) == dated(g, h, film, 2, more=more)).all(), more
    plain = dated(None, h, 2, 2)
    for more in (0, 99, 12801, 1 << 31): assert (dated(None, h, 2, 2, more=more) == plain).all(), more
    for more in (126, 159, 317, 3200, 12800):
        ratio = dated(None, h, 2, 2, more=more).sum() / plain.sum() * more / 100
        assert abs(ratio - 1) < .05, (more, ratio)
    pic, _ = lamps(11648, 8736)
    plane, work = to_raw(h, pic, 8, 6, 2), np.zeros(h.host_work(), np.uint8)
    assert (exposed(g, h, plane, 0, 0, 3, work) == exposed(g, h, plane, 0, 0, 1, work, more=400)).all()
    print("The highest ISO: as much less light as stock adds later")


def lamps(w, h_, seed=5):
    """A night scene in codes of the JPEG: dark, with lamps of many sizes."""
    rnd = np.random.default_rng(seed)
    pic = np.zeros((h_, w, 3), np.uint8); pic[:] = (10, 9, 14)
    spots = [(int(x), int(y), int(r)) for x, y, r in zip(rnd.integers(300, w - 300, 40), rnd.integers(300, h_ - 300, 40), rnd.choice([10, 24, 40, 90, 200], 40))]
    for x, y, r in spots:
        yy, xx = np.ogrid[-r:r + 1, -r:r + 1]
        pic[y - r:y + r + 1, x - r:x + r + 1][yy * yy + xx * xx <= r * r] = (255, 250, 235)
    return pic, spots


def to_raw(h, pic, left, top, stops=0):
    """The plane whose samples make these codes."""
    nets = np.array([h.host_net(c * 16) for c in range(257)], float)
    raw = np.full((HEIGHT, LINE), BLACK, np.uint16)
    h_, w = pic.shape[:2]
    assert not left & 1 and not top & 1
    part = raw[top:top + h_, left:left + w]
    r, b = 302 / 516, 302 / 574
    for y, x, c, gain in ((0, 0, 1, 1), (1, 1, 1, 1), (0, 1, 2, b), (1, 0, 0, r)):
        part[y::2, x::2] = np.minimum(65535, BLACK + nets[pic[y::2, x::2, c]] * gain / 2 ** stops).astype(np.uint16)
    return raw


def still(g, film, roll=0):
    """Simulate the bank separately from the mocked current-film lookup."""
    g.u8(INPUT, 0x21)
    g.u8(INPUT + 0x80, 0)
    g.call(g.sym["gfx_pro_native_menus_get_val"], 0)
    g.u8(g.sym["g_pro_menu_state"] + 77, 0 if roll or not film else 0x26 + film - 1)


def grain_reference(g, h, base, ident, roll=0, window=0, process=0):
    """Apply a host texture to a clean or independently halated plane."""
    profile = json.loads((HERE.parents[1] / 'tests/host64/profiles.json').read_text())['profiles'][ident - 1]
    model = struct.pack('<HHBBBB', profile['code_x100'], profile['radius_um_x100'], profile['chroma_pct'],
                        profile['model'] >> 8 & 255, profile['radius_delta'], profile['activity_q10'])
    photos = g.w32(g.sym['g_r64_marks'] + 24)
    seed = g.w32(JOB + 0x2C) ^ int.from_bytes(g.get(JOB + 0x3384 + 15, 4), 'little') ^ ((photos * 0x85ebca77) & 0xffffffff)
    same = base.copy()
    assert h.host_emulsion(ptr(same), g.get(JOB, 0x7000), roll, window, BLACK, model, process, C.c_uint32(seed))
    return same


def exposed(g, h, plane, roll, shape, dr, work, more=100, single=12):
    """The plane with the glow, by the packaged code. The same source on the computer gives the same."""
    same = plane.copy(); work[:] = 0xEE
    ident=(roll&63) or single
    assert h.host_glow(ptr(same), record(shape, dr, more), roll, 0, BLACK, ptr(work), ident) == 1
    if g:
        raw = g.expose(plane, shape=shape, dr=dr, more=more)
        still(g, ident, roll)
        g.note(film=ident, roll=roll)
        # Legacy rolls did not select fine grain. Single-film exposures do
        # both stages. Compare every sample before measuring the isolated
        # optical halo returned below, so texture cannot bias those metrics.
        want = GLOW if roll else GLOW | GRAIN
        assert g.kept() == (ident, want, 0), g.kept()
        expected = same if roll else grain_reference(g, h, same, ident)
        before = len(g.rows())
        g.develop()
        assert g.kept() == (ident, want, want) and len(g.rows()) == before, "the block is given back"
        assert np.array_equal(raw, expected), (ident, np.count_nonzero(raw != expected))
        g.finish()
    return same


SCENES = ((0, 0, 1), (2, 0, 1), (3, 3, 1), (6, 1, 1), (2, 0, 3), (0, 1, 1))


def glow(g, h, lib, scenes=SCENES):
    code = to_code(h)
    work = np.zeros(h.host_work(), np.uint8)
    for fmt, shape, dr in scenes:
        w, hh = SIZES[shape]
        pic, spots = lamps(w, hh)
        left, top, stops = CX - w // 2, CY - hh // 2, dr - 1
        plane = to_raw(h, pic, left, top, stops)
        ours = exposed(g, h, plane, roll_word(12, fmt, date=0) if fmt else 0, shape, dr, work)
        added = (ours.astype(np.int32) - plane)
        assert added.min() >= 0
        # The library's map, on the same scene in codes
        n = lib.gfx_halation_bytes(w, hh)
        room = np.zeros(n // 4 + 16, np.uint32)
        neutral = np.zeros((hh, w, 4), np.uint8); neutral[..., :3] = pic
        assert lib.gfx_halation_rows(ptr(room), C.c_size_t(n), 1, 1, fmt, w, hh, 0, hh, ptr(neutral), C.c_size_t(neutral.size), w * 4) == 0
        black = np.zeros((hh, w, 4), np.uint8)
        assert lib.gfx_halation_tile(ptr(room), C.c_size_t(n), 1, 1, fmt, w, hh, 0, 0, w, hh, ptr(black), C.c_size_t(black.size), w * 4) == 0
        R, G, B = quads(added, top, left, hh, w)
        # the library lets a strong glow fade a little on its way into the picture: undo that
        v = np.arange(256.); shown = np.where(v > 0, np.minimum(255, (v * 255 + (255 + v / 3) / 2) / (255 + v / 3)), 0)
        theirs = np.interp(np.arange(256), shown, v)[black[0::2, 0::2, 0]]
        nets = np.arange(65536) * (516 / 302 * 2 ** stops)
        mine = code(nets)[R.astype(int)]
        far = np.ones(R.shape, bool)
        for x, y, r in spots:                                       # inside and at the rim of a lamp the picture is white anyway
            y, x, r = y // 2, x // 2, r // 2 + 14
            far[max(0, y - r):y + r, max(0, x - r):x + r] = False
        off = np.abs(mine - theirs)[far]; lit = (theirs > 4)[far]
        ratio = mine[far][lit].sum() / theirs[far][lit].sum()
        assert lit.sum() > 20000 and off[lit].mean() < 3.5 and .9 < ratio < 1.12, (off[lit].mean(), off.max(), ratio)
        strong = R > 400
        gr, br = (G[strong] / R[strong]).mean() * 302 / 516, (B[strong] / R[strong]).mean() * 574 / 516
        assert abs(gr - .18) < .004 and br == 0, (gr, br)
        print(f"  format {fmt}, shape {shape}, DR {100 << stops}: {off[lit].mean():.1f} codes from the library's glow on average, "
              f"{np.percentile(off[lit], 99):.0f} for 99 %, sum {ratio:.2f}; light G/R {gr:.3f} B/R {br:.3f}")
    print("Glow: lamps glow as in the library." + (" ARM equals the source on the computer" if g else ""))


def fields(g, h):
    """Even fields and a blue sky have no glow at all, and one hot sample doesn't either."""
    work = np.zeros(h.host_work(), np.uint8)
    for name, rgb in (("grey", (128, 128, 128)), ("white", (255, 255, 255)), ("blue sky", (150, 190, 235)), ("dark", (0, 0, 0))):
        pic = np.zeros((8736, 11648, 3), np.uint8); pic[:] = rgb
        plane = to_raw(h, pic, 8, 6)
        if name == "dark": plane[4001, 5000] = 65535
        ours = exposed(g, h, plane, 0, 0, 1, work)
        inside = np.abs(ours.astype(np.int32) - plane)[200:-200, 200:-200]
        assert inside.max() <= (80 if name == "white" else 0), (name, inside.max())
    print("Glow: none on even fields, on a blue sky and around one hot sample")


def refusals(g, h):
    """Everything that must leave the photo as it is. Then a second JPEG and the next photo at the same place."""
    pic, _ = lamps(11648, 8736)
    plane = to_raw(h, pic, 8, 6)

    def shoot(expect, fields=None, change=None, **note):
        raw = g.expose(plane, **(fields or {}))
        still(g, note.get("film", 0), note.get("roll", 0))
        if note.pop("noted", True): g.note(**note)
        if change: change()
        photos = g.w32(g.sym["g_r64_marks"] + 24)
        g.develop()
        changed = bool((raw != plane).any())
        assert changed == bool(expect), (fields, note)
        kept = g.kept()
        why = g.w32(g.sym["g_r64_marks"] + 8) if g.w32(g.sym["g_r64_marks"] + 24) != photos else None
        g.u8(0x0399B348, 0); g.u8(0x034E1768, 2)
        g.finish()
        return kept, why
    roll = roll_word(12, 2)
    assert shoot(1, roll=roll)[0] == (12, 3, 3)
    # no mark is asked for
    assert shoot(0, film=0)[0] == (0, 0, 0)
    assert shoot(0, film=1)[0] == (1, 0, 0)
    assert shoot(1, film=2)[0] == (2, GRAIN, GRAIN)
    # Inject an inconsistent job below the shutter guard. Preserve the RAW.
    assert shoot(0, film=12, card_raw=2, fields={"raw": 2})[0] == (12, 0, 0)
    assert shoot(0, film=12, drive=1)[0] == (12, 0, 0)
    assert shoot(0, roll=roll_word(2, 2, date=0))[0] == (2, 0, 0)
    # asked for, but the photo keeps a RAW file, is converted in Playback or was never noted
    assert shoot(0, roll=roll, fields={"raw": 2})[1] is None
    assert shoot(0, roll=roll, fields={"play": 1})[1] is None
    g.put(g.sym["s_shot"], bytes(20 * 128))
    assert shoot(0, noted=False) == (None, None)
    # something about the picture is not as expected: it stays, and the photo knows that its date is missing
    for name, change, code in (("black level", lambda: g.fields(black=(3000,) * 4), None), ("memory mode", lambda: g.u8(0x0399B348, 5), None),
                               ("window", lambda: g.u8(0x034E1768, 0), None)):
        kept, why = shoot(0, roll=roll, change=change)
        assert kept == (12, 3, 0) and why, (name, kept, why)
    # no time in the record: the glow comes, the date doesn't
    kept, why = shoot(1, roll=roll, fields={"zone": ""})
    assert kept == (12, 3, GLOW) and why == 0
    # the memory list is busy: up to one second in all, then no glow, but the date
    g.busy = 1000; g.waits = 0
    kept, _ = shoot(1, roll=roll); g.busy = 0
    assert kept == (12, 3, DATE) and g.waits <= 1000, (kept, g.waits)
    # CLARITY makes a second JPEG of the same picture: once is enough. The next photo gets its own, at the same place too
    raw = g.expose(plane); g.note(roll=roll); g.develop(); first = raw.copy()
    g.develop(); assert (raw == first).all()
    g.finish()
    raw = g.expose(plane); g.note(roll=roll); g.develop(); assert (raw == first).all() and g.kept() == (12, 3, 3)
    g.finish()
    print("Refusals: RAW files, other films, Playback, an odd black level, memory or window leave every sample. One second JPEG adds nothing")


def cine(g,h,ordinary=False):
    """Identical lamps, stock-dependent strength in ordinary and roll modes."""
    w,hh=SIZES[0]
    pic,_=lamps(w,hh)
    plane=to_raw(h,pic,8,6)
    del pic
    work=np.zeros(h.host_work(),np.uint8)
    sums=[]
    for i in (46,47,12):
        roll=0 if ordinary else roll_word(i,2,date=0)
        raw=exposed(g,h,plane,roll,0,1,work,single=i)
        assert np.all(raw>=plane)
        added=raw-plane
        r,gc,b=(int(q.sum()) for q in quads(added,6,8,hh,w))
        assert not b and r>gc>0,(i,r,gc,b)
        sums.append(r)
        del raw,added
    assert sums[0]<sums[1]<sums[2],sums
    if not ordinary:
        assert sums==[161001046,236193505,291747780],sums
    print("PASS 50D / 400D / 800T, increasing red halation on same lights",sums,"ordinary" if ordinary else "120",flush=True)
    if ordinary and g:
        for other in (2,17,19,25,48,61):
            raw=g.expose(plane,shape=0,dr=1)
            still(g, other)
            g.note(film=other)
            assert g.kept()==(other,GRAIN,0)
            same=grain_reference(g,h,plane,other)
            g.develop()
            assert g.kept()==(other,GRAIN,GRAIN) and np.array_equal(same,raw)
            assert not np.array_equal(plane,raw)
            g.finish()
        print('PASS six ordinary controls including VISION3 50D and 500T without a red halo',flush=True)


def emulsion(g,h):
    """Real build versus the portable kernel, with independent inputs."""
    menu=g.sym['g_pro_menu_state']+20
    g.u8(INPUT,0x21)
    g.call(g.sym['gfx_pro_native_menus_get_val'],0)
    g.u8(menu+24,1)
    plane=np.full((HEIGHT,LINE),BLACK,np.uint16)
    # Dark and saturated endpoints, alternating colour channels and midtones.
    plane[6:8742,8:11656]=np.linspace(BLACK,65535,11648,dtype=np.uint16)
    plane[7:8742:2,8:11656:2]//=2
    plane[6:8742:2,9:11656:2]//=3
    plane[3920:4800,8:11656]=BLACK+7216
    for film,rawfile,drive,multi,play,mode in [(34,2,0,0,0,0x21),(34,0,1,0,0,0x21),(34,0,0,1,0,0x21),
                                              (34,0,0,0,1,0x21),(34,0,0,0,0,0x2C),(1,0,0,0,0,0x21)]:
        raw=g.expose(plane,raw=rawfile,play=play)
        g.u8(INPUT+0x80,multi); g.u8(INPUT,mode)
        g.note(film=film,card_raw=rawfile,drive=drive)
        g.develop()
        assert not g.kept()[2] and np.array_equal(raw,plane)
        g.finish()
    print('PASS paired RAW, drive, multi, playback, movie and digital stock unchanged',flush=True)
    for ident,fmt,owner,dr,window in [(34,0,0,1,0),(56,1,3,2,9552),(17,0,1,1,6656),(34,2,1,1,0)]:
        process=owner if fmt else 0
        roll=roll_word(ident,fmt,date=0) | (process<<22) if fmt else 0
        raw=g.expose(plane,shape=1 if fmt==1 else 0,dr=dr)
        still(g,ident,roll)
        g.u8(menu+50,owner if not fmt else (process+1)%4);g.u8(menu+24,0)
        if fmt:g.u32(g.sym['S']+72,process<<6|1<<11)
        g.note(film=ident,roll=roll,window=window)
        assert g.kept()==(ident,4,0),g.kept()
        photos=g.w32(g.sym['g_r64_marks']+24)
        assert g.call(g.sym['gfx_r31_process'],ident)==process
        same=grain_reference(g,h,plane,ident,roll,window,process)
        g.develop()
        assert g.kept()==(ident,4,4) and g.w32(g.sym['g_r64_marks']+24)==photos+1
        assert np.array_equal(raw,same),(ident,np.count_nonzero(raw!=same))
        assert np.count_nonzero(raw!=plane)>1000000
        assert (g.raw[:71]==0x5A5A).all() and (g.raw[71+HEIGHT:]==0x5A5A).all()
        g.develop()
        assert np.array_equal(raw,same),'second development must not double grain'
        assert g.w32(g.sym['g_r64_marks']+24)==photos+1 and not g.locks
        g.finish()
        print('PASS full-plane texture exact',ident,fmt,process,dr,window,flush=True)
        del same


def change(g, h):
    """Another film is chosen while a photo waits. Its picture gets the colours of the menu's film, so its note and its glow follow."""
    pic, _ = lamps(11648, 8736)
    plane = to_raw(h, pic, 8, 6)

    def shoot(before, after, roll=0, fields=None, between=None, **note):
        raw = g.expose(plane, **(fields or {}))
        still(g, before, roll)
        g.note(film=before, roll=roll, **note)
        still(g, after, roll)
        g.film = after
        if between: between()
        g.develop()
        changed, kept = bool((raw != plane).any()), g.kept()
        g.finish()
        return changed, kept
    assert shoot(2, 25) == (True, (25, GRAIN, GRAIN))
    assert shoot(2, 0) == (False, (0, 0, 0)) and shoot(12, 1) == (False, (1, 0, 0))
    assert shoot(0, 7) == (True, (7, GRAIN, GRAIN))
    assert shoot(12, 2) == (True, (2, GRAIN, GRAIN)), "grain only on Portra"
    assert shoot(2, 12) == (True, (12, GLOW | GRAIN, GLOW | GRAIN)), "both stages on 800T"
    for how in (dict(fields={"raw": 2}, card_raw=2), dict(drive=1)): assert shoot(2, 12, **how) == (False, (12, 0, 0)), how
    assert shoot(2, 12, fields={"play": 1}) == (False, (2, GRAIN, 0)), "a RAW converted in Playback keeps its note"
    # on a roll the film is the roll's, whatever the menu says
    assert shoot(7, 25, roll=roll_word(12, 2, date=0)) == (True, (12, GLOW, GLOW))
    assert shoot(7, 12, roll=roll_word(2, 2)) == (True, (2, DATE, DATE))
    # chosen while the glow is worked out: the name still says which film the colours come from
    raw = g.expose(plane); still(g, 12); g.note(film=12)
    def late(): g.film = 14; g.stolen = None
    g.stolen = late; g.develop(); assert g.kept()[0] == 14 and (raw != plane).any(); g.finish()
    # as many photos as stock has records, each with its own note
    jobs = [0x8300000 + 0x7680 * i for i in range(128)]
    for i, job in enumerate(jobs + jobs):
        g.film = i % 62
        g.call(g.sym["gfx_r64_photo"], job)
    got = [struct.unpack("<B", g.get(g.call(g.sym["gfx_r64_shot"], job) + 10, 1))[0] for job in jobs]
    assert got == [(i + 128) % 62 for i in range(128)], got
    g.put(g.sym["s_shot"], bytes(20 * 128))
    print("Another film while a photo waits: name and glow follow the colours, not on a roll. 128 photos keep 128 notes")


def low(g, h):
    """A RAW in memory group 0. When stock takes its place away, nothing more is written there."""
    pic, _ = lamps(11648, 8736)
    plane = to_raw(h, pic, 8, 6)
    roll = roll_word(12, 2)
    raw = g.expose(plane, group=0); g.note(roll=roll); g.develop()
    assert struct.unpack_from("<I", g.d, 4)[0] < 0x80000000 and g.kept() == (12, 3, 3)
    full = raw.copy(); g.finish()
    raw = g.expose(plane); g.note(roll=roll); g.develop(); assert (raw == full).all(); g.finish()
    changed = np.nonzero((full != plane).any(axis=1))[0]
    glow = g.sym["g_r64_marks"] + 16                        # the time at which the glow was done, and the date comes after it
    for name, at in (("while it looks for lights", 1500), ("while it adds the glow", None), ("while it prints the date", "date")):
        raw = g.expose(plane, group=0); g.note(roll=roll)
        va, kept, count = struct.unpack_from("<I", g.d, 4)[0], [], [0]
        base = va + 71 * 23616
        row = next(i for i in range(512) if g.w32(0x0399FBD0 + 56 * i) == 0x111 | 0x011B0000)

        def gone():
            kept.append(raw.copy())
            g.u32(SAVING, 0)
        if at == 1500:
            def step():
                count[0] += 1
                if count[0] == at: g.stolen = None; gone()
            g.stolen = step
        else:
            line = int(changed[len(changed) // 2])
            from tests.isp_guest import MEM_HOOK
            g.u32(glow, 0)
            def hook(_u, _k, a, *_):
                y = (a - base) // 23616
                if not kept and (y >= line if at is None else y > 7800 and g.w32(glow)): gone()
            cb, hk = MEM_HOOK(hook), C.c_size_t(); g.keep.append(cb)
            g.ok(g.lib.uc_hook_add(g.uc, C.byref(hk), 2048, cb, None, base, base + HEIGHT * 23616 - 1))
        g.develop(); g.stolen = None
        g.lib.uc_hook_del.argtypes = [C.c_void_p, C.c_size_t]
        if at != 1500: g.lib.uc_hook_del(g.uc, hk)
        assert kept, name
        after = np.nonzero((raw != kept[0]).any(axis=1))[0]
        assert len(after) <= 2, (name, len(after))                  # at most the pair of rows it was in
        assert g.kept()[2] != 3
        g.u32(SAVING, 0x2000); g.finish()
        print(f"  gone {name}: {len(after)} rows written after that")
    print("Memory group 0: same picture as elsewhere, and hands off once the place is gone")


COUNT = "#include <stdint.h>\nuint64_t n; void count(void *u, uint64_t a, uint32_t s, void *d) { n += s / 4; }"


def effort(g, h, tmp):
    """ARM instructions per photo: an ordinary night scene, and the worst one, all of it lamps."""
    source, helper = Path(tmp) / "count.c", Path(tmp) / "count.dylib"
    source.write_text(COUNT)
    subprocess.run(["clang", "-O2", "-fPIC", "-dynamiclib" if sys.platform == "darwin" else "-shared", "-o", helper, source], check=True)
    helper = C.CDLL(str(helper)); total = C.c_uint64.in_dll(helper, "n")
    k = C.c_size_t()
    g.ok(g.lib.uc_hook_add(g.uc, C.byref(k), 8, C.cast(helper.count, C.c_void_p), None, 1, 0))
    full = np.zeros((8736, 11648, 3), np.uint8)
    full[(np.add.outer(np.arange(8736) // 64, np.arange(11648) // 64) & 1) == 1] = 255
    for name, pic, film, date in (("date only", np.zeros((8736, 11648, 3), np.uint8), 2, 1), ("dark, no lamps", np.zeros((8736, 11648, 3), np.uint8), 12, 0),
                                  ("40 lamps", lamps(11648, 8736)[0], 12, 0), ("lamps everywhere", full, 12, 0)):
        g.expose(to_raw(h, pic, 8, 6)); g.note(roll=roll_word(film, 2, date=date))
        total.value = 0; g.develop(); g.finish()
        print(f"  {name}: {total.value / 1e6:.0f} million ARM instructions")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("card", type=Path)
    p.add_argument("--stock-ram", type=Path, required=True)
    p.add_argument("--lib", required=True)
    p.add_argument("--library", required=True)
    p.add_argument("--slot", default="a")
    p.add_argument("--part", default="dates,printed,table,lenses,iso,glow,cine,ordinary,fields,refusals,change,emulsion,low,strips,effort")
    a = p.parse_args()
    ram = a.stock_ram.read_bytes()
    if hashlib.sha256(ram).hexdigest() != "126cddb9e752e3c59fe5cf28435f3b89c4b0913d3006f90e4ba9b778f119fd5b": p.error("not the RAM image of 2.13")
    from tests.photo_guest import frame_budget
    with frame_budget(), tempfile.TemporaryDirectory() as tmp:
        h, lib = host(tmp), C.CDLL(a.library)
        lib.gfx_halation_bytes.restype = C.c_size_t
        for part in a.part.split(","):
            if part == "dates": dates(h, lib); continue
            if part.endswith("_host"):                              # the same source without the camera, to look at a change
                {"printed": lambda: printed(None, h, lib), "lenses": lambda: lenses(None, h), "glow": lambda: glow(None, h, lib),
                 "fields": lambda: fields(None, h)}[part[:-5]]()
                continue
            g = Camera(library(a.lib, tmp), ram, a.card, a.slot)
            try:
                {"printed": lambda: printed(g, h, lib), "lenses": lambda: lenses(g, h), "fields": lambda: fields(g, h), "refusals": lambda: refusals(g, h),
                 **{f"glow{i}": lambda i=i: glow(g, h, lib, SCENES[i:i + 1]) for i in range(len(SCENES))}, "glow": lambda: glow(g, h, lib),
                 "cine": lambda: cine(g,h), "ordinary": lambda: cine(g,h,True), "emulsion": lambda: emulsion(g,h), "table": lambda: table(g), "iso": lambda: iso(g, h), "change": lambda: change(g, h), "low": lambda: low(g, h), "strips": lambda: strips(g, h, record()), "effort": lambda: effort(g, h, tmp)}[part]()
            finally:
                # Every group creates its own guest mappings and callbacks.
                # Release them even on a failed assertion, before the next RAW.
                g.lib.uc_close.argtypes=[C.c_void_p]
                g.ok(g.lib.uc_close(g.uc))
                del g
                gc.collect()
    print("PASS slot", a.slot, a.part)


if __name__ == "__main__":
    main()

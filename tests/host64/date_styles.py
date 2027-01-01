#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Date-back host checks on synthetic EXIF and raw sample rows; no camera or firmware.
Pass --legacy-work pointing to a separate V3.21 source tree to compare complete strips.
"""
import argparse
import ctypes as c
import datetime as dt
from itertools import product
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from zoneinfo import ZoneInfo

import numpy as np

HERE = Path(__file__).resolve().parent
SRC = HERE.parents[1] / "main/payload/src"
ZONES = re.findall(r'/\* ([^ ]+/[^ ]+) \*/', (SRC / "r64_zones.inc").read_text())
LETTERS = {"Asia/Singapore": "SGT", "Asia/Bangkok": "ICT", "Asia/Kathmandu": "NPT", "Asia/Dubai": "GST"}
PARTS = ("YMDTZ", "YMD", "YMDT", "MDT", "MD", "T", "MDTZ", "TZ", "YMDZ", "MDZ")
TIMES = ((b"2026:12:31 23:58:59", b"+05:45"), (b"2024:06:30 23:35:01", b"-10:00"),
         (b"2024:02:29 00:01:02", b"+14:00"))
SHAPES = ((11648, 8736), (11648, 7768), (11648, 6552), (8736, 8736), (11648, 4304),
          (10928, 8736), (10192, 8736), (11648, 4992), (11648, 5824), (11648, 3880))
WIDTHS = (11648, 5824, 2912, 9552)
U, I = c.c_uint32, c.c_int32


def build(directory, legacy=None):
    output = Path(directory) / ("legacy.so" if legacy else "current.so")
    src = legacy / "main/payload/src" if legacy else SRC
    args = [os.environ.get("HOST_CC", "clang"), "-std=gnu11", "-Wall", "-Wextra", "-Werror",
            "-Wno-unused-function", "-fPIC", "-O2", "-dynamiclib" if sys.platform == "darwin" else "-shared",
            "-I", src, HERE / "date_styles_host.c", "-o", output]
    if legacy:
        args.append("-DTEST_LEGACY_321")
    subprocess.run(args, check=True)
    lib = c.CDLL(str(output))
    lib.stamp_shape.argtypes = [U, U]
    lib.stamp_shape.restype = None
    lib.stamp_check.argtypes = [c.c_char_p, c.c_char_p, U, c.c_void_p, U, c.POINTER(I)]
    lib.stamp_render.argtypes = [U, U, c.POINTER(U)]
    lib.stamp_render.restype = c.POINTER(c.c_uint16)
    lib.stamp_stroke.argtypes = [c.c_char, I, I]
    return lib


def sanitize(directory):
    exe = Path(directory) / "date-sanitize"
    args = [os.environ.get("HOST_CC", "clang"), "-std=gnu11", "-Wall", "-Wextra", "-Werror",
            "-Wno-unused-function", "-O1", "-g", "-fno-omit-frame-pointer", "-fsanitize=address,undefined",
            "-fno-sanitize-recover=all", "-DDATE_STYLE_SANITIZE", "-I", SRC, HERE / "date_styles_host.c", "-o", exe]
    if sys.platform.startswith("linux"):
        args.append("-no-pie")
    subprocess.run(args, check=True)
    subprocess.run([exe], check=True)


def converted(t, z, name, dst):
    source = dt.datetime.strptime((t + z).decode(), "%Y:%m:%d %H:%M:%S%z")
    target = ZoneInfo(name)
    if dst:
        # The lower of Jan/Jul offsets is standard in these cities, wherever the hemisphere.
        samples = (dt.datetime(source.year, m, 15, tzinfo=target) for m in (1, 7))
        choice = (min if dst == 1 else max)(samples, key=lambda d: d.utcoffset())
        target = dt.timezone(choice.utcoffset(), choice.tzname())
    local = source.astimezone(target)
    return local, LETTERS.get(name, local.tzname())


def formatted(local, letters, pattern, info):
    fields = PARTS[info]
    order = ("YMD", "DMY", "MDY")[pattern % 15 // 5]
    sep = (".", "/", "-", " ", "")[pattern % 5]
    formats = {"Y": "%y" if pattern >= 15 else "%Y", "M": "%m", "D": "%d"}
    date = sep.join(local.strftime(formats[f]) for f in order if f in fields)
    return " ".join(s for s in (date, local.strftime("%H:%M") if "T" in fields else "",
                                letters if "Z" in fields else "") if s)


def expected_box(label, width, shape):
    w, h = (value * width // 11648 for value in SHAPES[shape])
    size = (min(w, h) + 24) // 48
    margin = size // 4 + 2
    # Full cells, shortened punctuation and word spaces. The last digit ends at 96.
    units = 155 * (len(label) - 1) + 96 - 47 * (label.count(".") + label.count(":")) - 33 * label.count(" ")
    extent = (units * size + 159) // 160
    right, bottom = (n - n * 8 // 100 - n // 2 for n in (w, h))
    return (right - extent - margin, bottom - size - margin, right + margin, bottom + margin)


def check(lib, t, z, packed, width, shape):
    lib.stamp_shape(shape if shape < 7 else 2, SHAPES[shape][1] if shape >= 7 else 0)
    guard, box = (c.c_char * 25)(), (I * 4)()
    guard.raw = b"!" * 25
    assert lib.stamp_check(t, z, packed, c.byref(guard, 2), width, box) == 1, (t, z, packed)
    assert guard.raw[:2] == guard.raw[-2:] == b"!!"
    return guard.raw[2:-2], tuple(box)


def all_labels(lib):
    assert len(ZONES) == 27
    n = 0
    for (t, z), (city, name), dst in product(TIMES, enumerate(ZONES, 1), range(3)):
        local, letters = converted(t, z, name, dst)
        for pattern, info in product(range(30), range(10)):
            packed = city | pattern << 8 | info << 13 | dst << 17
            width, shape = WIDTHS[n % len(WIDTHS)], n % len(SHAPES)
            text, box = check(lib, t, z, packed, width, shape)
            label = formatted(local, letters, pattern, info)
            assert text == label.encode().ljust(21, b"\0"), (t, z, packed, text, label)
            assert box == expected_box(label, width, shape), (text, width, shape, box)
            n += 1
    print(f"PASS {n} labels and HDR exclusions (27 cities, 30 formats, 10 field sets, 3 DST policies, 3 dates)")


def malformed(lib):
    t, z = TIMES[0]
    guard, box = (c.c_char * 25)(), (I * 4)(91, 92, 93, 94)
    guard.raw = b"!" * 25
    p = c.byref(guard, 2)
    bad = [0, *range(28, 256), 0x80000001, 0xFFFFFFFF]
    bad += [1 | k << 8 for k in range(2048) if (k & 31) > 29 or (k >> 5 & 15) > 9 or k >> 9 > 2]
    bad += [k << 8 for k in range(2048)]
    for value in bad:
        assert lib.stamp_check(t, z, value, p, WIDTHS[0], box) == 0
    for invalid in (None, b"2023:02:29 10:20:00", b"2026:12:31 24:00:00", b"2026:00:31 00:00:00",
                    b"2026:12:31 23:60:00", b"2026:12:31 23:59:60", b"9999:12:31 23:59:59"):
        assert lib.stamp_check(invalid, z, 27, p, WIDTHS[0], box) == 0
    for invalid in (None, b"+14:01", b"-12:60", b" 00:00", b"+XX:XX"):
        assert lib.stamp_check(t, invalid, 1, p, WIDTHS[0], box) == 0
    assert lib.stamp_check(t, z, 1, None, WIDTHS[0], box) == 0
    assert guard.raw == b"!" * 25 and tuple(box) == (91, 92, 93, 94)
    assert lib.stamp_check(t, z, 1, p, 1, box) == -2  # sub-pixel height, no box
    assert tuple(box) == (91, 92, 93, 94)
    print(f"PASS {len(bad)} invalid or disabled IDs, malformed EXIF, null pointers and empty frame")


def raster(lib, packed, mono, box):
    span = (U * 2)()
    data = lib.stamp_render(packed, mono, span)
    assert data and 0 < span[1] <= 320
    rows = np.ctypeslib.as_array(data, shape=(span[1], 11808))
    yy, xx = np.nonzero(rows)
    left, top, right, bottom = box
    assert len(xx) and left <= xx.min() - 5832 <= xx.max() - 5832 <= right
    assert top <= yy.min() + span[0] - 4374 <= yy.max() + span[0] - 4374 <= bottom
    return tuple(span), rows


def test_render(lib, old):
    for x, y in ((72, 8), (48, 80), (24, 152)):
        assert lib.stamp_stroke(b"/", x, y) == 0
    assert lib.stamp_stroke(b"/", 24, 8) > 64
    assert lib.stamp_stroke(b"-", 48, 80) == 0 and lib.stamp_stroke(b"-", 48, 115) > 64
    for p, i in product(range(30), range(10)):
        packed = 13 | p << 8 | i << 13 | ((p + i) % 3) << 17
        text, box = check(lib, *TIMES[i % 3], packed, WIDTHS[2], (p + i) % len(SHAPES))
        _, rows = raster(lib, packed, (p + i) % 2, box)
        assert rows.any(), text
    print("PASS slash/dash strokes, 300 monochrome or colour strips within matching HDR exclusions")
    if old:
        count = 0
        for city, width, mono, date in product(range(1, 28), WIDTHS, (0, 1), TIMES):
            info = (*date, city, width, count % len(SHAPES))
            current = check(lib, *info)
            assert current == check(old, *info)
            span, rows = raster(lib, city, mono, current[1])
            prior, pixels = raster(old, city, mono, current[1])
            assert span == prior and np.array_equal(rows, pixels)
            count += 1
        print(f"PASS {count} default-style text, bounding box and pixel strips bit-identical to V3.21")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Python assertions required")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--legacy-work", type=Path)
    parser.add_argument("--sanitize", action="store_true", help="also exercise malformed EXIF under ASan/UBSan")
    opts = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        if opts.sanitize:
            sanitize(directory)
        current = build(directory)
        all_labels(current)
        malformed(current)
        test_render(current, build(directory, opts.legacy_work) if opts.legacy_work else None)

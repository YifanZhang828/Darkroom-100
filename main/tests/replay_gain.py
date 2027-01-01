"""The HDR gain map at a quarter: from the RAW picture to the bytes that go to the card, with the packaged code.

  python3 tests/replay_gain.py CARD_DIR --stock-ram RAM --lib LIBUNICORN [--host64 R64_DIR] [--slot a] [--part shapes,...]

Stock's memory pool and window mapper run as ARM code, and so do both steps of ours. Modelled: OS calls, the RAW picture, the
photo's JPEG (headers as this camera writes them) and stock's card write.
This isolates the map stage using supplied planes. Injected RAW jobs and
burst flags exercise fallback paths below the shutter guard, not selectable
physical-film combinations. replay_v31_files tests full development as well.
Compared with: the cells and the encoder of the R6.4 library, and, for crops and corrected lenses, a second calculation here.
SPDX-License-Identifier: GPL-2.0-only
"""
import argparse
import gc
import ctypes as C
import hashlib
import io
import os
import re
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.film31 import EV as FILM_EV
from tests.isp_guest import library  # noqa: E402
from tests.photo_guest import HEIGHT, INPUT, JOB, LINE, TAGS, Camera, roll_word  # noqa: E402
from tests.replay_name import tiff  # noqa: E402
from tests.replay_wide import cut, down, lines, marked  # noqa: E402

HERE = Path(__file__).resolve().parent
FLAT = 4096, [65536] * 31                                   # stock's scale, and its factors from the centre outwards
BARREL = 4149, [round(65536 * (0.999 - 0.0011 * i - 0.00001 * i * i)) for i in range(31)]
CUSHION = 4060, [round(65536 * (0.985 + 0.0021 * i)) for i in range(31)]                    # needs more than there is at the sides
WIDE = {0: 11648, 1: 8256, 2: 4000}
SIZES = {0: [(11648, 8736), (11648, 7768), (11648, 6552), (8736, 8736), (11648, 4304), (10928, 8736), (10192, 8736)],
         1: [(8256, 6192), (8256, 5504), (8256, 4640), (6192, 6192), (8256, 3048), (7744, 6192), (7232, 6192)],
         2: [(4000, 3000), (4000, 2664), (4000, 2248), (2992, 2992), (4000, 1480), (3744, 3000), (3504, 3000)]}
EV = [300, 199, 204, 192, 100, 138, 116, 221, 190, 139, 150, 121, 185, 122, 126, 171, 165, 152, 182, 205, 167, 144, 258, 201, 137, 106, 100,
      188, 147, 300, 192, 139, 120]
assert tuple(EV)==FILM_EV[:33]
EV.extend(FILM_EV[33:])


def host(tmp, r64, made=None):
    if made: h = C.CDLL(str(made)); h.host_jpeg.restype = C.c_uint32; return h
    out = Path(tmp) / "gain.dylib"
    if r64:
        code = Path(r64) / "main/payload/src/r64"
        headers, sources = Path(r64) / "host64/include", Path(r64) / "host64/src"
    else:
        code = headers = sources = HERE.parents[1] / "tests/host64/reference"
    subprocess.run([os.environ.get("HOST_CC", "clang"), "-O2", "-shared", "-fPIC", "-DGFX64_PHOTO_ONLY=1",
                    "-Wno-unknown-pragmas", "-I", code, "-I", headers, "-I", sources, HERE / "gain_host.c",
                    code / "sensor64.c", code / "gray63.c", sources / "container.c", "-lm", "-o", out], check=True)
    h = C.CDLL(str(out))
    h.host_jpeg.restype = C.c_uint32
    return h


# ---- the second calculation ----
def code(net, white):
    """The code of light above the start, integers as in the camera."""
    q = net.astype(np.uint64) * 4096 // white
    slope = {98304: 10880, 49152: 7605, 24576: 5845, 12288: 4747}[white]
    e = np.floor(np.log2(np.maximum(q, 1).astype(np.float64))).astype(np.int64)
    f = ((q.astype(np.int64) << (31 - e)) >> 16) - 32768
    log = ((e - 12) << 15) + f + ((f * (32768 - f) >> 15) * 11240 >> 15)
    return np.where(q <= 4096, 0, np.minimum((log * slope + (1 << 21)) >> 22, 255)).astype(np.uint32)


def pack(total, black, stops=0):
    white, black = 98304 >> stops, 8 * black
    shift = 9 - stops
    net = np.maximum(total.astype(np.int64) - black, 0)
    light = np.where(total > black + white, 192, np.maximum(total.astype(np.int64) - (black - (1 << (shift - 1))), 0) >> shift)
    return ((light + 1) << 8 | np.where(total > black + white, code(net, white), 0)).astype(np.uint16)


def place(w, h, size, window, lens, cols, below=0):
    """Where each cell of the map lies on the sensor, from its centre, in fractions of a sample. below: lines of the photo."""
    full, step = WIDE[size], 11648 // cols
    across, down = w * 11648 / full, h * 11648 / full
    gw, gh = 2 * int(across / step / 2 + 0.5), 2 * int(down / step / 2 + 0.5)
    k = (window or 11648) / 11648
    x = ((np.arange(gw) + 0.5) / gw - 0.5) * across * k
    y = (((np.arange(gh) + 0.5) / gh - 0.5) * down + below * 11648 / full) * k
    x, y = np.meshgrid(x, y)
    m = bend(lens[1], x * x + y * y) / 65536 * lens[0] / 4096
    return x * m, y * m


def bend(lens, r2):
    at = np.minimum(r2 * 31119 / 2 ** 36, 29.99999)
    i = at.astype(int); lens = np.array(lens, float)
    return lens[i] + (lens[i + 1] - lens[i]) * (at - i)


def sample(plane, x, y):
    ox = np.clip(2 * np.floor((x + 1) / 2 + 1e-7).astype(int) + 5830, 0, 11660)           # many lie exactly between two places
    oy = np.clip(2 * np.floor((y + 1) / 2 + 1e-7).astype(int) + 4372, 0, 8744)
    p = plane.astype(np.uint32)
    return sum(p[oy + r, ox + c] for r, c in ((0, 0), (0, 2), (1, 1), (1, 3), (2, 0), (2, 2), (3, 1), (3, 3)))


def finish(cells, table):
    """Cells to codes: help for weak light, then the table of the film."""
    light, gain = (cells >> 8).astype(np.int64) - 1, (cells & 255).astype(np.int64)
    assert light.min() >= 0 and light.max() <= 192
    top, n = int(light.max()), light.size
    if gain.max() < 34 and top > 2:
        knee = max((int(light.sum()) + n // 2) // n, top // 3, 2)
        if top > knee:
            slope = (min(34 - int(gain.max()), top - 2) << 12) // max(top - knee, top // 3, 12)
            gain = gain + ((np.maximum(light - knee, 0) * slope + 2048) >> 12)
    return table[gain].astype(np.uint8)


def halved(c):
    light, gain = (c >> 8).astype(np.uint32), (c & 255).astype(np.uint32)
    four = lambda v: v[0::2, 0::2] + v[0::2, 1::2] + v[1::2, 0::2] + v[1::2, 1::2]
    return ((four(light) + 2) >> 2 << 8 | (four(gain) + 2) >> 2).astype(np.uint16)


def smaller(codes):
    """Half as many codes each way: the mean of the area of each new one, also when a count is odd."""
    h, w = codes.shape; nh, nw = (h + 1) // 2, (w + 1) // 2
    share = lambda n, m: np.array([[max(0, min((j + 1) * n, (y + 1) * m) - max(j * n, y * m)) for y in range(n)] for j in range(m)], np.int64)
    return ((share(h, nh) @ codes.astype(np.int64) @ share(w, nw).T + w * h // 2) // (w * h)).astype(np.uint8)


def direct(plane, w, h, size, window, bits, stops=0, below=0):
    """The cells of a map that is made without a block, for a lens without correction, with the camera's own fractions."""
    full, unit = WIDE[size], 16 << bits
    n = lambda v: ((v * 11648 + full // 2) // full + unit // 2) // unit * (2 << bits)
    gw, gh, scale = n(w), n(h), ((window or 11648) << 16) // full
    px, py = scale * w // gw, scale * h // gh
    x, y = ((1 - gw) * px >> 1) + np.arange(gw) * px, ((2 * np.arange(gh) + 1 - gh) * py >> 1) + below * scale
    col, row = (x + 65536 >> 17) * 2 + 5830, (2 * (y >> 1) + 65536 >> 17) * 2 + 4372
    p, (row, col) = plane.astype(np.uint32), np.ix_(row, col)
    c = pack(sum(p[row + r, col + o] for r, o in ((0, 0), (0, 2), (1, 1), (1, 3), (2, 0), (2, 2), (3, 1), (3, 3))), 4096, stops)
    if not bits: return c
    k = 1 << bits
    mean = lambda v: (v.astype(np.uint32).reshape(gh // k, k, gw // k, k).sum((1, 3)) + k * k // 2) // (k * k)
    return (mean(c >> 8) << 8 | mean(c & 255)).astype(np.uint16)


KEPT = 0x29000                                              # bytes for a map that is made without a block


def without_block(h, plane, size, wide, window, lut, stops=0, below=0):
    for bits in range(4):
        jpeg = jpeg_of(h, finish(direct(plane, *wide, size, window, bits, stops, below), lut), KEPT)
        if jpeg: return jpeg
    raise AssertionError("no size fits")


def film(h, ev):
    t = (C.c_uint8 * 256)(); h.host_table(ev, t)
    return np.array(t)


def jpeg_of(h, codes, cap=0x200000):
    out = np.zeros(cap, np.uint8); codes = np.ascontiguousarray(codes)
    n = h.host_jpeg(codes.ctypes.data_as(C.c_void_p), codes.shape[1], codes.shape[0], out.ctypes.data_as(C.c_void_p), cap)
    return bytes(out[:n])


def library_cells(h, plane, tier, dr=100, black=4096):
    out = np.zeros((8736 // tier, 11648 // tier), np.uint16)
    why = h.host_cells(np.ascontiguousarray(plane).ctypes.data_as(C.c_void_p), (C.c_uint32 * 31)(*FLAT[1]), (C.c_uint32 * 4)(*[black] * 4), dr, 1, tier,
                       out.ctypes.data_as(C.c_void_p))
    assert not why, why
    return out


# ---- pictures ----
def scene(kind, seed=1):
    """A RAW plane. Red and blue have values of their own that must not matter."""
    r = np.random.default_rng(seed)
    y, x = np.mgrid[0:HEIGHT // 8 + 1, 0:LINE // 8 + 1].astype(np.float32)
    if kind == "street":
        light = 900 + 700 * np.sin(x / 90) * np.cos(y / 70)
        for _ in range(60):
            cx, cy, rad, v = r.uniform(0, x.shape[1]), r.uniform(0, x.shape[0]), r.uniform(2, 22), r.uniform(9000, 61000)
            light = np.maximum(light, v * np.clip(1.4 - np.hypot(x - cx, y - cy) / rad, 0, 1))
    elif kind == "dusk": light = 40 + 6000 * np.exp(-((x - 700) ** 2 + (y - 300) ** 2) / 90000.0) + 300 * np.sin(x / 40)
    elif kind == "snow": light = 21000 + 9000 * np.sin(x / 13) * np.cos(y / 17)
    else: raise KeyError(kind)
    light = np.repeat(np.repeat(light, 8, 0), 8, 1)[:HEIGHT, :LINE]
    out = light + r.integers(-60, 61, (HEIGHT, LINE), dtype=np.int16) if kind != "snow" else light + r.integers(-9000, 9001, (HEIGHT, LINE), dtype=np.int16)
    out = np.clip(out + 4096, 3600, 65535).astype(np.uint16)
    odd = (np.add.outer(np.arange(HEIGHT), np.arange(LINE)) & 1).astype(bool)
    out[odd] = r.integers(0, 65536, 1 << 16, dtype=np.uint16)[(np.arange(HEIGHT)[:, None] * 131 + np.arange(LINE)[None]) & 65535][odd]
    return out


def xmp_segment():
    xmp = (b'http://ns.adobe.com/xap/1.0/\0<?xpacket begin="\xef\xbb\xbf" id="W5M0MpCehiHzreSzNTczkc9d"?>\n<x:xmpmeta xmlns:x="adobe:ns:meta/">\n'
           b'<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">\n<rdf:Description rdf:about="" xmlns:xmp="http://ns.adobe.com/xap/1.0/" '
           b'xmp:Rating="0"/>\n</rdf:RDF>\n</x:xmpmeta>\n' + (b" " * 99 + b"\n") * 110 + b'<?xpacket end="w"?>')
    return b"\xff\xe1" + struct.pack(">H", len(xmp) + 2) + xmp


XMP = xmp_segment()


def photo_file(w, h, body=120000):
    """A JPEG with the headers of this camera: EXIF, an XMP packet with room to grow, 4:2:2."""
    seg = lambda m, d: bytes((0xFF, m)) + struct.pack(">H", len(d) + 2) + d
    return (b"\xff\xd8" + seg(0xE1, b"Exif\0\0" + tiff()) + XMP + seg(0xDB, bytes(65)) +
            seg(0xC0, struct.pack(">BHHB", 8, h, w, 3) + bytes((1, 0x21, 0, 2, 0x11, 0, 3, 0x11, 0))) +
            seg(0xDA, bytes((3, 1, 0, 2, 0, 3, 0, 0, 63, 0))) + bytes(range(1, 251)) * (body // 250) + b"\xff\xd9")


def ordinary(old, new, film=0):
    """Stock's JPEG as it was. Only the name of the film may stand in the empty comment of its EXIF data."""
    at = old.index(b"http://ns.adobe.com/xap/1.0/")
    return len(new) == len(old) and new[at:] == old[at:] and (b"/ Film %02d /" % film in new[:at] if film else new[:at] == old[:at])


def gain_part(old, new):
    """The gain JPEG behind a photo without its two headers, and what these say. Checks the photo's own part."""
    n = len(old)
    assert len(new) > n and new[n - 2:n + 2] == b"\xff\xd9\xff\xd8"
    at = old.index(b"<x:xmpmeta"); assert new[:at - 200] != b"" and new[old.index(b"\xff\xdb"):n] == old[old.index(b"\xff\xdb"):], "the picture itself"
    g, p, says = new[n:], 2, {}
    m, size = g[p + 1], struct.unpack(">H", g[p + 2:p + 4])[0]
    assert m == 0xE1
    for k in ("GainMapMin", "GainMapMax", "Gamma", "HDRCapacityMin", "HDRCapacityMax", "OffsetSDR", "OffsetHDR"):
        says[k] = float(re.search(f'hdrgm:{k}="([^"]*)"'.encode(), g[p:p + 2 + size]).group(1))
    p += 2 + size
    m, size = g[p + 1], struct.unpack(">H", g[p + 2:p + 4])[0]
    assert m == 0xE2 and g[p + 4:p + 32] == b"urn:iso:std:iso:ts:21496:-1\0"
    n14 = struct.unpack(">14I", g[p + 37:p + 93])
    says["iso"] = (n14[2] / n14[3], n14[6] / n14[7])
    p += 2 + size
    says["length"] = int(re.search(rb'Item:Length="(\d+)"', new[:n]).group(1))
    assert says["length"] == len(g)
    return b"\xff\xd8" + g[p:], says


class Photo:
    def __init__(self, uc, a): self.g, self.a, self.told = Camera(uc, a.stock_ram.read_bytes(), a.card, a.slot), a, 0

    def take(self, plane, shape=0, size=0, wide=0, film=0, roll=0, window=0, drive=0, lens=None, noted=True, before=None, group=1, cap=0, part=0, **more):
        g = self.g
        self.u8 = g.u8
        if drive: more.setdefault("raw", 2)                     # a series without RAW files has no HDR, see series()
        raw = g.expose(plane, group=group, shape=shape, size=size, **({"lens": lens} if lens else {}), **more)
        g.u8(JOB + 0xD46, size)
        g.call(g.sym["gfx_r64_wide_use"], wide)
        if noted: g.note(film=film, roll=roll, window=window, drive=drive)
        else: g.put(g.sym["s_shot"], bytes(20 * 128))
        if roll and roll >> 9 & 1: g.develop()
        self.raw = raw.copy()
        if before: before()
        g.release()
        assert (raw == self.raw).all(), "reading changes nothing"
        block = [r for r in g.rows() if r[0] == 0x111 | 0x2B << 16 | 0x5F << 24]
        self.grid = g.memory(int(block[0][5]) << 32 | int(block[0][4]))[0x1000:0x1000 + 2912 * 2184 * 2].view("<u2").copy() if block else None
        w, h = SIZES[size][shape]
        self.old, skipped = marked(size, XMP) if wide else photo_file(w, h), self.log(1)
        self.new = g.store(self.old, part=part, cap=cap)
        if wide: self.old, h = cut(self.old, size), lines(size)
        self.size = w, h
        self.told = self.log(1) - skipped
        g.finish()
        if len(self.new) > len(self.old): return gain_part(self.old, self.new)
        assert ordinary(self.old, self.new, (roll & 63 or film) if noted else 0)
        return None


    def log(self, i): return self.g.w32(self.g.sym["g_pro_uhdr_log"] + 4 + 4 * i)        # photos, skipped, dark
    def why(self): return self.g.w32(self.g.sym["g_pro_uhdr_log"] + 16 + 8 * 32 + 8 * 32), self.told


def check(name, got, want, ev):
    jpeg, says = got
    assert jpeg == want, (name, len(jpeg), len(want), Image.open(io.BytesIO(jpeg)).size, Image.open(io.BytesIO(want)).size if want else 0)
    assert says["iso"] == (round(ev * 65536 / 100) / 65536,) * 2 and abs(says["GainMapMax"] - ev / 100) < 2e-5 and says["GainMapMax"] == says["HDRCapacityMax"]
    assert says["GainMapMin"] == says["HDRCapacityMin"] == says["OffsetSDR"] == says["OffsetHDR"] == 0 and says["Gamma"] == 1


def shapes(p, h, which=range(7)):
    """Size L in every shape: byte for byte the map that the library makes of the same RAW picture."""
    plane = scene("street", 3)
    grid = library_cells(h, plane, 4)
    for shape in which:
        for wide in ((0, 1) if shape == 2 else (0,)):
            number = 1 + shape
            got = p.take(plane, shape=shape, wide=wide, film=number)
            w, high = p.size[0] // 4, p.size[1] // 4
            top, left = (2184 - high) // 2 + (down(0) // 4 if wide else 0), (2912 - w) // 2
            want = jpeg_of(h, finish(grid[top:top + high, left:left + w], film(h, EV[number])))
            check((shape, wide), got, want, EV[number])
            print(f"  {p.size[0]} x {p.size[1]}: map {w} x {high}, {len(got[0])} bytes, film {number} with +{EV[number] / 100} EV", flush=True)


def scenes(p, h):
    """Weak light, DR200 to DR800, a 14-bit file, both places of the JPEG and every film's table."""
    dusk, street = scene("dusk", 4), scene("street", 5)
    got = p.take(dusk, film=29); check("dusk", got, jpeg_of(h, finish(library_cells(h, dusk, 4), film(h, 300))), 300)
    assert np.array(Image.open(io.BytesIO(got[0]))).max() > 20, "weak light gets its help"
    print("  a dusk without highlights", flush=True)
    for dr, stops, extra in ((2, 1, 0), (3, 2, 0), (4, 3, 4)):
        got = p.take(street, film=2, dr=dr, dr800=extra, part=dr & 1)
        check(("dr", dr), got, jpeg_of(h, finish(library_cells(h, street, 4, dr=100 << stops), film(h, 204))), 204)
    print("  DR200, DR400 and DR800", flush=True)


def crops(p, h, which=None):
    """The map lies on the picture: digital crops, the frame of a 135 roll and corrected lenses, in L, M and S, single and in a series."""
    street = scene("street", 6)
    cases = [("1.1 x", dict(window=10592)), ("a 135 roll", dict(window=9552, shape=1, roll=roll_word(7, 1, date=0))), ("1.8 x, 16:9", dict(window=6464, shape=2)),
             ("2 x", dict(window=5824)), ("4 x, 1:1, which is 2.5 x in this size", dict(window=2912, shape=3)), ("size M, 3:2", dict(size=1, shape=1)), ("size M, 1.5 x, 5:4", dict(size=1, shape=5, window=7760)),
             ("size S, 1.25 x", dict(size=2, window=9312, shape=3)), ("a series, 1.4 x", dict(window=8320, drive=1)), ("a corrected lens", dict(lens=BARREL)),
             ("another one, 1.3 x, 65:24", dict(lens=CUSHION, window=8960, shape=4)), ("a corrected lens, 645", dict(lens=CUSHION, roll=roll_word(2, 2, date=0))),
             ("21:9, 1.4 x", dict(window=8320, shape=2, wide=1)), ("21:9, size M, corrected lens", dict(size=1, shape=2, wide=1, lens=BARREL)),
             ("21:9, size S", dict(size=2, shape=2, wide=1)), ("21:9, a series", dict(shape=2, wide=1, drive=1)), ("21:9, size S, 2 x, a series", dict(size=2, shape=2, wide=1, window=5824, drive=1)),
             ("size M, 4 x, which is 3 x in this size", dict(size=1, window=2912)), ("size S, 4 x, 1:1", dict(size=2, window=2912, shape=3))]
    for i, (name, how) in enumerate(cases):
        if which is not None and i not in which: continue
        size, lens = how.get("size", 0), how.get("lens", FLAT)
        window = max(how["window"], (4656, 3888, 2912)[size]) if "window" in how else 0         # stock's scaler goes no further
        number = how["roll"] & 63 if "roll" in how else 0
        got = p.take(street, **how)
        cols = 1456 if how.get("drive") or size == 2 or 0 < window <= 5824 else 2912
        x, y = place(*p.size, size, window, lens, cols, down(size) if how.get("wide") else 0)
        grid = p.grid[:x.size].reshape(x.shape)
        # its cells are the samples at these places, give or take what 1/65536 for each step comes to at the edge. The lens is
        # worked out for every eighth cell of a row, so with a strong one a few cells in the corners are up to two samples off.
        # Where the corrected picture would need more than the sensor has, the edge repeats, here as in the library. Not compared
        # are the few cells around the place where that begins.
        begins = np.abs(np.abs(x) - 5828) < 40 if lens is not FLAT else np.zeros(x.shape, bool)
        beyond, x = (np.abs(x) > 5868).sum(), np.clip(x, -5828, 5828)
        wrong = (pack(sample(street, x, y), 4096) != grid) & ~begins
        found = [1 - wrong.mean()]
        for e in (0.1,) if lens is FLAT else (0.3, 1, 2):
            for dy in (-e, -e / 2, 0, e / 2, e):
                for dx in (-e, -e / 2, 0, e / 2, e):
                    at = wrong.nonzero()
                    if len(at[0]): wrong[at] = pack(sample(street, x[at] + dx, y[at] + dy), 4096) != grid[at]
            found.append(1 - wrong.mean())
        assert found[0] > (0.95 if lens is FLAT else 0.9) and found[1] > (0.99999 if lens is FLAT else 0.995) and found[-1] == 1, (name, found)
        assert got[0] == jpeg_of(h, finish(grid, film(h, EV[number]))), name
        if lens is CUSHION and not window: assert beyond > 1000, beyond
        print(f"  {name}: map {x.shape[1]} x {x.shape[0]}, cells within 0, " + (", ".join(("0.1",) if lens is FLAT else ("0.3", "1", "2"))) + " samples of their place: "
              + ", ".join(f"{v:.3%}" for v in found), flush=True)
        check_meta(got, EV[number])


def check_meta(got, ev): assert got[1]["iso"] == (round(ev * 65536 / 100) / 65536,) * 2


def series(p, h):
    """A series, size S and a photo we have no note of: the map of R6.3, with the headroom of the film."""
    street = scene("street", 7)
    grid = library_cells(h, street, 8)
    for name, how, ev in (("a series", dict(drive=1, film=12), 185), ("size S", dict(size=2, film=5), 138), ("not noted", dict(noted=False), 300), ("a series, 3:2", dict(drive=5, shape=1, film=0), 300)):
        p.g.film = how.get("film", 0)
        if how.get("noted") is False: p.g.u32(p.g.sym["g_r64_roll"], 0); p.g.u32(p.g.sym["s_next"], 0)
        got = p.take(street, **how)
        w, high = p.size
        gh = (1456 * high + w // 2) // w
        top = (1092 - gh) // 2
        g = grid[top:top + gh]
        if (1092 - gh) & 1:
            b = grid[top + 1:top + 1 + gh]
            g = (((g >> 8) + (b >> 8) + 1 >> 1) << 8 | ((g & 255) + (b & 255) + 1 >> 1)).astype(np.uint16)
        check(name, got, jpeg_of(h, finish(g, film(h, ev))), ev)
        print(f"  {name}: map 1456 x {gh}", flush=True)
    for drive in (1, 5):
        assert p.take(street, drive=drive, raw=0, uncorrected=True) is None and p.why() == (14, 1), p.why()
    print("  a series without RAW files: ordinary photos, and the camera says so")
    said = p.why()
    for size in (0, 1, 2):
        p.g.expose(street, size=size, raw=1); p.g.u8(JOB + 0xD46, 0x16); p.g.note(film=12)      # as stock marks a photo that is a RAW file only (0x022E9354)
        p.g.release()
        assert not [r for r in p.g.rows() if r[0] == 0x111 | 0x2B << 16 | 0x5F << 24], "no JPEG, so nobody needs a map"
        p.g.finish()
    assert p.why() == said, "and nothing to say about it"
    print("  a RAW file only: no map, no memory taken")


def full(p, h):
    """Too much texture for 2 MB, or no room behind the photo: an eighth, and then the ordinary photo."""
    snow = scene("snow", 8)
    cells = library_cells(h, snow, 4)
    lut = film(h, 199)
    assert not jpeg_of(h, finish(cells, lut)), "this one must be too big"
    small = jpeg_of(h, finish(halved(cells), lut))
    got = p.take(snow, film=1); check("too big", got, small, 199)
    print(f"  snow with grain: map 1456 x 1092, {len(small)} bytes", flush=True)
    street = scene("street", 9)
    lut = film(h, 300)
    codes = finish(halved(library_cells(h, street, 4)), lut)
    maps = [jpeg_of(h, finish(library_cells(h, street, 4), lut)), jpeg_of(h, codes)]
    while codes.shape[1] > 182:
        codes = smaller(codes); maps.append(jpeg_of(h, codes))
    n = len(photo_file(11648, 8736))
    for i, want in enumerate(maps):
        got = p.take(street, cap=n + len(want) + 1024); check(("just enough", i), got, want, 300)
        got = p.take(street, cap=n + len(want) + 1023)
        if i + 1 < len(maps): check(("not enough", i), got, maps[i + 1], 300)
        else: assert got is None, "no room at all: the ordinary photo"
    print("  room behind the photo for " + ", ".join(str(len(m)) for m in maps) + " bytes and one less each time: maps of 2912 to 182 cells across", flush=True)
    said = p.why()
    assert said == (47, 1), said
    # the same for a map of R6.3: in a series, with a shape whose counts are odd
    c = library_cells(h, street, 8)[:, (1456 - 1274) // 2:][:, :1274]
    codes = finish(c, lut); maps = [jpeg_of(h, codes)]
    while codes.shape[1] > 182:
        codes = smaller(codes); maps.append(jpeg_of(h, codes))
    n = len(photo_file(10192, 8736))
    for i, want in enumerate(maps):
        got = p.take(street, shape=6, drive=1, cap=n + len(want) + 1024); check(("a series, just enough", i), got, want, 300)
        got = p.take(street, shape=6, drive=1, cap=n + len(want) + 1023)
        if i + 1 < len(maps): check(("a series, not enough", i), got, maps[i + 1], 300)
        else: assert got is None
    print("  a series, 7:6: " + ", ".join("%d x %d" % Image.open(io.BytesIO(m)).size for m in maps), flush=True)


def pool(p, h, which=None):
    """Stock's memory has no 16 MB block left: the map is made in memory of our own, with fewer cells where it would be too long."""
    street, dusk, snow = (scene(k, 21) for k in ("street", "dusk", "snow"))
    p.g.none = 1
    cases = [("4:3", street, {}), ("dusk, 3:2", dusk, dict(shape=1)), ("16:9, 1.1 x", street, dict(shape=2, window=10592)), ("1:1, DR400", street, dict(shape=3, dr=3)),
             ("65:24", street, dict(shape=4)), ("21:9", street, dict(shape=2, wide=1)), ("5:4, 2.5 x", dusk, dict(shape=5, window=4656)), ("7:6", street, dict(shape=6)),
             ("size M, 3:2", street, dict(size=1, shape=1)), ("size S", street, dict(size=2)), ("a series", street, dict(drive=1)), ("not noted", street, dict(noted=False)),
             ("a 135 roll", street, dict(window=9552, shape=1, roll=roll_word(7, 1, date=0))), ("RAW in the low group", street, dict(group=0)), ("snow with grain", snow, {}),
             ("snow, a 135 roll", snow, dict(window=9552, shape=1, roll=roll_word(25, 1, date=0))), ("snow, size S, 1:1", snow, dict(size=2, shape=3))]
    for i, (name, plane, how) in enumerate(cases):
        if which is not None and i not in which: continue
        if how.get("noted") is False: p.g.u32(p.g.sym["g_r64_roll"], 0); p.g.u32(p.g.sym["s_next"], 0)
        number = how["roll"] & 63 if "roll" in how else 5
        got = p.take(plane, **({} if "roll" in how or "noted" in how else {"film": 5}), **how)
        if "noted" in how: number = 5; p.g.film = 0
        ev = EV[number]
        want = without_block(h, plane, how.get("size", 0), p.size, how.get("window", 0), film(h, ev), {3: 2}.get(how.get("dr"), 0), down(0) if "wide" in how else 0)
        check(name, got, want, ev)
        print(f"  {name}: map {'%d x %d' % Image.open(io.BytesIO(want)).size}, {len(want)} bytes", flush=True)


def means(jpeg):
    """The mean of each 8 x 8 block of a gray JPEG, read with the tables that it brings."""
    tables, p = {}, 2
    while jpeg[p + 1] != 0xDA:
        n = int.from_bytes(jpeg[p + 2:p + 4], "big"); d = jpeg[p + 4:p + 2 + n]
        if jpeg[p + 1] == 0xDB: step = d[1]
        elif jpeg[p + 1] == 0xC0: high, wide = struct.unpack(">HH", d[1:5])
        elif jpeg[p + 1] == 0xC4:
            t, code, at = tables.setdefault(d[0] >> 4, {}), 0, 17
            for long in range(1, 17):
                for _ in range(d[long]): t[long, code] = d[at]; at += 1; code += 1
                code <<= 1
        p += 2 + n
    p += 2 + int.from_bytes(jpeg[p + 2:p + 4], "big")
    bits, at = "".join(f"{b:08b}" for b in jpeg[p:-2].replace(b"\xff\0", b"\xff")), 0

    def symbol(t):
        nonlocal at
        for n in range(1, 17):
            v = t.get((n, int(bits[at:at + n], 2)))
            if v is not None: at += n; return v
        raise AssertionError("no such code")
    out, dc = np.zeros(((high + 7) // 8, (wide + 7) // 8), np.uint8), 0
    for i in range(out.size):
        n = symbol(tables[0])
        if n:
            v = int(bits[at:at + n], 2); at += n
            dc += v if v >> n - 1 else v - (1 << n) + 1
        out.flat[i] = 128 + dc * step // 8
        k = 1
        while k < 64:
            s = symbol(tables[1])
            if not s: break
            at += s & 15; k += (s >> 4) + 1
        assert k <= 64
    assert 0 <= len(bits) - at < 8 and "0" not in bits[at:], "read to the end"
    return out


def behind(p, h):
    """A finished map, made without a block, and no room for it behind the photo: the means of its blocks, and only then the ordinary photo."""
    street, dusk, snow = (scene(k, 31) for k in ("street", "dusk", "snow"))
    p.g.none = 1
    for name, plane, how in (("4:3", street, {}), ("dusk, 3:2", dusk, dict(shape=1)), ("size M, 1:1, 1.5 x", street, dict(size=1, shape=3, window=7760)), ("snow with grain", snow, {}),
                             ("a 135 roll", street, dict(window=9552, shape=1, roll=roll_word(7, 1, date=1)))):
        number = how["roll"] & 63 if "roll" in how else 5
        film_of = {} if "roll" in how else {"film": 5}
        w, high = SIZES[how.get("size", 0)][how.get("shape", 0)]; n = len(photo_file(w, high))
        want = p.take(plane, cap=1 << 24, **film_of, **how)[0]                               # the parts pool and own compare this one
        less = means(want); size = Image.open(io.BytesIO(want)).size
        assert np.abs(np.array(Image.open(io.BytesIO(want)))[:less.shape[0] * 8 - 8, :less.shape[1] * 8 - 8].astype(int).reshape(less.shape[0] - 1, 8, less.shape[1] - 1, 8).mean((1, 3)) - less[:-1, :-1]).max() <= 1
        small = jpeg_of(h, less)
        assert len(small) < len(want) - 1 and less.std() > 1, (len(small), less.std())
        check((name, "just enough"), p.take(plane, cap=n + len(want) + 1024, **film_of, **how), want, EV[number])
        check((name, "one less"), p.take(plane, cap=n + len(want) + 1023, **film_of, **how), small, EV[number])
        check((name, "just enough again"), p.take(plane, cap=n + len(small) + 1024, **film_of, **how), small, EV[number])
        assert p.take(plane, cap=n + len(small) + 1023, **film_of, **how) is None and p.why() == (47, 1), p.why()
        print(f"  {name}: map {size[0]} x {size[1]}, {len(want)} bytes, and one of {less.shape[1]} x {less.shape[0]}, {len(small)} bytes", flush=True)


def own(p, h, which=None):
    """Without a block, what the camera does to the picture still counts: a printed date, a corrected lens, a crop and 14 bits. The map is
    byte for byte the one that a block gives at the same size."""
    street, dusk = scene("street", 22), scene("dusk", 23)
    cases = [("a 135 roll with a date", street, dict(window=9552, shape=1, roll=roll_word(7, 1, date=1))),
             ("a black and white 135 roll with a date, corrected lens", dusk, dict(window=9552, shape=1, lens=BARREL, roll=roll_word(27, 1, date=1))),
             ("1.3 x, 65:24, corrected lens", street, dict(lens=CUSHION, window=8960, shape=4, film=3)), ("size M, 1.5 x, DR200", street, dict(size=1, window=7760, dr=2, film=12))]
    for i, (name, plane, how) in enumerate(cases):
        if which is not None and i not in which: continue
        # A series has a map of this size. raw=0 because the date is only printed on a photo that is kept as a JPEG alone.
        p.g.none = 0; a = p.take(plane, drive=1, raw=0, **how); block = p.grid is not None
        date = p.raw != plane
        p.g.none = 1; b = p.take(plane, drive=1, raw=0, **how); c = p.take(plane, **how); p.g.none = 0
        assert block and p.grid is None and a == b == c, (name, len(a[0]), len(b[0]))
        assert bool(date.any()) == ("date" in name)
        print(f"  {name}: map {'%d x %d' % Image.open(io.BytesIO(a[0])).size}, {len(a[0])} bytes, the same three times", flush=True)
    for i, (name, plane, shift) in enumerate((("14 bits, on the scale of 16", street & 0xFFFC, 0), ("14 bits, at the bottom of the word", street >> 2, 2)), len(cases)):
        if which is not None and i not in which: continue
        p.g.none = 1; got = p.take(plane, film=14, bits=0x15); p.g.none = 0
        want = without_block(h, street & 0xFFFC, 0, p.size, 0, film(h, EV[14]))
        check(name, got, want, EV[14])
        print(f"  {name}", flush=True)


def waiting(p, h):
    """Photos that wait for the card without a block each: every one gets its own map, one that is never saved leaves nothing behind."""
    g = p.g; g.none = 1; lut = film(h, 300)
    small = lambda seed: np.roll(base, seed * 640, 1)
    base = scene("street", 30)
    w, high = SIZES[0][0]; old = photo_file(w, high)

    def made(plane, tag, time):
        raw = g.expose(plane, tag=tag, time=time); g.u8(JOB + 0xD46, 0); g.note(); g.release()
        if g.handle: raise AssertionError
        job, shot = g.get(JOB, 0x7000), g.shot
        g.give(tag, 0x1B, 1, 0); g.shot = None
        return job, shot

    def saved(photo):
        g.put(JOB, photo[0]); g.shot = photo[1]
        new = g.store(old); g.shot = None
        return gain_part(old, new) if new != old else None
    want = {n: without_block(h, small(n), 0, (w, high), 0, lut) for n in range(6)}
    assert len(set(want.values())) == 6
    photos = [made(small(n), 0x100 + n, "2026:12:26 15:04:%02d" % n) for n in range(4)]
    for n in (0, 1, 2, 3): check(("in turn", n), saved(photos[n]), want[n], 300)
    print("  four photos of a series, saved in turn", flush=True)
    photos = [made(small(n), 0x100 + n, "2026:12:26 15:05:%02d" % n) for n in range(5)]
    assert saved(photos[0]) is None, "the fifth one takes the place of the oldest"
    for n in (1, 2, 3, 4): check(("five", n), saved(photos[n]), want[n], 300)
    print("  one too many: the oldest stays without a map", flush=True)
    for n in range(9):                                      # nobody saves these
        made(small(n % 6), 0x300, "2026:12:26 15:06:%02d" % n)
    check("after nine lost ones", saved(made(small(5), 0x300, "2026:12:26 15:07:00")), want[5], 300)
    made(small(1), 0x111, "2026:12:26 15:08:00"); g.hdr = 0
    assert saved(made(small(2), 0x111, "2026:12:26 15:08:01")) is None, "HDR off"
    g.hdr = 3; made(small(1), 0x111, "2026:12:26 15:09:00"); g.none = 0
    got = saved(made(small(2), 0x111, "2026:12:26 15:09:01"))
    assert Image.open(io.BytesIO(got[0])).size == (2912, 2184), "its own map from a block"
    print("  photos that were never saved, HDR off after one, and a block after one", flush=True)
    # stock's memory really is full: every 16 MB block has an owner when the RAW picture is given back
    raw = g.expose(small(3), tag=0x111, group=1); g.u8(JOB + 0xD46, 0); g.note()
    taken = []
    for group in range(4):
        while g.unused(group): taken.append((0x1000 + len(taken), group)); g.take(taken[-1][0], 0x2B, 0x33, 1 << 24, group)
    g.release()
    assert not [r for r in g.rows() if r[0] >> 24 == 0x5F] and len(taken) > 60, len(taken)
    g.give([t for t, group in taken if group == 2][0], 0x2B, 0x33, 0)
    new = g.store(old); g.finish()
    check("no block left", gain_part(old, new), want[3], 300)
    print(f"  {len(taken)} blocks in use and none left", flush=True)


def dates(p, h):
    """A printed date gets no gain and changes nothing else in the map."""
    dusk = scene("dusk", 10)
    for name, plane, roll in (("black and white, dusk", dusk, 25), ("colour, street", scene("street", 11), 7)):
        got = {d: p.take(plane, shape=1, window=9552, roll=roll_word(roll, 1, date=d)) for d in (0, 1)}
        printed = (p.raw != plane).any(0).nonzero()[0], (p.raw != plane).any(1).nonzero()[0]
        assert len(printed[0]) and got[1], "the date is there"
        a, b = (np.array(Image.open(io.BytesIO(got[d][0]))).astype(int) for d in (0, 1))
        assert a.shape == b.shape
        x, y = place(11648, 7768, 0, 9552, FLAT, 2912)
        box = (x > printed[0][0] - 5832 - 40) & (x < printed[0][-1] - 5832 + 40) & (y > printed[1][0] - 4374 - 40) & (y < printed[1][-1] - 4374 + 40)
        assert np.abs(a - b)[~box].max() <= 1, (name, np.abs(a - b)[~box].max())
        inner = (x > printed[0][0] - 5832) & (x < printed[0][-1] - 5832) & (y > printed[1][0] - 4374) & (y < printed[1][-1] - 4374)
        assert b[inner].max() <= 1, (name, b[inner].max())
        print(f"  {name}: {box.mean():.2%} of the map around the date, codes there at most {b[inner].max()}", flush=True)


def gone(p, h):
    """The memory of the photo goes away, or its lock never comes: an ordinary photo, and nothing written after that."""
    g, street = p.g, scene("street", 12)
    count = [0]

    def after(n):
        def step():
            count[0] += 1
            if count[0] == n:
                g.stolen = None
                state["block"] = g.memory(block()).copy(); g.u32(0x01CBF4D8, 0)
        return step

    def block():
        r = [r for r in g.rows() if r[0] == 0x111 | 0x2B << 16 | 0x5F << 24]
        return int(r[0][5]) << 32 | int(r[0][4])
    state = {}
    for n in (3, 1100):
        count[0] = 0
        assert p.take(street, group=0, before=lambda: setattr(g, "stolen", after(n))) is None
        assert count[0] == n
        g.u32(0x01CBF4D8, 0x2000)
    print("  RAW memory taken away in the first step, twice", flush=True)
    small = without_block(h, street, 0, SIZES[0][0], 0, film(h, 300))      # made without a block, and without the lock
    check("no lock for 200 ms", p.take(street, before=lambda: setattr(g, "busy", 1)), small, 300)
    assert p.take(street, before=lambda: setattr(g, "busy", 10 ** 6)) is None and p.why() == (51, 1)
    g.busy = 0
    got = p.take(street, before=lambda: setattr(g, "late", 30))
    assert Image.open(io.BytesIO(got[0])).size == (2912, 2184) and not g.late
    check("late every time, more than a second in all", p.take(street, before=lambda: setattr(g, "late", 10 ** 6)), small, 300)
    g.late = 0
    print("  a lock that never comes, one that comes a little late, and one that always does", flush=True)

    def ours(n):
        def step():
            count[0] += 1
            if count[0] == n:                               # stock has given our block to another photo, the RAW picture is still there
                g.stolen = None
                rows = [g.get(0x0399FBD0 + 56 * i, 56) for i in range(g.w32(0x039A6D3C))]
                i, = [i for i, r in enumerate(rows) if r[:4] == struct.pack("<I", 0x111 | 0x2B << 16 | 0x5F << 24)]
                rows.append(struct.pack("<I", 0x112 | 0x2B << 16 | 0x21 << 24) + rows.pop(i)[4:])       # stock leaves no gaps
                g.put(0x0399FBD0, b"".join(rows))
        return step
    for n in (9, 1500):
        count[0] = 0
        got = p.take(street, before=lambda: setattr(g, "stolen", ours(n)))
        assert count[0] == n and got, (n, count[0], p.why())
        check(("our block went away", n), got, small, 300)
        g.give(0x112, 0x2B, 0x21, 0)
        assert not len(g.rows())
    print("  our block taken away in the first step, twice", flush=True)
    g.hdr = 0; assert p.take(street) is None; g.hdr = 3
    assert p.take(street, play=1) is None and p.take(street, native35=1) is None
    print("  HDR off, a conversion in Playback and the 35 mm format of the camera", flush=True)


def plain(p, h):
    """Ordinary photos with HDR on are counted and told, each one once. A photo that is no still of ours, or without HDR, is not."""
    g, street = p.g, scene("street", 15)
    frames = lambda: g.w32(g.sym["g_pro_uhdr_log"] + 16 + 516)                              # noqa: E731
    roll = roll_word(25, 1, date=0)
    small = np.zeros((8749, 11808), "<u2"); small[:] = 4200

    def unhook():
        """Stock gives its window back somewhere else than at the place we know."""
        g.u32(TAGS + 16, g.w32(JOB + 0x3C)); assert g.call(0x02313520, g.handle, TAGS + 16) == 0; g.handle = 0

    def never(jpeg, mode=0x23, **more):
        """Stock never came to the first step with this one: no window of the RAW picture, or no RAW picture in its list."""
        g.expose(small, **more); g.u8(JOB + 0xD46, 0); g.note(roll=roll); g.u8(JOB + 0x8CC, mode)
        unhook()
        before = p.log(1), frames()
        out = g.store(jpeg)
        g.finish()
        assert ordinary(jpeg, out, 0 if "play" in more else 25)
        return p.log(1) - before[0], frames() - before[1]
    w, high = SIZES[0][0]; one, two = photo_file(w, high), photo_file(w, high) + bytes(64)
    assert never(one) == (1, 1) and p.why()[0] == 33, p.why()
    assert never(one) == (0, 0), "the same photo once more after a card error"
    assert never(two) == (1, 1) and p.why()[0] == 33
    for how in (dict(play=1), dict(mode=0x2C), dict(mode=0x19)): assert never(one, **how) == (0, 0), how
    g.hdr = 0; assert never(one) == (0, 0); g.hdr = 3
    print("  a photo that never came through the first step, one saved twice, a conversion, other modes and HDR off", flush=True)
    got = p.take(street, roll=roll, shape=1, window=9552)
    assert got and p.told == 0
    again = p.new
    g.expose(small); g.u8(JOB + 0xD46, 0); g.note(roll=roll); unhook()                      # the card refused it: stock saves the longer file again
    n = p.log(1), frames(); assert g.store(again) == again and (p.log(1), frames()) == n; g.finish()    # with the name in it already
    print("  an HDR photo that is saved twice", flush=True)
    # A mount adapter with distortion, for a lens with contacts and without: stock moves the picture for both.
    for none, mount, dist, there in ((0, 1, 3, 0), (0, 3, 6, 0), (1, 1, 1, 0), (1, 2, 5, 0), (0, 1, 0, 1), (1, 0, 3, 1)):
        before = frames()
        def adapter(): g.u8(JOB + 0x944, none); g.u8(JOB + 0x5D68, mount); g.u8(JOB + 0x5D69, dist)         # noqa: E306,B023
        got = p.take(street, before=adapter, roll=roll, shape=1, window=9552, drive=there)   # a series has the smaller map: quicker
        assert bool(got) == bool(there) and (there or p.why() == (3, 1)) and frames() - before == 1 - there, (none, mount, dist, p.why())
    adapter = lambda: (g.u8(JOB + 0x5D68, 1), g.u8(JOB + 0x5D69, 1))                        # noqa: E731
    before = frames()
    p.take(street, before=adapter); assert p.why() == (3, 1) and frames() == before, "without a roll it counts as no frame"
    print("  distortion of a mount adapter", flush=True)


def effort(p, h):
    """ARM instructions of both steps, next to what R6.3 needs for its map."""
    g = p.g
    with tempfile.TemporaryDirectory() as tmp:
        source, helper = Path(tmp) / "count.c", Path(tmp) / "count.dylib"
        source.write_text("#include <stdint.h>\nuint64_t n; void count(void *u, uint64_t a, uint32_t s, void *d) { n += s / 4; }")
        subprocess.run(["clang", "-O2", "-fPIC", "-dynamiclib" if sys.platform == "darwin" else "-shared", "-o", helper, source], check=True)
        helper = C.CDLL(str(helper))
    total, k, first = C.c_uint64.in_dll(helper, "n"), C.c_size_t(), [0]
    g.ok(g.lib.uc_hook_add(g.uc, C.byref(k), 8, C.cast(helper.count, C.c_void_p), None, 1, 0))
    old = g.store
    def store(*a, **b):
        first[0], total.value = total.value, 0
        return old(*a, **b)
    g.store = store
    street, snow = scene("street", 13), scene("snow", 14)
    for name, plane, how in (("R6.3's, for a series", street, dict(drive=1)), ("a quarter", street, {}), ("a quarter, corrected lens", street, dict(lens=BARREL)),
                             ("a 135 roll", street, dict(window=9552, shape=1, roll=roll_word(7, 1, date=0))), ("snow with grain, a quarter and then an eighth", snow, {}),
                             ("the same in a series", snow, dict(drive=1))):
        def before(): total.value = 0
        got = p.take(plane, before=before, **how)
        print(f"  {name}: {first[0] / 1e6:.0f} M at the RAW release, {total.value / 1e6:.0f} M at the save, {len(got[0])} bytes", flush=True)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("card", type=Path)
    a.add_argument("--stock-ram", type=Path, required=True)
    a.add_argument("--lib", required=True)
    a.add_argument("--host64", type=Path, help="Optional external R6.4 reference checkout")
    a.add_argument("--slot", default="a")
    a.add_argument("--library", help="gain_host.c and the R6.4 library, compiled before")
    a.add_argument("--part", default="shapes,scenes,crops,series,full,pool,behind,own,waiting,dates,gone,plain")
    a.add_argument("--only", default="", help="numbers of shapes or crops")
    a = a.parse_args()
    assert hashlib.sha256(a.stock_ram.read_bytes()).hexdigest() == "126cddb9e752e3c59fe5cf28435f3b89c4b0913d3006f90e4ba9b778f119fd5b", "RAM image of 2.13"
    only = [int(v) for v in a.only.split(",")] if a.only else None
    from tests.photo_guest import frame_budget
    with frame_budget(), tempfile.TemporaryDirectory() as tmp:
        h = host(tmp, a.host64, a.library)
        for part in a.part.split(","):
            p = Photo(library(a.lib, tmp), a)
            try:
                print(part, flush=True)
                if part in ("shapes", "crops", "pool", "own") and only is not None: {"shapes": shapes, "crops": crops, "pool": pool, "own": own}[part](p, h, only)
                else: {"shapes": shapes, "scenes": scenes, "crops": crops, "series": series, "full": full, "pool": pool, "behind": behind, "own": own, "waiting": waiting, "dates": dates, "gone": gone, "plain": plain, "effort": effort}[part](p, h)
            finally:
                # Every group creates its own guest mappings and callbacks.
                # Release them even on a failed assertion, before the next RAW.
                p.g.lib.uc_close.argtypes=[C.c_void_p]
                p.g.ok(p.g.lib.uc_close(p.g.uc))
                del p
                gc.collect()
    print("PASS slot", a.slot, a.part)


if __name__ == "__main__":
    main()

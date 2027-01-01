"""21:9 out of the finished 16:9 JPEG, as packaged.

  python3 tests/replay_wide.py CARD_DIR --stock-ram RAM --lib LIBUNICORN [--slot a] [--part cuts,refused,trouble,copies] [--photo FILE.JPG ...]

cuts     real JPEGs of L, M and S, at both places of the job: the result has the bytes that a second program makes, and every line of
         it decodes to what that line is in the 16:9 photo
refused  whatever is not exactly stock's 16:9 photo stays as it is, every byte and its length
copies   an ISO, white balance or film simulation bracket is one exposure: stock's own code copies the first record for the other two
         photos, and all three keep the same crop, film and 21:9, whatever was in these records before
trouble  a lock that is late, a photo that loses its memory, a card error after which stock saves again
--photo  a full-size photo of the camera itself: it is made 16:9 first, then the same comparison. Such files stay on this computer

The packaged code runs with stock's own memory pool and window mapper. SPDX-License-Identifier: GPL-2.0-only
"""
import argparse
import io
import re
import struct
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.isp_guest import STACK, STOP, library  # noqa: E402
from tests.photo_guest import JOB, TAGS, Camera  # noqa: E402
from tests.replay_name import tiff  # noqa: E402

Image.MAX_IMAGE_PIXELS = None
#      width, height of 16:9, rows of blocks that go at the top, rows that stay
CUT = {0: (11648, 6552, 96, 624), 1: (8256, 4640, 72, 441), 2: (4000, 2248, 32, 214)}
MARK = re.compile(rb"\xff[\xd0-\xd7]")


def lines(size): return 8 * CUT[size][3]
def down(size): return 8 * CUT[size][2] + 4 * CUT[size][3] - CUT[size][1] // 2            # middle of the photo below the middle of the frame


def segment(mark, data): return bytes((0xFF, mark)) + struct.pack(">H", len(data) + 2) + data
def head(w, h, focus=None): return b"\xff\xd8" + segment(0xE1, b"Exif\0\0" + tiff(width=w, height=h, focus=focus))


def scan(data):
    """Where the compressed data begins, and where the height is."""
    at, sof = 2, 0
    while True:
        assert data[at] == 0xFF
        mark, n = data[at + 1], struct.unpack(">H", data[at + 2:at + 4])[0]
        if mark == 0xC0: sof = at + 5
        at += 2 + n
        if mark == 0xDA: return at, sof


def rows(data, across, top, count):
    """The second program: take the data apart at its marks, keep whole rows of blocks, count the marks from 0 again."""
    at, sof = scan(data)
    parts = MARK.split(data[at:-2])
    a, b = top * across // 4, (top + count) * across // 4
    assert not top * across % 4 and not (top + count) * across % 4
    body = b"".join(p + bytes((0xFF, 0xD0 + i % 8)) for i, p in enumerate(parts[a:b]))[:-2]
    return len(parts), body + b"\xff\xd9", at, sof


def marked(size, extra=b"", seed=1, focus=None):
    """A small file with the right build and nothing to look at: every piece between two marks has bytes of its own."""
    w, h, _, _ = CUT[size]
    n = (w // 16 * (h // 8) + 3) // 4
    r = np.random.default_rng(seed)
    noise = r.integers(1, 255, (n, 5), np.uint8)
    noise[:, 0] = np.arange(n) % 251
    body = np.empty((n, 7), np.uint8); body[:, :5] = noise; body[:, 5] = 0xFF; body[:, 6] = 0xD0 + np.arange(n) % 8
    return (head(w, h, focus) + extra + segment(0xDB, bytes(65)) + segment(0xDD, b"\0\4") + sof(w, h) +
            segment(0xDA, bytes((3, 1, 0, 2, 0, 3, 0, 0, 63, 0))) + body.tobytes()[:-2] + b"\xff\xd9")


def sof(w, h, first=0x21): return segment(0xC0, struct.pack(">BHHB", 8, h, w, 3) + bytes((1, first, 0, 2, 0x11, 0, 3, 0x11, 0)))


def cut(data, size, focus=None):
    """What a file of marked() or picture() should become."""
    w, h, top, count = CUT[size]
    n, body, at, _ = rows(data, w // 16, top, count)
    assert n == (w // 16 * (h // 8) + 3) // 4
    y = focus and (focus[0], min(max(focus[1] - 8 * top, 0), 8 * count - 1))
    old, new = head(w, h, focus), head(w, 8 * count, y)
    assert data.startswith(old) and len(old) == len(new)
    rest = data[len(old):at]
    where = rest.index(b"\xff\xc0")
    return new + rest[:where + 5] + struct.pack(">H", 8 * count) + rest[where + 7:] + body


def picture(size, seed, quality=80, grey=False, focus=None):
    """A photo as Pillow compresses it: 4:2:2, a mark after every four blocks."""
    w, h, _, _ = CUT[size]
    r = np.random.default_rng(seed)
    y, x = np.mgrid[0:h // 8, 0:w // 8].astype(np.float32)
    small = np.stack([128 + 100 * np.sin(x / 37 + seed) * np.cos(y / 23), 255 * y / (h // 8), 128 + 90 * np.sin((x + 2 * y) / 61)], -1)
    for _ in range(80):
        cx, cy = r.integers(0, w // 8 - 40), r.integers(0, h // 8 - 40)
        small[cy:cy + r.integers(4, 40), cx:cx + r.integers(4, 40)] = r.integers(0, 256, 3)
    full = np.asarray(Image.fromarray(small.astype(np.uint8)).resize((w, h), Image.Resampling.BICUBIC)).astype(np.int16)
    full = np.clip(full + r.integers(-9, 10, (h, w, 1), dtype=np.int16), 0, 255).astype(np.uint8)
    full[:, ::max(w // 7, 1)] = 255
    im = Image.fromarray(full); im = im.convert("L") if grey else im
    out = io.BytesIO()
    im.save(out, "JPEG", quality=quality, restart_marker_blocks=4, **({} if grey else {"subsampling": 1}))
    out = out.getvalue()
    return head(w, h, focus) + out[out.index(b"\xff\xdb"):]


def pixels(data):
    im = Image.open(io.BytesIO(data)); im.load()
    return np.asarray(im)


class Wide(Camera):
    """Files as large as those of the camera."""
    def __init__(self, uc, a):
        super().__init__(uc, a.stock_ram.read_bytes(), a.card, a.slot)
        self.cleaned = []
        self.on(0x59224, lambda p, n, *_: (self.cleaned.append((p, n)), 0)[1])

    def _window(self, va, n, pa):
        assert n and not (n | pa) & 0xFFFFFF, (hex(n), hex(pa))
        assert all(va + n <= a or a + s <= va for a, (s, _) in self.windows.items())
        self.view = va
        self._show(va, n, pa)

    def ready(self, data, size, part=1, wide=1, shape=2, quality=2, group=1, before=None, **bytes_at):
        """Stock has compressed a photo. Its settings were noted when it was taken."""
        g = self
        g.put(JOB, bytes(0x7000)); g.u32(JOB + 0x2C, 0x111); g.u32(JOB + 0x34, 1)
        for at, v in {0x8D8: size, 0xD46: size, 0x8DA: shape, 0x8E1: quality, 0x8CC: 0x23, 0x959: 1, 0xCD9: 1}.items(): g.u8(JOB + at, v)
        g.call(g.sym["gfx_r64_wide_use"], wide)
        g.note()
        self.part, self.at = part, JOB + 0x41B0 + part * 0x270
        self.block = (len(data) + 0xFFFFFF) & ~0xFFFFFF
        r = g.take(0x111, 0x2B, 0x22 - part, self.block, group)
        self.view = int(r[5]) << 32 | int(r[4])             # low memory needs no window
        self.room = g.memory(self.view)[:self.block]
        self.room[:] = 0x77
        self.room[:len(data)] = np.frombuffer(data, np.uint8)
        g.put(self.at, struct.pack("<4I", int(r[4]), int(r[5]), len(data), 0) + bytes(0x20))
        for at, v in bytes_at.get("job", {}).items(): g.u8(JOB + at, v)
        if before: before()
        return self

    def go(self):
        g, old = self, self.room.copy()
        g.cleaned.clear()
        rows = len(g.rows())
        assert g.run(g.sym["gfx_r64_cut"], STOP, (JOB, self.part), 0) is not None
        assert not g.locks and not [v for v in g.windows if v >= 0x80000000], "all given back"
        n = g.w32(self.at + 8)
        self.gone_rows = rows - len(g.rows())
        # what was changed was also written out of the cache
        changed = np.flatnonzero(old != self.room)
        if len(changed):
            seen = np.zeros(self.block, bool)
            for p, k in g.cleaned: seen[p - self.view:][:k] = True
            assert seen[changed].all(), "a changed byte stays in the cache"
        return bytes(self.room[:n])

    def done(self):
        self.give(0x111, 0x2B, 0x22 - self.part, 0)


def says(g): return g.call(g.sym["gfx_r64_uncut"], JOB)


def cuts(g):
    for size in range(3):
        for part, grey, focus in ((1, 0, (3000, 1000)), (0, 1, (12, 3))) if size else ((1, 0, (5823, 3275)),):
            old = picture(size, 3 + size + part, grey=bool(grey), focus=focus)
            g.ready(old, size, part)
            assert says(g) == 1
            new = g.go()
            if grey: want = None                            # one colour: other blocks, checked by its lines
            else: assert new == cut(old, size, focus), (size, len(old), len(new))
            a, b = pixels(old), pixels(new)
            w, h, top, count = CUT[size]
            assert b.shape[:2] == (8 * count, w) and (b == a[8 * top:8 * (top + count)]).all()
            assert says(g) == 0
            assert g.r8(JOB + 0xCD9) == 0, "stock's transfer to a phone stops with an error at a photo of this shape"
            assert g.go() == new, "once"
            g.done()
            print(f"  {w} x {h} to {w} x {8 * count}, place {part}{', one colour' if grey else ''}: {len(old)} bytes to {len(new)}, every line the same", flush=True)
    for size in range(3):                                   # the focus point at the edges
        for y in (0, 8 * CUT[size][2] - 1, 8 * CUT[size][2], 8 * (CUT[size][2] + CUT[size][3]), CUT[size][1] - 1):
            old = marked(size, focus=(7, y))
            g.ready(old, size); assert g.go() == cut(old, size, (7, y)); g.done()
    old = marked(0)
    for group in range(4):
        g.ready(old, 0, group=group); assert g.go() == cut(old, 0); g.done()
    print("  the focus point stays on its place, all four memory groups")


def refused(g):
    good = marked(0, focus=(5, 3000)); at, sof_at = scan(good)
    w, h = CUT[0][:2]
    def swap(a, b, data=good):
        assert data.count(a) == 1 and len(a) == len(b); return data.replace(a, b)
    def poke(where, value): return good[:where] + bytes((value,)) + good[where + 1:]
    marks = [m.start() + at for m in MARK.finditer(good[at:-2])]
    first, last = CUT[0][2] * 182, (CUT[0][2] + CUT[0][3]) * 182
    exif = good.index(struct.pack("<HHII", 0xA003, 4, 1, h))
    dri = good.index(b"\xff\xdd\0\4\0\4")
    cases = {
        "not chosen": (good, dict(wide=0)), "a computer has its size": (good, dict(job={0x958: 1})), "made in Playback": (good, dict(job={0x935: 1})),
        "stock skips it": (good, dict(job={0x4197: 1})), "saved in another way": (good, dict(job={0x4171: 1})), "the other flag": (good, dict(job={0x4198: 1})),
        "in two pieces": (good, dict(job={0x41B0 + 0x270 + 0x18: 1})), "another shape": (good, dict(shape=4)), "the 35 mm size": (good, dict(job={0x8D8: 4})),
        "a mark every 8 blocks": (poke(dri + 5, 8), {}), "no word about marks": (swap(b"\xff\xdd\0\4\0\4", b"\xff\xfe\0\4\0\4"), {}),
        "another height": (poke(sof_at + 1, h + 8 & 255), {}), "another width": (poke(sof_at + 3, w + 16 & 255), {}),
        "4:2:0": (poke(sof_at + 6, 0x22), {}), "4:4:4": (poke(sof_at + 6, 0x11), {}), "progressive": (poke(sof_at - 4, 0xC2), {}),
        "12 bits": (poke(sof_at - 1, 12), {}), "EXIF has another height": (poke(exif + 8, h + 8 & 255), {}), "EXIF in short numbers": (poke(exif, 4), {}),
        "no EXIF": (poke(3, 0xE2), {}), "no end": (good[:-1] + b"\xd8", {}),
        "a wrong mark above": (poke(marks[first // 2] + 1, 0xD0 + (first // 2 + 1) % 8), {}), "a wrong mark at the first line": (poke(marks[first - 1] + 1, 0xD0), {}),
        "a wrong mark at the last line": (poke(marks[last - 1] + 1, 0xD0), {}), "a wrong mark below": (poke(marks[-1] + 1, 0xD0 + len(marks) % 8), {}),
        "something else above": (poke(marks[5] + 1, 0xFE), {}), "something else below": (poke(marks[-9] + 1, 0xDC), {}),
        "a mark too few above": (good[:marks[9]] + good[marks[10]:], {}), "a mark too few below": (good[:marks[last + 9]] + good[marks[last + 10]:], {}),
        "ends early": (good[:marks[40]] + b"\xff\xd9" + bytes(90000), {}), "only its head": (good[:at], {}),
        "too long for its place": (good, dict(before=lambda: g.u32(g.at + 8, 0x4000001))), "not where the job says": (good, dict(before=lambda: g.u32(g.at, g.w32(g.at) + 0x1000000))),
        "nothing there": (good, dict(before=lambda: g.u32(g.at + 8, 0))),
    }
    for name, (data, how) in cases.items():
        g.ready(data, 0, **how)
        n, keep = g.w32(g.at + 8), g.room.copy()
        g.go()
        assert (g.room == keep).all() and g.w32(g.at + 8) == n and g.r8(JOB + 0xCD9) == 1, name
        if name not in ("not chosen", "made in Playback", "another shape", "the 35 mm size"): assert says(g) == 1, name
        g.done()
    g.ready(good, 0); assert g.go() == cut(good, 0, (5, 3000)), "and the good one is cut"
    g.done()
    print(f"  {len(cases)} other files stay as they are")


def trouble(g):
    old = marked(0); new = cut(old, 0)
    # the lock is late now and then, or not free for 4 s in the middle
    g.ready(old, 0); g.late = 20; assert g.go() == new and not g.late; g.done()
    pieces = [0]
    def busy():
        pieces[0] += 1
        if pieces[0] in (1, 7, 20): g.busy = 20
    g.ready(old, 0); g.stolen = busy; assert g.go() == new and pieces[0] > 20 and not g.busy; g.stolen = None; g.done()
    # never free from the start: nothing is touched
    g.ready(old, 0); g.busy = 10 ** 6; assert g.go() == old and says(g) == 1 and g.r8(JOB + 0xCD9) == 1; g.busy = 0; g.done()
    # stock takes the photo's memory away before we begin, or in the middle
    def away(): g.stolen = None; g.vanish(0x111, 0x2B, 0x22 - g.part)
    g.ready(old, 0, before=away); g.go(); assert g.w32(g.at + 8) == len(old) and (g.room[:len(old)] == np.frombuffer(old, np.uint8)).all() and says(g) == 1
    pieces[0] = 0
    def later():
        pieces[0] += 1
        if pieces[0] == 5: away()
    g.ready(old, 0); g.stolen = later
    was = g.room.copy(); g.go()
    assert g.w32(g.at + 8) == len(old) and says(g) == 1 and pieces[0] == 5 and g.r8(JOB + 0xCD9) == 1
    moved = np.flatnonzero(was != g.room)
    assert moved.max() < 0x20000 + 5 * 0x8000, "not one byte after it was gone"
    # below 2 GB, without stock's mark of a photo in work: these bytes are stock's own until they are saved
    mark = g.w32(0x01CBF4D8)
    g.ready(old, 0, group=0); g.u32(0x01CBF4D8, 0); assert g.go() == new; g.u32(0x01CBF4D8, mark); g.done()
    print("  a late lock, no lock, memory gone before and during the work, and no mark")


BRACKETS = {9: "ISO", 10: "white balance", 6: "film simulation"}                           # +0x8C8


def copies(a, lib):
    ram, records, size, frames, settings, frame = a.stock_ram.read_bytes(), 0x0A000000, 0x7680, 0x038E6D20, 0x0A800000, STACK + 0x800
    choices, count = ((0, 0, 0), (5824, 0, 4), (0, 1, 12), (4656, 1, 32)), 0                # the crop, 21:9, the film
    for kind in BRACKETS:
        for before in (None, *choices):
            for now in choices:
                g = Camera(lib, ram, a.card, a.slot)
                s, rec = g.sym, lambda i: records + i * size

                def note(i, how):
                    g.u32(s["s_next"], how[0]); g.call(s["gfx_r64_wide_use"], how[1]); g.film = how[2]
                    g.call(s["gfx_r64_photo"], rec(i))
                g.put(0x022DFA9C, struct.pack("<I", 0xE12FFF1E))                            # stock's text for an error
                g.u32(frames + 0x5898, records)
                for i in range(128): g.put(frames + 0xF8 + 8 * i, struct.pack("<iI", -1, 0))
                if before:                                  # a quick series took these three records, and gave them back
                    assert [g.call(0x022DFC0C) for _ in range(3)] == [0, 1, 2]
                    for i in range(3): note(i, before)
                    for i in range(3): g.u8(rec(i) + 0x7678, 0)
                assert g.call(0x022DFC0C) == 0
                j = rec(0)
                for at, v in {0x8C8: kind, 0x92B: 1, 0x8CC: 0x23, 0x8DA: 2 if now[1] else 0, 0x8D8: 0, 0x936: 1, 0x937: 2, 0x938: 3, 0x8E0: 1}.items():
                    g.u8(j + at, v)
                g.put(j + 0x3380, struct.pack("<H", 1)); g.u32(j + 0x2C, 0x111); g.u32(j + 0x34, 1); g.u32(j + 0x5420, 0x0A8F0000); g.u32(j + 0x53F4, 7)
                note(0, now)
                g.call(s["gfx_r64_wide_use"], 1 - now[1]); g.u32(s["s_next"], 7296)         # the owner goes on at once
                g.put(frames + 0xF8, struct.pack("<iI", 0, 1)); g.u8(frames + 0xBB40, 1); g.u32(frames + 0x504, 7)
                made = [0]                                  # stock's count of the photos in the series, which other code keeps
                g._watch(0x022D9004, lambda: (made.__setitem__(0, made[0] + 1), g.u32(0x038F1448, made[0])))
                for _ in range(2):                          # as at 0x022DA510 and 0x022DA514
                    g.u32(frames + 0xAE7CC, settings); g.u32(frames + 0xA768, settings); g.put(settings, bytes(0x100)); g.u32(0x038F1448, 0)
                    g.call(0x022D9CE4)
                assert [i for i in range(128) if g.r8(rec(i) + 0x7678)] == [0, 1, 2]
                want = (now[0] or 11648, now[1], now[2], CUT[0][3] * 8 * now[1])
                for i in range(3):
                    assert struct.unpack("<H", g.get(rec(i) + 0x3380, 2))[0] == i + 1 and g.r8(rec(i) + 0x8C8) == kind
                    g.put(frame - 0x34, struct.pack("<4I", 16, 12, 11648, 8736))
                    for r, v in ((71, rec(i)), (74, 0), (77, frame)): g.reg(r, v)
                    g.run(0x0229FA90, 0x0229F8F0)           # stock asks for the part of the picture
                    x, y, w, h = struct.unpack("<4I", g.get(frame - 0x34, 16))
                    got = (w, g.call(s["gfx_r64_uncut"], rec(i)), g.call(s["gfx_r64_film"], rec(i)), g.call(s["gfx_r64_wide_height"], rec(i), 0))
                    assert got == want, f"{BRACKETS[kind]} bracket after {before}, now {now}: photo {i + 1} has {got}, not {want}"
                    assert (x + w, y + h) == (16 + 11648, 12 + 8736)                        # in the middle: stock counts x and y in halves
                g.ok(lib.uc_close(g.uc))                    # an emulator that stays open keeps its memory
                count += 1
    print(f"  {count} brackets of one exposure: the three photos have the crop, the film and the 21:9 of the first")


def photo(g, path):
    """A photo of the camera, 4:3 and size L. Its first 16:9 rows that keep the marks in step stand in for a 16:9 photo."""
    data = path.read_bytes()
    at, sof_at = scan(data)
    assert struct.unpack(">2H", data[sof_at:sof_at + 4]) == (8736, 11648), "size L, 4:3"
    data = data[:data.index(b"\xff\xd9", at) + 2]           # without a gain map
    n, body, at, _ = rows(data, 728, 136, 819)
    assert n == 1092 * 182
    front = bytearray(data[:at]); front[sof_at:sof_at + 2] = struct.pack(">H", 6552)
    tall = front.index(struct.pack("<HHII", 0xA003, 4, 1, 8736)); front[tall + 8:tall + 12] = struct.pack("<I", 6552)
    old = bytes(front) + body
    g.ready(old, 0); new = g.go(); g.done()
    _, want, at2, sof2 = rows(old, 728, 96, 624)
    assert new[at:] == want and at2 == at
    changed = [i for i in range(at) if new[i] != old[i]]
    spot = front.index(struct.pack("<HHI", 0x1023, 3, 2)) + 10
    assert set(changed) <= {sof2, sof2 + 1, tall + 8, tall + 9, spot, spot + 1}, changed
    y = struct.unpack("<H", old[spot:spot + 2])[0]
    assert struct.unpack(">H", new[sof2:sof2 + 2]) == (4992,) and struct.unpack("<I", new[tall + 8:tall + 12]) == (4992,)
    assert struct.unpack("<H", new[spot:spot + 2]) == (min(max(y - 768, 0), 4991),)
    a, b = pixels(data)[8 * 136 + 768:][:4992], pixels(new)
    assert (a == b).all()
    print(f"  a photo of the camera: {len(old)} bytes to {len(new)}, every line the same", flush=True)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("card", type=Path)
    a.add_argument("--stock-ram", type=Path, required=True)
    a.add_argument("--lib", required=True)
    a.add_argument("--slot", default="a")
    a.add_argument("--part", default="cuts,refused,trouble,copies")
    a.add_argument("--photo", type=Path, nargs="*", default=[])
    a = a.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        lib = library(a.lib, tmp)
        g = Wide(lib, a)
        for part in filter(None, a.part.split(",")):
            if part == "copies": copies(a, lib)
            else: {"cuts": cuts, "refused": refused, "trouble": trouble}[part](g)
        for path in a.photo: photo(g, path)
    print("PASS slot", a.slot, a.part)


if __name__ == "__main__":
    main()

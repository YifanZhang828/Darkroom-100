"""The name of the film: into the JPEG, out of the EXIF part that stock reads, and onto the picture in Playback.

  python3 tests/replay_name.py CARD_DIR --stock-ram RAM --lib LIBUNICORN --library LIBROLL64 [--slot a] [--part written,read,screen]

The packaged code runs with stock's own memory pool, window mapper and EXIF entry. Modelled: the JPEG's header (as this camera
writes it), the display registers, the clock and stock's record of the picture on the screen.
SPDX-License-Identifier: GPL-2.0-only
"""
import argparse
import ctypes as C
import random
import re
import struct
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.isp_guest import Guest, library  # noqa: E402
from tests.photo_guest import JOB, Camera, roll_word  # noqa: E402
from tests.replay_series_note import CLOCK, FB, MENU, OTHER, PENDING, UI, Screen  # noqa: E402

BLOCK, FACTS, FACTS_AT, TOP_OF_RAM = 1 << 24, 0x03B7C56C, 0x07000000, 0x10000000
PARSE, PARSED, CTX, DISP, LAST = 0x011A8C74, 0x011A8C84, 0x07010000, 0x01CBFFD4, 0x01CC6424
BLANK = bytes(8) + b" " * 248


def directory(entries, base, extra):
    """One IFD at `base`. Longer values go behind it. Returns its bytes."""
    head, tail = struct.pack("<H", len(entries)), b""
    behind = base + 2 + 12 * len(entries) + 4
    for tag, kind, value in entries:
        if isinstance(value, int):
            head += struct.pack("<HHII", tag, kind, 1, value)
            continue
        size = len(value) // {2: 1, 7: 1, 3: 2, 4: 4, 5: 8}[kind]
        if len(value) <= 4: head += struct.pack("<HHI", tag, kind, size) + value.ljust(4, b"\0")
        else:
            head += struct.pack("<HHII", tag, kind, size, behind + len(tail))
            tail += value + b"\0" * (len(value) & 1)
    return head + struct.pack("<I", extra) + tail


def tiff(time="2026:12:26 15:04:05", comment=BLANK, generation=0, kind=7, size=65460, width=11648, height=8736, focus=None, offset=None):
    """The EXIF part of a JPEG of this camera: the entries that matter, and more."""
    maker = b"FUJIFILM" + struct.pack("<I", 12) + directory([(0x0000, 7, b"0130"), (0x0010, 2, b"FC A1234     592D32343531\0"), (0x1000, 2, b"FINE   \0"),
        *([(0x1023, 3, struct.pack("<2H", *focus))] if focus else []),
        (0x1400, 3, 1), (0x1401, 3, 0), (0x1431, 4, 0), (0x1436, 3, generation), (0x1438, 3, 0x46)], 12, 0)
    stamp = time.encode() + b"\0"
    first = [(0x010F, 2, b"FUJIFILM\0"), (0x0110, 2, b"GFX100S\0"), (0x0112, 3, 1), (0x0132, 2, stamp)]
    at = 8 + len(directory(first + [(0x8769, 4, 0)], 8, 0))
    inner = [(0x829A, 5, struct.pack("<2I", 1, 125)), (0x9003, 2, stamp), (0x9004, 2, stamp), (0x927C, 7, maker)]
    if offset is not None: inner.insert(3, (0x9011, 2, offset.encode('ascii') + b'\0'))
    if comment is not None: inner.append((0x9286, kind, comment))
    inner += [(0xA002, 4, width), (0xA003, 4, height)]
    data = struct.pack("<2sHI", b"II", 42, 8) + directory(first + [(0x8769, 4, at)], 8, 0)
    data += directory(inner, at, 0)
    return data.ljust(size, b"\0")


def label(lib, film):
    text = C.create_string_buffer(96)
    n = lib.gfx_film_caption(film, text, C.c_size_t(96))
    assert n
    return b"ASCII\0\0\0" + text.raw[:n].replace(b"GFX100S R6.4 /", b"GFX100S V3.30 /", 1)


def written(uc, a, lib):
    g = Camera(uc, a.stock_ram.read_bytes(), a.card, a.slot)
    caption = g.sym["gfx_r64_caption"]
    tail = random.Random(5).randbytes(300000)

    def jpeg(part, exif, tag=0x111):
        r = g.take(tag, 0x2B, 0x22 - part, BLOCK, 1)
        pa = int(r[5]) << 32 | int(r[4])
        data = b"\xff\xd8\xff\xe1" + struct.pack(">H", len(exif) + 8) + b"Exif\0\0" + exif + tail
        room = g.memory(pa)
        room[:] = 0x77
        room[:len(data)] = memoryview(data)
        at = JOB + 0x41B0 + part * 0x270
        g.put(at, struct.pack("<4I", int(r[4]), int(r[5]), len(data), 0))
        return room, data

    def photo(film, part=0, exif=None, play=0, before=None, roll=0):
        g.put(JOB, bytes(0x7000)); g.u32(JOB + 0x2C, 0x111); g.u32(JOB + 0x34, 1)
        g.note(film=film, roll=roll)
        g.u8(JOB + 0x935, play)
        room, data = jpeg(part, exif or tiff())
        if before: before(room)
        old = room[:BLOCK].copy()
        rows = len(g.rows())
        g.call(caption, JOB, part)
        assert not g.locks and len(g.rows()) == rows and not [v for v in g.windows if v >= 0x80000000], "all given back"
        new = room[:BLOCK].copy()
        g.give(0x111, 0x2B, 0x22 - part, 0)
        return old, new, data

    def same(what, *args, **more):
        old, new, _ = photo(*args, **more)
        assert (old == new).all(), what

    for film in range(1, 62):
        for part in ((0, 1) if film in (1, 12, 32, 33, 61) else (0,)):
            old, new, data = photo(film, part)
            at = data.index(BLANK)
            text = label(lib, film)
            assert bytes(new[at:at + 256]) == text.ljust(256, b"\0"), film
            assert (old[:at] == new[:at]).all() and (old[at + 256:] == new[at + 256:]).all()
    old, new, data = photo(3, roll=roll_word(25, 1))
    assert label(lib, 25) in bytes(new[:70000]), "the film of the roll"
    same("no film", 0)
    same("a RAW file converted in the camera", 12, play=1)
    same("a comment with text", 12, exif=tiff(comment=b"ASCII\0\0\0Hello".ljust(256, b" ")))
    same("one letter at its end", 12, exif=tiff(comment=BLANK[:-1] + b"x"))
    same("no comment", 12, exif=tiff(comment=None))
    same("a short comment", 12, exif=tiff(comment=BLANK[:40]))
    same("another type", 12, exif=tiff(kind=2))
    same("other byte order", 12, exif=b"MM\0*" + tiff()[4:])
    same("not a JPEG", 12, before=lambda room: room.__setitem__(1, 0))
    same("no EXIF first", 12, before=lambda room: room.__setitem__(3, 0xE2))
    same("not where the job says", 12, before=lambda room: g.u32(JOB + 0x41B0, g.w32(JOB + 0x41B0) + 0x1000000))
    cut = tiff(); at = cut.index(BLANK)
    same("a comment past the end", 12, exif=cut[:at + 200])
    # stock takes the memory back while we wait for its lock, or never gives the lock
    def gone(room): g.stolen = None; g.busy = 3; g.on(g.sym["gfx_r64_hold_take"], lambda *_: 1)
    same("the photo is gone", 12, before=gone)
    print("Written: all 61 names, nothing but the blank comment changes, and 13 cases that leave the file alone")


def reader(g):
    def seen(data):
        at = TOP_OF_RAM - len(data)                         # the first byte behind it is not there
        g.put(at, data)
        g.u32(CTX + 0x14, CTX + 0x100); g.u32(CTX + 0x13C, len(data))
        g.run(PARSE, PARSED, [at, CTX, 0x33, 0x44] + [0x1000 + i for i in range(4, 12)], 4_000_000)
        assert g.reg(66) == at and g.reg(67) == CTX and g.reg(71) == at and g.reg(70) == 0x1004, "stock's registers"

    def shown(time):
        g.u32(FACTS, FACTS_AT); g.put(FACTS_AT + 0x9D, time.encode()[:20].ljust(20, b"\0"))
        return g.call(g.sym["gfx_r64_shown"])
    return seen, shown


def text256(lib, film): return label(lib, film).ljust(256, b"\0")


def read(uc, a, lib):
    g = Guest(uc, a.stock_ram.read_bytes(), bytes(0x72000), a.card, a.slot)
    seen, shown = reader(g)
    time = lambda i: f"2026:12:26 15:{i // 60:02}:{i % 60:02}"
    assert shown(time(0)) == 0
    for film in range(1, 62):
        seen(tiff(time(film), text256(lib, film)))
        assert shown(time(film)) == film and shown(time(film + 1)) == 0
    for film in range(1, 62): assert shown(time(film)) == (film if film > 45 else 0), "the last 16"
    for i in range(40): seen(tiff(time(100 + i % 3), text256(lib, 5 + i % 3)))          # the same three again and again
    assert shown(time(61)) == 61 and [shown(time(100 + i)) for i in range(3)] == [5, 6, 7]
    seen(tiff(time(100))); assert shown(time(100)) == 5, "a file without a name changes nothing"
    seen(tiff(time(100), generation=128)); assert shown(time(100)) == 0, "a RAW conversion of the same second"
    seen(tiff(time(100), text256(lib, 5))); assert shown(time(100)) == 0
    seen(tiff(time(200), generation=128)); seen(tiff(time(200), text256(lib, 9))); assert shown(time(200)) == 0, "the other order"
    seen(tiff(time(210), generation=64)); seen(tiff(time(210), text256(lib, 9))); assert shown(time(210)) == 9, "64 is a photo"
    seen(tiff(time(220), text256(lib, 9))); seen(tiff(time(220), text256(lib, 10))); assert shown(time(220)) == 0, "two films"
    good = text256(lib, 12)
    for i, prior in enumerate((b"V3.0", b"R6.4", b"V3.1", b"V3.2", b"V3.21", b"V3.22", b"V3.23")):
        seen(tiff(time(230+i), good.replace(b"V3.30", prior)))
        assert shown(time(230+i)) == 12
    for p, suffix in enumerate((b" / PULL -1", b" / PUSH +1", b" / PUSH +2"), 1):
        tag = (good.rstrip(b"\0") + suffix + b"\0").ljust(256, b"\0")
        seen(tiff(time(240+p), tag))
        assert shown(time(240+p)) == 12 | (p << 6)
        seen(tiff(time(240+p), good))
        assert shown(time(240+p)) == 0, "ambiguous development at one instant"
    for name, bad in (("another version", good.replace(b"V3.30", b"V3.9")), ("wrong minor", good.replace(b"V3.30", b"V3.20")), ("wrong patch", good.replace(b"V3.30", b"V3.301")), ("future release", good.replace(b"V3.30", b"V3.24")),
                      ("another number", good.replace(b"Film 12", b"Film 13")),
                      ("film 0", good.replace(b"Film 12", b"Film 00")), ("film 33", good.replace(b"Film 12", b"Film 33")),
                      ("more behind it", good.replace(b"800T\0", b"800TX")), ("no mark", b"\0" * 8 + good[8:])):
        assert bad != good
        seen(tiff(time(300), bad)); assert shown(time(300)) == 0, name
    for bad in ("2026-12-26 15:05:00", "2026:12:26T15:05:00", "", "    :  :     :  :  "):
        seen(tiff(bad.ljust(19), good)); assert shown(bad) == 0, bad
    g.u32(FACTS, 0); assert g.call(g.sym["gfx_r64_shown"]) == 0
    # Damaged files: never outside of what stock read, and never a wrong name
    rnd, base = random.Random(64), tiff(time(400), good, size=0)
    seen(base); assert shown(time(400)) == 12
    for i in range(a.damaged):
        data = bytearray(base)
        for _ in range(rnd.randrange(1, 4)):
            at = rnd.randrange(len(data)) if rnd.random() < .3 else rnd.choice([m.start() for m in re.finditer(rb"[\x86\x7c\x03\x69\x36][\x92\x90\x87\x14]", bytes(data))]) + rnd.randrange(12)
            data[at % len(data)] = rnd.choice((0, 1, 7, 8, 0x7F, 0x80, 0xFF, rnd.randrange(256)))
        if rnd.random() < .3: data = data[:rnd.randrange(16, len(data))]
        seen(bytes(data))
        now = shown(time(400)); assert now in (0, 12)
        if not now:                                         # it was pushed out, or the damage made a conversion of it
            for k in range(16): seen(tiff(time(500 + k), good, size=0))
            seen(base); assert shown(time(400)) == 12
    print(f"Read: the picture's own name or none, after 16 others, conversions, odd texts and {a.damaged} damaged files")


class View(Screen):
    """What the display interrupt leaves in a picture memory: the box's place, its text and that nothing else changed."""
    def __init__(self, g, w, h, stride):
        super().__init__(g, w, h, stride)
        self.dot = g.call(g.sym["pro_text_dot"], w) if "pro_text_dot" in g.sym else (3 if w >= 1200 else 2)
        self.high, self.left = 13 * self.dot, w // 32
        self.places = (h - h // 6, h // 6 - self.high, h - h // 4, h // 4 - self.high)
        self.stock = {FB: bytes(stride * h * 4), OTHER: bytes(stride * h * 4)}

    def draw(self, y, rows, value=0xFF202020):
        """Stock's own graphics."""
        n = self.stride * 4
        data = struct.pack("<I", value) * (self.stride * rows)
        self.g.put(self.at + y * n, data)
        s = self.stock[self.at]; self.stock[self.at] = s[:y * n] + data + s[(y + rows) * n:]

    def name(self, font):
        """The text on the screen and its place, or None. Everything outside the box is stock's."""
        n, data, stock = self.stride * 4, self.pixels(), self.stock[self.at]
        if data == stock: return None
        changed = [y for y in range(self.h) if data[y * n:(y + 1) * n] != stock[y * n:(y + 1) * n]]
        assert changed == list(range(changed[0], changed[0] + self.high)), changed
        k = self.places.index(changed[0])
        rows = [struct.unpack(f"<{self.stride}I", data[y * n:(y + 1) * n]) for y in changed]
        old = [struct.unpack(f"<{self.stride}I", stock[y * n:(y + 1) * n]) for y in changed]
        right = max(x for x in range(self.stride) if any(r[x] != o[x] for r, o in zip(rows, old))) + 1
        assert not any(any(o[self.left:right]) for o in old) and all(r[:self.left] == o[:self.left] for r, o in zip(rows, old)), "on stock's own"
        ink, d, text = rows[-1][self.left], self.dot, ""
        for x in range(self.left + 6 * d, right - 6 * d + 1, 6 * d):
            text += font.get(tuple(tuple(int(rows[3 * d + r * d][x + c * d] == ink) if x + c * d < right else 0 for c in range(5)) for r in range(7)), "?")
        return k, text.rstrip()


def letters(g, s, film_note_text):
    """The alphabet as the camera draws it, one letter at a time."""
    font, at = {}, 0x07020000
    d = s.dot
    for ch in range(32, 91):
        g.put(at, bytes(256 * 64 * 4)); g.put(at + 0x40000, bytes([ch, 0]))
        g.put(0x7FFF8000, struct.pack("<5I", 0, 0, at + 0x40000, d, 0xFFFFFFFF))
        g.call(film_note_text, at, 256, 256, 64)
        px = struct.unpack("<16384I", g.get(at, 65536))
        font.setdefault(tuple(tuple(int(px[r * d * 256 + c * d] != 0) for c in range(5)) for r in range(7)), chr(ch))
    return font


def screen(uc, a, lib):
    g = Guest(uc, a.stock_ram.read_bytes(), bytes(0x72000), a.card, a.slot)
    seen, shown = reader(g)
    g.u32(g.sym["g_pro_live_hook_hits"], 1)
    name = lambda film: label(lib, film)[8:-1].decode().split(" / ")[2].upper()
    time = lambda i: f"2026:12:26 16:{i // 60:02}:{i % 60:02}"
    for w, h, stride in ((1024, 768, 1024), (1280, 960, 1280)):
        s = View(g, w, h, stride)
        font = letters(g, s, g.sym["osd_draw_str"])

        def look(film, steps=2):
            """The picture of that film, 0 for one without a name, is on the screen."""
            shown(time(film)); s.refresh(steps); return s.name(font)
        g.u8(UI, 4); g.u8(MENU, 0); g.u32(DISP, 0x301); g.put(LAST, struct.pack("<H", 0x301))
        for block in (range(1, 13), range(13, 25), range(33,45), range(45,57), range(57,62), range(25, 33)):
            for film in block: seen(tiff(time(film), text256(lib, film), size=0))
            for film in block:
                got = look(film); assert got == (0, name(film)), (film, got)
                assert look(film, 100) == got
                if film % 5 == 0: assert look(0) is None, "a picture without a name"
        keep = s.pixels()
        for screen_id in (0x300, 0x302, 0x305): g.u32(DISP, screen_id); assert look(32) == (0, name(32)), hex(screen_id)
        g.u32(DISP, 0); assert look(32) and s.pixels() == keep, "stock names the screen in another place then"
        for screen_id in (0x309, 0x30A, 0x30B, 0x311, 0x312, 0x306, 0x307, 0x403):
            g.u32(DISP, screen_id); assert look(32) is None, f"screen {screen_id:#x}"
            g.u32(DISP, 0x301); assert look(32) == (0, name(32))
        # stock's own graphics are never touched
        assert look(0) is None
        for used in range(1, 5):
            y = s.places[used - 1]
            s.draw(y + 5, 4)
            got = [look(32, 2) for _ in range(6)][-1]
            if used < 4: assert got == (used, name(32)), (used, got)
            else: assert got is None and look(32, 60) is None, "no place"
            assert look(0) is None
        for y in s.places: s.draw(y + 5, 4, 0)
        got = [look(32, 60) for _ in range(5)][-1]; assert got and got[1] == name(32), "it comes back"
        # stock puts something over the box: ours goes, stock's stays
        look(0); got = look(31); y = s.places[got[0]]
        s.draw(y + 2, 6, 0xFF123456)
        assert look(0) is None
        s.draw(y + 2, 6, 0)
        # two picture memories in turn, and another picture in between
        assert look(30); s.show(OTHER); assert look(30)[1] == name(30); assert look(29)[1] == name(29)
        s.show(FB); assert look(29)[1] == name(29); assert look(0) is None; s.show(OTHER); assert look(0) is None; s.show(FB)
        # back to shooting
        assert look(28)
        g.u8(UI, 3); g.u8(MENU, 1); g.u32(DISP, 0x100); s.refresh(); assert s.name(font) is None, "not in shooting mode"
        g.u8(PENDING, 0)
        print(f"  {w} x {h}: all names readable, dots of {s.dot}, one line of {s.high} rows")
    print("Screen: the name of the picture that is there, on free space only, gone with zoom, index, movie, menu and shooting")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("card", type=Path)
    p.add_argument("--stock-ram", type=Path, required=True)
    p.add_argument("--lib", required=True)
    p.add_argument("--library", required=True)
    p.add_argument("--slot", choices="ab", default="a")
    p.add_argument("--part", default="written,read,screen")
    p.add_argument("--damaged", type=int, default=2000)
    a = p.parse_args()
    lib = C.CDLL(a.library)
    lib.gfx_film_caption.restype = C.c_uint
    with tempfile.TemporaryDirectory() as tmp:
        for part in a.part.split(","):
            {"written": written, "read": read, "screen": screen}[part](library(a.lib, tmp), a, lib)
            print("PASS slot", a.slot, part, flush=True)


if __name__ == "__main__":
    main()

"""No menu of stock's may store a setting that the add-on has covered. Stock's menus, setters and store, with the packaged R6.4 in them.

  python3 tests/replay_own_rows.py CARD_DIR --stock-ram RAM --lib LIBUNICORN [--slot ab] [--part marks,menu,dial,fn,sets,raw,after]

A 21:9 row stores its corresponding native 16:9, with one extra bit in volatile memory per bank. No additional native
setting is touched. HDR JPEG, dial crop and a roll of film change the settings in use only. Stock marks
the row that is in use when a list opens, and stores the marked row at once. So a second camera without the add-on takes every step
too, and after each step the whole store (0x4628 bytes at 0x01C7339C, with the sets C1 to C6 in it) has to be the same in both.

marks  the marked row is the stored one for every size and every CLARITY. For all 631 lists of stock's the answer is stock's own, but for
       those that HDR JPEG, the crop or a roll holds, and their rows are grey
menu   MENU: on a row, OK, and out again by OK, BACK or a half press; and another row chosen in the list. Not FILM SIMULATION with the added
       films in it: that list needs what the running camera has in memory
dial   Q: a click of the dial on a row, both ways
fn     the lists and the switch behind an Fn button
sets   the mode dial on C1, with and without AUTO UPDATE
raw    stock's question whether RAW is switched for one photo only (0x01191D3C). After such a photo stock takes no half press until it is off again
after  a roll that ends while Q is open: BACK takes the settings in use from a copy that was made during the roll

Modelled: that the UI is free, drawing, and the message to the capture task. 0x01195BA0 works the settings out itself.
SPDX-License-Identifier: GPL-2.0-only
"""
import argparse
import struct
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.isp_guest import STOP, Guest, library  # noqa: E402

INPUT, STORE, SIZE = 0x01C97EB8, 0x01C7339C, 0x4628
GET, SET, READ, WRITE, CONVERT = 0x021697E4, 0x0215DEBC, 0x01021470, 0x01021450, 0x01023538
HDR, FILM, FORMAT, WIDE, DIAL = 2, 25, 26, 30, 33
PIXELS, CLEAR = 0x435, 0x3E7
OK, BACK, HALF = (0x17, 0x25), (0x17, 0x22), (2, 0x25)
WANT = 98                                   # S.want in r64_roll.c. tested below: with 4 in it the lists of a roll are locked
# What the owner has chosen, with stock's own setter: list -> row
OWN = {PIXELS: 5, 0x43A: 1, 0x451: 2, 0x113: 0, 0x47C: 9, 0x47E: 3, 0x476: 2, 0xFA: 0, 0xFB: 0, 0xFD: 2, 0xFE: 1, 0xFF: 1, CLEAR: 9, 0x5E5: 1, 0x5E6: 0,
       0x473: 1}                            # D RANGE PRIORITY off, else stock hides TONE CURVE
# The rows of the MENU page IMAGE QUALITY SETTING. GRAIN EFFECT and TONE CURVE open two lists each
ROWS = {"IMAGE SIZE": 0x64, "IMAGE QUALITY": 0x66, "RAW RECORDING": 0x119, "FILM SIMULATION": 0x24, "GRAIN EFFECT": 0x11A, "COLOR CHROME": 0x11B,
        "CHROME BLUE": 0x11C, "SMOOTH SKIN": 0x11D, "TONE CURVE": 0x2F, "COLOR": 4, "CLARITY": 0x39, "NATURAL LIVE VIEW": 0x142,
        "DYNAMIC RANGE": 0x28, "D RANGE PRIORITY": 0x2A, "WHITE BALANCE": 0x35, "SHARPNESS": 0x2D, "HIGH ISO NR": 0x37}
GONE = "row not reached"
# The lists behind those rows: size, shape, quality, RAW, film, grain, color chrome, chrome blue, skin, tone, color, live view, clarity
HELD = {0x435, 0x439, 0x43A, 0x5E4, 0x5E5, 0x5E6, 0x451, 0x452, 0x453, 0xF9, 0xFA, 0xFB, 0xFC, 0xFD, 0xFE, 0xFF, 0x47A, 0x47C, 0x47E, 0x476, 0x113, CLEAR}


class Camera:
    def __init__(self, lib, ram, card=None, slot="a", regions=()):
        self.g = g = Guest(lib, ram, bytes(0x72000), card, slot)
        # V3.2 extends IMAGE SIZE in all four tables. The compiled menu
        # arrays and state are metadata, not separate files in _build.
        for at, data in regions: g.put(at, data)
        self.ours, self.asked = bool(card), []
        self.attach_menu(g.on)
        g.u8(0x01CBFC98, 3)                                                                 # shooting
        g.u8(INPUT, 0x21)
        g.call(WRITE, 0x508, 1, 0)                                                          # 35mm FORMAT MODE: 0, as in an empty store, is on
        g.call(0x01195BA0, 0)
        if self.ours:
            assert self.mark(CLEAR) == 5, "HDR JPEG is on after switching on, and CLARITY is 0"
            self.value(HDR, 0)                                                              # else CLARITY could not be chosen
        for group, row in OWN.items(): self.choose(group, row)
        g.call(0x01195BA0, 0)
        self.first = self.memory()

    def attach_menu(self, on):
        """Bind the UI adapter to this guest. The roll integration binds
        the same handlers only while a real list is being exercised."""
        for a in (0x020BD550, 0x0118604C, 0x011869F0, 0x020C9258, 0x02123E70, 0x02123D1C, 0x0117F3F8, 0x0119E224, 0x010B1974, 0x010B1834): on(a, lambda *_: 0)
        for a in (0x02110B00, 0x0215053C, 0x02138AA4): on(a, lambda *_: 1)
        for a in (0x01F47334, 0x01F47694, 0x01F44DA0): on(a, lambda *_: 0xFFFFFFFF)       # the UI is free
        on(0x02137BF8, lambda group, row, *_: self.asked.append((group & 0xFFFF, row)) or 0)     # the message to store a row

    def memory(self): return np.frombuffer(self.g.get(0, 0x5000000), np.uint8).reshape(-1, 4096)
    def again(self):
        """Back to the state after switching on."""
        for p in np.flatnonzero((self.memory() != self.first).any(1)): self.g.put(int(p) * 4096, self.first[p].tobytes())
        self.asked.clear()
        return self

    def choose(self, group, row): self.g.run(SET, STOP, (group, row), 60_000_000)
    def store(self): return self.g.get(STORE, SIZE)
    def mark(self, group): return self.g.call(GET, group) & 0xFFFF
    def used(self, at): return self.g.r8(INPUT + at)
    def cursor(self): return self.g.call(0x01022C60), self.g.call(0x01022C90)
    def move(self, *a): return self.g.run(0x01F35148, STOP, a, 60_000_000)

    def menu(self, op, page, key, fn=0x0206C8D8):
        """UI_EXE_MENU_CTRL as stock builds it at 0x02137E60, and then what it asked to store."""
        g = self.g
        self.asked.clear()
        for i, v in enumerate((op, page, key, 0)): g.u32(0x01CBF024 + 4 * i, v)
        g.u32(0x01CC2840, 0x8004)
        g.u32(0x01CBF020, 0x32)
        g.run(fn, STOP, (), 60_000_000)
        asked = list(self.asked)
        for group, row in asked: self.choose(group, row)
        return asked

    def page(self): return self.g.call(0x01022C00)
    def go(self, row):
        for _ in range(110):
            if self.g.call(0x01022C90) == row: return True
            self.move(4, 1, 1, 0)
        return False

    # -- the add-on --
    def value(self, row, v): self.g.u8(self.g.sym["g_pro_menu_state"] + 20 + row, v)
    def cover(self, what):
        """Switch something on as the owner does, up to the settings in use."""
        g, sym = self.g, self.g.sym
        self.value(HDR, 3 if what in ("hdr", "wide+hdr") else 0)
        if what.startswith("wide"):
            # Simulate return to a restored native 4:3 or 5:4 preset with a
            # previous 21:9 bit. It must never impose a different framing.
            self.value(WIDE, 1)
            assert g.call(sym["gfx_r64_crop_event"], 0) == 1
        if what == "crop":
            self.value(DIAL, 1)
            g.u32(sym["s_step"], 4)
        if what in ("roll", "end"): g.u32(sym["g_r64_roll"], 2 | 1 << 6 | 3 << 16 | 36 << 24)            # Portra 400, 135, 3 of 36
        g.call(0x01195BA0, 0)
        want = {"wide": {0x70: 5}, "hdr": {0x5AB: 0}, "wide+hdr": {0x70: 5, 0x5AB: 0}, "crop": {0x5AB: 0}, "none": {},
                "roll": {0x6B: 0, 0x6D: 2, 0x70: 1, 0x71: 0, 0x79: 0, 0xCE: 0, 0x51C: 8, 0x51D: 8, 0x578: 0, 0x579: 0, 0x5A1: 0, 0x5AB: 0, 0x522: 1}}
        want["end"] = want["roll"]
        assert {at: self.used(at) for at in want[what]} == want[what], (what, {hex(at): self.used(at) for at in want[what]})
        if what == "end":                                       # the last frame is saved, and the settings in use are still those of the roll
            locked = sym["gfx_r64_row_locked"]
            g.u32(sym["g_r64_roll"], 0)
            assert not g.call(locked, 9, 0x64)
            g.u8(sym["S"] + WANT, 4)
            assert g.call(locked, 9, 0x64) == 1


def ids(a, b, cam):
    """The names of what differs, for a message."""
    return {hex(0x01C7339C + i): (a[i], b[i]) for i in range(SIZE) if a[i] != b[i]}


def same(ours, stock, what):
    a, b = ours.store(), stock.store()
    assert a == b, (what, "store of the camera with the add-on, of stock's", ids(a, b, ours))


def lists():
    """The number of every list in stock's table of menu pages."""
    at = struct.unpack("<1400I", RAM[0x017D93CC:0x017D93CC + 5600])
    return sorted({struct.unpack_from("<H", RAM, a + 4)[0] for a in at if 0x01000000 < a < len(RAM) and not a & 3})


def marks(new):
    """The row that a list marks."""
    rows = [struct.unpack_from("<IBB", RAM, 0x01587FA8 + 20 * i) for i in range(24)]
    rows = [(r, s, a) for r, s, a in rows if s < 3 and a < 7]
    assert len(rows) == 21, len(rows)
    ours, stock = new("wide"), new()
    for row, size, shape in rows:
        for c in (ours, stock):
            c.choose(PIXELS, row)
            c.g.call(0x01195BA0, 0)
            assert c.mark(PIXELS) == row, (row, c.mark(PIXELS), c.ours)
        assert (ours.used(0x6B), ours.used(0x70)) == (stock.used(0x6B), stock.used(0x70)) == (size, shape)
        same(ours, stock, f"IMAGE SIZE {row}")
    for what in ("hdr", "crop"):
        ours, stock = new(what), new()
        for row in range(11):
            ours.value(HDR, 0); ours.value(DIAL, 0)                 # off again, in the same visit to the menu: nothing is worked out yet
            for c in (ours, stock): c.choose(CLEAR, row)
            ours.value(HDR, 3 if what == "hdr" else 0); ours.value(DIAL, what == "crop")
            for c in (ours, stock): c.g.call(0x01195BA0, 0)
            assert ours.used(0x5AB) == 0 and ours.mark(CLEAR) == 5, "in use: the row is greyed, with 0"
            ours.value(HDR, 0); ours.value(DIAL, 0)
            assert ours.used(0x5AB) == 0 and ours.mark(CLEAR) == stock.mark(CLEAR) == row, (what, row, ours.mark(CLEAR))
            same(ours, stock, f"CLARITY {row}")
    every, held = lists(), {}
    assert len(every) == 631, len(every)
    for what in ("none", "wide", "hdr", "wide+hdr", "crop", "roll", "end"):
        ours, stock = new(what), new()
        held[what] = {group for group in every if ours.mark(group) != stock.mark(group)}
        # Where the setting in use is another one than the owner's, no row leads to the list: the parts menu, dial and fn
        assert held[what] <= (HELD if what in ("roll", "end") else {CLEAR} if what not in ("none", "wide") else set()), (what, [hex(g) for g in held[what]])
    assert held["hdr"] == held["crop"] == {CLEAR} and len(held["roll"]) > 9, {k: [hex(g) for g in v] for k, v in held.items()}
    return f"21 sizes, 11 times CLARITY after HDR and after the crop, {len(every)} lists as stock marks them, but {len(held['roll'])} that a roll holds"


def walk(new, what, name, out, pick=0):
    """The same steps in both: MENU, to the row, OK, `pick` rows on, and out."""
    said = []
    ours, stock = new(what), new()
    ours.before = ours.store()
    for c in (ours, stock):
        c.move(1, 0x59, 0, 0)
        opened = c.menu(0x16, c.page(), 0x25) if c.go(ROWS[name]) else GONE
        said.append(opened)
        if opened == GONE: continue
        steps = pick if isinstance(pick, int) else pick[0 if c.ours else 1]
        for _ in range(steps): c.menu(4, c.page(), 1)
        c.menu(out[0], c.page(), out[1])
    return ours, stock, said


def menu(new):
    n, shut = 0, 0
    for name in ("IMAGE SIZE", "CLARITY", "COLOR"):                             # COLOR: 21:9 and HDR leave it alone
        for what in ("wide", "hdr", "wide+hdr", "crop"):
            if (what, name) == ("crop", "COLOR"): continue
            for out in (OK, BACK, HALF):
                ours, stock, said = walk(new, what, name, out)
                locked = name == "CLARITY" and what != "wide"   # HDR JPEG or the crop
                assert said[1] != GONE and (said[0] == GONE if locked else said[0] == said[1]), (what, name, said)
                same(ours, stock, (what, name, out))
                shut += locked
                n += 1
    for what in ("roll", "end"):
        for name in ROWS:
            ours, stock, said = walk(new, what, name, OK)
            # "end" is the interval between closing the journal and applying
            # the owner's settings. Do not allow a stale edit in that gap.
            assert said[0] == GONE and said[1] != GONE, (what, name, said, "a list of a roll can be opened")
            assert ours.store() == ours.before, (what, name)
            if what == "end":
                g = ours.g
                assert g.call(g.sym["gfx_r64_row_locked"], 9, ROWS[name])
                # Model acknowledgement of the pending owner refresh.
                g.u8(g.sym["S"] + WANT, 0)
                g.call(0x01195BA0, 0)
                assert g.call(g.sym["gfx_r64_row_locked"], 9, ROWS[name]) == 0, (name, "lingering lock")
                assert ours.store() == ours.before, (name, "owner store changed")
            shut += 1
            n += 1
    # Starting at L row 5, five steps now land on M 21:9. Its native
    # counterpart is M 16:9 (row 9). Six steps reach native row 10.
    for pick, native, marked in ((1,1,6), (2,2,7), (4,4,9), (5,4,98), (6,5,10)):
        ours, stock, said = walk(new, "wide", "IMAGE SIZE", OK, (pick, native))
        same(ours, stock, ("image size", pick, marked))
        assert stock.mark(PIXELS) == (9 if marked == 98 else marked)
        assert ours.mark(PIXELS) == marked, (pick, marked, ours.mark(PIXELS))
        ours.g.u8(0x01B08A24, 0)
        ours.g.call(ours.g.sym["gfx_r64_crop_event"], 0)
        for c in (ours, stock): c.g.call(0x01195BA0, 0)
        assert bool(ours.g.call(ours.g.sym["gfx_r64_wide_used"])) == (marked == 98)
        assert (ours.used(0x6B),ours.used(0x70)) == (stock.used(0x6B),stock.used(0x70))
        n += 1
    return f"{n} walks through MENU, {shut} of them stopped at a greyed row"


def slot_of(c, item):                                                           # the row of the Q menu that was used last
    c.g.call(WRITE, 0x334, c.g.call(CONVERT, 9, item, 0, 1), 0)


def dial(new):
    n = 0
    for item, what in ((0x64, "wide"), (0x64, "wide+hdr"), (0x39, "wide"), (0x39, "hdr"), (0x39, "crop"), (0x64, "roll"), (0x24, "roll"), (0x31, "roll"),
                       (0x33, "roll"), (0x39, "roll"), (0x66, "roll"), (0x64, "end"), (0x24, "end"), (0x31, "end"), (0x33, "end"), (0x66, "end"), (0x39, "end")):
        locked = what in ("roll", "end") or (item == 0x39 and what != "wide")
        for op in (8, 9):
            cams, asked = (new(what), new()), []
            before = []
            for c in cams:
                slot_of(c, item)
                before.append(c.store())
                c.menu(1, 4, 0x25)
                c.menu(4, 4, 1)
                assert c.cursor() == (9, item) or (c.ours and locked), (hex(item), c.cursor())
                asked.append(c.menu(op, 4, 1))
            if locked:
                assert cams[0].store() == before[0] and not [a for a in asked[0] if a[0] != 9], (hex(item), what, op, asked[0])
            else:
                assert asked[0] == asked[1] and asked[0], (hex(item), what, asked)
                same(*cams, ("Q", hex(item), what, op))
            if item not in (0x31, 0x33):                    # highlights and shadows: a click does nothing here, in stock's either
                assert cams[1].store() != before[1], (hex(item), op, asked, "stock's own click must do something")
            n += 1
    return f"{n} clicks in the Q menu"


def fn(new):
    n = 0
    for page, group, what in ((0x0F, PIXELS, "wide"), (0x0F, PIXELS, "roll"), (0x0F, PIXELS, "end"), (0x3A, CLEAR, "hdr"), (0x3A, CLEAR, "crop")):
        for step in (4, 5):
            cams, asked = (new(what), new()), []
            locked = what != "wide"
            before = cams[0].store()
            for c in cams:
                c.menu(1, page, 0x25)
                if c.ours and locked:
                    assert c.cursor() == (0, 0), (hex(group), what, "a locked list has opened")
                    asked.append([])
                    continue
                assert c.cursor()[0] == group, c.cursor()
                asked.append(c.menu(step, page, 1))
            if locked: assert cams[0].store() == before, (hex(group), what, asked)
            else:
                assert asked[0] == asked[1] and asked[0][0][0] == group, asked
                same(*cams, ("Fn list", hex(group), what, step))
            assert cams[1].store() != before
            n += 1
    for own in (0, 1):                                                          # NATURAL LIVE VIEW, which is off in a roll
        for what in ("roll", "end", "none"):
            cams, said = (new(what), new()), []
            for c in cams:
                c.g.call(WRITE, 0x113, own, 0)
                at = 0x03F00000
                c.g.put(at, bytes(16))
                r = c.g.run(0x0213C140, STOP, (0x26, 4, at, at + 8), 60_000_000)
                if r: c.choose(c.g.w32(at) & 0xFFFF, c.g.w32(at + 8))
                said.append((bool(r), c.g.call(READ, 0x113, 0)))
            assert said[1] == (True, 1 - own) or said[1][0], said
            assert said[0] == (said[1] if what == "none" else (False, own)), (what, own, said)
            n += 1
    return f"{n} presses of an Fn button"


def sets(new):
    for auto in (0, 1):
        for out in (OK, BACK, HALF):
            cams = new("wide"), new()
            for c in cams:
                g = c.g
                g.u8(0x01CC0AA7, 5)                                             # C1
                g.u8(0x01CC4315, auto); g.u8(0x01CC4316, auto)
                for at in (0x30C, 0x38CA, 0x1F5E): g.u8(STORE + at, 5)
                g.call(WRITE, 0x508, 1, 0)
                g.call(0x01195BA0, 0)
                assert g.call(0x01196DAC) == 0 and c.used(0x70) == 5, (c.ours, c.used(0x70))
                c.move(1, 0x59, 0, 0)
                assert c.go(0x64)
                c.menu(0x16, c.page(), 0x25)
                c.menu(out[0], c.page(), out[1])
            same(*cams, ("C1", auto, out))
    return "6 times with the mode dial on C1"


def raw(new):
    SWITCHED, SWITCH, n = 0x01191D3C, 0x020BB9B4, 0
    for row in range(7):                                                        # IMAGE QUALITY, with and without RAW
        for switch in (0, 1):
            for what in ("none", "roll", "end"):
                cams = new("none"), new()
                for c in cams:
                    c.choose(0x43A, row)
                    c.g.call(0x01195BA0, 0)
                    assert not c.g.call(SWITCHED), (row, "nothing is switched yet", c.ours)
                    if switch: c.g.call(SWITCH)
                    c.g.call(0x01195BA0, 0)
                ours, stock = cams
                assert ours.g.call(SWITCHED) == stock.g.call(SWITCHED) == switch and ours.used(0x71) == stock.used(0x71), (row, switch)
                if what != "none":
                    ours.cover(what)
                    assert not ours.g.call(SWITCHED), (row, switch, what, "stock would take no half press after the next photo")
                    assert what == "end" or ours.g.call(0x02170F44, 9, 0x7E) == 2, "the RAW button of a roll"
                same(ours, stock, ("RAW", row, switch, what))
                n += 1
    return f"{n} times stock's answer, and never switched during a roll"


def after(new):
    MODE, KEEP, TAKE, CLOSED, n = 0x01196254, 0x02153E7C, 0x02153ED0, 0x0213C8C0, 0
    for i in range(24):
        mode, display, quality = 0x21 + i // 6, i % 6, i % 7
        cams = new("none"), new()
        for c in cams:
            c.g.run(MODE, STOP, (mode, 0), 90_000_000)
            c.g.u8(INPUT, mode)
            c.choose(0x0A, display); c.choose(0x43A, quality)
            c.g.call(0x01195BA0, 0)
            c.g.call(KEEP)                                                      # as below, so that both have the same past
            c.g.call(TAKE)
        ours, stock = cams
        ours.cover("roll")
        assert ours.g.get(INPUT + 0x9E, 2) == b"\x87\0" and (ours.used(0x71), ours.used(0x6D)) == (0, 2)
        for c in cams:
            c.g.call(KEEP)                                                      # Q opens
            if c.ours: c.cover("end")                                           # and the last frame is on the card
            c.g.call(0x01195BA0, 0)
            c.g.call(TAKE)                                                      # BACK
            c.g.run(CLOSED, STOP, (), 90_000_000)
        a, b = (c.g.get(INPUT, 0x5D8) for c in cams)
        assert a == b, (hex(mode), display, quality, "in use with the add-on, in stock's", {hex(k): (a[k], b[k]) for k in range(0x5D8) if a[k] != b[k]})
        same(*cams, ("after a roll", hex(mode), display, quality))
        n += 1
    return f"{n} rolls that ended with Q open, and all of the owner's settings are in use again"


PARTS = {f.__name__: f for f in (marks, menu, dial, fn, sets, raw, after)}
if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("card", type=Path)
    ap.add_argument("--stock-ram", type=Path, required=True)
    ap.add_argument("--lib", required=True)
    ap.add_argument("--slot", default="ab")
    ap.add_argument("--part", default=",".join(PARTS))
    a = ap.parse_args()
    RAM = a.stock_ram.read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        lib = library(a.lib, tmp)
        for slot in a.slot:
            from tests.replay_menu_cancel import tables
            two = {True: Camera(lib, RAM, a.card, slot, tables(RAM, a.card)), False: Camera(lib, RAM)}

            def new(what=None):
                c = two[bool(what)].again()
                if what: c.cover(what)
                return c
            for part in a.part.split(","):
                print(f"slot {slot} {part}: pass, {PARTS[part](new)}", flush=True)

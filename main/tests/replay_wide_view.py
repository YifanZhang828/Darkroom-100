"""21:9 on the rear display and in the viewfinder, by stock's own code with the packaged hooks in it.

  python3 tests/replay_wide_view.py CARD_DIR --stock-ram RAM --lib LIBUNICORN [--slot ab] [--part live,shot,review,play,storing,assist] [--older CARD_DIR]

live     Live View from the three callbacks of a frame down to the registers of the displays: rear display, finder at both sizes, the two
         pictures of manual focus, a monitor on HDMI, sizes L, M and S, 21:9 switched on and off between two frames and by the menu
shot     the picture right after a photo, from the actions of stock's review
review   the review from the finished photo, from stock's order to the picture in memory: both displays, whole, enlarged at the edges and
         in the middle, scrolled and zoomed, the small picture in the finder, the last photo after the eye has left the finder, photos
         without a JPEG and photos that Playback makes from a RAW file
play     Playback goes by the size of the file: portrait photos turned upright, RAW CONVERSION beside a 21:9 JPEG, stock's list of sizes
storing  the picture between PLAY and Playback. --older: compared with that build too
assist   what the add-on draws over Live View or takes from its picture: the frame of the crop, clipped areas, false colour, motion
In the first four parts a second camera without the add-on takes every step too. Whatever is not a 21:9 photo has to give the same registers
and the same memory, and with a 21:9 photo only its window or its bars may differ.
Faults of the add-on that are known are named in KNOWN, counted and printed. Anything else that is wrong stops the test, and so does a
fault in KNOWN that is gone.
SPDX-License-Identifier: GPL-2.0-only
"""
import argparse
import ctypes as C
import struct
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.isp_guest import CODE_HOOK, CPSR, LR, SP, STACK, STOP, Guest, library  # noqa: E402
from tests.roll_guest import PANEL, SIZE, SHAPE, WIDE as WIDE_ROW, Cam  # noqa: E402
from tests.profile_clarity import picture as record  # noqa: E402
from tests import replay_clarity_pair as pair, replay_play_preview as preview  # noqa: E402

INPUT, MOVDC = 0x01C97EB8, 0x032BD278                       # the settings of the capture task, Live View
LCD, HDMI = (0x01CB15DC, 0xFFFA9000, 0x0126B9D0), (0x01CB0A94, 0xFFF7A000, 0x0126B9BC)    # driver, registers, interrupt of both channels
R = range(66, 79)                                           # r0 to r12
REGISTERS = (*R, SP, LR)
OWN = ((0x860000, 0x8A0000), (0xDA0000, 0x1000000))         # memory of the add-on
WIDE = 2                                                    # stock's 16:9
#       lines of the 16:9 photo, the first one that stays, the first one below
PHOTO = {0: (6552, 768, 5760), 1: (4640, 576, 4104), 2: (2248, 256, 1968)}
NAME = "LMS"
# Faults of the add-on that this test has found, with the black lines above and below in the wrong pictures: for each display, sizes L, M and S.
# They are counted and printed, and any other wrong picture stops the test. When one is mended the test says so and stops: then take it out.
KNOWN = {}
#   a view: the finder, $INPUT +0xA1, manual focus with the part large; layer, x and width of the photo, line and height for L, M and S
VIEWS = {
    "rear": (0, 12, 0, 1, 0, 1024, (164, 438), (169, 436), (162, 438)),
    "finder": (1, 12, 0, 1, 0, 1280, (205, 548), (211, 546), (202, 548)),
    "small finder": (1, 13, 0, 1, 100, 1080, (248, 462), (253, 460), (246, 462)),
    "rear, two pictures": (0, 11, 0, 0, 56, 672, (239, 288), (243, 286), (238, 288)),
    "rear, large part": (0, 11, 1, 0, 736, 256, (329, 110), (331, 108), (328, 110)),
    "finder, two pictures": (1, 11, 0, 0, 76, 832, (301, 356), (304, 356), (300, 356)),
    "finder, large part": (1, 11, 1, 0, 916, 320, (412, 136), (413, 136), (412, 136))}
#   registers of a layer: place, size, step, address, line, source, fraction. Layer 2 is the right half of a picture wider than 1920 on HDMI
LAYERS = {0: (0x140, 0x144, 0x148, 0x134, 0x138, 0x13C, 0x14C), 1: (0x174, 0x178, 0x17C, 0x168, 0x16C, 0x170, 0x180),
          2: (0x1A4, 0x1A8, 0x1AC, 0x198, 0x19C, 0x1A0, 0x1B0)}
IN_USE = {0: 0x100, 1: 0x10, 2: 1}                          # their bits in the register at 8


def place(name, size):
    """Where a 21:9 photo is: x, y, width, height."""
    _, _, _, _, x, width, *lines = VIEWS[name]
    return x, lines[size][0], width, lines[size][1]


class Camera(Guest):
    """One camera, with the add-on or without."""
    def __init__(s, a, card):
        super().__init__(a.unicorn, a.ram, bytes(0x72000), card, a.slot)
        s.count, s.seen = {}, {}

    def spy(s, name, address):
        """Count how often this address is reached. Nothing is replaced."""
        s.count[name] = 0

        def hook(_uc, _pc, _size, _data): s.count[name] += 1
        cb, h = CODE_HOOK(hook), C.c_size_t()
        s.keep.append(cb)
        s.ok(s.lib.uc_hook_add(s.uc, C.byref(h), 4, cb, None, address, address))

    def note(s, name, address, free):
        """Keep the registers behind a hook, each time this address is reached. Stock needs nothing more from the free ones: they are
        left out, and the camera with the add-on gets four of their bits inverted, so that any use of them would show."""
        s.seen[name] = []

        def hook(_uc, _pc, _size, _data):
            s.seen[name].append({r: s.reg(r) for r in REGISTERS if r not in free} | ({"flags": s.reg(CPSR) >> 28} if CPSR not in free else {}))
            for r in free if s.sym else (): s.reg(r, s.reg(r) ^ 0xF0000000)
        cb, h = CODE_HOOK(hook), C.c_size_t()
        s.keep.append(cb)
        s.ok(s.lib.uc_hook_add(s.uc, C.byref(h), 4, cb, None, address, address))


def words(g, a, n): return np.frombuffer(g.get(a, 4 * n), "<u4")
def u16(g, a, v): g.put(a, struct.pack("<H", v & 0xFFFF))


class Pair:
    """The camera under test and one with stock's code only. Both take the same steps."""
    def __init__(s, a, kind=Camera):
        s.stock, s.ours = s.both = kind(a, None), kind(a, a.card)
        s.start = s.differences()
        s.on, s.moved = 0, set()

    def wide(s, on):
        s.on = on; s.ours.call(s.ours.sym["gfx_r64_wide_use"], on)
        if not on: s.moved.clear()

    def narrowed(s, old, new):
        """These registers may differ, and stock's own copies of them in memory with them."""
        s.moved |= {(int(x), int(y)) for x, y in zip(old, new) if x != y}

    def differences(s):
        found = []
        for at in range(0, 0x10000000, 0x1000000):
            x, y = (words(g, at, 0x400000) for g in s.both)
            found += [(at + 4 * int(i), int(x[i]), int(y[i])) for i in np.flatnonzero(x != y) if not any(lo <= at + 4 * int(i) < hi for lo, hi in OWN)]
        return found

    def same(s, what):
        """All memory outside the add-on is what it is without the add-on, but for the words that the loader changed and the window of 21:9."""
        now = [found for found in s.differences() if found[1:] not in s.moved]
        assert now == s.start, (what, [(hex(at), hex(x), hex(y)) for at, x, y in set(now) ^ set(s.start)][:8])


# ---- Live View ----
def displays(g):
    """The drivers as they are with the displays on."""
    for i, (driver, _, _) in enumerate((LCD, LCD, HDMI)): g.u32(0x018131AC + 16 * i, driver)
    for at in (0, 0x40, 0x44): g.u8(LCD[0] + at, 1)
    g.u32(MOVDC + 0x10, 1)


def settings(g, view, size, shape, crop35=0):
    for at, v in zip((0xB2, 0xA1, 0x57C, 0x6B, 0x70, 0x58D), (*view[:3], size, shape, crop35)): g.u8(INPUT + at, v)


def frame(g, state=3, movie=0, entry=0x0250E8B4, line=None, ring=3):
    """One frame. Stock works out display, shape, mode and the size of the picture. The ring gets one finished picture. Then the callback
    of the frame and the interrupt of the display. Gives the address of the picture and the bytes of a line."""
    display = g.call(0x012DEEEC, g.r8(INPUT + 0xB2)); g.u32(MOVDC + 0x110, display)
    g.call(0x012DE140, MOVDC + 0xEC, g.r8(INPUT + 0x70))
    mode = g.call(0x012DEF44, *(g.r8(INPUT + at) for at in (0xA1, 0xB2, 0x57C)))
    g.call(0x02518D34, g.r8(MOVDC + 0x15F), mode, 0)                                        # the second layer goes when manual focus ends
    for at, v in ((0x15F, mode), (0x1C, state), (0x155, movie), (0x180, g.r8(INPUT + 0x58D))): g.u8(MOVDC + at, v)
    g.put(STACK, bytes(8)); g.call(0x0250F854, 0, 0x8200000, 0x8200100, 0x8200200)          # as 0x025105C0 does for the next picture
    h, w, pixels = struct.unpack("<3I", g.get(0x8200200, 12))
    if mode in (3, 4): w, h = (1024, 768) if display == 1 else (1280, 960)                  # both parts in one picture
    pixels, at = line or pixels, 0x40000000 + 0x1000000 * ring
    for i in range(11): g.u8(MOVDC + 0x1450 + 0x30 * i, 0)
    for first in (0x1448, 0x1A18): g.put(MOVDC + first + 0x30 * ring, struct.pack("<QB3xIII", at, 5, pixels, w, h))
    u16(g, MOVDC + 0x2C7A, ring)                                                             # the ring of the movies has its own index
    g.call(entry)
    g.call(LCD[2])
    return at, 2 * pixels


def registers(g, base=LCD[1]):
    """The registers of a channel. A layer that is off keeps its last window, but nobody sees it: here it is nothing."""
    regs = words(g, base, 0x400).copy()
    for layer, bit in IN_USE.items():
        if not regs[2] & bit: regs[[r // 4 for r in LAYERS[layer]]] = 0
    return regs


def shown(regs, layer, at, line):
    """Window, scaler and first line of a layer: x, y, width, height, the picture's line at the top, lines of the picture per line."""
    place, size, step, address, *_ = (int(regs[r // 4]) for r in LAYERS[layer])
    return place & 0xFFFF, place >> 16, size & 0xFFFF, size >> 16, (address - at) / line, (step >> 16) / 4096


def narrower(old, new, name, size, picture, note):
    """A 21:9 photo: the window of the table, and the same by a second way from stock's own 16:9 window."""
    layer, want = VIEWS[name][3], place(name, size)
    x, y, w, h, first, step = shown(new, layer, *picture)
    x0, y0, w0, h0, first0, step0 = shown(old, layer, *picture)
    assert (x, y, w, h) == want, f"{note}: {w}x{h}@{x},{y} and not {want[2]}x{want[3]}@{want[0]},{want[1]}"
    lines, a, b = PHOTO[size]
    top, end = y - (y0 + a * h0 / lines), y + h - (y0 + b * h0 / lines)                     # lines of the display away from the photo's own
    assert -1 <= top <= 2 and abs(end) <= 1 and (x, w, step) == (x0, w0, step0), (note, top, end)
    assert abs(first - first0 - (y - y0) * step) <= 1, (note, "wrong part of the picture", first, first0)
    moved = {4 * int(i) for i in np.flatnonzero(old != new)}
    assert moved <= {LAYERS[layer][i] for i in (0, 1, 3)}, (note, "other registers", [hex(r) for r in moved])
    return top, end


def live(a):
    p = Pair(a)
    for g in p.both: displays(g); g.note("table", 0x025126CC, (*R[:4], R[12], LR, CPSR)); g.spy("ours", g.sym.get("gfx_r64_wide_window", 0))
    worst, frames = [0, 0, 0], [0, 0]

    def step(name, size=0, shape=WIDE, state=3, movie=0, entry=0x0250E8B4, line=None, crop35=0, panel=None):
        view, regs = VIEWS[name], []
        for g in p.both:
            g.count["ours"] = 0; g.seen["table"].clear()
            settings(g, view, size, shape, crop35)
            if panel is not None: g.u8(INPUT + 0xA1, panel)
            picture = frame(g, state, movie, entry, line)
            regs.append(registers(g))
        note = f"{name}, size {NAME[size]}, shape {shape}, state {state:#x}, movie {movie}, {entry:#x}, 21:9 {'on' if p.on else 'off'}"
        if p.on and shape == WIDE and not movie and not crop35 and state not in (0xD, 0xE, 0x10) and regs[0][2] & IN_USE[view[3]]:
            top, end = narrower(*regs, name, size, picture, note)
            worst[0], worst[1], worst[2] = min(worst[0], top), max(worst[1], top), max(worst[2], abs(end))
            p.narrowed(*regs)
            frames[0] += 1
        else:
            assert (regs[0] == regs[1]).all(), (note, "not stock's", [hex(4 * int(i)) for i in np.flatnonzero(regs[0] != regs[1])])
            frames[1] += 1
        assert p.ours.seen == p.stock.seen, (note, "registers behind the hook", p.ours.seen, p.stock.seen)
        return len(p.ours.seen["table"]), p.ours.count["ours"]

    # With 21:9 on: other shapes, movies, the 35 mm crop. With 21:9 off: 16:9. Everything as without the add-on.
    p.wide(1)
    for name in VIEWS:
        for shape in (0, 1, 3, 4, 5, 6, 7): step(name, shape % 3, shape); step(name, shape % 3, shape, entry=0x02519A9C, state=5)
        for state in (3, 0xD, 0xE, 0x10): step(name, state=state, movie=1)
        for state in (0xD, 0xE, 0x10): step(name, state=state)
        step(name, crop35=1)
    p.wide(0)
    for name in VIEWS:
        for size in range(3): step(name, size); step(name, size, entry=0x02519A9C, state=5)
        for shape in range(7): step(name, shape % 3, shape)
    p.same("Live View without 21:9")
    print(f"  {frames[1]} frames that are no 21:9 photo: registers and memory as without the add-on", flush=True)

    # Every view and size, each with stock's own line length and with two others: the window must not depend on it
    p.wide(1)
    for name, view in VIEWS.items():
        for size in range(3):
            for line in (None, 1600, 2048):
                for entry, state in ((0x0250E8B4, 3), (0x02519A9C, 5)): step(name, size, line=line, entry=entry, state=state)
    p.same("Live View with 21:9")
    print(f"  {frames[0]} frames with 21:9: top {worst[0]:.1f} to {worst[1]:.1f}, bottom up to {worst[2]:.1f} lines from the photo's own.", end=" ")
    print("In memory only the window differs", flush=True)

    # Every choice of the DISP button: the same window, or no picture at all as in the INFO display
    for name in ("rear", "finder"):
        frames[0] = 0
        for i in range(16):
            if i not in (11, 13): step(name, panel=i)
        assert frames[0] == 11, (name, "choices with a picture", frames[0])

    # The way of an ordinary frame: every callback, in every state that shows Live View, asks our window once for each layer
    for name in ("rear", "finder", "rear, two pictures", "finder, two pictures"):
        layers = (2, 2) if VIEWS[name][3] == 0 else (1, 1)                                  # calls of the table in stock's code, and of our window
        for state in (3, 4, 5, 6, 7, 8, 0xF, 0x11): assert step(name, state=state) == layers, (name, hex(state))
        for state in range(3, 9): assert step(name, state=state, entry=0x02519A9C) == layers, (name, hex(state))
        for state in (5, 6): assert step(name, state=state, entry=0x0251C8F0) == layers, (name, hex(state))

    # Settings that change from one frame to the next: no frame has the window of the one before
    for on, name, size, shape in ((1, "rear", 0, 2), (0, "rear", 0, 2), (1, "rear", 0, 2), (1, "rear", 1, 2), (1, "rear", 2, 2), (1, "finder", 2, 2), (1, "finder", 0, 1),
                                  (1, "finder", 0, 2), (0, "finder", 0, 2), (0, "small finder", 1, 2), (1, "small finder", 1, 2), (1, "rear, two pictures", 1, 2),
                                  (1, "rear", 1, 5), (1, "rear", 1, 2), (0, "rear", 1, 2)):
        p.wide(on); step(name, size, shape)
    for name in VIEWS: step(name)
    p.same("after 21:9 was switched off")
    print("  all three callbacks ask our window in every state and display; the next frame after a change has the new window", flush=True)
    monitor(p)
    by_menu(a)


def monitor(p):
    """HDMI shows the picture of the display in use: the same photo lines, in the monitor's own scale."""
    def step(width, height, name, size, note):
        view, own, tv = VIEWS[name], [], []
        for g in p.both:
            settings(g, view, size, WIDE)
            for at, v in ((LCD[0] + 0x48, 2), *((HDMI[0] + at, v) for at, v in ((0, 0), (0x40, 1), (0x44, 1), (0x48, 2), (0x49, 0), (0xB8E, view[0])))): g.u8(at, v)
            u16(g, HDMI[0] + 0x71C, width); u16(g, HDMI[0] + 0x728, height); g.u32(HDMI[0] + 0x714, 0)
            picture = frame(g)
            assert g.r8(HDMI[0] + 4), (note, "nothing for the monitor")
            g.call(HDMI[2])
            own.append(registers(g)); tv.append(registers(g, HDMI[1]))
        if not p.on:
            assert (tv[0] == tv[1]).all() and (own[0] == own[1]).all(), note
            return
        parts = [view[3]] + [2] * (tv[0][2] & 1)
        (_, a, _, b, _, _), (_, y, _, h, first, _) = (shown(r, view[3], *picture) for r in own)
        for layer in parts:
            (x0, a0, w0, b0, _, step0), (x1, y1, w1, h1, first1, step) = (shown(r, layer, *picture) for r in tv)
            k = b0 / b                                                                      # lines of the monitor for a line of the display
            assert (x1, w1, step) == (x0, w0, step0) and abs(y1 - a0 - (y - a) * k) <= 1 and abs(h1 - h * k) <= 1, (note, y1, h1)
            assert abs(first1 - first) <= 1 + step and int(tv[1][LAYERS[layer][5] // 4]) >> 16 == h, (note, "wrong part of the picture", first1, first)
        moved = {4 * int(i) for i in np.flatnonzero(tv[0] != tv[1])}
        assert moved <= {LAYERS[layer][i] for layer in parts for i in (0, 1, 3, 5, 6)}, (note, "other registers", [hex(r) for r in moved])
        p.narrowed(*own); p.narrowed(*tv)

    for size, on in ((0, 1), (1, 1), (2, 1), (0, 0)):
        p.wide(on)
        note = f"size {NAME[size]}, 21:9 {'on' if on else 'off'}"
        for width, height in ((3840, 2160), (1920, 1080), (1280, 720), (640, 480)):
            for name in VIEWS: step(width, height, name, size, f"{width}x{height}, {name}, {note}")
        p.same("a monitor, " + note)
    print("  a monitor on HDMI shows the same lines, at four sizes", flush=True)


def pick_size(c, size, wide, ordinary=0, **other):
    """Exercise the V3.2 IMAGE SIZE commit, then feed Cam the native result.
    Cam replaces the owner's settings store. replay_v32_navigation checks
    the stock setter and its undo separately against the unchanged camera.
    """
    g = c.g
    item = 97 + size if wide else 7 * size + ordinary
    result = g.call(g.sym['gfx_pro_hook_menu_commit'], 0x435, item)
    assert result == (2 + 7 * size + WIDE if wide else 0), (item, result)
    c.own[SIZE], c.own[SHAPE] = divmod(result - 2 if wide else item, 7)
    c.menu(**other)
    assert bool(g.call(g.sym['gfx_r64_wide_used'])) == bool(wide)
    assert c.used()[SHAPE] == (WIDE if wide else ordinary)


def by_menu(a):
    """The unified size menu, through the packaged commit and settings task."""
    c = Cam(a.unicorn, a.ram, a.card, a.slot)
    c.start(); displays(c.g)
    for on, size in ((0, 0), (1, 0), (1, 1), (1, 2), (0, 2)):
        pick_size(c, size, on)
        for name in ("rear", "finder"):
            finder, panel, _, layer, _, w, *_ = VIEWS[name]
            c.own[SIZE], c.own[PANEL] = size, finder
            c.renew()
            c.g.u8(INPUT + 0xA1, panel)
            at = frame(c.g)
            got, want = shown(registers(c.g), layer, *at)[:4], place(name, size) if on else (0, 0, w, w * 3 // 4)
            assert got == want, (name, NAME[size], on, got, want)
    print("  switched in the menu: 21:9 on both displays, and the owner's 4:3 again", flush=True)


# ---- Right after a photo ----
FIRST, AGAIN, MERGED = 0x02244FE0, 0x022451DC, 0x02245024   # actions of stock's review: the ISP's picture, the same once more, the whole screen after a merge


def picture(g, action, size, shape, finder, flags=0):
    """The settings of the photo, stock's message with the ISP's picture, the action and the interrupt of the display."""
    for at, v in ((0, 0x24), (0x6B, size), (0x70, shape), (0xB2, finder), (0xB3, 0), (0xB4, 0), (0xB5, 0)): g.u8(INPUT + at, v)
    g.call(0x022900F0, INPUT)
    g.u32(0x02D63748 + 0x78C, INPUT)
    at, line, message = 0x40000000, 3200, 0x0344B764 + 4
    if action == AGAIN: g.put(message, struct.pack("<IHHHHII", at, 0, 0, line // 2, 0, flags, INPUT))
    else: g.put(message, struct.pack("<IHHHHIII", at, 0, 0, line // 2, 0, INPUT, 0, flags))
    g.call(action)
    assert g.r8(LCD[0] + 4), "nothing for the display"
    g.call(LCD[2])
    return at, line


def shot(a):
    p = Pair(a)
    for g in p.both:
        displays(g); g.spy("window", 0x022908D4)
        for name, at in (("first", 0x0226F228), ("again", 0x0226F484)): g.note(name, at, (*R[:4], R[12], LR, CPSR))

    def step(action, size, shape, finder, flags=0):
        regs = []
        for g in p.both:
            g.count["window"] = 0
            for found in g.seen.values(): found.clear()
            at = picture(g, action, size, shape, finder, flags)
            regs.append(registers(g))
        ways = {name: len(found) for name, found in p.ours.seen.items()}
        assert ways == {"first": action == FIRST, "again": action == AGAIN} and p.stock.count == p.ours.count == {"window": 1}, (hex(action), ways, p.ours.count)
        assert p.stock.seen == p.ours.seen, (hex(action), "registers behind a hook", p.stock.seen, p.ours.seen)
        name = "finder" if finder else "rear"
        note = f"{action:#x}, {name}, size {NAME[size]}, shape {shape}, flags {flags:#x}, 21:9 {'on' if p.on else 'off'}"
        if p.on and shape == WIDE and action != MERGED and not flags:
            narrower(*regs, name, size, at, note); p.narrowed(*regs)
            return
        assert (regs[0] == regs[1]).all(), (note, "not stock's", [hex(4 * int(i)) for i in np.flatnonzero(regs[0] != regs[1])])

    for on in (1, 0):
        p.wide(on)
        for finder in (0, 1):
            for size in range(3):
                for shape in range(7):
                    if on and shape == WIDE: continue
                    step(FIRST, size, shape, finder); step(AGAIN, size, shape, finder)
                step(MERGED, size, WIDE, finder); step(FIRST, size, WIDE, finder, 0x20000000)
    p.same("the picture after a photo without 21:9")
    print("  every other shape and the whole screen after a merge: registers and memory as without the add-on", flush=True)
    p.wide(1)
    for finder in (0, 1):
        for size in range(3): step(FIRST, size, WIDE, finder); step(AGAIN, size, WIDE, finder)
    p.same("the picture after a photo with 21:9")
    p.wide(0)
    for finder in (1, 0): step(FIRST, 0, WIDE, finder); step(AGAIN, 0, WIDE, finder)
    p.same("after 21:9 was switched off")
    print("  21:9: the windows of Live View on both displays, sizes L, M and S, and stock's again when it is off", flush=True)


# ---- The review from the finished photo ----
ORDER, WORK, PHOTOS = 0x038EC4A0, 0x038E9AE0, 0x038E6D20    # stock's order for the display, its work on it, its list of photos
JOBS, FRAME, MESSAGE = 0x8300000, 0x50000000, 0x8220000     # records of photos, the 4:3 frame that stock keeps of a photo, a message
KERNEL = (0x12B6094, 0x12B64BC, 0x12B65AC, 0x12B6624, 0x119E224, 0x12E40F4, 0x12B7148, 0x12B712C, 0x12B720C, 0x23221C8, 0x12B92F0, 0x12B9054, 0x12B90D4, 0x5921C,
          0x49220, 0x59234, 0x2312128, 0x59224, 0x12B6834, 0x12B6884)
#   lines above and below: rear display, finder, the small picture in the finder. The spec has them for L, M and S
BARS = {0: ((164, 166), (168, 163), (162, 168)), 1: ((204, 207), (210, 203), (202, 210)), 2: ((247, 250), (252, 247), (246, 252))}
CLOSE = ((61, 64), (67, 60), (59, 68))                      # the first step closer, 146 %, on the rear display
PANELS = ((1024, 768), (1280, 960), (1280, 960))
NEW, CHANGED, KEPT, LEFT = 0x022D0F10, 0x022D1F88, 0x022D1198, 0x022EBEF8   # stock shows a photo, on the other display, the last one without its job, notes the last one
UP, DOWN, NEARER, AWAY, CLOSER = 8, 9, 0x10, 0x11, 0x02A32DE8           # orders: scroll, a step closer and back; the steps closer than the whole photo
RAW_ONLY = 0x16                                             # stock's number for the size of the picture in a RAW file: 4000x3000 for every shape


class Review(Camera):
    """Stock's review task from the order to the picture in memory, with stock's own pool of pictures. The kernel's calls do nothing. The
    scaler of the ISP writes in every line of the picture which line of the frame it comes from, and its fill unit writes black."""
    def __init__(s, a, card):
        super().__init__(a, card)
        s.image, s.sent, s.painted = a.ram, [], 0
        for at in KERNEL: s.put(at, struct.pack("<2I", 0xE3A00000, 0xE12FFF1E))
        s.ok(s.lib.uc_mem_map(s.uc, 0x39000000, 0x2000000, 3))
        s.on(0x022C7E38, lambda *_: 0)                      # news for the UI
        s.on(0x022918AC, lambda *_: 1)                      # the photo still has its memory
        s.on(0x012B6C9C, lambda _q, m, *_: s.sent.append(s.get(s.w32(m + 8), 0x44)) or 0)
        s.on(0x0229F78C, lambda _job, a, b, _w: s.scale(a, b))
        s.on(0x022A099C, lambda a, b, *_: s.scale(a, b))
        s.on(0x022B8990, s.fill)
        for at in (0x022DEED0, 0x02311548, 0x023112E0, 0x022DFA9C, 0x022DE7CC): s.on(at, s.error)
        s.spy("painter", 0x022F0F88)
        for name, at in (("bars", 0x022F1AEC), ("last", 0x022EC0AC)): s.note(name, at, (R[12], CPSR))

    def error(s, *args): raise AssertionError(("stock's own error", [hex(v) for v in args], hex(s.reg(LR))))

    def record(s, a):
        """A picture as stock notes it: address, bytes from line to line, bytes of a line, lines."""
        return struct.unpack("<Q", s.get(a + 8, 8)) + struct.unpack("<3I", s.get(a + 0x1C, 12))

    def scale(s, a, b):
        (a, line, _, lines), (b, step, width, count) = s.record(a), s.record(b)
        rows = ((a - FRAME) // line + (2 * np.arange(count) + 1) * lines // (2 * count) + 1).astype("<u4")
        for i, row in enumerate(np.repeat(rows[:, None], width // 4, 1)): s.put(b + i * step, row.tobytes())
        return 0

    def fill(s, p, *_):
        at, step, width, count, _ = struct.unpack("<Q4I", s.get(p, 24))
        first, line, _, lines = s.record(WORK + 0x698)
        assert first <= at and at + (count - 1) * step + width <= first + lines * line, ("painted outside the picture", hex(at), step, width, count)
        assert count > 3, ("a bar of so few lines: stock has never asked its painter for one, and it waits for the end without a limit", count)
        for i in range(count): s.put(at + i * step, bytes(width))
        return 1

    def fresh(s):
        """The review as after switching on."""
        for at, n in ((PHOTOS, 0xB4000), (0x0399B000, 0x20000), (0x02A32000, 0x3000)): s.put(at, s.image[at:at + n])

    def photo(s, i, size, shape, display, focus=(0xFFFF, 0xFFFF), raw=0, old=0):
        """Photo i has just been made: its record, with the frame stock keeps, and the photo's own lines in it. raw: there is no JPEG. Then both are
        the whole frame, as small as the picture in the RAW file (0x022E9354, 0x0229DC4C). old: Playback has made it from a RAW file."""
        j, jpeg = JOBS + 0x7680 * i, RAW_ONLY if raw else size
        s.put(j, bytes(0x7680)); s.u32(PHOTOS + 0x5898, JOBS)
        for at, v in ((0x8DA, shape), (0x8D8, size), (0xD46, jpeg), (0x906, raw), (0x935, old), (0x8F7, display > 0), (0x8F6, 0xD * (display == 2))): s.u8(j + at, v)
        for at, v in ((0x3896, focus[0]), (0x3898, focus[1]), (0x2C, 0x100 + i)): u16(s, j + at, v)
        (w, h), (pw, ph) = ((s.call(0x012DAED4, jpeg, k), s.call(0x012DB044, jpeg, k)) for k in (0, shape))
        picture = lambda at, wide, high: struct.pack("<QQQIIIIII", 0, at, 0, w * 2 * high, w * 2, wide * 2, high, 0x00100402, 0)
        for at in (0x1B8, 0x6C8): s.put(j + at, picture(FRAME, w, h))
        s.put(j + 0x128, picture(FRAME + (h - ph) // 2 * w * 2 + (w - pw), pw, ph))
        if s.sym: s.call(s.sym["gfx_r64_photo"], j)
        s.u32(PHOTOS + 0xF8, i)

    def show(s, start, display, *args, mode=None, zoom=0, by_hand=()):
        """From stock's order to the picture: the order, stock's message to its worker, the worker. The painter has to come to an end."""
        s.call(0x02293CF8, 0); s.call(0x022912A4, 0); s.call(0x022DDD14); s.call(0x022C440C)     # nothing in the pool, in its two lists, on the display
        s.sent.clear(); s.count["painter"] = 0
        if mode is not None: s.u8(ORDER + 0x10, mode); s.u8(ORDER + 0x20, display); s.u32(ORDER + 0x28, zoom)
        s.run(start, STOP, args, 4_000_000)
        assert len(s.sent) == 1, "no message to the worker"
        for at, v in by_hand: s.u8(WORK + at, v)
        s.put(MESSAGE, s.sent[0])
        s.run(0x022F4494, STOP, (MESSAGE,), 4_000_000)
        at, line, _, _ = s.record(WORK + 0x698)
        return np.frombuffer(s.get(at, line * 1200), "<u4").reshape(1200, line // 4)


def review(a):
    p = Pair(a, Review)
    known, count, few = {}, [0, 0], []
    width, tall = ([p.stock.call(at, size, shape) for size in range(3)] for at, shape in ((0x012DAED4, WIDE), (0x012DB044, 0)))     # of the photo, of the 4:3 frame
    small = p.stock.call(0x012DB044, RAW_ONLY, 0)                                           # lines of the frame in a RAW file
    above = [(tall[size] - PHOTO[size][0]) // 2 for size in range(3)]                       # lines of the 4:3 frame above the 16:9 photo

    def judge(old, new, wide, size, display, note, spec, raw):
        """The rows of both pictures. 21:9: a row that shows a cut line of the 16:9 photo is black, every other row is stock's."""
        count[not wide] += 1
        if not wide:
            assert (old == new).all(), (note, "not stock's picture")
            return
        w, h = PANELS[display]
        old, new, (_, first, below) = old[:h, :w // 2], new[:h, :w // 2], PHOTO[size]
        row = old[:, w // 4].astype(int)
        line = (row - .5) * (tall[size] / small if raw else 1) - above[size]             # the line of the photo in every row
        def bars(black): return (h, h) if black.all() else (int(np.argmin(black)), int(np.argmin(black[::-1])))
        got, want = bars(~new.any(1)), bars((row == 0) | (line < first) | (line >= below))
        assert (new[got[0]:h - got[1]] == old[got[0]:h - got[1]]).all(), (note, "other lines than stock's", got)
        if spec: assert max(abs(x - y) for x, y in zip(spec, want)) <= 1, (note, spec, want)
        near = 1 + 2 * raw
        if any(0 < y < 4 for y in want): few.append((got, want))
        if got == spec or not spec and all(abs(x - y) <= near or not x and y <= 3 + near for x, y in zip(got, want)): return
        kind = "the whole photo" if spec in BARS[display] else "RAW only, enlarged" if raw else "all of it cut away" if want == (h, h) else "enlarged"
        text = f"{note}: {got[0]} and {got[1]} black lines, not {(spec or want)[0]} and {(spec or want)[1]}"
        assert kind in KNOWN and got == KNOWN[kind][display][size], text
        known.setdefault(kind, []).append(text)

    def step(what, wide, size, display, start, *args, spec=None, raw=0, **more):
        old, new = (g.show(start, display, *args, **more) for g in p.both)
        for regs in p.stock.seen["bars"] + p.ours.seen["bars"] if wide else (): del regs[R[3]]      # the upper bar
        assert p.stock.seen == p.ours.seen and p.ours.seen["bars"], (what, "registers behind a hook")
        for found in (*p.stock.seen.values(), *p.ours.seen.values()): found.clear()
        assert wide or p.ours.count["painter"] == p.stock.count["painter"], (what, "the painter")
        judge(old, new, wide, size, display, f"{what}, size {NAME[size]}, display {display}", spec, raw)

    def photo(on, size, shape, display, line=None, i=3, raw=0, old=0):
        """Photo i for this display: whole, or enlarged around the focus on this line. The next one will be of the other kind already, but this one
        has its own note of what it is."""
        p.wide(on)
        focus = (0xFFFF, 0xFFFF) if line is None else (2000, (line + above[size]) * small // tall[size]) if raw else (width[size] // 2, line)
        for g in p.both:
            g.photo(i, size, shape, display, focus, raw, old)
            g.u8(PHOTOS + i * 0x1478 + 0xBB47, 1 if line is None else 3)
        p.wide(1 - on)

    def saved(i=3):
        """The saving task has cut the JPEG in the meantime: r64_wide.c says so in the note of the photo."""
        g, j = p.ours, JOBS + 0x7680 * i
        if g.call(g.sym["gfx_r64_uncut"], j): g.u8(g.call(g.sym["gfx_r64_shot"], j) + 14, 2)
        assert not g.call(g.sym["gfx_r64_uncut"], j)

    def leave(i=3):
        """The photo is saved. Then the eye leaves the finder: stock notes the photo for the rear display, and its record is free."""
        saved(i)
        for g in p.both:
            g.run(LEFT, STOP, (i,), 3_000_000)
            assert len(g.seen["last"]) == 1
            g.put(JOBS + 0x7680 * i, bytes(0x7680))

    def fresh():
        for g in p.both: g.fresh()

    def every(on, shape, old=0):
        """A photo of this shape in every size: on both displays, then on the other one, enlarged at several lines, in the small picture."""
        wide, kind = on and shape == WIDE and not old, f"shape {shape}, 21:9 {'on' if on else 'off'}{', from a RAW file' * old}"
        for size in range(3):
            lines, first, below = PHOTO[size]
            for display in (0, 1):
                fresh(); photo(on, size, shape, display, old=old)
                step("a new photo, " + kind, wide, size, display, NEW, spec=BARS[display][size])
                saved(); step("the other display, " + kind, wide, size, 1 - display, CHANGED, mode=2, spec=BARS[1 - display][size])
                for line in (0, first - 200, first, lines // 2, below - 1, below + 200, lines - 1):
                    fresh(); photo(on, size, shape, display, line, old=old)
                    step(f"enlarged at line {line}, {kind}", wide, size, display, NEW)
            fresh(); photo(on, size, shape, 2, old=old)
            step("the small picture, " + kind, wide, size, 2, NEW, by_hand=((0, 0x19), (1, 2)), spec=BARS[2][size])

    for shape in range(7):
        for on in (0, 1) if shape != WIDE else (0,): every(on, shape)
    every(1, WIDE, 1)
    p.same("the review without 21:9")
    print(f"  {count[1]} pictures that are no 21:9 photo: every pixel and the memory as without the add-on", flush=True)
    every(1, WIDE)

    # The last photo on the rear display, when the eye has left the finder. The photo has its own shape, whatever the menu says by then
    fresh()
    for i, (on, size, shape) in enumerate(((1, 0, 2), (1, 0, 1), (1, 1, 2), (0, 1, 2), (1, 2, 2), (1, 2, 3), (0, 0, 2), (1, 0, 2))):
        wide, what = on and shape == WIDE, f"photo {i}, shape {shape}, 21:9 {'on' if on else 'off'}"
        photo(on, size, shape, 1, i=i)
        step(what, wide, size, 1, NEW, spec=BARS[1][size])
        leave(i)
        for order, spec in ((dict(mode=2), BARS[0][size]), (dict(mode=0, zoom=1), CLOSE[size])):
            for now in (on, 1 - on, on): p.wide(now); step(f"{what}, the last one, now {'on' if now else 'off'}, {order}", wide, size, 0, KEPT, spec=spec, **order)

    # Scrolling over both edges of the photo, and all steps of the zoom from the closest one to the whole photo
    for size, (lines, first, below) in PHOTO.items():
        for line, order in ((first + 300, UP), (below - 300, DOWN), (first + 100, AWAY)):
            fresh(); photo(1, size, WIDE, 1, line); leave()
            step(f"the last one at line {line}", 1, size, 0, KEPT, mode=0)
            for i in range(40):
                whole = order == AWAY and p.stock.r8(CLOSER) == 1
                step(f"order {order:#x}, {i + 1} times from line {line}", 1, size, 0, KEPT, mode=order, spec=BARS[0][size] if whole else None)
                if whole or order != AWAY and i == 11: break

    # Few lines of what is cut away at an edge of the display. They stay: see Review.fill
    for size, closer, order, n in ((1, 3, DOWN, 1), (0, 2, DOWN, 4), (0, 4, UP, 6), (2, 6, UP, 5)):
        fresh(); photo(1, size, WIDE, 1); leave(); few.clear()
        step("the last one", 1, size, 0, KEPT, mode=2, spec=BARS[0][size])
        for i in range(closer): step(f"{i + 1} steps closer", 1, size, 0, KEPT, mode=NEARER)
        for i in range(n): step(f"{closer} steps closer, then order {order:#x}, {i + 1} times", 1, size, 0, KEPT, mode=order)
        assert few and all(not x for got, want in few for x, y in zip(got, want) if 0 < y < 4), (NAME[size], closer, order, n, few)

    # Photos without a JPEG: whole, and enlarged in the middle and at the upper edge
    for size, (lines, first, below) in PHOTO.items():
        for display in (0, 1):
            for line in (None, lines // 2, first - 200):
                fresh(); photo(1, size, WIDE, display, line, raw=1)
                step(f"RAW only, {'whole' if line is None else f'enlarged at line {line}'}", 1, size, display, NEW, spec=None if line else BARS[display][size], raw=1)
        leave(); step("RAW only, the last one", 1, size, 0, KEPT, mode=0, raw=1)
    p.same("the review with 21:9")
    wrong = sum(map(len, known.values()))
    print(f"  {count[0]} pictures with 21:9, " + (f"{wrong} of them wrong" if wrong else "all right"), flush=True)
    for kind, found in known.items(): print(f"  KNOWN FAULT, {kind}: {len(found)} pictures, the first: {found[0]}", flush=True)
    assert known.keys() == KNOWN.keys(), ("mended, take it out of KNOWN", KNOWN.keys() - known.keys())
    return wrong


# ---- Playback ----
HEAD, ANSWER, RECORD = 0x8210000, 0x8218000, 0x01B19D78     # what stock has read from the head of a file, what it makes of it, the file on the screen
MAKER, MODEL, BODY = b"FUJIFILM", b"GFX100S", bytes(range(0x41, 0x5F))                          # in the camera's own data, the last one is its number
#   a 21:9 file, and the 16:9 one of the same width in stock's list
CINEMA = {(11648, 4992): (11648, 6552), (8256, 3528): (8256, 4640), (4000, 1712): (4000, 2248),
          (11648, 5824): (11648, 6552), (11648, 3880): (11648, 6552), (5824, 4368): (11648, 8736)}


def play(a):
    p = Pair(a)
    for g in p.both:
        for at, text in ((0x16F, MAKER), (0x15C, MODEL), (0x11B, BODY)): g.put(0x4E08000 + at, text)
        for name, at, free in (("turn", 0x04338AD0, (R[1], R[2], R[12], LR)), ("done", 0x04338B04, (*R[:4], R[12], LR, CPSR)),
                               ("row", 0x02175E30, (*R[:3], R[12], LR, CPSR)), ("start", 0x021104D8, (*R[:3], R[12], LR, CPSR))): g.note(name, at, free)
        for at, v in ((0x01158C54, 0), (0x01158954, 0), (0x010B1174, 1), (0x010B0ECC, 1)): g.on(at, lambda *_, v=v: v)    # no message on the screen, a card is there
        for at, v in ((0x01CC1B70 + 0xD1B, 1), (0x01CC1B70 + 0xD07, 0), (0x01CC1B70 + 0xD0D, 1), (0x01CC1B70 + 0xCCB, 2), (0x01CBFB70 + 0x4DB, 0)): g.u8(at, v)
        u16(g, 0x01CC2840, 0x8004)

    def opened(g, w, h, turn, small, kind=1, movie=0, maker=MAKER, model=MODEL, body=BODY):
        """Stock's look at the head of a file: is it a file of this camera and of a size it knows, is it from this very body, how has it to be turned?"""
        g.put(HEAD, bytes(0x800)); g.put(ANSWER, b"\xEE" * 12)
        u16(g, HEAD + 0x4C, turn); u16(g, HEAD + 0x70, small); g.u32(HEAD + 0x2C, w); g.u32(HEAD + 0x30, h); g.u8(HEAD + 0x25, kind)
        for at, text in zip((0x2D, 0x4D, 0x44D) if movie else (0x75, 0x95, 0x6BD), (maker, model, body)): g.put(HEAD + at, text)
        g.put(STACK, struct.pack("<I", movie)); g.call(0x043388D4, ANSWER, ANSWER + 4, ANSWER + 8, HEAD)
        return g.r8(ANSWER), g.r8(ANSWER + 4), g.w32(ANSWER + 8)

    at, known = 0x044EC20C, []
    while (size := struct.unpack("<2h", p.stock.get(at, 4)))[0] >= 0: at += 12; known.append(size)
    assert len(known) == 40 and not set(known) & CINEMA.keys() and set(known) >= set(CINEMA.values())
    near = [(w + x, h + y) for w, h in CINEMA for x, y in ((0, 1), (0, -1), (1, 0), (-1, 0), (0, 8), (0, -8))]
    mixed = [(w, h) for w, _ in CINEMA for _, h in CINEMA if (w, h) not in CINEMA]
    others = dict.fromkeys(known + [size[::-1] for size in (*known, *CINEMA)] + near + mixed + [(7000, 3000), (1, 1)])
    files = ({}, dict(kind=4), dict(body=BODY[::-1]), dict(maker=b"OTHER"), dict(model=b"GFX100"), dict(movie=1))
    count = [0, 0]
    p.wide(0)                                               # an old file stays what it is
    for size in (*others, *CINEMA):
        for more in files:
            for turn, small in ((6, 6), (8, 8), (3, 3), (1, 1), (6, 1), (1, 8), *((i, i) for i in (0, 2, 4, 5, 7, 9)), (6, 0)):
                cinema = size in CINEMA and not {"maker", "model", "movie"} & more.keys() and 0 < turn < 9 and small
                want, got = opened(p.stock, *(CINEMA[size] if cinema else size), turn, small, **more), opened(p.ours, *size, turn, small, **more)
                note = f"{size[0]}x{size[1]}, {more}, turned {turn} and {small}: {got} and not {(0, *want[1:]) if cinema else want}"
                if cinema:                                  # as the 16:9 file, but for the mark that lets stock cut or shrink a file of a known size
                    assert got == (0, *want[1:]) and want[0] == 1 and got[2] == {1: 0, 3: 2, 6: 1, 8: 3}.get(turn, got[2]), note
                    assert not p.ours.seen["turn"] and p.stock.seen["done"] == p.ours.seen["done"], (note, "registers")
                else: assert got == want and p.stock.seen == p.ours.seen, (note, p.stock.seen, p.ours.seen)
                for found in (*p.stock.seen.values(), *p.ours.seen.values()): found.clear()
                count[bool(cinema)] += 1
    p.same("files in Playback")
    print(f"  {count[1]} orientation checks for 21:9, 6x12, 6x17 and 25MP files, matching the source. {count[0]} at others: as without the add-on", flush=True)

    def raw(g, kind, mark, w, h):
        """RAW CONVERSION for the file on the screen: its row in the menu, 0 or 2 for a grey one, and stock's answer to the button for it."""
        g.put(RECORD, bytes(0x640)); g.put(RECORD, bytes((kind, mark, 1))); g.put(RECORD + 0x418, struct.pack("<2H", w, h))
        return g.call(0x02170F44, 9, 0xEB), g.call(0x02110428)

    opens = set()
    for size in (*others, *CINEMA, *(size[::-1] for size in CINEMA)):
        cinema = size in CINEMA or size[::-1] in CINEMA
        for kind in range(0x14):
            for mark in (0, 1):
                want, got = raw(p.stock, kind, mark or cinema, *size), raw(p.ours, kind, mark, *size)
                note = f"RAW CONVERSION, {size[0]}x{size[1]}, kind {kind}, mark {mark}: {got} and not {want}"
                assert got == want and p.stock.seen == p.ours.seen, (note, p.stock.seen, p.ours.seen)
                for found in (*p.stock.seen.values(), *p.ours.seen.values()): found.clear()
                if cinema and got == (0, 1): opens.add(kind)
    assert opens == {7, 8, 9, 0xB}, opens
    p.same("RAW CONVERSION")
    print("  RAW CONVERSION: allowed beside the six sizes, upright or not, for every kind of file with a RAW. Everything else as without the add-on", flush=True)


# ---- The picture behind STORING ----
def storing(a):
    """With CLARITY stock's first step (89) leaves a small picture of the photo, and the add-on keeps it for the time between PLAY and Playback."""
    preview.SOURCE = preview.source()
    new, old = (card and preview.camera(a.unicorn, a.ram, bytes(0x72000), card, a.slot) for card in (a.card, a.older))

    def kept(p, shape, size, wide, check=0):
        """One photo with PLAY pressed: the registers of the finder and the rear display, and the lines of the picture."""
        g, n = p.g, 5
        g.u8(preview.NEXT, 0); g.call(g.sym["gfx_r64_wide_use"], wide)
        at = record(p.c, n, 3, pair.WIDTH, pair.LINES, size, shape)
        g.u32(at + 296 + 8, pair.INPUT); g.u8(at + 0x8D8, size)
        g.call(g.sym["gfx_r64_photo"], at); g.call(g.sym["gfx_r64_wide_use"], 1 - wide)     # the next photo will be of the other kind already
        assert g.call(0x022E0034, n, 0) == 0                # stock adds the photo to its list
        work = pair.Worker(n, n, 0); work.ops = [89]; p.run([work])
        g.u8(preview.NEXT, 4)
        regs = []
        for w, h in ((1280, 960), (1024, 768)): g.u32(preview.PANEL, h << 16 | w); regs.append(preview.shown(p))
        if check: preview.check_picture(p, regs[1], shape)
        lines = np.frombuffer(g.get(regs[1][0x168], 1024 * 768 * 2), "<u4").reshape(768, 512)
        g.call(0x022C2D34, n); assert g.call(0x022E011C, n) == 0                            # stock frees the photo and takes it off the list
        return regs, lines

    for shape in range(7):
        regs, plain = kept(new, shape, 0, 0, 1)             # its shape and its colours by plain arithmetic
        assert (regs[0][0x178], regs[0][0x17C]) == (960 << 16 | 1280, 0x0CCC0CCC), "the finder doesn't show all of the picture"
        for size in range(3):
            note = f"behind STORING, size {NAME[size]}, shape {shape}"
            for p, wide in ((new, 0), (new, 1), (old, 0)):
                if not p or shape == WIDE and wide: continue
                now, lines = kept(p, shape, size, wide)
                assert now == regs and (lines == plain).all(), (note, "21:9 on" if wide else "the older build" if p is old else "21:9 off", "another picture")
            if shape != WIDE: continue
            now, lines = kept(new, shape, size, 1)
            full = (lines != 0x80800000).any(1)
            got = int(np.argmax(full)), int(np.argmax(full[::-1]))
            assert got == (165, 165), f"{note}, 21:9 on: {got[0]} and {got[1]} black lines, not 165 and 165"
            assert now == regs and (lines[165:603] == plain[165:603]).all(), (note, "other lines than those of the 16:9 photo")
    for p in filter(None, (new, old)): pair.close(p)
    print("  21:9: 165 black lines above and below, for both displays, L, M and S. Every other shape as before" + (" and in the older build" if old else ""), flush=True)


# ---- What the add-on draws over Live View ----
SHADOW, TICK, HEAP = 0x01CB1CE8, 0x0005C104, 0x01B232BC     # what the driver has for the display, the 10 ms clock, the heap of stock's interface
CLEARS, WAITS = 0x01281408, 0x01281780                      # stock's drawing task clears its picture, and waits for the next message
SCOPES, STEADY, CLIPPED, FALSE_COLOR = 42, 45, 4, 6         # two rows of the menu, and two choices in the first
GREY = 0x80806464                                           # two dots of level 100, in the picture and in false colour


class Drawn(Cam):
    """The packaged UI code over a frame of Live View. Stock's filled boxes are noted, not drawn."""
    def __init__(s, a):
        super().__init__(a.unicorn, a.ram, a.card, a.slot)
        g, s.ink, s.boxes, s.mail = s.g, None, [], []
        signed = lambda *v: tuple(i - (i >> 31 << 32) for i in v)
        g.on(0x0136AB1C, lambda _kind, _n, at, _: setattr(s, "ink", struct.unpack("<4f", g.get(at, 16))) or 0)
        g.on(0x0136BA34, lambda *box: s.boxes.append((*signed(*box), s.ink)) or 0)
        g.on(0x012B6EE8, lambda *_: s.mail.pop(0) if s.mail else 0)                         # the mailbox: -50 without a message in time
        g.on(0x012B6834, lambda *_: 0); g.on(0x012B6884, lambda *_: 0)                      # the lock of the drawing is free
        s.start(); displays(g)

    def look(s, name, size, ring=3):
        """A frame of Live View, then stock clears its drawing for the next one. The boxes from the top of the display, and the window of the photo."""
        g, (finder, panel, big, layer, *_) = s.g, VIEWS[name]
        s.own[SIZE], s.own[PANEL] = size, finder
        s.renew()
        g.u8(INPUT + 0xA1, panel); g.u8(INPUT + 0x57C, big)
        s.at, s.line = frame(g, ring=ring)
        s.regs = registers(g)
        s.width, s.height = (1280, 960) if finder else (1024, 768)
        g.u32(SHADOW + 0x44, s.height << 16 | s.width); g.u32(TICK, g.w32(TICK) + 20)
        s.boxes.clear()
        g.run(CLEARS, CLEARS + 4, (0, 0, s.width, s.height))
        assert s.boxes[0][:4] == (0, 0, s.width, s.height), "stock's own clearing"
        window = shown(s.regs, layer, s.at, s.line)
        assert window[:4] == place(name, size) or not s.row(WIDE_ROW), (name, NAME[size], window, "not the window of 21:9")
        return [(x, s.height - y - h, w, h, ink) for x, y, w, h, ink in s.boxes[1:]], window

    def wait(s, *mail):
        """The task waits for a message. Gives the kind of the one it works on next."""
        s.mail = list(mail)
        s.g.u32(0x018A4538, 0)
        s.g.run(WAITS, WAITS + 4, (106, 0x018A4538, 0xFFFFFFFF, 0))
        return s.g.w32(0x018A4538) & 0xFFFF


def assist(a):
    c = Drawn(a)
    pick_size(c, 0, 1, DIAL=1)
    crop_frame(c)
    c.menu(DIAL=2)
    assert not c.look("rear", 0)[0], "something is drawn with everything off"
    sampled(c)


def crop_frame(c):
    """The crop on the front dial. The lines of the photo that are left are a rectangle around the middle of the 4:3 picture."""
    g, count = c.g, 0
    g.run(0x020D8950, STOP, (4,))                           # a press: the dial has the crop
    assert g.call(g.sym["gfx_r64_frame"]) == 0
    for turn in range(14):
        g.u8(STACK + 0x34, 1); g.run(0x020D927C, STOP, (0x44, 0, 0, 0))
        for size, (lines, first, below) in PHOTO.items():
            for name in VIEWS:
                drawn, (x, y, w, h, *_) = c.look(name, size)
                note = f"the frame of the crop, {name}, size {NAME[size]}, {turn + 1} turns"
                if VIEWS[name][1] == 11:
                    assert not drawn, (note, "drawn over two pictures")
                    continue
                across = g.call(g.sym["gfx_r64_frame"]) / 11648                             # of the width of the sensor
                k = w * across / g.call(0x012DAED4, size, WIDE)                             # lines of the display for a line of this photo
                want = (c.width - w * across) / 2, c.height / 2 - (lines / 2 - first) * k, (c.width + w * across) / 2, c.height / 2 + (below - lines / 2) * k
                canvas = np.zeros((c.height, c.width), int)
                for i, (bx, by, bw, bh, _) in enumerate(drawn): canvas[by:by + bh, bx:bx + bw] = i + 1
                ys, xs = np.nonzero(canvas > len(drawn) - 4)                                # the last four boxes are the frame, two dots wide
                got = int(xs.min()) + 2, int(ys.min()) + 2, int(xs.max()) - 1, int(ys.max()) - 1
                assert max(abs(i - j) for i, j in zip(got, want)) <= 1.5, (note, got, want)
                out = np.ones_like(canvas, bool); out[y:y + h, x:x + w] = False
                assert not canvas[out].any() and not canvas[got[1]:got[3], got[0]:got[2]].any(), (note, "drawn over the bars or inside of it")
                assert (canvas[y:y + h, x:x + w] > 0).sum() == w * h - (got[2] - got[0]) * (got[3] - got[1]), (note, "not all around it is darker")
                count += 1
    # The window moves after the drawing: our wait asks stock for a new one within half a second, and only then
    g.u32(0x018A4540, 0x018A4544); g.u32(0x018A4544, 0x018131A0); g.u32(0x018BCA88, 1); g.u8(0x018A4574, 0)
    for on in (0, 1):
        c.look("rear", 0)
        assert c.wait(*[-50] * 8, 0) == 0, "a new drawing without a reason"
        pick_size(c, 0, on); frame(g)
        assert c.wait(-50, -50, 0) == 0x178D, "the frame of the crop stays where the old window was"
        g.run(0x01281D8C, 0x01281D90)                       # stock's first step with it. The lock is ours already
        assert not g.r8(g.sym["pro_assist_own"])
    print(f"  the frame of the crop: {count} times inside the window and around the lines of the photo, never over two pictures.", end=" ")
    print("It is drawn again when the window moves", flush=True)


def sampled(c):
    """What looks at the picture itself. The lines that go away are overexposed here or move the other way, and nothing may come from them."""
    g, noise = c.g, np.random.default_rng(64).integers(0, 64, (2, 400))
    for ring in (2, 3): g.ok(g.lib.uc_mem_map(g.uc, 0x40000000 + 0x1000000 * ring, 0x400000, 3))
    # The heap of stock's interface, made and filled by stock's functions as it is after switching on: false colour has its memory from there
    assert g.call(0x00040F50, 0x0007C130, 0x0007C164, HEAP, 768000) == 0
    g.u32(0x0007BD00, 0x0007C130); g.u32(HEAP + 0xBB800, 1); g.u32(0x0005B610, 16)
    for n in (192, 3084) * 133: assert g.call(0x0004F568, 1, n, 0x8220000) == 0

    def paint(dots):
        for ring in (2, 3): g.put(0x40000000 + 0x1000000 * ring, dots.astype("<u4").tobytes())

    for name in ("rear", "finder", "small finder"):
        for size, (lines, a, b) in PHOTO.items():
            pick_size(c, size, 0, ordinary=WIDE)
            _, (_, y0, _, h0, first, step) = c.look(name, size)
            cut = lambda line: (line < a) | (line >= b)
            bright = lambda line: cut(line) | (line >= .3 * lines) & (line < .4 * lines)
            rows = np.arange(0x400000 // c.line)
            photo = (rows + .5 - first) * lines / h0 / step                                 # the line of the photo in every row of the picture
            for on in (0, 1):                               # without 21:9 they are part of the picture, so all of this would see them
                pick_size(c, size, on, ordinary=WIDE)
                note = f"{name}, size {NAME[size]}, 21:9 {'on' if on else 'off'}"
                paint(np.repeat(np.where(bright(photo), 0x8080FFFF, GREY)[:, None], c.line // 4, 1))
                # Clipped areas: a mark for each of 42 bands, in the band of the display that shows it
                c.row(SCOPES, CLIPPED)
                drawn, window = c.look(name, size)
                x, y, w, h, *_ = window
                want = [y + j * h // 42 for j in range(42) if bright((y + (j + .5) * h / 42 - y0) * lines / h0)]
                got = [box[1] for box in drawn]
                assert all(box[0] == x and box[2] == w for box in drawn) and len(got) >= 3, (note, "clipped areas", drawn[:4])
                assert set(got) <= {i + d * h // 42 for i in want for d in (-1, 0, 1)} and abs(len(got) - len(want)) <= 2, (note, "clipped areas", got, want)
                # False colour: two frames, then the task makes the coloured copy while it waits, and the next frame shows it
                c.row(SCOPES, FALSE_COLOR)
                for ring in (2, 3): c.look(name, size, ring)
                c.wait(0)
                _, now = c.look(name, size, 2)
                regs = [int(c.regs[r // 4]) for r in LAYERS[1]]
                assert now[:4] == window[:4] and regs[3] and regs[4] == 64 and regs[5] == 192 << 16 | 256, (note, "false colour", now, [hex(r) for r in regs])
                assert abs(h * now[5] - 192) < 1 and abs(w * (regs[2] & 0xFFFF) / 4096 - 256) < 1, (note, "the copy doesn't fill the window")
                copy = np.frombuffer(g.get(regs[3], 256 * 192 * 2), "<u4").reshape(192, 128)
                assert (copy == copy[:, :1]).all() and len(np.unique(copy)) == 2, (note, "colours", [hex(i) for i in np.unique(copy)])
                want = bright((y + np.arange(h) + .5 - y0) * lines / h0)
                got = copy[(np.arange(h) * now[5]).astype(int), 0] != GREY
                assert all(got[i] in want[max(i - 3, 0):i + 4] for i in range(h)), (note, "false colour in the wrong place")
                c.row(SCOPES, 0); c.look(name, size)
                # Motion: the photo moves by 5 dots and -3 lines, a stronger pattern in the lines that go away by -5 dots
                c.row(STEADY, 1)
                dots = np.arange(c.line // 2) + 64
                for dx, dy in ((0, 0), (0, 0), (0, 0), (5, -3)):
                    inside = 60 + noise[0][(dots + dx) // 8][None] + noise[1][(rows + dy + 64) // 8][:, None]
                    level = np.where(cut(photo)[:, None], 4 * noise[0][(dots - dx) // 8][None], inside)
                    paint(0x80800000 | level[:, 1::2] << 8 | level[:, ::2])
                    c.look(name, size)
                (dx, dy), sure = struct.unpack("<2h", g.get(g.sym["g_pro_assist"] + 32, 4)), g.r8(g.sym["g_pro_assist"] + 47)
                assert sure == 3 and abs(dx - (80 if on else -80)) <= 12 and abs(dy + 48) <= 12, (note, "motion in 1/16 dots", dx, dy, sure)
                c.row(STEADY, 0)
    print("  clipped areas, false colour and motion: only from the lines that the display shows, in their place, on both displays, L, M and S", flush=True)


PARTS = {"live": live, "shot": shot, "review": review, "play": play, "storing": storing, "assist": assist}


def main():
    a = argparse.ArgumentParser()
    a.add_argument("card", type=Path)
    a.add_argument("--stock-ram", type=Path, required=True)
    a.add_argument("--lib", required=True)
    a.add_argument("--slot", default="ab")
    a.add_argument("--part", default=",".join(PARTS))
    a.add_argument("--older", type=Path)
    a = a.parse_args()
    a.ram, slots, wrong = a.stock_ram.read_bytes(), a.slot, 0
    with tempfile.TemporaryDirectory() as tmp:
        a.unicorn = library(a.lib, tmp)
        for a.slot in slots:
            for part in a.part.split(","):
                start = time.time()
                wrong += PARTS[part](a) or 0
                print(f"slot {a.slot}, {part}: {time.time() - start:.0f} seconds", flush=True)
    print(f"PASS, but for {wrong} pictures with the faults in KNOWN" if wrong else "PASS")


if __name__ == "__main__":
    main()

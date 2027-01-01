"""The crop on the front dial, CLARITY beside it, 21:9 in the settings, DISPLAYS OFF, and when all of that goes to the capture task.

  python3 tests/replay_controls.py CARD_DIR --stock-ram RAM --lib LIBUNICORN [--slot ab] [--part crop,record,clarity,wide,keys,eye,screens,sending,real]

Everything of ours runs as packaged, with the stand-in for stock's UI and capture task of tests/roll_guest.py around it. What is not asked
for must be what stock does: the dial, the window of a photo, sizes and the settings in use are compared with stock's own code in a
second guest without hooks. SPDX-License-Identifier: GPL-2.0-only
"""
import argparse
import struct
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.card_files import TICK  # noqa: E402
from tests.isp_guest import LR, SP, STACK, STOP, Guest, library  # noqa: E402
from tests.roll_guest import (ACCEPTED, BACK, CLARITY, DARK, DIAL, DONE, EV, EXPOSING, HDR, HELD, INPUT, KEPT, KEYS, MENU, MODE, NAG, NEXT, OK,  # noqa: E402
                              PANEL, PLAY, QUALITY, QUEUE, READY, REFUSED, REVIEW, REVIEW_OFF, S1, S2, SAVING, SCREEN, SENDING, SETTLE, SHAPE, SIZE, STARTING, UP, WAITS,
                              WIDE, Cam)

ZOOMS = [100, 110, 120, 125, 130, 140, 150, 160, 180, 200, 206, 225, 250, 300, 400]
WIDTHS = [11648, 10592, 9712, 9312, 8960, 8320, 7760, 7296, 6464, 5824, 5664, 5184, 4656, 3888, 2912]
MOST = (250, 300, 400)                                      # of the sizes L, M and S
SMALLER, LARGER = 0x43, 0x44                                # the two ways the front dial turns
FULL, HIGH = 11648, 8736
JOB, NOTE, FRAME = 0x8200000, 0x8230000, 0x8240100
OURS = range(0xE80000, 0x1000000)                           # both slots
EYE, ECO, HDMI, IN_ECO = 0x2C, 0xA02D, 0xB3, 0x5A5
VIEW_MODE, EYE_AWAY = 0x678, 0x679                          # stock's parameters
PANELS = {0: ((0, 0), (0, 0)), 1: ((1, 0), (1, 0)), 2: ((1, 0), (0, 0)), 3: ((1, 0), (0, 1)), 4: ((1, 0), (0, 0))}      # eye at the finder, away
HALF = 0x01CC0AA6                                           # 1 from the first answer to a half press to that of its end or of the photo, 14 for the self-timer
SURROUND = 41                                               # the menu row whose choices 12 to 14 crop the JPEG too, since R6.3
SCREENS, DISPLAYS_OFF = 47, 5                               # F2 on the body (internal dispatcher slot 1)
MARKS = 0x01CBF500                                          # stock's marks of the keys that are down, one bit each
PLACE = 0x01CC0028                                          # stock's place of the Fn button that was pressed
NUMBER = 0x01CBF184                                         # stock's number of the photo it asked for last (0x020BAD8C)
CHOICE = 0x02D6A844                                         # stock's mark of a choice of the owner that is not final yet
ROLL_ROWS = [*((9, row) for row in (0x64, 0x66, 0x119, 0x24, 0x11A, 0x2F, 4, 0x142, 0x7E)),     # some of the rows and lists that only a roll greys
             *((group, 0) for group in (0x435, 0x439, 0x43A, 0x5E4, 0x451, 0xF9, 0x47A, 0x476))]
FN = {1: 0x203F, 2: 0x37, 3: 0x38, 8: 0x2026, 9: 0x2028, 10: 0x24, 11: 0x2B}       # the keys of the places, by stock's table 0x014125A8
REDRAW = [0x121, (0x50A, 0)]                                # what stock does after a change of the displays (0x02123E70, 0x02123D1C)

# V3.0 requires all the controls below to pass, with no accepted faults.
KNOWN = {}


class Camera(Cam):
    """The stand-in, and what these settings need besides: the messages of a half press with stock's note of them, VIEW MODE and the eye
    at the finder, stock's own checks after each complete, stock's Fn buttons, what our code stores, and the redraw of the displays."""
    def __init__(self, *a, view=2, eye=1, **k):
        self.asked, self.drawn, self.ran, self.notes, self.got, self.own_sends, self.eaten, self.waking, self.owed, self.on = {}, [], [], [], [], 0, 0, 0, 0, 0
        super().__init__(*a, **k)
        g, on = self.g, self.files._on
        self.hooks = {g.sym["gfx_pro_shoot_ui_event"]: 0x020ACB0C, g.sym["gfx_r64_menu_closing"]: 0x0215BD04}
        on(0x0117390C, lambda *_: 0 if g.reg(LR) in OURS else None)     # when a menu closes: stock keeps what was stored in it, or takes it back
        g.run = lambda *a, run=g.run, **k: self._run(run, *a, **k)
        assert all((g.call(0x01158E10, i), g.call(0x01158E24, i)) == (0, 1 << i) for i in (S1, S2)), "stock's marks of the keys"
        for at in (0x02123E70, 0x02123D1C): on(at, lambda what, how, *_, at=at: self._draw(at, what, how))
        on(0x020DEBCC, lambda *_: (self.ran.append(g.r8(PLACE)), 1)[1])
        self.own.update({HDMI: 0, IN_ECO: 0})
        self.on = 1
        for i, v in ((VIEW_MODE, view), (EYE_AWAY, 1), (0x0A, 2)): self.store(i, v)     # 2 in IMAGE DISPLAY: the 0x9D in OWN
        self.look(eye)

    def _run(self, run, pc, until, *a, **k):
        """These two of ours go in where stock calls them. And an error in the stand-in says what it is, and not only where the guest stopped."""
        if pc in self.hooks: pc = self.hooks[pc]; until = pc + 4
        try: return run(pc, until, *a, **k)
        finally: self.files.check()

    # -- stock --
    def _settings(self, *_):
        if EYE_AWAY in self.param: self.own[PANEL], self.own[DARK] = PANELS[self.param[VIEW_MODE]][self.param[EYE_AWAY]]
        return super()._settings()

    def _store(self, i, v, *_):
        assert self.g.reg(LR) not in OURS or i == EYE_AWAY, f"the stored setting {i:#x} is the owner's alone"
        return super()._store(i, v)

    def _post(self, m, *_):
        super()._post(m)
        i, mod, sub = self.queue.pop()
        if i & ~0xC00 < 0x6000: i, mod = i & ~0xC00, i & 0xC00      # stock's reader at 0x020ACAC8: the number of a key has its status in it
        self.queue.append((i, mod, sub))
        return 0

    def _draw(self, at, what, how):
        if self.g.reg(LR) in OURS:
            assert self.g.w32(EV) == DONE, "drawn again before the capture task has the settings"
            self.drawn.append((what, how) if at == 0x02123D1C else what)

    def _setparam(self, p, *_):
        g = self.g
        if not self.stock:                                  # one of ours: not in front of an event of stock's, nor into a half press
            down = [g.w32(MARKS) >> i & 1 for i in (S1, S2)]
            assert not g.w32(EV) or self.waking, f"sent in front of the event {g.w32(EV):#x}"
            assert not self.half and not g.r8(HALF) and not self.busy, "sent into a half press, or before the answer to another message"
            assert not g.r8(NEXT) and 0x20 < g.r8(INPUT) < 0x25 and not down[1] and (not down[0] or self.owed), "not a moment to send"
            self.own_sends += 1
        super()._setparam(p)
        self.answers.sort(key=lambda a: a[0])
        return 0

    def _half(self, end):
        """The message for a half press, or for its end. Stock's own function notes that it has no answer yet."""
        handle = self.g.call(0x0211F7C8, 0x020B0000 if end else 0x020A0000)
        self.asked[handle] = not end
        self.answers += [(self.now() + 1, ACCEPTED, handle), (self.now() + 3, DONE, handle)]
        self.answers.sort(key=lambda a: a[0])

    def _stock(self, i, kind, mod, sub):
        g, new, n = self.g, i == DONE and sub in self.sent, len(self.taken)
        if i: self.got.append((i, kind))
        if i == NAG and (self.half or g.w32(SAVING) & SENDING): return i        # seen in stock's own main loop: nothing comes of it then
        if i == S1:                                         # owed: this press is lost, because settings are on their way (0x020C3870)
            self.owed = not kind and bool(g.w32(SAVING) & SENDING)
            if self.half if kind == UP else not kind and not self.half and not self.owed: self._half(kind == UP)
        q = len(self.queue)
        if new: g.reg(77, FRAME); g.run(0x02131BB8, 0x02131BFC)     # stock compares the CLARITY in use with the stored one, but not while it saves
        nag = self.queue[q:]
        del self.queue[q:]
        if new and self.kept: self._half(0)                 # in front of the press that stock kept (0x02125F50)
        out = super()._stock(i, kind, mod, sub)
        if new: self.queue = [e for e in self.queue if e[0] != NAG] + nag   # its own answer, and not the one of the stand-in
        if i == S2 and len(self.taken) > n:                 # the first answer to a photo is the end of the half press. Stock sends no other one
            g.u8(HALF, 0); self.half, self.asked = 0, dict.fromkeys(self.asked, 0)
            g.u32(NUMBER, g.w32(NUMBER) + 1)                # stock numbers this photo, and fills its record
            g.put(NOTE, bytes(0x1000)); self.ask("gfx_r64_photo", NOTE)
            self.notes.append(struct.unpack("<2H", g.get(self.ask("gfx_r64_shot", NOTE) + 8, 2) + g.get(self.ask("gfx_r64_shot", NOTE) + 14, 1) + b"\0"))
        if i == ACCEPTED and sub in self.asked: g.u8(HALF, self.asked.pop(sub))
        if new and self.on: g.call(0x0212180C, 1); self.files.check()       # and it looks whether the eye is where the settings say
        if i == EYE:                                        # 0x02167020
            self.store(EYE_AWAY, int(kind == UP))
            if self.param[VIEW_MODE] > 1: self._send()
        if i in FN.values() and not kind: g.run(0x020D131C, STOP, (i,))     # an Fn button does its work when it goes up
        elif i in FN.values() and kind == UP and g.call(0x020D1598, i): g.run(0x020DEBC8, STOP, (i,)); self.files.check()
        return out

    def raw(self, i, mod=0, sub=0, way=QUEUE, first=1):
        self.waking, n = first and i in (S1, S2) and not mod & 0xC00 and self.dark(), self.own_sends
        self.busy = self.g.r8(WAITS) or self.g.w32(SAVING) & 0x1C03
        out = super().raw(i, mod, sub, way, first)
        assert i != REFUSED or self.own_sends == n, "sent again in the same turn as the refusal"
        self.eaten += i == NAG and not out
        assert self.nags < 9, "stock works the settings out and sends them without an end"
        return out

    def step(self):
        """One event, the one pump() would take next: put off, from the queue, an answer, or a timer. 0: nothing is on its way."""
        due = [(a[0], 0) for a in self.answers[:1]] + [(t[0], at) for at, t in self.timers.items()]
        if self.held and not self.g.r8(WAITS): self.raw(*self.held.pop(0), HELD, 0)
        elif self.queue: self.raw(*self.queue.pop(0))
        elif due:
            when, at = min(due)
            self.g.u32(TICK, max(when, self.now()))
            if at: self.g.call(self.timers.pop(at)[1], 9)
            else: self.raw(self.answers[0][1], 0, self.answers.pop(0)[2])
        else: return 0
        return 1

    # -- the owner --
    def store(self, i, v): self.param[i] = v
    def dark(self): return (self.g.r8(INPUT + PANEL), self.g.r8(INPUT + DARK)) == (0, 1)
    def ask(self, name, *a): return self.g.call(self.g.sym[name], *a)

    def look(self, eye):
        """The eye comes to the finder, or goes away. What stock gets of it."""
        out = self.key(EYE, 0 if eye else UP)
        assert self.down(EYE) == bool(eye) and self.param[EYE_AWAY] == int(not eye), "stock no longer knows where the eye is"
        return out

    def view(self, code):
        self.store(VIEW_MODE, code)
        self.renew()

    def clarity(self, v):
        """The owner stores another CLARITY, and stock did not send it yet."""
        self.own[CLARITY] = v & 255
        self.store(0x3E7, v + 6)

    def fn(self, place):
        """One of stock's Fn buttons, down and up. 4: a stroke on the touch screen. Did stock run its function?"""
        n = len(self.ran)
        if place in FN: self.key(FN[place]); self.key(FN[place], UP)
        else: self.g.u8(PLACE, place); self.g.run(0x020DEBC8, STOP, (0,)); self.files.check()
        self.pump(SETTLE)
        assert self.ran[n:] in ([], [place])
        return len(self.ran) - n

    def go(self):
        """The shutter button all the way down and up in one go, as the queue brings it. How many photos stock took."""
        n = len(self.taken)
        self.queue += [(S1, 0, 0), (S2, 0, 0)]; self.pump()
        self.queue += [(S2, UP, 0), (S1, UP, 0)]; self.pump(SETTLE)
        assert not self.half and not self.g.r8(HALF)
        return len(self.taken) - n

    def again(self): return self.box() == ("WAIT: NEW SETTINGS" if "line" in KNOWN else "LIFT FINGER, PRESS AGAIN")

    def frames(self):
        """Once for each frame that is still on the roll."""
        for n in range(36):
            if not self.roll(): return
            yield n
        assert not self.roll(), "a roll without an end"

    def sent_by(self, fn, *a, **k):
        """How often the settings go to the capture task because of this, until nothing more comes."""
        n = self.sends
        fn(*a, **k)
        self.pump(SETTLE); self.told()
        return self.sends - n


class Dial:
    """The front dial. Stock's own code goes through the functions, here and in the guest without hooks. f: stock's bits for them."""
    def __init__(self, cam, stock, f=(1, 2, 0)):
        self.cam, self.stock, self.turned = cam, stock, []
        for i, v in enumerate(f):
            cam.dial[i] = stock.call(0x0102572C, v)
            cam.store(0x322 + i, v); stock.call(0x01021450, 0x322 + i, v, 0)
        cam.store(0x326, 0); stock.call(0x01021450, 0x326, 0, 0)
        for at in (0x01174760, 0x020C0E5C, 0x02131B50, 0x02124124): cam.files._on(at, lambda *_: 0)     # what stock draws then
        cam.files._on(0x0118D1A0, lambda *_: 0)
        cam.files._on(0x020D9280, lambda *_: (self.turned.append([cam.g.reg(66 + i) for i in range(12)] + [cam.g.reg(SP), cam.g.reg(LR)]), 0)[1])

    def press(self, why=4):
        """The function the dial has then: a place of stock's, or our crop."""
        self.cam.g.run(0x020D8950, STOP, (why,))
        self.cam.files.check()
        self.cam.pump()
        return "crop" if self.cam.ask("gfx_r64_gear") else self.cam.param[0x326]

    def as_stock(self):
        self.stock.run(0x020D8950, STOP, (4,))
        return self.stock.call(0x01021470, 0x326, 0)

    def turn(self, way, act=1):
        """3 when the turn is ours. Any other comes to stock's code exactly as without us."""
        n, regs = len(self.turned), []
        for g, until in ((self.stock, 0x020D9280), (self.cam.g, STOP)):
            g.u8(STACK + 0x34, act)
            for i in range(12): g.reg(66 + i, 0x500 + i)
            g.run(0x020D927C, until, (way, 5, 6, 7))
            regs.append([g.reg(66 + i) for i in range(12)] + [g.reg(SP), g.reg(LR)])
        self.cam.files.check()
        if len(self.turned) > n:
            assert self.turned[n:] == [regs[0]] and regs[1][0] == 0
        else:
            assert regs[1][1:13] == [5, 6, 7] + [0x504 + i for i in range(8)] + [STACK], "a register is lost"
        return regs[1][0]


def window(g, job=JOB, size=None, src=(16, 12, FULL, HIGH), kind=0, start=0x0229FA90, **at):
    """The part of the sensor's picture that this photo gets, by the last steps of stock's own 0x0229F78C with or without us in them."""
    keep = g.get(job, 0x1000)
    if size is not None: g.u8(job + 0x8D8, size)
    for k, v in at.items(): g.u8(job + int(k[1:], 16), v)
    g.put(FRAME - 0x34, struct.pack("<4I", *src))
    for r, v in ((71, job), (74, kind), (77, FRAME)): g.reg(r, v)
    g.run(start, 0x0229F8F0)
    g.put(job, keep)
    return struct.unpack("<4I", g.get(FRAME - 0x34, 16))


def middle(w, src=(16, 12, FULL, HIGH)): return src[0] + FULL - w, src[1] + HIGH - w * 3 // 4, w, w * 3 // 4


def crop(new, stock):
    cam = new(); cam.start()
    g, zoom, frame = cam.g, lambda: cam.ask("gfx_r64_zoom100"), lambda: cam.ask("gfx_r64_frame")                         # noqa: E731
    size = lambda v: (cam.own.__setitem__(SIZE, v), cam.renew(), cam.told())                                              # noqa: E731
    assert cam.row(DIAL) == 1, "on from the start"
    cam.menu(DIAL=0)
    d = Dial(cam, stock)
    assert [d.press() for _ in range(5)] == [d.as_stock() for _ in range(5)] == [1, 0, 1, 0, 1], "without CROP ON FRONT DIAL the dial is stock's"
    assert d.turn(LARGER) == 0 and d.turn(SMALLER) == 0 and len(d.turned) == 2
    cam.menu(DIAL=1)
    cam.param[0x326] = 0
    assert [d.press() for _ in range(7)] == [1, "crop", 0, 1, "crop", 0, 1]
    assert d.press(1) == 1 and d.press() == "crop"          # 1: another call of stock's, not a press
    assert cam.box() == "DIGITAL CROP X1.0" and cam.state() == "DIAL: CROP X1.0" and not zoom() and not frame()
    # Every step up and down for each size, and both ends hold. The window is the one stock's own teleconverter would take.
    tele = [0]
    stock.on(0x0129D578, lambda *_: tele[0])
    for s in (2, 1, 0):
        size(s)
        steps = ZOOMS[:ZOOMS.index(MOST[s]) + 1]
        for z in steps[1:] + 2 * [MOST[s]]:
            assert d.turn(LARGER) == 3 and zoom() == z, (s, z, zoom())
        assert cam.box() == f"DIGITAL CROP X{MOST[s] / 100} AE WAIT" and cam.state() == f"DIAL: CROP X{MOST[s] / 100} AE WAIT", cam.box()
        cam.pump(SETTLE); cam.told()
        assert cam.task[0x5C] == 1 and cam.state() == f"DIAL: CROP X{MOST[s] / 100} SPOT", cam.state()
        for z, w in list(zip(ZOOMS, WIDTHS))[len(steps) - 1::-1]:
            cam.pump(); cam.told()
            assert (zoom() or 100, frame() or FULL) == (z, w) and w % 16 == 0 and abs(FULL / w * 100 / z - 1) < 0.005, (s, z, w)
            g.put(JOB, bytes(0x1000)); cam.ask("gfx_r64_photo", JOB)
            for own in range(3):                            # the photo's own size is what counts for the most
                mine = max(w, WIDTHS[ZOOMS.index(MOST[own])])
                for at in (0, 16, 64):                      # up to 64 the add-on takes it for the whole picture of the sensor. Stock's is at 16, 12
                    src = (at, at, FULL, HIGH)
                    assert window(g, size=own, src=src) == (src if w == FULL else middle(mine, src)), (s, z, own)
                    if FULL * 0x4000 % mine == 0 and w != FULL:
                        tele[0] = FULL * 0x4000 // mine
                        assert window(g, size=own, src=src) == window(stock, src=src, start=0x0229F9CC), "stock's teleconverter goes to another place"
            for how in ({"kind": 1}, {"kind": 3}, {"size": 3}, {"size": 4}, {"x947": 1}, {"x947": 2, "xE18": 1},
                        *({"src": s} for s in ((16, 12, 9552, HIGH), (16, 12, FULL, 6368), (65, 12, FULL, HIGH), (16, 65, FULL, HIGH)))):
                stock.put(JOB, g.get(JOB, 0x1000))
                assert window(g, **how) == window(stock, **how), how
            assert window(g, size=s, x935=1) == (16, 12, FULL, HIGH), "a RAW that Playback converts is never cropped"
            assert d.turn(SMALLER) == 3
        assert not zoom() and d.turn(SMALLER) == 3 and not zoom() and len(d.turned) == 2
    # A larger size takes the factor down to its most. Without a turn the old one is back with the smaller size.
    size(2)
    for _ in ZOOMS: d.turn(LARGER)
    for s in (0, 1, 2, 0, 2, 1, 0):
        size(s); assert zoom() == MOST[s] and frame() == WIDTHS[ZOOMS.index(MOST[s])] and cam.state() == f"DIAL: CROP X{MOST[s] / 100} SPOT"
        assert cam.photo(JOB) and window(g, size=s) == middle(frame())
    for s in (3, 4, 0): size(s); assert d.turn(LARGER) == 3 and zoom() == 250, "a size without a most of its own has that of L"
    assert d.turn(LARGER) == 3 and zoom() == 250            # at the end: nothing changes
    size(2); assert zoom() == 400
    size(0); assert d.turn(SMALLER) == 3 and zoom() == 225; size(2); assert zoom() == 225, "the dial goes on from the factor in use"
    for _ in range(3): d.turn(LARGER)
    size(1); assert zoom() == 300 and d.turn(SMALLER) == 3 and zoom() == 250; size(2); assert zoom() == 250
    for _ in ZOOMS: d.turn(SMALLER)
    # The other dials, the other direction of this one, asking only, a lock, and an exposure that runs.
    n = len(d.turned); assert [d.turn(way) for way in (0x25, 0x26, 0x42, 0x45)] == [0] * 4 and len(d.turned) == n + 4 and not zoom()
    cam.param[0x32A] = 1
    assert d.turn(SMALLER) == 3 and zoom() == 110 and d.turn(LARGER) == 3 and not zoom()
    cam.param[0x32A] = 0
    assert d.turn(LARGER, 0) == 3 and not zoom()
    cam.locked = 1
    assert d.turn(LARGER) == 0 and not zoom() and len(d.turned) == n + 5
    cam.locked = 0
    for exposing in (1, 2):
        g.u8(EXPOSING, exposing); assert d.turn(LARGER) == 3 and not zoom()
    g.u8(EXPOSING, 0)
    # A photo keeps what it was taken with, in every later step, and the next one gets the new crop.
    for _ in range(4): d.turn(LARGER)
    cam.pump()
    jobs = [JOB + 0x4000 * i for i in range(3)]
    for j in jobs: g.put(j, bytes(0x1000))
    assert cam.photo(jobs[0]); w = frame()
    cam.key(S1); assert cam.key(S2) == S2
    cam.free(0); d.turn(LARGER); assert window(g, JOB + 0x20000) == middle(w), "a photo without a note goes by what the last one had"
    cam.ask("gfx_r64_photo", jobs[1]); cam.free(1); cam.key(S2, UP); cam.key(S1, UP)
    assert cam.photo(jobs[2])
    assert [window(g, j)[2] for j in jobs] == [w, w, frame()] and frame() != w
    assert window(g, JOB + 0x20000) == middle(frame()), "a photo without a note goes by what is set now"
    # Leaving the crop keeps the factor. Then the dial is stock's again.
    kept, n = zoom(), len(d.turned)
    assert d.press() == 0 and zoom() == kept and d.turn(LARGER) == 0 and len(d.turned) == n + 1
    assert cam.state() == "CROP X1.4", cam.state()
    d.press(); assert d.press() == "crop" and zoom() == kept
    # Neither of the two 35 mm settings has a crop of ours, and both say so. Movies leave the dial to stock.
    for at in (0x52C, 0x58D):
        cam.own[at] = 1; cam.renew()
        assert not zoom() and not frame() and d.turn(LARGER) == 3 and cam.box() == "CROP: 35MM FORMAT MODE OFF" and not zoom()
        d.press(); d.press(); cam.pump(400); assert cam.box() == "" and d.press() == 0 and cam.box() == "CROP: 35MM FORMAT MODE OFF"
        cam.own[at] = 0; cam.renew()
        assert zoom() == kept and d.press() == 1 and d.press() == "crop"
    for mode in (0x22, 0x23, 0x24): cam.own[0] = mode; cam.renew(); assert zoom() == kept
    for mode in (0x20, 0x25, 0x2C):
        cam.own[0] = mode; cam.renew()
        assert not zoom() and not frame() and d.turn(LARGER) == 0 and [d.press() for _ in range(3)] == [0, 1, 0], hex(mode)
        cam.own[0] = 0x21; cam.renew()
        assert zoom() == kept and d.press() == 1 and d.press() == "crop"
    # A photo that begins with a RAW which Playback converts. Stock uses the records again, so this one had a photo of ours in it.
    assert cam.photo(jobs[0]) and window(g, jobs[0]) == middle(frame()) and window(g, jobs[0], x935=1) == (16, 12, FULL, HIGH)
    # A roll: the dial belongs to stock, 135 has its own frame, and the crop comes back after the roll.
    cam.menu(FILM=0, FORMAT=0, ROLL=1)
    assert not zoom() and frame() == 9552
    cam.param[0x326] = 0
    assert [d.press() for _ in range(3)] == [1, 0, 1]
    n = len(d.turned)
    assert d.turn(LARGER) == 0 and len(d.turned) == n + 1
    assert cam.photo(jobs[0]) and window(g, jobs[0]) == window(g, JOB + 0x20000) == middle(9552) and window(g, jobs[0], x935=1) == (16, 12, FULL, HIGH)
    for _ in cam.frames(): cam.photo()
    assert zoom() == kept
    cam.menu(FILM=0, FORMAT=5, ROLL=1); assert not frame()
    cam.photo(jobs[0]); assert window(g, jobs[0]) == (16, 12, FULL, HIGH)
    for _ in cam.frames(): cam.photo()
    # One and three functions of stock's on the dial.
    for f, want in (((1, 0, 0), [0, "crop", 0, "crop"]), ((1, 2, 4), [1, 2, "crop", 0, 1, 2]), ((0, 0, 0), ["crop", 0, "crop"])):
        cam = new(); cam.start()
        d = Dial(cam, stock, f)
        got = [d.press() for _ in range(len(want) + 2)]
        assert any(got[i:i + len(want)] == want for i in range(3)), (f, got)
    # SURROUND VIEW 1.30X, 1.60X and 2.06X JPEG TEST crop as in R6.3: size L in 4:3, in P, S, A and M, no 35 mm crop, and never in a roll.
    g = cam.g
    for row, w in ((11, FULL), (12, 8960), (13, 7296), (14, 5664)):
        cam.row(SURROUND, row)
        assert [window(g, size=s) for s in range(3)] == [middle(w), (16, 12, FULL, HIGH), (16, 12, FULL, HIGH)], row
    for at, v in ((0, 0x25), (0, 0x2C), (SHAPE, 2), (0x58D, 1)):
        keep, cam.own[at] = cam.own[at], v
        cam.renew(); assert window(g) == (16, 12, FULL, HIGH), hex(at); cam.own[at] = keep; cam.renew(); assert window(g) == middle(5664)
    known("surround", window(g, x935=1) == (16, 12, FULL, HIGH))
    cam.menu(FILM=0, FORMAT=5, ROLL=1); cam.photo(JOB); assert window(g) == (16, 12, FULL, HIGH)
    return f"{len(ZOOMS)} factors, up and down, per size and per photo"


def record(new):
    """The two instructions around the hook in stock's 0x02313D20: the film goes into the record, or 0 when it comes from us."""
    cam = new(); cam.start()
    g, at = cam.g, 0x8220000
    for roll in (0, 1):
        if roll: cam.menu(FILM=5, FORMAT=6, ROLL=1)
        for converted in (0, 1):
            g.put(JOB, bytes([0xEE]) * 0x1000); g.u8(JOB + 0x935, converted); g.u32(at + 8, 0x1234)
            for r, v in ((70, JOB), (77, at)): g.reg(r, v)
            g.run(0x02313E90, 0x02313E94, (1, 2, 3, 4))
            assert g.reg(66) == 0x1234 and [g.reg(67 + i) for i in range(3)] == [2, 3, 4]
            assert cam.ask("gfx_r64_film", JOB) == (12 if roll and not converted else 0)
            if not converted: assert g.r8(JOB + 0x8E0) == (0 if roll else 0xEE)
    films = lambda: [cam.ask("gfx_r64_film", at) for at in (JOB, JOB + 0x20000)]            # noqa: E731
    for _ in cam.frames(): assert cam.photo(JOB) and (films() == [12, 12] or not cam.roll())
    assert films() == [12, 0], "the last frame is developed when the roll is over. A photo without a note goes by what is chosen then"
    return "its film"


def clarity(new, stock):
    """0 with an HDR JPEG or a crop, its row and its list grey with a 0, and the owner's own value again as soon as neither is on."""
    cam = new(); cam.start(); g = cam.g

    def menu(x): return [x.call(0x02170F44, 9, 0x39)] + [x.call(0x02170F44, 0x3E7, v) for v in range(11)] + [x.call(0x021697E4, 0x3E7)]

    def off(yes):
        """The value in use and in the capture task, the one the owner stored, and what the menu shows. Not covered: all as stock."""
        cam.told()
        assert g.r8(INPUT + CLARITY) == cam.task[CLARITY] == (0 if yes else cam.own[CLARITY]) and cam.param[0x3E7] - 6 & 255 == cam.own[CLARITY]
        if yes: return menu(g) == [2] * 12 + [5]            # 2: greyed. 5: the 0 in the list
        for at, n in ((INPUT, 0x5D8), (MODE, 4)): stock.put(at, g.get(at, n))
        stock.call(0x01021450, 0x3E7, cam.param[0x3E7], 0)
        return menu(g) == menu(stock)

    def alone():                                            # what only a roll greys is as stock has it
        for at, n in ((INPUT, 0x5D8), (MODE, 4)): stock.put(at, g.get(at, n))
        return all(g.call(0x02170F44, *at) == stock.call(0x02170F44, *at) for at in ROLL_ROWS)

    def choose(v, takes=1):                                 # in stock's own list, by stock's own code. The menu sends after that
        g.run(0x0215DEBC, STOP, (0x3E7, 5 - v))
        if takes: cam.own[CLARITY] = v & 255; cam._send()
    assert cam.row(HDR) == 3 and off(1) and alone(), "the camera starts with HDR JPEG"
    assert cam.sent_by(cam.menu, HDR=0) == 1 and off(0) and alone() and menu(stock) == [0] * 12 + [11 - cam.param[0x3E7]] != [0] * 12 + [5]
    for hdr in (1, 2, 3, 0): assert cam.sent_by(cam.menu, HDR=hdr) == 1 and off(hdr == 3), hdr
    for hdr in (3, 0): cam.row(HDR, hdr); assert cam.sent_by(cam.key, 3) == 1 and off(hdr == 3), "chosen with a button, where stock works nothing out"
    for at, v in ((MENU, 1), (MODE, 4), (MODE, 5), (NEXT, 4), (INPUT, 0x20), (INPUT, 0x25), (INPUT, 0x2C)):        # moved over in a list, and taken back with BACK
        n, keep = cam.sends, g.r8(at)
        g.u8(at, v)
        for hdr in (3, 0): cam.row(HDR, hdr); cam.key(3)
        g.u8(at, keep); cam.key(3); cam.pump(SETTLE); assert cam.sends == n and off(0), hex(at)
    g.u8(MENU, 1); g.u8(MODE, 5); cam.row(HDR, 3); assert menu(g) == [2] * 12 + [5] and g.r8(INPUT + CLARITY) == 3, "in the same menu, nothing worked out yet"
    cam.row(HDR, 0); assert off(0); g.u8(MENU, 0); g.u8(MODE, 3)
    for v in (-5, 5, 3): assert cam.sent_by(choose, v) == 1 and off(0) and g.r8(INPUT + CLARITY) == v & 255
    # The dial: at once on the first step, no more messages on the next ones, and back at 1.0.
    cam.menu(DIAL=1); d = Dial(cam, stock); d.press(); assert d.press() == "crop" and off(0)
    assert cam.sent_by(d.turn, LARGER) == 1 and off(1) and alone() and cam.own_sends
    for _ in range(3): assert cam.sent_by(d.turn, LARGER) == 0 and off(1)
    assert cam.sent_by(d.press) == 0 and off(1), "the crop stays when the dial has another function"
    for hdr in (3, 0): assert cam.sent_by(cam.menu, HDR=hdr) == 1 and off(1)
    # Not covered any more while the 35 mm crop takes the place of ours, and in movies.
    for at, v in ((0x58D, 1), (0x52C, 1), (0, 0x2C)):
        keep, cam.own[at] = cam.own[at], v
        assert cam.sent_by(cam.renew) == 1 and off(0), hex(at)
        cam.own[at] = keep; assert cam.sent_by(cam.renew) == 1 and off(1)
    cam.row(HDR, 3); cam.own[0] = 0x2C; cam.renew(); assert cam.task[CLARITY] == cam.own[CLARITY]; known("movies", off(0))
    cam.row(HDR, 0); cam.own[0] = 0x21; cam.renew(); assert off(1)
    # The greyed list stores nothing. The owner changes the value all the same, as with a stored bank of settings, and has it after the cover.
    assert cam.sent_by(choose, -2, 0) == 0 and off(1) and cam.param[0x3E7] == 9
    for v in (-4, 0, 5): cam.clarity(v); assert cam.sent_by(cam.renew) == 1 and off(1)
    assert "crop" in (d.press(), d.press()) or d.press() == "crop"
    for _ in range(3): assert cam.sent_by(d.turn, SMALLER) == 0 and off(1)
    assert cam.sent_by(d.turn, SMALLER) == 1 and off(0) and g.r8(INPUT + CLARITY) == 5 and not cam.drawn
    # Stock's own check after each complete: while the value is covered it ends here, and otherwise stock works the settings out again, once.
    assert cam.eaten and not cam.nags
    cam._send(); cam.clarity(-2); assert cam.sent_by(cam.pump) == 1 and cam.nags == 1 and off(0) and g.r8(INPUT + CLARITY) == 0xFE
    d.turn(LARGER); cam.pump(SETTLE); n = cam.eaten
    cam._send(); cam.clarity(3); assert cam.sent_by(cam.pump) == 0 and cam.nags == 1 and cam.eaten == n + 1 and off(1)
    # Nothing to send when the owner's own value is 0.
    d.turn(SMALLER); cam.pump(SETTLE); cam.clarity(0); cam.renew()
    assert cam.sent_by(d.turn, LARGER) == 0 and off(1) and cam.sent_by(d.turn, SMALLER) == 0 and off(0)
    cam.clarity(3); cam.renew(); assert off(0)
    # A turn while stock takes or saves a photo: the next press waits until the capture task has the new value.
    cam.free(0, 10 ** 6); n = cam.sends
    d.turn(LARGER); cam.pump(SETTLE); assert cam.sends == n and g.r8(INPUT + CLARITY) == cam.own[CLARITY]
    cam.key(S1); assert cam.key(S2) == 0 and cam.again() and cam.key(S2, UP) == 0; cam.key(S1, UP)
    cam.free(1); cam.pump(SETTLE); assert cam.sends == n + 1 and off(1) and cam.photo() and cam.taken[-1][CLARITY] == 0
    d.turn(SMALLER); cam.pump(SETTLE); assert off(0) and cam.photo() and cam.taken[-1][CLARITY] == cam.own[CLARITY]
    # A press at any moment after the turn: a photo with the crop and without CLARITY, or none and a line that says why.
    seen = set()
    for refuse in (0, 1):
        for way, value, width in ((LARGER, 0, 10592), (SMALLER, 3, 0)) * 9:
            cam.refuse = refuse
            d.turn(way)
            for _ in range(len(seen) % 9): cam.step()
            n = cam.go()
            assert (cam.taken[-1][CLARITY], cam.notes[-1][0]) == (value, width) if n else cam.again(), (n, value)
            seen.add((refuse, way, len(seen), n))
            assert off(way == LARGER) and cam.go() == 1 and not cam.drawn
            cam.pump(400)
    assert {n for *_, n in seen} == {0, 1}
    # A roll is HDR JPEG from the first frame to the last, whatever the row says.
    cam.menu(FILM=5, FORMAT=6, ROLL=1)
    for _ in cam.frames(): assert off(1) and cam.photo() and cam.taken[-1][CLARITY] == 0
    assert off(0) and cam.photo() and cam.nags == 1
    return "0 with HDR JPEG, a crop and in a roll, one message for each change, and the owner's value after that"


def wide(new, stock):
    """21:9 is 16:9 for stock. Nothing else differs, and each photo has a note of its own (tests/replay_wide.py cuts it)."""
    cam = new(); cam.start(); g = cam.g

    def on(yes):
        """In use or not. The settings in use and those of the capture task are the owner's but for the shape."""
        cam.told()
        assert cam.used() == {**cam.should(), SHAPE: 2 if yes else cam.own[SHAPE]} and cam.ask("gfx_r64_wide_used") == yes
        for size in range(5):                               # whatever stock asks about a size
            for shape in range(8):
                for at in (0x012DAED4, 0x012DB044): assert g.call(at, size, shape) == stock.call(at, size, shape), (hex(at), size, shape)
                for q in range(5): assert g.call(0x012DCA44, size, q, shape) == stock.call(0x012DCA44, size, q, shape), (size, q, shape)
        return True

    def shut(**rows):                                       # the menu closes on this choice. Stock sends, and nothing of it is done yet
        g.u8(MENU, 1); g.u8(MODE, 5)
        for name, v in rows.items(): cam.row(globals()[name], v)
        g.u8(MENU, 0); g.u8(MODE, 3); cam.ask("gfx_r64_menu_closing"); cam._send()
    assert on(0)
    # The V3.2 image-size selector pairs 21:9 with stock's own 16:9.
    cam.own[SHAPE] = 2; cam.renew()
    for v in (1, 0, 1):                                     # the end of the menu alone brings it there, without another event of stock's
        g.u8(MENU, 1); g.u8(MODE, 5); cam.row(WIDE, v); g.u8(MENU, 0); g.u8(MODE, 3); assert cam.sent_by(cam.ask, "gfx_r64_menu_closing") == 1 and on(v)
    for at, inside, outside in ((0, (0x22, 0x23, 0x24, 0x21), (0x20, 0x25, 0x2C)), (SIZE, (0, 2, 1), (3, 4)), (0x52C, (0,), (1,)), (0x58D, (0,), (1,)),
                                (SHAPE, (2,), (1, 3, 4, 5, 6, 0))):
        for v in outside + inside:
            cam.own[at] = v; cam.renew(); assert on(v in inside), (hex(at), v)
            for own in (0, 2) if v != 0x2C and at != SHAPE else ():     # a photo goes by the settings, not by the row, also with the owner's own 16:9
                cam.own[SHAPE] = own; cam.renew(); assert cam.photo() and cam.wide == cam.notes[-1][1] == (v in inside and own == 2), (hex(at), v, own)
                assert cam.box() == ""; cam.own[SHAPE] = 2; cam.renew()
    # A roll has the shape of its format.
    cam.own[SHAPE] = 5; cam.renew()
    cam.menu(FILM=5, FORMAT=3, ROLL=1); assert cam.used()[SHAPE] == 3 and not cam.ask("gfx_r64_wide_used") and not cam.ask("gfx_r64_wide")
    for _ in cam.frames(): assert cam.photo() and not cam.wide and cam.taken[-1][SHAPE] == 3 and cam.box() != "SAVED AS 16:9, NOT 21:9"
    cam.pump(400); assert on(0)
    cam.own[SHAPE] = 2; cam.renew(); assert on(1)
    # Each photo has a note of it. One that could not be cut is told, once. A RAW that Playback converts is never 21:9.
    for cut in (1, 0, 1):
        assert cam.photo(cut=cut) and cam.wide == 1 and cam.box() == ("" if cut else "SAVED AS 16:9, NOT 21:9"), cam.box()
        cam.pump(400); assert cam.box() == ""
    for size, (full, high, top) in enumerate(((6552, 4992, 768), (4640, 3528, 576), (2248, 1712, 256))):      # top: the lines that go there
        for converted in (0, 1):
            g.put(JOB, bytes(0x1000)); g.u8(JOB + 0x935, converted); g.u8(JOB + 0x8DA, 2); g.u8(JOB + 0x8D8, size)
            cam.ask("gfx_r64_photo", JOB); assert cam.ask("gfx_r64_wide_height", JOB, 0) == (0 if converted else high)
            if not converted:                               # and how far below the middle of the 16:9 photo its own is
                assert cam.ask("gfx_r64_wide_height", JOB, JOB + 0x2000) == high and g.w32(JOB + 0x2000) == top + high // 2 - full // 2 & 0xFFFFFFFF, size
            for at, v in ((0x8DA, 0), (0x8D8, 3), (0x8D8, 4)):      # stock made another shape or size of it
                keep = g.r8(JOB + at); g.u8(JOB + at, v); assert not cam.ask("gfx_r64_wide_height", JOB, 0), (hex(at), v); g.u8(JOB + at, keep)
            cam.saved(JOB); assert cam.box() == ("" if converted else "SAVED AS 16:9, NOT 21:9"); cam.pump(400); cam.box()
    # Switched while stock takes or saves a photo: that one keeps its shape, and the next one waits for the new settings.
    for yes in (0, 1):
        g.put(JOB, bytes(0x1000)); g.u8(JOB + 0x8DA, 2); cam.ask("gfx_r64_photo", JOB)
        cam.free(0, 10 ** 6); cam.menu(WIDE=yes); assert on(not yes) and cam.go() == 1 and cam.notes[-1][1] == (not yes) and cam.taken[-1][SHAPE] == 2
        cam.free(1); cam.key(3); cam.pump(SETTLE); assert on(yes) and bool(cam.ask("gfx_r64_wide_height", JOB, 0)) != yes
    # A press at any moment after the menu closed on the other choice: what the photo is taken with and its note never differ.
    seen = set()
    for refuse in (0, 1):
        for k in range(20):
            shut(WIDE=k & 1); cam.refuse = refuse
            for _ in range(k // 2): cam.step()
            n = cam.go()
            assert (cam.notes[-1][1], cam.taken[-1][SHAPE]) == (k & 1, 2) if n else cam.again(), (k, n)
            assert on(k & 1) and cam.go() == 1 and cam.notes[-1][1] == k & 1; cam.pump(400); seen.add(n)
    assert seen == {0, 1} and not cam.nags and not cam.drawn
    # Without the choice, stock's own 16:9 stays what it is.
    cam.menu(WIDE=0); cam.own[SHAPE] = 2; cam.renew(); assert on(0)
    assert cam.photo() and not cam.wide and cam.box() == ""
    return "is stock's 16:9 in the settings, only where it can be cut, and every photo goes by what it was taken with"


class Off:
    """F2 set to DISPLAYS OFF, and what has to be true when they went off or on: in the settings in use, in the capture task, one message
    for each change, stock's redraw after it, and the owner's VIEW MODE as it was."""
    def __init__(self, cam):
        self.cam = cam
        cam.row(SCREENS, DISPLAYS_OFF)

    def __call__(self, how=None):
        cam = self.cam
        self.before, self.lit, self.drawn = cam.used(), cam.sends, len(cam.drawn)
        assert cam.fn(1) == 0 if how is None else how(cam)
        cam.told()
        assert cam.used() == {**self.before, PANEL: 0, DARK: 1} and cam.sends == self.lit + 1 and cam.drawn[self.drawn:] == REDRAW
        assert cam.ask("gfx_r64_dark") == 1
        self.lit, self.drawn = cam.sends, len(cam.drawn)
        return True

    def still(self):                                        # dark, and nothing was sent
        self.cam.pump(SETTLE)
        return self.cam.dark() and self.cam.sends == self.lit and len(self.cam.drawn) == self.drawn

    def light(self, sends=1, drawn=1):                      # the owner's own display, by VIEW MODE and the eye of this moment
        cam = self.cam
        cam.pump(SETTLE); cam.told()
        at = PANELS[cam.param[VIEW_MODE]][cam.param[EYE_AWAY]]
        assert (cam.used()[PANEL], cam.used()[DARK]) == at and cam.ask("gfx_r64_dark") == (at == (0, 1))
        assert cam.roll() or cam.used() == {**cam.should(), PANEL: at[0], DARK: at[1]}
        return cam.sends == self.lit + sends and cam.drawn[self.drawn:] == REDRAW * drawn


def known(what, right):
    """What has to be right, but for the faults listed above. When one is gone, the test says so, and the list has to follow."""
    assert right == (what not in KNOWN), f"{'mended, take it out of KNOWN' if right else 'wrong'}: {what}"
    if not right: print(f"  KNOWN FAULT, {what}: {KNOWN[what]}", flush=True)


def keys(new, stock):
    """What each button does while the displays are off: every key of stock's own table 0x01591E24, touches, dials, the eye sensor."""
    cam = new(); cam.start(); g = cam.g
    assert cam.fn(1) == 1 and not cam.dark(), "without the choice the button is stock's"
    cam.row(53, 1)  # original Q behavior in this legacy all-keys sweep. Dual Q has its own suite.
    off = Off(cam)
    table = [struct.unpack("<3H", g.get(0x01591E24 + 6 * i, 6)) for i in range(100)]
    table = {i for scan, i, _ in table[:next(n for n, t in enumerate(table) if not t[0])]}
    dial = {i for i in table if 0x300A <= i <= 0x3018}
    only = {OK, BACK, PLAY, 0x11, 0x24, 0x2B, 0x2022, 0x2026, 0x2028, 0x2039, 0x2046, *range(0x3A, 0x43)}
    assert len(dial) == 11 and only < table and {0x25, 0x26, 0x43, 0x44, EYE, S1, S2, FN[1], FN[2], FN[3]} < table
    for i in sorted(table - {S1, S2, EYE, FN[1], FN[2], FN[3]}):
        off()
        out = cam.key(i)
        if i in dial: assert out == i and off.light() and cam.key(i, UP) == i, hex(i)       # lights them, and does its work
        elif i in only:                                     # only lights them: stock gets neither the press nor the release, and no Fn is run
            assert out == 0 and off.light() and cam.key(i, UP) == 0 and not cam.down(i) and len(cam.ran) == 1, hex(i)
            n = len(cam.ran)
            assert cam.key(i) == i and cam.down(i) and cam.key(i, UP) == i and off.light() and len(cam.ran) == n + (i in FN.values()), hex(i)
            del cam.ran[n:]
        else:                                               # dials, plugs, the focus switch, the lamp of the small display on top
            assert out == i and off.still() and cam.key(i, UP) == i and off.still(), hex(i)
            cam.key(OK); cam.key(OK, UP); assert off.light()
    # Another button while the one that lit them is still down: stock gets all of that one, and nothing of the first.
    off(); assert cam.key(OK) == 0 and off.light() and cam.key(BACK) == BACK and cam.key(BACK, UP) == BACK and cam.key(OK, UP) == 0
    # A direction of the lever that is held: the driver repeats it, with the status 0x400 (0x011A0054, times from 0x0117AD3C).
    off(); assert cam.key(0x3A) == 0 and off.light()
    repeat, release = cam.key(0x3A, 0x400), cam.key(0x3A, UP); assert release == 0; known("lever", repeat == 0 and not cam.down(0x3A))
    cam.key(0x3A); cam.key(0x3A, UP)
    # Any of the Fn buttons lights them and does nothing else. Lit, all of them but the first are stock's.
    passed = []
    for place in (1, 2, 3, 4):
        off(); n = len(cam.got); assert cam.fn(place) == 0 and off.light(), place
        passed += [i for i, _ in cam.got[n:] if i == FN.get(place)]
        if place > 1: assert cam.fn(place) == 1 and off.light(), place
    known("fn", not passed)
    # Twice at once, or before it could be done: nothing happens.
    cam.free(0, 10 ** 6); n = cam.sends
    assert cam.fn(1) == 0 and not cam.dark() and cam.fn(1) == 0; cam.free(1); cam.pump(SETTLE); assert not cam.dark() and cam.sends == n
    # Touches do nothing, and stock's STUDIO ECO does not go on with its own work.
    for i in range(0xB00C, 0xB018): assert cam.key(i) == i
    assert cam.key(ECO) == ECO
    off()
    for i in range(0xB00C, 0xB018): assert cam.key(i) == (0 if 0xB00D <= i <= 0xB016 else i) and off.still(), hex(i)      # 0xB00C: the finger is off
    assert cam.key(ECO) == 0 and off.still()
    assert cam.touch() == 1 and off.still(), "a photo that a phone or a computer takes is no reason to light them"
    return f"{len(table)} keys, {len(only)} of them light the displays and do nothing else"


def eye(new, stock):
    """DISPLAYS OFF for each VIEW MODE, with the eye at the finder or away from it, and the eye that comes and goes in the dark."""
    cam = new(); cam.start(); off = Off(cam)
    for code in PANELS:
        for at in (0, 1):
            cam.look(at); cam.view(code); before = dict(cam.param)
            assert cam.ask("gfx_r64_dark") == (PANELS[code][not at] == (0, 1)), "stock's own dark state"
            off()
            for e in (1 - at, at, at, 1 - at): assert cam.look(e) == 0 and off.still(), (code, at, e)
            assert cam.param == {**before, EYE_AWAY: at}
            assert cam.key(OK) == 0 and off.light() and cam.key(OK, UP) == 0, (code, at)
            assert cam.look(at) == EYE and cam.look(1 - at) == EYE
            # The eye moves before the displays are off: stock's as always.
            cam.free(0, 10 ** 6); cam.fn(1); assert cam.look(at) == EYE; cam.free(1); cam.pump(SETTLE); assert cam.dark()
            cam.key(OK); cam.key(OK, UP); cam.pump(SETTLE)
    # Stock's own functions for the light of the LCD take our two settings for its dark state.
    cam.view(2); cam.look(0); lit = cam.task; off(); dark = cam.task
    for at, settings in ((0x8300000, lit), (0x8301000, dark)): stock.put(at, settings)
    assert [stock.call(at, a, b) for at in (0x0227E7BC, 0x0227E80C) for a, b in ((0x8300000, 0x8301000), (0x8301000, 0x8300000))] == [1, 0, 0, 1]
    return "the owner's own display comes back, by where the eye is then"


def screens(new, stock):
    """DISPLAYS OFF: the shutter button from the dark, and the states of the camera that have no such thing."""
    cam = new(); cam.start(); g = cam.g; off = Off(cam)
    # The whole press in one go: one photo, with the lit settings.
    for at in (1, 0):
        cam.look(at)
        off(); assert cam.go() == 1 and off.light() and (cam.taken[-1][PANEL], cam.taken[-1][DARK]) == (at, 0) and cam.task == cam.taken[-1]
        off(); assert cam.photo() and off.light()
    for mode in (0x22, 0x23, 0x24, 0x21): cam.own[0] = mode; cam.renew(); off(); assert cam.key(OK) == 0 and off.light() and cam.key(OK, UP) == 0, hex(mode)
    # Half: lost to our message, and given again once, unless the finger is off by then.
    n, lost = len(cam.got), cam.lost
    off(); cam.queue.append((S1, 0, 0)); cam.pump(SETTLE); assert off.light() and cam.half and g.r8(HALF) == 1 and cam.lost == lost + 1
    cam.pump(300); assert [e for e in cam.got[n:] if e[0] == S1] == [(S1, 0)] * 2; cam.key(S1, UP); assert not cam.half
    n = len(cam.got)
    off(); cam.queue += [(S1, 0, 0), (S1, UP, 0)]; cam.pump(300); assert off.light() and [e for e in cam.got[n:] if e[0] == S1] == [(S1, 0), (S1, UP)] and not cam.half
    # The finger was there before the button: nothing is sent as long as the half press lasts.
    cam.key(S1); n = cam.sends; assert cam.half and cam.fn(1) == 0
    cam.pump(300); assert cam.sends == n and not cam.dark() and cam.half and not cam.ask("gfx_r64_dark"), "a line would wait for the light"
    cam.key(S1, UP); cam.pump(SETTLE); assert cam.dark() and cam.sends == n + 1; cam.key(OK); cam.key(OK, UP); cam.pump(SETTLE)
    cam.key(S1); assert cam.fn(1) == 0 and cam.key(S2) == S2 and cam.key(S2, UP) == S2; cam.key(S1, UP); cam.pump(SETTLE); assert not cam.dark()
    # While a photo is taken or saved the button waits.
    cam.free(0, 10 ** 6); n = cam.sends; assert cam.fn(1) == 0 and cam.sends == n and not cam.dark() and not cam.ask("gfx_r64_dark")
    cam.free(1); cam.pump(SETTLE); assert cam.dark() and cam.ask("gfx_r64_dark")
    cam.key(OK); cam.key(OK, UP); cam.pump(SETTLE)
    for at, v in ((READY, 0), (STARTING, 1), (HALF, 14), *((SAVING + n // 8, 1 << n % 8) for n in (0, 1, 10, 11, 12))):       # see sending()
        keep, n = g.r8(at), cam.sends
        g.u8(at, v); assert cam.fn(1) == 0 and not cam.dark() and cam.sends == n, (hex(at), v)
        g.u8(at, keep); cam.pump(SETTLE); assert cam.dark() and cam.sends == n + 1, (hex(at), v)
        cam.key(OK); cam.key(OK, UP); cam.pump(SETTLE); assert not cam.dark()
    # Refused: it is sent again, and the redraw comes once.
    n = cam.sends, cam.refused, len(cam.drawn)
    cam.refuse = 2; cam.fn(1); cam.pump(SETTLE); assert cam.dark() and (cam.sends, cam.refused, len(cam.drawn)) == (n[0] + 3, n[1] + 2, n[2] + 2); cam.told()
    cam.refuse = 1; cam.key(OK); cam.key(OK, UP); cam.pump(SETTLE); assert not cam.dark() and (cam.sends, cam.refused, len(cam.drawn)) == (n[0] + 5, n[1] + 3, n[2] + 4)
    # A press at any moment after the button: one photo, and the displays are lit.
    for refuse in (0, 1):
        for k in range(12):
            cam.refuse = refuse
            cam.queue += [(FN[1], 0, 0), (FN[1], UP, 0)]
            for _ in range(k): cam.step()
            assert cam.go() == 1, (refuse, k); cam.pump(SETTLE); cam.told(); assert not cam.dark(), (refuse, k)
            cam.refuse = 0; off.lit, off.drawn = cam.sends, len(cam.drawn); assert off.light(0, 0)
    # Not with a monitor on HDMI, and light when one is plugged in. Not when stock's STUDIO ECO is on.
    cam.own[HDMI] = 1; cam.renew(); n = cam.sends
    assert cam.fn(1) == 0 and not cam.dark() and cam.sends == n and cam.box() == "DISPLAYS OFF: NOT WITH HDMI"; cam.pump(400); assert cam.box() == ""
    cam.own[HDMI] = 0; cam.renew(); off(); cam.own[HDMI] = 1; cam.renew(); assert off.light(2)      # stock's own message, then ours
    cam.own[HDMI] = 0; cam.renew()
    cam.own[IN_ECO] = 1; cam.renew(); n = cam.sends; assert cam.fn(1) == 0 and not cam.dark() and cam.sends == n and cam.box() == ""
    cam.own[IN_ECO] = 0; cam.renew()
    # The menu, Playback, sleep: over at the next event, touches reach stock again, the button does nothing. Our message waits for the way back.
    sleep = g.sym["g_ss_state"]
    for at, there, back in ((MENU, 1, 0), (MODE, 4, 3), (MODE, 5, 3), (NEXT, 4, 0), (sleep, 2, g.r8(sleep))):
        off(); g.u8(at, there); cam.key(3); assert cam.key(0xB00F) == 0xB00F and cam.key(OK) == OK and cam.key(OK, UP) == OK, hex(at)
        assert cam.fn(1) == 0 and (at == sleep or cam.sends == off.lit), hex(at)
        g.u8(at, back); cam.key(3); assert off.light(), hex(at)
    for mode in (4, 5):                                     # stock works its settings out on the way there: lit at once
        off(); g.u8(MODE, mode); cam._send(); assert not cam.dark(), mode
        cam.pump(); g.u8(MODE, 3); cam.key(3); assert off.light(2), mode
    for at, v in ((SCREEN, 0x208), (KEYS, 0x04000000)):     # stock's two marks for movies, each alone
        off(); g.u32(at, v); assert cam.key(3) == 3 and cam.key(OK) == OK and cam.key(OK, UP) == OK and off.light(), hex(at)
        g.u32(at, v); assert cam.fn(1) == 0 and off.light(), hex(at); g.u32(at, 0)
    for mode, place in ((0x2C, 0x3010), (0x20, 0x3013), (0x25, 0x3018)):        # the mode dial goes away from P, S, A and M, and back. 0x3010: to movies
        off(); cam.own[0] = mode; cam.key(place); cam.renew(); assert cam.down(place) and off.light(1, 0), hex(mode)
        n = cam.sends; assert cam.fn(1) == 0 and not cam.dark() and cam.sends == n, hex(mode)
        cam.own[0] = 0x21; cam.key(place, UP); cam.key(0x300A); cam.renew(); cam.pump(SETTLE); assert not cam.dark(), hex(mode)
    # With a roll in the camera: its own settings stay, and its frames count.
    cam.menu(FILM=5, FORMAT=6, ROLL=1)
    for n in cam.frames():
        off(); assert cam.photo() if n & 1 else cam.go()
        if not n & 1: cam.saved()
        assert off.light(cam.sends - off.lit)               # and one more after the last frame
    assert n == 7 and cam.used() == cam.should() and cam.key(PLAY) == PLAY and not cam.nags
    return "one photo from the dark, with the lit settings, and nothing goes out while a half press lasts"


def sending(new, stock):
    """When a change of ours goes to the capture task, and the shutter button until it is there. The crop of the dial takes CLARITY away
    with its first step, and that is a change that matters for the photo."""
    cam = new(); cam.start(); g = cam.g
    cam.menu(HDR=0, DIAL=1); d = Dial(cam, stock); d.press(); assert d.press() == "crop"

    def change(): return d.turn(SMALLER if cam.ask("gfx_r64_zoom100") else LARGER)

    def waits(time=80):                                     # with events of stock's, and longer than the two seconds of the soft reasons below
        n = cam.sends
        for _ in range(3): cam.key(3); cam.pump(time)
        return cam.sends == n

    def goes(n=1, then=None):                               # now it is sent, once, and not in front of an event of stock's
        sends = cam.sends
        if then: then()
        else: cam.raw(3); assert cam.sends == sends
        cam.pump(SETTLE); cam.told()
        return cam.sends == sends + n and g.r8(INPUT + CLARITY) == (0 if cam.row(HDR) or cam.ask("gfx_r64_zoom100") else cam.own[CLARITY])

    def sent():                                             # up to the moment when it has gone out
        n = cam.sends
        change()
        for _ in range(99): cam.sends > n or cam.step()
        assert cam.sends == n + 1
    # Each reason to wait, alone: another state of the UI, the menu, a mode besides P, S, A and M, an exposure, the capture task that is not
    # ready or starts, stock that waits for a first answer, a half press in the capture task, the self-timer (14), and each message of stock's
    # that has no last answer yet.
    for at, v in ((MODE, 4), (MODE, 5), (NEXT, 4), (MENU, 1), (INPUT, 0x20), (INPUT, 0x25), (INPUT, 0x2C), (EXPOSING, 1), (EXPOSING, 2), (READY, 0), (STARTING, 1),
                  (WAITS, 1), (HALF, 1), (HALF, 14), *((SAVING + n // 8, 1 << n % 8) for n in (0, 1, 3, 10, 11, 12, 13))):
        keep = g.r8(at)
        g.u8(at, v); cam.row(HDR, 3 - cam.row(HDR)); assert waits(), (hex(at), v)
        g.u8(at, keep); assert goes(), (hex(at), v)
        g.u8(READY, 0); cam.row(HDR, 3 - cam.row(HDR)); assert waits(10); g.u8(READY, 1)       # and with the change there before the reason
        g.u8(at, v); assert waits(), (hex(at), v)
        g.u8(at, keep); assert goes(), (hex(at), v)
    cam.menu(HDR=0)
    cam.free(0, 10 ** 6); change(); assert waits(); cam.free(1); assert goes()
    cam.files.free = False; change(); assert waits(); cam.files.free = True; assert goes()              # the answer of stock's own 0x0210098C
    # What stock asks itself before it sends in other places holds it back too, but not for ever: ten seconds, 8.9 to 11.5 as they are counted,
    # for a choice of the owner that is not final yet, and two for the others.
    g.u8(CHOICE, 1); change(); n = cam.sends; known("choice", waits(290)); cam.pump(280); assert cam.sends == n + 1; cam.told(); g.u8(CHOICE, 0)
    soft = {}
    for at in (0x0115966C, 0x020C9E1C): cam.files._on(at, lambda a, *_, at=at: soft.get(at) if at == 0x020C9E1C or a == 0x01090000 else None)
    for hold, let in ((lambda: g.u8(0x01CC0072, 1), lambda: g.u8(0x01CC0072, 0)), (lambda: soft.update({0x0115966C: 1}), soft.clear),
                      (lambda: soft.update({0x020C9E1C: 0}), soft.clear)):
        hold(); change(); n = cam.sends; assert waits(50) and cam.sends == n
        cam.pump(150); cam.told(); assert cam.sends == n + 1; let()
    for key in (S1, S2):                                    # by stock's marks of the keys alone
        g.call(0x01158E90, key); change(); assert waits(), key; g.call(0x01158ECC, key); assert goes(), key
    # Fingers on the button: not into a half press, and not before both are up after a photo.
    up = lambda: cam.key(S1, UP)                                                           # noqa: E731
    cam.key(S1); change(); assert waits() and goes(1, up)
    cam.key(S1); assert cam.key(S2) == S2; cam.free(0); cam.free(1); change(); assert waits()
    cam.key(S2, UP); assert waits() and goes(1, up)
    # Refused, and without an answer: again, until the capture task has it.
    cam.refuse, n = 3, cam.refused; change(); assert goes(4) and cam.refused == n + 3
    for accepted in (0, 1):
        sent()
        if accepted: cam.step()
        assert g.r8(WAITS) == 1 - accepted
        for handle in cam.sent: g.call(0x0211FCB0, handle, DONE)        # how stock gives a message up (0x020BAEB0)
        cam.answers.clear(); cam.sent.clear(); g.u8(WAITS, 0); assert goes(), accepted
    # A full press before that: none, and the line says why. Stock sees neither the press nor the release. Then one with the new settings.
    def refused(press):
        n = len(cam.got)
        return press() == 0 and cam.again() and S2 not in {i for i, _ in cam.got[n:]}
    g.u8(READY, 0); change(); assert refused(cam.go) and refused(cam.go) and refused(cam.touch)
    known("line", cam.box() == "LIFT FINGER, PRESS AGAIN"); cam.pump(300)
    for mode in (0x20, 0x25, 0x2C, 0x22, 0x23, 0x24, 0x21): g.u8(INPUT, mode); assert cam.go() == (not 0x20 < mode < 0x25), "only photos of P, S, A and M wait"
    g.u8(READY, 1); assert goes() and cam.go() == 1 and cam.touch() == 1 and cam.taken[-1][CLARITY] == cam.taken[-2][CLARITY] == g.r8(INPUT + CLARITY)
    sent(); assert refused(lambda: cam.raw(S2, 0, 0, QUEUE, 0)) and cam.raw(S2, UP, 0, QUEUE, 0) == 0, "sent, and no answer yet"; cam.pump(SETTLE)
    sent(); old = cam.task[CLARITY]; assert g.r8(WAITS) and cam.go() == 1 and cam.taken[-1][CLARITY] == g.r8(INPUT + CLARITY) != old, "stock keeps this one"
    # Should it never work, the camera takes photos all the same, after ten seconds with nothing else going on, and from then on.
    g.u8(READY, 0); change(); cam.pump(880); assert refused(cam.go); cam.pump(180); assert cam.go() == 1 and cam.touch() == 1
    for _ in range(4): cam.pump(500); assert cam.go() == 1
    g.u8(READY, 1); assert goes() and cam.go() == 1
    # A half press that stock drops because of our message: given again after it, once. Not when the finger is off by then.
    presses = lambda n: [k for i, k in cam.got[n:] if i == S1]                              # noqa: E731
    for keys, want in (([(S1, 0, 0)], [0, 0]), ([(S1, 0, 0), (S1, UP, 0)], [0, UP]), ([(S1, 0, 0), (S1, UP, 0), (S1, 0, 0)], [0, UP, 0, 0])):
        n = len(cam.got); sent(); cam.queue += keys; cam.pump(300)
        assert presses(n) == want and bool(cam.half) == (keys[-1][1] == 0) == g.r8(HALF); cam.told()
        if cam.half: cam.key(S1, UP)
    # Another change while the first one is on its way, whatever makes it (stock's UI drops a turn of the dial there): it goes out with the
    # finger on the button, and the half press comes after that one.
    for _ in range(2):
        n, sends = len(cam.got), cam.sends
        sent(); cam.queue.append((S1, 0, 0)); cam.step(); change(); cam.pump(300)
        assert cam.sends == sends + 2 and presses(n) == [0, 0] and cam.half; cam.told()
        assert cam.key(S2) == S2 and cam.key(S2, UP) == S2 and not g.r8(HALF)      # the finger back halfway: the next change waits for it again
        change(); assert waits() and goes(1, up) and presses(n) == [0, 0, UP]
    # Lost once more, because stock sends right behind ours: no third one, not after another change either.
    n = len(cam.got); sent(); cam.queue.append((S1, 0, 0))
    for _ in range(99): (S1, 0, 0x110) in cam.queue or cam.step()
    cam._send(); cam.pump(300); assert presses(n) == [0, 0] and not cam.half; cam.told()
    change(); cam.pump(300); assert presses(n) == [0, 0]; cam.key(S1, UP); cam.pump(SETTLE); cam.told()
    # One that was lost to a message of stock's: ours may go out all the same, and brings it back.
    n = len(cam.got); cam._send(); cam.queue.append((S1, 0, 0)); cam.pump(SETTLE); known("half", presses(n) == [0, 0])
    if not cam.half: change(); assert goes()
    assert presses(n) == [0, 0] and cam.half; cam.key(S1, UP)
    assert not cam.drawn, "the redraw is for the displays only"
    # A turn in the dark, and then a button that lights them: one message for both, and it holds the photo back.
    off = Off(cam); off(); g.u8(READY, 0); change(); assert off.still() and cam.key(OK) == 0 and cam.key(OK, UP) == 0 and refused(cam.go)
    g.u8(READY, 1); assert off.light() and cam.go() == 1
    # A roll. Four photos may be on their way. Presses without a photo do not count when the camera is quiet again, nor does a refused one, and
    # one that stock keeps while it sends comes twice and counts once.
    cam.menu(FILM=5, FORMAT=6, ROLL=1); assert [cam.go() for _ in range(5)] == [1] * 5; cam.free(0, 10 ** 6); n = len(cam.taken)
    cam._send(); cam.queue += [(S1, 0, 0), (S2, 0, 0)]; cam.pump(); assert len(cam.taken) == n + 1
    for _ in range(2): cam.key(S2, UP); assert cam.key(S2) == S2
    for first in (1, 0):
        cam.key(S2, UP); cam.raw(3, 0, 0, KEPT, 0)          # another event that stock kept is no press
        assert cam.raw(S2, 0, 0, QUEUE, first) == 0 and cam.box() == "WAIT: SAVING PHOTO" and cam.key(S2, UP) == 0
        cam.saved(); assert cam.key(S2) == S2
    cam.key(S2, UP); cam.key(S1, UP)
    for _ in range(4): cam.saved()
    cam.free(1); cam.pump(SETTLE); assert cam.state().endswith("6X9 6/8"), cam.state()
    # PLAY waits for the end, from wherever it comes.
    for first in (1, 0):
        assert cam.raw(PLAY, 0, 0, QUEUE, first) == 0 and cam.box() == "FINISH THE ROLL FIRST"
        cam.pump(400); assert cam.box() == "" and cam.raw(PLAY, UP, 0, QUEUE, first) == 0 and cam.box() == ""
    late = new(dict(cam.files)); late.g.u8(MODE, 4); late.start(); assert late.roll()       # a start in Playback: a half press of ours leaves it
    press, release = [k for i, k in late.got if i == S1]; assert press == 0; known("start", release == UP and not late.down(S1))
    for _ in cam.frames(): cam.photo()
    assert cam.key(PLAY) == PLAY and not cam.nags
    return "waits for every reason stock has, comes again after a refusal, and no photo is taken with the old settings"


class Real(Camera):
    """The same camera, but stock's own code works the settings out from its own stored ones. A second guest is stock alone."""
    def __init__(self, lib, ram, *a, **k):
        self.twin, self.first, self.passes = Guest(lib, ram, bytes(0x72000), None), 1, 0
        super().__init__(lib, ram, *a, **k)

    def both(self, at, *a):
        for g in (self.g, self.twin): g.run(at, STOP, a, 80_000_000)

    def _settings(self, *_): self.passes += 1               # and no answer from here: stock's own code runs
    def _stored(self, at): return None
    def _param(self, *_): return None

    def _store(self, i, v, *_):
        super()._store(i, v)
        if self.g.reg(LR) in OURS: self.twin.call(0x01021450, i, v, 0)

    def store(self, i, v):
        self.param[i] = v
        self.both(0x01021450, i, v, 0)

    def _send(self, mode=0):
        """mode: the dial goes to another one, and stock works everything out again."""
        self.stock = 1
        if self.first:                                      # logs, a question to the sensor, and two messages to other tasks
            for g in (self.g, self.twin):
                for at, v in ((0x0119E224, 0), (0x0115A59C, 0), (0x012B6094, 4), (0x0115A540, 0), (0x012C85C4, 0)): g.on(at, lambda *_, v=v: v)
                g.put(MODE, b"\3\3\3\0")
            for at in (0x012CB064, 0x012B6C9C): self.twin.on(at, lambda *_: 0)
            self.first, mode = 0, 0x21
        self.twin.put(MARKS, self.g.get(MARKS, 0x40))       # the eye at the finder is one of the keys that are down
        if mode: self.both(0x01196D40, mode, 0)
        self.both(0x01195BA0, 0)
        self.own = {at: self.twin.r8(INPUT + at) for at in (*self.own, HDMI, IN_ECO)}
        self.g.run(0x020BD550, STOP); self.files.check()
        self.stock = 0

    def _stock(self, i, kind, mod, sub):
        if i == DONE and sub in self.sent:                  # the copy of the capture task that stock's UI looks at
            self.g.put(0x01B1C61C, self.sent[sub])
            self.twin.put(0x01B1C61C, self.twin.get(INPUT, 0x5D8))
        return super()._stock(i, kind, mod, sub)

    def differs(self):
        """Where the settings in use are not those of stock alone: all 0x5D8 bytes. The capture task has the same."""
        self.pump(SETTLE)
        self.twin.run(0x01195BA0, STOP, (0,), 80_000_000)
        ours, own = self.g.get(INPUT, 0x5D8), self.twin.get(INPUT, 0x5D8)
        assert self.task == ours
        return {i: ours[i] for i in range(0x5D8) if ours[i] != own[i]}


def real(new, stock):
    """Stock's own code works the settings out and compares them after each complete. Only what is covered differs from stock alone, and
    nothing of it is left when the cover goes. A message that brings another one for ever would never end here."""
    cam = new(cls=Real); cam.start(); own = cam.twin
    cam.store(0x508, 1); cam.clarity(3); cam.renew()        # no 35 mm crop
    assert cam.differs() == {CLARITY: 0} and cam.eaten and not cam.nags
    cam.menu(HDR=0, DIAL=1); assert cam.differs() == {}
    for mode in (0x22, 0x23, 0x24, 0x2C, 0x21):             # each mode, and movies: nothing is covered there
        cam._send(mode); assert cam.differs() == {}
        cam.row(HDR, 3); cam.key(3); assert cam.differs() == ({} if mode == 0x2C else {CLARITY: 0}), hex(mode)
        cam.row(HDR, 0); cam.key(3); assert cam.differs() == {}
    for v in (1, 0):                                        # with these two stored, stock works them out twice in mode S (0x01195BD0, 0x01195C08)
        for i in (0x765, 0x578): cam.store(i, v)
        cam.row(HDR, 3 * v); cam.passes = 0; cam._send(0x22 - (not v)); assert cam.passes == 2 + 2 * v and cam.differs() == ({CLARITY: 0} if v else {})
    cam.menu(WIDE=1)
    assert cam.differs() == {} and not cam.ask("gfx_r64_wide_used"), "other saved shapes must stay intact"
    # Compare a real 16:9 base in both stores with just one 21:9 choice.
    cam.store(0x439, 2)
    cam.renew()
    assert cam.differs() == {} and cam.ask("gfx_r64_wide_used")
    d = Dial(cam, stock); d.press(); assert d.press() == "crop"
    n = cam.sends; d.turn(LARGER); assert cam.differs() == {CLARITY: 0} and cam.sends == n + 1
    cam.store(0x508, 0); cam.renew(); assert cam.differs() == {}, "the 35 mm crop"
    cam.store(0x508, 1); cam.renew()
    cam.row(SCREENS, DISPLAYS_OFF)
    for code in PANELS:
        for eye in (0, 1):
            cam.look(eye); cam.view(code); at = PANELS[code][not eye]
            assert (own.r8(INPUT + PANEL), own.r8(INPUT + DARK)) == at and cam.differs() == {CLARITY: 0}
            n = cam.sends; assert cam.fn(1) == 0 and cam.dark() and cam.sends == n + 1
            covered = {place: v for place, v, own_v in zip((PANEL, DARK), (0, 1), at) if v != own_v}
            assert {k: v for k, v in cam.differs().items() if k not in (SHAPE, CLARITY)} == covered, (code, eye)
            for e in (1 - eye, eye, 1 - eye): assert cam.look(e) == 0
            assert cam.sends == n + 1 and cam.go() == 1 and cam.sends == n + 2 and cam.differs() == {CLARITY: 0}, (code, eye)
            assert (own.r8(INPUT + PANEL), own.r8(INPUT + DARK)) == PANELS[code][eye]
    for _ in range(3): d.turn(SMALLER)
    cam.menu(WIDE=0); assert cam.differs() == {} and not cam.ask("gfx_r64_wide_used")
    # A roll: what the documents say and nothing else, and after it all of stock's, those too that stock does not work out itself. The other
    # settings of a roll are stored like that already in this image of the camera. tests/replay_loop.py has an owner with others.
    cam.menu(FILM=5, FORMAT=3, ROLL=1); now = cam.differs()
    assert now == {QUALITY: 2, SHAPE: 3, REVIEW: REVIEW_OFF, 0xCE: 0, 0x51C: 8, 0x51D: 8, CLARITY: 0}, now
    for _ in cam.frames(): assert cam.photo() and cam.task == cam.taken[-1] or not cam.roll()
    assert cam.differs() == {} and not cam.nags
    return f"{0x5D8} bytes of settings, only the covered ones differ from stock alone"


PARTS = {"crop": crop, "record": lambda new, stock: record(new), "clarity": clarity, "wide": wide, "keys": keys, "eye": eye, "screens": screens,
         "sending": sending, "real": real}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("card", type=Path)
    ap.add_argument("--stock-ram", type=Path, required=True)
    ap.add_argument("--lib", required=True)
    ap.add_argument("--slot", default="ab")
    ap.add_argument("--part", default=",".join(PARTS))
    a = ap.parse_args()
    ram = a.stock_ram.read_bytes()
    with tempfile.TemporaryDirectory() as work:
        uc = library(a.lib, work)
        for slot in a.slot:
            for part in a.part.split(","):
                new = lambda content=(), cls=Camera, **k: cls(uc, ram, a.card, slot, content, **k)      # noqa: E731,B023
                print(f"slot {slot}, {part}: {PARTS[part](new, Guest(uc, ram, bytes(0x72000), None))}", flush=True)
    print("PASS")


if __name__ == "__main__":
    main()

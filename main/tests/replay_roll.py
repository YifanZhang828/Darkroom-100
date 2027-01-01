"""A roll of film from loading to the last frame, as packaged, both slots: the settings it covers and when the capture task gets them,
which presses take a photo, what goes to the card and comes back after a power loss, the greyed rows, and what the screen says.

  python3 tests/replay_roll.py CARD_DIR --stock-ram RAM --lib LIBUNICORN --library ROLL_LIB [--slot a] [--part settings,touch] [--films 0-6]

ROLL_LIB is roll.c of the R6.4 library as a shared library. Each record the camera writes must be one that the library takes.
V3.0 extensions are checked separately before projecting the common fields to the R6.4 reference.
Every part stands for itself, so that they can run side by side.
SPDX-License-Identifier: GPL-2.0-only
"""
import argparse
import ctypes as C
import random
import struct
import sys
import tempfile
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests import roll_guest  # noqa: E402
from tests.card_files import TICK  # noqa: E402
from tests.isp_guest import MEM_HOOK, STOP, library  # noqa: E402
from tests.roll_guest import *  # noqa: E402,F403
from tests.roll_guest import OWN, PowerOff, Cam  # noqa: E402

A, B = "A:\\ROLLA.R64", "A:\\ROLLB.R64"
FILMS = [(2, 6), (3, 6), (4, 3), (6, 6), (7, 3), (12, 6), (13, 7), (14, 6), (25, 7), (27, 7), (28, 7), (29, 7), (31, 6), (32, 6)]
FORMATS = [(1, 24, 1, 1), (1, 36, 2, 1), (2, 16, 4, 0), (3, 12, 4, 3), (4, 10, 4, 6), (5, 9, 4, 0), (6, 8, 4, 1)]
JOB, HALF, GONE, DEPTH, GRAIN, COLOR = 0x8100000, 0x01CC0AA6, 0x802A, 0x5A0, 0x522, 0x7B
# What a roll fixes, but for the shape and the grain: L, FINE, no RAW, standard film, IMAGE DISPLAY off, no last photo on the rear display ...
# Stock's names for +0x7B, COLOR: 0 EXTRA_HEAVY ... 4 STANDARD ... 8 EXTRA_LIGHT.
FIXED = {SIZE: 0, QUALITY: 2, RAW: 0, 0x79: 0, 0xCE: 0, REVIEW: REVIEW_OFF, REVIEW + 1: 0, 0x57D: 0, 0x51C: 8, 0x51D: 8, 0x578: 0, 0x579: 0, DEPTH: 1,
         0x5A1: 0, COLOR: 4, CLARITY: 0}
OWNER = {**OWN, 0x76: 0, COLOR: 2, DEPTH: 0}                # +0x76 is an old SATURATION without a row, always 0
SHAPES = {1: "135", 2: "645", 3: "6X6", 4: "6X7", 5: "6X8", 6: "6X9"}
NEW, SAVING_PHOTO, LAST = "LIFT FINGER, PRESS AGAIN", "WAIT: SAVING PHOTO", "ROLL COMPLETE - PRESS PLAY"
# Stock does not work these out at 0x011926C4: a dial, a menu or a button puts them in. The parameters they are stored in, and that of CLARITY.
ELSEWHERE, STORED = (QUALITY, RAW, REVIEW, REVIEW + 1), {RAW: 0xCB, REVIEW: 0x0A, CLARITY: 0x3E7}
# Other settings of the owner's, none as before, and none as in a roll where there are more than two
OTHER = {SIZE: 2, QUALITY: 0, SHAPE: 2, RAW: 1, 0x79: 5, REVIEW: 0x9E, 0x51C: 4, 0x51D: 12, 0x578: 2, 0x579: 1, 0x5A1: 2, COLOR: 6, CLARITY: 5}
TWICE, TOUCHED, SWITCHED, USED = 0x765, 0x01CC2803, 0x01191D3C, 0x01B1C61C                    # see Stock


class Library:
    def __init__(self, path):
        self.lib = C.CDLL(str(path))
        self.lib.gfx_film_name.restype = C.c_char_p

    def read(self, data):
        if len(data) < 80: return None
        w = struct.unpack_from("<20I", data)
        if w[1] in (5, 6): return list(w) if self.phase(w) else None
        r = (C.c_uint32 * 20)()
        ok = self.lib.gfx_roll_read(r, bytes(data[:80]), 80)
        return list(r) if not ok else None

    def phase(self, w):
        state = self.lib.gfx_roll_state
        if w[1] not in (5, 6): return state((C.c_uint32 * 20)(*w))
        if zlib.crc32(struct.pack("<19I", *w[:19])) != w[19] or not w[3]: return 0
        if w[17] != int(w[18] != 0) or w[18] > 27: return 0
        if w[1] == 6 and w[18] < 2: return 0
        if w[1] == 5 and (w[10] or w[7] >= w[6]): return 0
        v = list(w)
        v[1], v[18] = 4, w[17]
        v[19] = zlib.crc32(struct.pack("<19I", *v[:19]))
        phase = state((C.c_uint32 * 20)(*v))
        return (4 if phase == 2 else 0) if w[1] == 5 else phase
    def name(self, film): return self.lib.gfx_film_name(film).decode()

    def load(self, film, size, frames, mode=1, date=0, after=None):
        """The record the library itself makes of a new roll, in place of the one before."""
        w = (C.c_uint32 * 20)(*(after or ()))
        assert after or not self.lib.gfx_roll_init(w)
        assert not self.lib.gfx_roll_load_ex(w, film, size, frames if size == 1 else 0, mode, date)
        return w

    def frame(self, w): assert not (self.lib.gfx_roll_reserve(w, w[3], w[8]) or self.lib.gfx_roll_settle(w, w[3], w[9], 1))


class Files(roll_guest.Files):
    """The two places stock has for open files. An open that fails holds none. With `stays` a file whose close failed holds one for good:
    then nothing of ours may open another one, and Card must not take the one that is left for a fault of ours.
    looking: 3 while stock still looks at the card."""
    looking = 0

    def _on(self, address, fn): super()._on(address, (lambda d, *_: self.looking or fn(d)) if address == 0x012B2664 else fn)

    def _start(self, name, *a, **k):
        super()._start(name, *a, **k)
        if name == self.fail == "open": self.open = None

    def _receive(self, *a):
        left = self.open if self.stays and not self.pending else None
        if left: self.open = None
        out = super()._receive(*a)
        self.open = left or self.open
        return out


roll_guest.Files = Files


class Stock(Cam):
    """Cam, with what stock's own code does with the shutter button. A half press, its end and a photo are messages to the capture task too, noted by
    stock's own 0x0211F7C8. While settings are on their way a half press is lost (0x020C3870), and full presses are kept, every one of them, until
    `complete` (0x02125F50). While a photo is exposed both do nothing. A full press without a half press in front is asked for anew (0x01FBE57C):
    both presses, with 0x100, on a list that is read first, and also when the finger is off already. So one full press can pass our last hook three times.
    drives, fail: the card when the camera is switched on. loader: the tick from which on the card task has time for us. deny: photos to be refused.
    got: the presses that reached stock's state charts, each once. What stock puts off passes our first hook before that.
    rolls: for each photo the roll that was in the camera then. A press of PLAY never gets there with a roll, no release without its press.
    A touch (TOUCHED) is let go by stock's own 0x020D9CF0, right after it has asked for the photo. Where there is none, somebody has to call that.
    With the parameter TWICE stock works its settings out a second time in the same go, at 0x01195C08. SWITCHED: is RAW switched for one photo?
    After a refusal of whatever message stock takes all of its settings in use back from the capture task (0x020BEB44), which has them in USED."""
    def __init__(self, *a, drives="A", fail=None, loader=0, **k):
        self.card, self.loader, self.shot, self.exposure, self.broken, self.deny = (drives, fail), loader, 0, 3, 0, 0
        self.front, self.back, self.ring, self.times, self.got, self.rolls, self.pressed = [], [], [], [], [], [], set()
        self.order, self.asked = bytes(0x5D8), 0            # the settings that were sent last; DISPLAYS OFF was pressed, and is not sent yet
        super().__init__(*a, **{"own": OWNER, **k})
        self.store(self.own)
        self.files._on(0x0119A304, lambda *_: 0xFFFFFFFF if self.param.get(TWICE) else None)
        self.files._on(0x02126778, lambda i, sub, mod, _: (self.front.append((i, mod, sub)), 0)[1])

    def renew(self):
        if self.card:                                       # the camera is being switched on
            (self.files.drives, self.files.fail), self.card = self.card, None
            self.files.map()
            run, first = self.g.run, self.g.sym["gfx_pro_shoot_ui_event"]

            def told(pc, until, *a, **k):                   # our first hook where stock's reader calls it. And what a stand-in found wrong says more
                if pc == first: pc, until = 0x020ACB0C, 0x020ACB10                          # than where the run stopped
                try: return run(pc, until, *a, **k)
                except RuntimeError: self.files.check(); raise
            self.g.run = told
        super().renew()

    def _settings(self, *_):                                # whatever is not the owner's goes out, whoever wrote it
        for at, v in self.own.items():
            if at not in ELSEWHERE or at not in self.last: self.last[at] = v; self.g.u8(INPUT + at, v)
        return 0

    def store(self, own):
        self.own.update(own)
        for at, i in STORED.items():
            if at in own: self.param[i] = self.g.call(0x01023538, i, own[at], 3, 1)

    def choose(self, own):
        """The owner stores something, or turns to a place of the mode dial with other settings. Stock works them out and sends them."""
        self.store(own)
        for at in ELSEWHERE:
            if at in own: self._stored(at)
        self.renew()

    def saved(self, job=JOB, part=0, ok=1):                 # the finished JPEG is in part 0 after CLARITY, and in part 1 without it
        super().saved(job, part or int(not self.taken[-1][CLARITY]), ok)

    def _post(self, m, *_):
        """Stock's reader (0x020ACAC8) finds in the number of a key what was done with it, and nowhere else."""
        i, sub, *rest = struct.unpack("<14I", self.g.get(m, 56))
        assert not any(rest), ("the rest of a message is for other events", i, rest)
        self.queue.append((i & ~0xC00, i & 0xC00, sub) if i & ~0xC00 < 0x6000 else (i, 0, sub))
        return 0

    def _setparam(self, p, *_):
        e = self.g.w32(EV), self.g.w32(EV + 4)
        assert self.stock or not e[0] or (e in ((S1, 0), (S2, 0)) and (self.order[DARK] or self.asked)), "sent in front of an event of stock's"
        self.order, self.asked = self.g.get(INPUT, 0x5D8), self.asked and self.stock
        before, self.sent = self.sent, {} if self.stock else self.sent          # stock itself does not wait for the last answer to the one before,
        self.refuse += bool(before)                                             # and is refused then
        super()._setparam(p)
        self.sent = {**before, **self.sent}
        self.times.append((self.now(), self.stock))
        if self.broken and self.answers[-1][1] == DONE and not self.stock:      # stock's books are closed without a `complete`
            self.broken -= 1
            when, _, handle = self.answers.pop()
            self.answers.append((when, GONE, handle))
        self.answers.sort()
        return 0

    def _note(self, kind, ticks, refused=0):
        """One more message to the capture task: its number, noted as stock does it. Both answers come, or that it is refused."""
        self.g.run(0x0211F7C8, STOP, (kind << 16,))
        handle, now = self.g.reg(66), self.now() + 1
        self.answers = sorted(self.answers + ([(now, REFUSED, handle)] if refused else [(now, ACCEPTED, handle), (now + ticks, DONE, handle)]))
        return handle

    def _over(self):
        self.half = 0
        self._note(0x20B, 2)

    def _stock(self, i, kind, mod, sub):
        g, sending = self.g, self.g.w32(SAVING) & SENDING
        if i in (S1, S2): self.got.append((i, mod))
        if i in (S2, PLAY):
            assert i == S2 or kind or not self.roll(), "PLAY with a roll in the camera"
            assert not kind or i in self.pressed, "a release without its press"
            (self.pressed.discard if kind else self.pressed.add)(i)
        if i == S1 and kind:
            if self.half == 1: self._over()
        elif i == S1:
            if self.half: pass
            elif sending: self.lost += 1
            else:
                self.half = 1
                g.u8(HALF, 1)
                self._note(0x20A, 4)
                if not self.down(S1): self.queue.append((S1, UP, 0x110))        # the finger has gone meanwhile
        elif i == S2:
            if kind or self.half == 2: pass
            elif self.half:
                self.half, no = 2, self.deny > 0            # no: the capture task takes no photo
                self.shot, self.deny = self._note(0x20D, self.exposure, no), self.deny - no
                if not no: self.taken.append(self.task); self.rolls.append(self.roll()); self.free(0)
                g.call(0x020D9CF0)
            elif sending: self.ring.append((S2, mod, sub))
            elif sub != 0x100: self.front += [(S1, 0, 0x100), (S2, 0, 0x100)]
        elif i in (DONE, REFUSED) and sub == self.shot: self.shot = 0; self._over()
        elif i == DONE and sub >> 16 == 0x20B: g.u8(HALF, self.half == 1)
        else:
            super()._stock(i, kind, mod, sub)
            if i == GONE: self.sent.pop(sub, None)
            if i == DONE and not g.w32(SAVING) & SENDING: self.back, self.ring = self.back + self.ring, []
        if i == REFUSED: g.run(0x0211FA74, STOP, (sub,)); g.run(0x020BEB44, STOP)           # the next one has the same number again
        return i

    def pump(self, wait=0, answers=1):
        """What stock's main loop gets in the next `wait` ticks, in its order: the presses it asks for itself, those it kept, what it put off, the
        queue. answers: and on, until the capture task has answered everything."""
        g, f, end, seen = self.g, self.files, self.now() + wait, []
        for _ in range(20000):
            if f.wakes and not f.pending and self.now() >= self.loader:
                f.load()
                continue
            free = not g.r8(WAITS)
            way, events = next(((w, e) for w, e in ((LIST, self.front), (KEPT, self.back), (HELD, self.held)) if free and e), (QUEUE, self.queue))
            if events:
                e = events.pop(0)
                seen.append((e[0], e[1], self.raw(*e, way, events is self.queue)))
                continue
            due = [t for t, _ in self.timers.values()] + [a[0] for a in self.answers[:1]] + [self.loader] * bool(f.wakes and not f.pending)
            if not due or (min(due) > end and not (answers and self.answers)): break
            g.u32(TICK, max(min(due), self.now()))
            if self.answers and self.answers[0][0] == min(due):
                _, i, sub = self.answers.pop(0)
                if i == DONE and sub in self.sent: g.put(USED, self.sent[sub])              # before stock's UI knows of it
                self.raw(i, 0, sub)
            elif self.timers and min(t for t, _ in self.timers.values()) == min(due):
                _, call = self.timers.pop(min(self.timers, key=lambda t: self.timers[t][0]))
                call() if callable(call) else g.call(call, 9)                   # one of ours here, or of the add-on
        else:
            raise AssertionError("never quiet")
        g.u32(TICK, max(end, self.now()))
        return seen

    def go(self, ticks): return self.pump(ticks, 0)

    def off(self):
        """The Fn button with DISPLAYS OFF."""
        self.asked = self.g.call(self.g.sym["gfx_r64_screens_key"], 1)
        return self.asked

    def close(self, **rows):
        """The menu closes with these choices, and stock sends its settings. What comes after that has not begun."""
        g = self.g
        g.u8(MENU, 1); g.u8(MODE, 5)
        for name, v in rows.items(): self.select(globals()[name], v)
        self.raw(3)
        g.u8(MENU, 0); g.u8(MODE, 3)
        g.call(g.sym["gfx_r64_menu_closing"])
        self._send()

    def develop(self, ok=1, printed=1):
        """The photo that was taken gets its record, date and glow (printed), and goes to the card. Then stock is free again."""
        g = self.g
        g.put(JOB, bytes(0x1000)); g.call(g.sym["gfx_r64_photo"], JOB)
        note = g.call(g.sym["gfx_r64_shot"], JOB)
        if note and printed: g.u8(note + 12, g.r8(note + 11))
        self.saved(JOB, 0, ok)
        self.free(1); self.pump()

    def frames(self): return self.roll() >> 16 & 63  # bits 22..23 store development
    def writes(self): return self.files.calls.count("write")


def newest(cam, lib):
    """The record that counts. Every whole file must be good for the library too."""
    best = None
    for f in (A, B):
        d = cam.files.get(f, b"")
        if len(d) >= 80:
            r = lib.read(d)
            assert r and len(d) == 512 and not any(d[80:]), (f, d[:80].hex())
            if best is None or r[2] > best[2]: best = r
    return best


def of_roll(copy, shape=None, fine=False):
    """Does this copy of the settings belong to a roll?"""
    return all(copy[at] == v for at, v in FIXED.items()) and copy[GRAIN] in ((0,) if fine else (1, 2)) and (shape is None or copy[SHAPE] == shape)


def owners(cam, copy): return all(copy[at] == v for at, v in cam.should().items())


WAYS = ("button", "fast", "again", "kept", "kept, off", "touch", "phone")


def press(cam, way="button"):
    """A full press and the finger off again. How many photos came of it. fast: the full press comes before the half press is accepted.
    kept: while settings of stock's own are on their way, off: the finger too. again: the half press was lost to such settings, or is still on from
    the photo before. touch, phone: not through the queue."""
    n = len(cam.taken)
    if way == "touch":
        cam.g.u8(TOUCHED, 1); cam.front += [(S1, 0, 0), (S2, 0, 0)]
    elif way == "phone":
        cam.front += [(S1, 0, 0x100), (S2, 0, 0x100)]; cam.pump(); cam.front += [(S2, UP, 0x100), (S1, UP, 0x100)]
    else:
        if way in ("again", "kept", "kept, off"): cam._send(); cam.go(3)
        cam.queue.append((S1, 0, 0))
        if way in ("button", "again"): cam.pump()
        cam.queue.append((S2, 0, 0))
        if way != "kept, off": cam.pump()
        cam.queue += [(S2, UP, 0), (S1, UP, 0)]
    cam.pump()
    assert not cam.down(S1) and not cam.down(S2), way + ": a key stays down"
    return len(cam.taken) - n


def whole_roll(new, lib, film, form, date):
    n, sold = FILMS[film]
    cam = new()
    shown = lambda *rows: [cam.g.call(0x021697E4, 0x7D5 + row) for row in rows]             # noqa: E731
    if date: cam.param[TWICE] = 1
    cam.start()
    assert cam.roll() == 0 and not cam.files.keys(), "a camera without a roll writes nothing"
    assert cam.used() == cam.should()
    for at in range(1, 0x5D8): cam.g.u8(INPUT + at, cam.own.get(at, 0x55))                  # white balance, dynamic range, sharpness ...: not for a roll
    before = dict(enumerate(cam.g.get(INPUT, 0x5D8)))
    cam.menu(FILM=film, FORMAT=form, DATE=date)
    form = next(f for f in (form, *range(7)) if sold & FORMATS[f][2])                       # or the first format this film was sold in
    size, frames, _, shape = FORMATS[form]
    assert not cam.roll() and shown(FILM, FORMAT, DATE) == [film, form, date], "nothing is loaded before LOAD"
    cam.menu(ROLL=1)
    assert shown(FILM, FORMAT, DATE) == [film, form, date] and not cam.g.call(SWITCHED)
    assert cam.row(ROLL) == 0 and cam.roll() == n | size << 6 | date << 9 | frames << 24, hex(cam.roll())
    assert cam.box() == "ROLL LOADED", cam.box()
    r, book = newest(cam, lib), lib.load(n, size, frames, 1, date)
    assert r == list(book) and r[4:10] == [n, size, frames, 0, 1, 0] and r[17] == date and lib.phase(r) == 2, r
    assert cam.writes() == 2 and cam.files[A] == cam.files[B], "both files, or an old roll in the other one could come back"
    grain = (book[11] & 255) - 1                            # of the film, smaller on a larger frame
    fixed = {**before, **FIXED, SHAPE: shape, GRAIN: 1 + (grain >> 1), GRAIN + 1: grain & 1 if size == 1 else 0}
    wrong = lambda copy: {hex(at): (copy[at], v) for at, v in fixed.items() if copy[at] != v}                               # noqa: E731
    assert not wrong(cam.task) and not wrong(cam.g.get(INPUT, 0x5D8)), ("before the first frame the capture task has", wrong(cam.task))
    maker, _, title = lib.name(n).upper().partition(" ")    # the line has no room for the maker
    title = (maker + " ") * (maker == "CINESTILL") + title + " " + SHAPES[size]
    for i in range(1, frames + 1):
        assert cam.state() == f"{title} {i - 1}/{frames}", (cam.state(), title)
        cam.refreshed = 0                                   # a new line is only seen when the view is told
        assert cam.key(PLAY) == 0 and cam.refreshed and cam.key(PLAY, UP) == 0 and cam.box() == "FINISH THE ROLL FIRST"
        cam.refreshed = 0
        assert cam.photo() and cam.refreshed and cam.film == 1
        r = newest(cam, lib); lib.frame(book)
        assert r == list(book) and r[7] == i and r[10] == 0 and lib.phase(r) == (4 if i == frames else 2) and cam.writes() == 2 + i + (i == frames), (i, r, cam.writes())
        if i == frames:
            assert cam.files[A] == cam.files[B], "neither fallback file may reopen a finished roll"
        else:
            assert {lib.read(cam.files[f])[7] for f in (A, B)} == {i - 1, i}, "the two files take turns"
        if i == frames // 2:                                # what is behind the roll changes, for some to just what the roll has
            cam.choose(OTHER if form & 1 else {at: v for at, v in FIXED.items() if at in OTHER})
            assert not cam.g.call(SWITCHED), "or stock would switch RAW back after each photo, and take no half press"
            stored = dict(cam.param)
    assert len(cam.taken) == frames and not any(map(wrong, cam.taken)), "each frame with them"
    assert cam.roll() == 0 and cam.box() == LAST and cam.state() == ""
    assert cam.used() == cam.should(), {k: (v, cam.own[k]) for k, v in cam.used().items() if v != cam.own[k]}
    cam.told()
    assert cam.key(PLAY) == PLAY and cam.key(PLAY, UP) == PLAY
    assert cam.photo() and dict(enumerate(cam.taken[-1])) == {**before, **cam.should()}, "after the roll the camera is the owner's"
    assert newest(cam, lib) == r and cam.writes() == 3 + frames, "nothing is counted without a roll"
    n = cam.sends
    cam.pump(6000)
    assert cam.sends == n and not cam.nags, "it comes to rest"
    assert cam.param == stored, "and what the owner has stored was never touched"
    cam.menu(FILM=film, FORMAT=form, DATE=date, ROLL=1)
    assert newest(cam, lib) == list(lib.load(FILMS[film][0], size, frames, 1, date, book)), "another one after it"


def refusals(new, lib):
    cam = new()
    cam.start()
    # What keeps a roll out of the camera. The row is empty again each time.
    def no(says):
        n = len(cam.files.calls)
        cam.menu(FILM=8, FORMAT=1, ROLL=1)
        assert not cam.roll() and cam.box() == says and cam.row(ROLL) == 0 and len(cam.files.calls) == n, (says, cam.box())
        cam.pump(400)
    checks = ((DRIVE, 1, "ROLL: SET DRIVE TO SINGLE"), (MULTI, 1, "ROLL: MULTI EXPOSURE OFF"), (0x52C, 1, "ROLL: 35MM FORMAT MODE OFF"),
              (0x58D, 1, "ROLL: 35MM FORMAT MODE OFF"))
    for at, v, says in checks + tuple((0x00, v, "ROLL: SET MODE P S A M") for v in (0x20, 0x25, 0x0F, 0x2C)):
        keep, cam.own[at] = cam.own[at], v
        cam.renew(); no(says)
        cam.own[at] = keep
        cam.renew()
    cam.param[0x3F6] = 1; no("ROLL: INTERVAL TIMER OFF"); del cam.param[0x3F6]
    merge = []
    for name in ("pro_ser_mode", "pro_mf_mode"):            # LIVE ND, STAR TRAILS, HDR MERGE and the others
        cam.files._on(cam.g.sym[name], lambda *_, name=name: 1 if name in merge else None)
        merge.append(name); no("ROLL: TURN MERGE MODES OFF"); merge.clear()
    cam.free(0); cam.close(ROLL=1); cam.go(5)
    assert not cam.roll() and cam.box() == "CAMERA BUSY - LOAD AGAIN" and not cam.row(ROLL), cam.box()
    cam.free(1); cam.pump(400)
    g = cam.g

    def movies(g):                                          # the movie switch, or the view of movies: on and off
        view = g.get(SCREEN, 2)
        return (lambda: g.u32(KEYS, 0x04000000), lambda: g.u32(KEYS, 0)), (lambda: g.put(SCREEN, b"\x08\x02"), lambda: g.put(SCREEN, view))
    for on, off in movies(g): on(); no("ROLL: SET MODE P S A M"); off()
    # The menu stores each choice the owner comes past, and takes it back on BACK. So nothing is loaded before it closes. The Q menu lies over the view.
    for mode in (5, 3):
        g.u8(MENU, 1); g.u8(MODE, mode); cam.row(ROLL, 1); cam.raw(3); cam.go(400)
        assert not cam.roll() and cam.row(ROLL) == 1, mode
        cam.row(ROLL, 0); cam.close(); cam.pump(SETTLE)
        assert not cam.roll() and cam.box() == ""
    # A half press, a full one and PLAY close the menu over the open list, and ROLL MENU may have the cursor on LOAD: that has to be left with OK before,
    # and then another list is the open one. Stock's 0x0215BC60 opens (1) and closes (2) a menu, with 0x22 or 0x24 it takes its settings back.
    for key in range(0x22, 0x26):
        for group in 0x7D5 + ROLL, 0x7D5 + FILM:
            g = (cam := new()).g; cam.start()
            g.put(0x860000, struct.pack("<4H", 0, 0, group, 0)); g.u32(0x01B07E7C, 0x860000)    # the list that is open
            g.run(0x0215BC60, STOP, (1, 0, 0, group))
            g.u8(MENU, 1); g.u8(MODE, 5); cam.select(ROLL, 1); cam.raw(3)
            g.run(0x0215BC60, STOP, (2, 0, key, group))
            g.u8(MENU, 0); g.u8(MODE, 3); cam.pump(SETTLE)
            assert bool(cam.roll()) == (group != 0x7D5 + ROLL and key not in (0x22, 0x24)) and cam.row(ROLL) == 0, (hex(key), hex(group), cam.box())
    # In each of the four modes: the roll belongs to the one it was loaded in.
    for mode in range(0x21, 0x25):
        cam = new()
        cam.own[0x00] = mode
        cam.start(); cam.menu(FILM=8, FORMAT=1, ROLL=1)
        assert cam.photo() and cam.frames() == 1 and newest(cam, lib)[8] == mode - 0x20
        for other in range(0x21, 0x25):
            cam.own[0x00] = other; cam.renew()
            assert of_roll(cam.task) and cam.photo() == (other == mode) and (other == mode or cam.box() == "ROLL: SET MODE TO " + "PSAM"[mode - 0x21]), cam.box()
        assert cam.frames() == 2
    cam = new()
    cam.start()
    cam.menu(FILM=8, FORMAT=1, ROLL=1)                      # Tri-X, 36
    for at, v, says in checks:
        keep, cam.own[at] = cam.own[at], v
        cam.renew()
        for way in WAYS: assert not press(cam, way) and cam.box() == says, (at, v, way, cam.box())
        cam.own[at] = keep
        cam.renew()
        assert cam.photo(), says
    cam.param[0x3F6] = 1
    assert not cam.photo() and cam.box() == "ROLL: INTERVAL TIMER OFF"
    del cam.param[0x3F6]
    # Movies: no photo, and in their own mode no settings of the roll either.
    for on, off in movies(cam.g):
        on()
        for mode, roll in (0x21, 1), (0x2C, 0):
            cam.own[0x00] = mode; cam.renew(); cam.pump(400)
            assert (of_roll(cam.used()) if roll else cam.used() == cam.should() == cam.own) and not cam.photo() and cam.box() == "FINISH THE ROLL FIRST"
        off()
        cam.own[0x00] = 0x21; cam.renew()
    n = cam.frames()
    # Not written: no frame. For both cards stock saves once (0x0229951C). A RAW that Playback converts: no frame.
    assert cam.photo(ok=0) and cam.frames() == n
    assert cam.photo() and cam.frames() == n + 1
    cam.g.u8(JOB + 0x935, 1)
    cam.saved()
    assert cam.frames() == n + 1
    cam.g.u8(JOB + 0x935, 0)
    cam.saved(part=2)                                       # a HEIF or a RAW part
    assert cam.frames() == n + 1
    # No second roll while one is in.
    cam.menu(FILM=0, ROLL=1)
    assert cam.roll() & 63 == 25 and cam.row(ROLL) == 0
    # The last frame can be pressed only once while photos are still being written. The one before it can fail: then there is one more.
    while cam.frames() < 34: assert cam.photo()
    assert press(cam) and press(cam) and not press(cam) and cam.box() == SAVING_PHOTO, cam.box()
    cam.saved(ok=0); cam.saved()
    assert not press(cam) and cam.box() == SAVING_PHOTO, "not before the camera is free"
    cam.free(1); cam.pump()
    assert cam.frames() == 35 and press(cam) and not press(cam)
    cam.develop()
    assert not cam.roll() and cam.box() == LAST and all(map(of_roll, cam.taken)) and len(cam.taken) == 36 + 2, "two were never written"
    # No more than four photos on their way to the card. Then one for each that is written. A press that gave none is forgotten.
    cam = new()
    cam.start()
    cam.menu(FILM=8, FORMAT=1, ROLL=1)
    assert [press(cam) for _ in range(5)] == [1] * 4 + [0] and cam.box() == SAVING_PHOTO, cam.box()
    for _ in range(3):
        cam.saved()
        assert press(cam) and not press(cam)
    assert cam.frames() == 3
    for _ in range(4): cam.saved()
    assert cam.frames() == 7 and press(cam)
    assert [press(cam) for _ in range(4)] == [1] * 3 + [0]
    cam.free(1); cam.pump()
    assert press(cam) and cam.frames() == 7


def settings(new):
    """When the capture task gets new settings, and what a full press does until then."""
    def loaded():
        cam = new()
        cam.start(); cam.menu(FILM=13, FORMAT=6); cam.close(ROLL=1)                         # SFX 200, 6x9: eight frames
        return cam, of_roll

    def full():
        cam = new()
        cam.start(); cam.menu(FILM=13, FORMAT=6, ROLL=1)
        for _ in range(7): assert cam.photo()
        assert press(cam)
        cam.g.call(cam.g.sym["gfx_r64_photo_saved"], JOB, 1, 1)
        cam.timers["free"] = cam.now() + 15, lambda: cam.free(1)
        return cam, lambda copy: owners(cam, copy)

    def hdr(on):                                            # by an Fn button: stock works nothing out by itself then
        switch.menu(HDR=3 * (not on)); switch.row(HDR, 3 * on); switch.queue.append((3, 0, 0))
        return switch, lambda copy: copy[CLARITY] == (0 if on else 3)

    def back():
        cam = new(old, loader=20)                           # a roll from before; its record is read a little later
        cam.raw(3)
        return cam, lambda copy: of_roll(copy) == bool(cam.roll())
    cam, _ = loaded()
    cam.pump(SETTLE)
    old, switch = dict(cam.files), new()
    switch.start()
    # A full press at every moment after the change. None ever takes a photo with settings of before, and the next one is free.
    for name, make, step in (("loaded", loaded, 1), ("last frame", full, 4), ("HDR on", lambda: hdr(1), 1), ("HDR off", lambda: hdr(0), 1),
                             ("switched on", back, 2)):
        seen = set()
        for t in range(0, 48, step):
            cam, good = make()
            n, off = len(cam.taken), [(S2, UP, 0), (S1, UP, 0)]
            cam.go(t)
            cam.queue += [(S1, 0, 0), (S2, 0, 0)] + (off if t % 3 else [])                  # every third time the finger stays on
            cam.go(3)
            says = cam.box()
            cam.pump(SETTLE)
            cam.queue += [] if t % 3 else off
            cam.pump(2 * SETTLE)
            took = cam.taken[n:]
            assert len(took) <= 1 and all(map(good, took)) and (took or says == NEW), (name, t, says)
            seen.add(len(took))
            if took: cam.develop()
            cam.told()
            assert not cam.down(S1) and not cam.down(S2) and press(cam) and good(cam.taken[-1]), (name, t)
            cam.develop()
        assert seen == {0, 1}, (name, seen)
    # The press that is as old as the roll: on this event the menu's choice is loaded. Neither it nor its release is for stock.
    cam, _ = loaded()
    cam.queue.insert(0, (S2, 0, 0)); cam.queue.insert(1, (S2, UP, 0))
    assert [e[2] for e in cam.pump(SETTLE) if e[0] == S2] == [0, 0] and cam.box() == "ROLL LOADED" and not cam.taken and press(cam)
    # Refused, or closed without `complete`: it goes out again a little later, and until then every press is eaten.
    for refused, broken in (1, 0), (3, 0), (0, 1), (0, 2), (2, 1):
        cam, good = loaded()
        cam.refuse, cam.broken, first = refused, broken, len(cam.times)
        for _ in range(30):
            if press(cam): break
            assert cam.box() == NEW or cam.ring, "eaten, or accepted already and kept by stock"
            cam.go(3)
        ours = [t for t, stock in cam.times[first:] if not stock]
        assert good(cam.taken[0]) and len(ours) == refused + broken + 1 and all(2 <= b - a <= 60 for a, b in zip(ours, ours[1:])), (refused, broken, ours)
    # One of stock's own is refused while ours are with the capture task. Stock's settings in use are those of before then: ours go out again.
    for t in range(14):
        cam, good = loaded()
        while cam.times[-1][1]: cam.go(1)
        cam.go(t); cam._send(); cam.pump(SETTLE); cam.told()
        assert good(cam.used()) and press(cam) and good(cam.taken[0]), t
    # Half a minute without an answer. Before the first one stock itself puts everything off, before `complete` it keeps the press. Nothing goes out twice.
    for missing in (ACCEPTED, DONE), (DONE,):
        cam, good = loaded()
        cam.pump(0, 0)
        while len(cam.sent) < 1 or cam.times[-1][1]: cam.go(1)
        cam.answers = [(t + 3000 * (i in missing), i, handle) for t, i, handle in cam.answers]
        n = cam.sends
        cam.go(3); cam.queue += [(S1, 0, 0), (S2, 0, 0)]; cam.go(2900)
        assert cam.sends == n and not cam.taken and len(cam.held) + len(cam.ring) >= 1
        cam.pump()
        assert cam.sends == n and len(cam.taken) == 1 and good(cam.taken[0]), (missing, len(cam.taken))

    # On a roll, an old setting could still request a RAW file or review.
    # Wait beyond both the ordinary ten-second timeout and poll saturation.
    def guarded(cam, most=3000):
        since = cam.now()
        while cam.now() - since < most:
            assert not press(cam), "unconfirmed roll must never use the old capture settings"
            assert not cam.taken and cam.frames() == 0
            cam.go(30)
        for way in ("button", "touch", "phone"):
            assert not press(cam, way) and not cam.taken and cam.frames() == 0, way
        return cam.now() - since
    cam, good = loaded()
    cam.g.u8(READY, 0)
    n, stuck = cam.sends, guarded(cam)
    assert stuck >= 3000 and cam.sends == n, stuck
    cam.g.u8(READY, 1); cam.pump(SETTLE)
    assert cam.sends == n + 1 and not cam.taken and press(cam) and good(cam.taken[-1])
    cam.develop()
    cam, good = loaded()
    cam.refuse = 10 ** 6
    refused = guarded(cam)
    assert refused >= 3000 and cam.sends > 1, refused
    cam.refuse = 0
    cam.pump(SETTLE)
    assert not cam.taken and press(cam) and good(cam.taken[-1])
    cam.develop()

    # Not a moment to send. One change waits through each of these, for longer than the two seconds below, and goes out right after it.
    cam = new()
    cam.start()
    g, later = cam.g, {}
    ask = lambda name: lambda first, *_: (later[name] if name in later and first == later.get("first", first) else None)       # noqa: E731
    cam.files._on(0x0115966C, ask("sending")); cam.files._on(0x020C9E1C, ask("ready"))

    def change():
        cam.row(HDR, 3 - cam.row(HDR)); cam.queue.append((3, 0, 0))
        return cam.sends
    byte = lambda at, *values: [(f"{at:x}={v:x}", lambda at=at, v=v: g.u8(at, v), lambda at=at, v=g.r8(at): g.u8(at, v)) for v in values]     # noqa: E731
    bits = lambda *values: [(f"message {v:x}", lambda v=v: g.u32(SAVING, v), lambda: g.u32(SAVING, 0)) for v in values]             # noqa: E731
    key = lambda k: [(f"key {k}", lambda: g.run(0x01158E90, STOP, (k,)), lambda: g.run(0x01158ECC, STOP, (k,)))]                    # noqa: E731
    saving = [("photo", lambda: setattr(cam.files, "free", False), lambda: setattr(cam.files, "free", True))]
    views = byte(MENU, 1) + byte(MODE, 4, 5) + byte(NEXT, 4) + byte(INPUT, 0x20, 0x25, 0x2C)
    hard = byte(EXPOSING, 1, 2) + byte(READY, 0) + byte(STARTING, 1) + byte(WAITS, 1) + byte(HALF, 1, 14) + \
        bits(1, 2, 8, 0x400, 0x800, 0x1000, 0x2000) + key(S1) + key(S2) + saving
    for (name, on, off), late in [(what, late) for what in views + hard for late in (0, 1)]:                # late: we knew of the change before
        n = change()
        if late: cam.go(0)
        on(); cam.go(300)
        assert cam.sends == n, (name, late, "sent")
        off()
        if (name, on, off) in views: cam.queue.append((3, 0, 0))                            # a new view has events of stock's own
        cam.go(25)
        assert cam.sends == n + 1, (name, late, "not sent after it")
        cam.pump(); cam.told()
    soft = byte(0x01CC0072, 1) + [("sending", lambda: later.update(sending=1, first=0x01090000), later.clear), ("ready", lambda: later.update(ready=0), later.clear)]
    choice = "a choice of the owner that is not final", lambda: g.u32(0x02D6A844, 1), lambda: g.u32(0x02D6A844, 0)
    for name, on, off in [*soft, choice]:                   # what stock asks itself in other places. Two seconds of it are enough, or ten for a choice
        n, (early, late) = change(), (800, 500) if name == choice[0] else (150, 100)
        on(); cam.go(early)
        assert cam.sends == n, (name, "sent")
        cam.go(late)
        assert cam.sends == n + 1, (name, "never sent")
        off(); cam.pump(); cam.told()

    # A half press that comes while settings are on their way is lost. It is given again once, if the button is still down. off: the finger has gone, or
    # stock has let go of it as after a touch (0x020D9CF0), which our first hook does not see.
    for held, off in (1, []), (0, cam.queue), (0, cam.front):
        n = change()
        while cam.sends == n: cam.go(1)
        cam.go(3)
        assert not cam.g.r8(WAITS) and g.w32(SAVING) & SENDING
        lost = cam.lost
        cam.queue.append((S1, 0, 0)); cam.go(1)
        off.append((S1, UP, 0)); cam.go(1)
        assert cam.lost == lost + 1 and not cam.half
        seen = cam.pump(300)
        assert [e for e in seen if e[0] == S1] == [(S1, 0, S1)] * held and cam.half == held, seen
        n = change(); cam.go(100)
        assert (cam.sends == n) == held, "nothing is sent as long as the half press lasts"
        cam.key(S1, UP); cam.pump(SETTLE)
        assert cam.sends == n + 1 and not cam.half
        cam.told()
    # One more change while it is lost. That goes out first, and then the half press is given again.
    n = change()
    while cam.sends == n: cam.go(1)
    cam.go(3); cam.queue.append((S1, 0, 0)); cam.go(1); change()
    seen = cam.pump(SETTLE)
    assert cam.sends == n + 2 and cam.half and [e for e in seen if e[0] == S1] == [(S1, 0, S1)], seen
    cam.key(S1, UP); cam.pump(SETTLE); cam.told()
    # It was lost to settings of stock's own, and ours still have to go out: they may, with the finger on the button.
    n = change(); cam.go(1); cam._send(); cam.go(3)
    cam.queue.append((S1, 0, 0))
    seen = cam.pump(SETTLE)
    assert cam.sends == n + 2 and cam.half and [e for e in seen if e[0] == S1] == [(S1, 0, S1)] * 2, seen
    cam.key(S1, UP)

    # CLARITY. Stock finds another one in use than the stored one after each message, and asks for it to be worked out again (0xA0C2).
    cam = new()
    cam.start()
    g, n = cam.g, cam.sends
    assert cam.task[CLARITY] == 0 and cam.raw(NAG, 0, 0x110) == 0, "covered: not for stock"
    cam.pump(6000)
    assert cam.sends == n and not cam.nags
    cam.menu(HDR=0)
    assert cam.task[CLARITY] == 3 and not cam.nags
    n, cam.own[CLARITY], cam.stock = cam.sends, 5, 1        # the owner's new value, not worked out yet
    g.run(0x020BD550, STOP); cam.files.check(); cam.stock = 0
    cam.pump(6000)
    assert cam.nags == 1 and cam.sends == n + 2 and cam.task[CLARITY] == 5, "not covered: stock does it, once"
    cam.menu(HDR=3)
    assert cam.task[CLARITY] == 0 and cam.nags == 1 and cam.own[CLARITY] == 5
    return stuck / 100, refused / 100


def touch(new, lib):
    """Every way to a photo has the same rules, also those that never pass our first hook, and each photo counts once. So has every way to Playback."""
    for way in WAYS:
        cam = new()
        cam.start()
        assert press(cam, way) == 1 and owners(cam, cam.taken[-1]), way
        cam.develop()
        cam.menu(FILM=13, FORMAT=6, ROLL=1)                 # SFX 200, 6x9: eight frames
        assert press(cam, way) == 1 and of_roll(cam.taken[-1]) and not cam.down(S2), (way, len(cam.taken), of_roll(cam.taken[-1]))
        cam.develop()
        assert cam.frames() == 1 == newest(cam, lib)[7]
        # Four on their way to the card, this one the first of them, and not one more.
        assert press(cam, way) == 1
        more = 0
        while more < 9 and press(cam): more += 1
        assert more == 3 and cam.box() == SAVING_PHOTO, (way, 1 + more, "photos on their way")
        for _ in range(4): cam.saved()
        cam.free(1); cam.pump()
        # The last frame, while the one before it is on its way. Never more photos than frames.
        while cam.frames() < 6: assert cam.photo()
        assert press(cam) and press(cam, way) == 1, (way, "counts more than once")
        assert not any(press(cam, w) for w in WAYS) and cam.box() == SAVING_PHOTO and not cam.down(S2)
        for _ in range(2): cam.saved()
        cam.free(1); cam.pump()
        assert not cam.roll() and len(cam.taken) == 1 + 8 and all(map(of_roll, cam.taken[1:])) and newest(cam, lib)[7] == 8
        cam.pump(SETTLE); cam.told()
        assert press(cam, way) == 1 and owners(cam, cam.taken[-1]), "the owner's again"
        cam.develop()

    # Stock has kept the full press, and then the settings change once more: the photo has to wait. The next press is a new one.
    cam, down, up = new(), [(S1, 0, 0), (S2, 0, 0)], [(S2, UP, 0), (S1, UP, 0)]
    cam.start()
    for off in (1, 0):                                      # the finger leaves the button before that, or after
        n, pics = cam.sends, len(cam.taken)
        cam.row(HDR, 3 - cam.row(HDR)); cam.queue.append((3, 0, 0))
        while cam.sends == n: cam.go(1)
        cam.go(3)
        cam.queue += down; cam.go(2)
        assert cam.ring and not cam.g.r8(WAITS)
        cam.row(HDR, 3 - cam.row(HDR)); cam.queue.append((3, 0, 0))
        cam.queue += up * off; cam.pump()
        assert len(cam.taken) == pics and cam.box() == NEW
        cam.queue += up * (not off); cam.pump(2 * SETTLE)
        assert not cam.down(S2) and press(cam) and len(cam.taken) == pics + 1, "stock had the press, so it must see the key let go"
        cam.develop()

    # One frame is left, and stock keeps two short presses, or a short one and a long one. Only the first makes a photo.
    for off in (1, 0):
        cam = new()
        cam.start()
        cam.menu(FILM=13, FORMAT=6, ROLL=1)
        while cam.frames() < 7: assert cam.photo()
        cam._send(); cam.go(3)
        cam.queue += down + up + down + up * off; cam.pump()
        assert len(cam.taken) == 8 and cam.box() == SAVING_PHOTO, len(cam.taken)
        cam.queue += up * (not off); cam.develop(); cam.pump(SETTLE)
        assert not cam.roll() and not cam.down(S2) and press(cam) and owners(cam, cam.taken[-1])

    # An Fn button set to PLAYBACK comes at the last hook only (0x110). The press and its release: stock gets both, or none.
    cam = new()
    cam.start()
    ways = ((PLAY, 0, QUEUE, 1), (PLAY, 0x110, LIST, 0))
    go = lambda way, up: cam.raw(PLAY, up, way[1], way[2], way[3])                          # noqa: E731
    for way in ways: assert go(way, 0) == PLAY and go(way, UP) == PLAY
    cam.menu(FILM=13, FORMAT=6, ROLL=1)
    for way in ways:
        cam.pump(400)
        assert go(way, 0) == 0 and cam.box() == "FINISH THE ROLL FIRST" and go(way, UP) == 0
    for _ in range(7): assert cam.photo()
    for way in ways:                                        # the last frame is written while the button is down
        if cam.roll():
            assert press(cam) and go(way, 0) == 0
            cam.develop()
            assert not cam.roll() and go(way, UP) == 0
        assert go(way, 0) == PLAY and go(way, UP) == PLAY


class View:
    """The shooting view: stock's drawing calls only note the text and its row."""
    def __init__(self, cam):
        self.cam, g, on = cam, cam.g, cam.files._on
        self.rows, self.open, self.log = [], 1, g.sym["g_pro_uhdr_log"]
        for a in (0x03BF4464, 0x03BF3DD4, 0x03FCA5F4): on(a, lambda *_: 0)
        on(0x03BFE118, lambda *_: self.open)                # stock lets a warning show
        on(0x03BF3008, self._text)

    def _text(self, _, x, y, text):
        t = self.cam.g.get(text, 32).split(b"\0")[0].decode()
        assert len(t) < 32 and x == (640 - 20 * len(t)) // 2 and (y - 6) % 24 == 0
        self.rows.append(((y - 6) // 24 + 1, t))
        return 0

    def look(self, wait=0):
        self.cam.pump(wait)
        self.rows = []
        self.cam.g.run(0x03BFEEDC, 0x03BFEEEC); self.cam.files.check()      # as stock leaves its warning handler
        return self.rows

    def boxes(self, ticks, step=10):
        """The texts in the row of the box in the next `ticks`, and how long each was there."""
        out, end = [], self.cam.now() + ticks
        while self.cam.now() < end:
            since, t = self.cam.now(), next((t for row, t in self.look() if row == 10), "")
            self.cam.pump(step)
            if not out or out[-1][0] != t: out.append([t, 0])
            out[-1][1] += self.cam.now() - since
        return out

    def plain(self, why, n=1):
        """Photos were saved as ordinary JPEGs: the reason, how many of them are frames of a roll, how many in all."""
        g, roll = self.cam.g, bool(self.cam.roll())
        for _ in range(n):
            g.u32(self.log + 16 + 512, why)
            g.u32(self.log + 16 + 516, g.w32(self.log + 16 + 516) + roll)
            g.u32(self.log + 8, g.w32(self.log + 8) + 1)


def results(new):
    """What became of the photos of a roll: one line after the other, each for its whole three seconds."""
    DATED, GLOW, UNSAVED = "DATE NOT PRINTED", "GLOW / GRAIN INCOMPLETE", "ROLL NOT SAVED ON CARD"

    def each(got, *lines, first=300):                       # these lines in this order, each for its time, then nothing
        assert [t for t, _ in got] == [*lines, ""] and all(abs(n - (300 if i else first)) <= 20 for i, (_, n) in enumerate(got[:-1])), got
    cam = new()
    cam.start()
    v = View(cam)
    cam.menu(FILM=5, FORMAT=4, DATE=1, ROLL=1)              # 800T, 6x7: ten photos
    assert cam.roll() >> 24 == 10
    v.boxes(400)
    assert cam.photo(); each(v.boxes(400))
    assert cam.photo(printed=0) and cam.frames() == 2; each(v.boxes(800), DATED, GLOW)
    assert cam.photo(); each(v.boxes(400))
    # The answer to a key goes in front, and the line it covered then has all of its time.
    assert cam.photo(printed=0)
    got = v.boxes(200); cam.key(PLAY); cam.key(PLAY, UP)
    each(got + v.boxes(1100), DATED, "FINISH THE ROLL FIRST", DATED, GLOW, first=200)
    # Two photos while the first line is there: once more from the start, not one line for each.
    assert cam.photo(printed=0) and cam.photo(printed=0); each(v.boxes(900), DATED, GLOW)
    # The last frame. First that the roll is complete, then the rest.
    while cam.frames() < 9: assert cam.photo()
    v.boxes(400)
    assert cam.photo(printed=0) and not cam.roll(); each(v.boxes(1200), LAST, DATED, GLOW)
    # With a card that takes no file any more, and another film without a glow.
    cam.menu(FILM=13, FORMAT=6, DATE=1, ROLL=1); v.boxes(400)
    while cam.frames() < 7: assert cam.photo()
    cam.files.fail = "write"
    assert cam.photo(printed=0) and not cam.roll(); each(v.boxes(1200), LAST, UNSAVED, DATED)
    cam.files.fail = None
    # A display that is off shows nothing: the time of a line begins with the light.
    cam.menu(FILM=5, FORMAT=6, DATE=1, ROLL=1); v.boxes(400)
    while cam.frames() < 7: assert cam.photo()
    assert press(cam) and cam.off() == 1
    cam.develop(printed=0); cam.pump(SETTLE)
    assert not cam.roll() and cam.used()[DARK] == 1; each(v.boxes(1000))
    cam.key(BACK); cam.key(BACK, UP); each(v.boxes(1200), LAST, DATED, GLOW)
    # A menu, the dark or Playback comes over a line before its time is over: after that it has all of its time again. PRESS PLAY not when PLAY was pressed.
    g = cam.g
    for way in "menu", "dark", "play":
        for time, i in (100, 0), (400, 1), (700, 2), (300, 1):                              # the last: it just had its time
            cam.menu(FILM=5, FORMAT=6, DATE=1, ROLL=1); v.boxes(400)
            while cam.frames() < 7: assert cam.photo()
            assert cam.photo(printed=0) and not cam.roll()
            v.boxes(time)
            if way == "dark": assert cam.off() == 1
            elif way == "menu": g.u8(MENU, 1); g.u8(MODE, 5)
            else: assert cam.key(PLAY) == PLAY and cam.key(PLAY, UP) == PLAY; g.u8(MODE, 4)
            cam.raw(3); assert v.look(1000) == []
            if way == "dark": cam.key(BACK); cam.key(BACK, UP)
            g.u8(MENU, 0); g.u8(MODE, 3); cam.raw(3)
            lines = [LAST, DATED, GLOW][i or int(way == "play"):]
            each(v.boxes(300 * len(lines) + 100), *lines)
    # Nor what is said when the camera is switched on, with the finder only and no eye at it.
    cam.menu(FILM=5, FORMAT=6, ROLL=1); cam.pump(400)
    cam = new(dict(cam.files), own={**OWNER, PANEL: 0, DARK: 1})
    cam.start(); v = View(cam); each(v.boxes(1000))
    cam.own.update({PANEL: 1, DARK: 0}); cam.renew(); each(v.boxes(600), "ROLL IN CAMERA")


def power(new, lib):
    """The power goes at each card call of loading, and of three frames. No roll comes back that was not there, and the count is never behind by more
    than the frame that is being noted. A file that was not closed yet may be there or be empty: both are tried."""
    def cut(content, act):
        """act with the power off at the 1st, 2nd ... card call: how far it came, and what is on the card then."""
        for off in range(1, 100):
            for torn in (0, 1):
                cam, done = new(content), [0]
                cam.start()
                cam.files.off_at = cam.files.steps + off
                try:
                    act(cam, done)
                    return
                except PowerOff as e:
                    if torn and str(e) != "close": break
                    yield off, done[0], {**cam.files, cam.files.wrote: b""} if torn else dict(cam.files)
        raise AssertionError("the power never stayed on")

    def load(cam, done):
        cam.menu(FILM=13, FORMAT=6, ROLL=1)                 # SFX 200, 6x9: eight frames
        done[0] = 1

    def shoot(cam, done):
        assert cam.roll() >> 24 == 8 and cam.box() == "ROLL IN CAMERA", (hex(cam.roll()), cam.box())
        for _ in range(3):
            assert cam.photo() and of_roll(cam.taken[-1])
            done[0] += 1
    cam = new()
    cam.start(); load(cam, [0])
    loaded = dict(cam.files)
    while cam.roll(): assert cam.photo()
    cam.pump(400)
    finished = dict(cam.files)
    n = lost = 0
    for files in finished, {A: finished[B], B: finished[A]}:                                # all frames are taken: nothing comes back
        cam = new(files)
        cam.start(400)
        assert not cam.roll() and cam.box() == "" and press(cam) and owners(cam, cam.taken[-1]) and not cam.writes()
    for content in {}, finished, {A: finished[B], B: finished[A]}:
        for off, done, files in cut(content, load):
            cam = new(files)
            cam.start()
            assert not done and cam.box() in ("", "ROLL IN CAMERA") and cam.roll() in (0, 32 | 6 << 6 | 8 << 24), (off, hex(cam.roll()), cam.box())
            if not cam.roll(): assert press(cam) and owners(cam, cam.taken[-1]); cam.develop(); load(cam, [0])
            assert cam.roll() >> 24 == 8 and not cam.frames() and cam.photo() and newest(cam, lib)[7] == 1
            n += 1
    for off, done, files in cut(loaded, shoot):
        cam = new(files)
        cam.start()
        have = cam.frames()
        assert cam.roll() >> 24 == 8 and done <= have <= done + 1 and of_roll(cam.task), (off, done, have, hex(cam.roll()))
        lost += have == done
        n += 1
        while cam.roll(): assert cam.photo()
        assert newest(cam, lib)[7] == 8
    # Switched off while a photo is still being saved. Stock saves it first, and takes the card away after that: the frame is noted.
    for at, v, there in ((NEXT, 13, 1), (NEXT, 14, 1), (MODE, 13, 1), (NEXT, 13, 0)):
        cam = new(loaded)
        cam.start()
        assert press(cam)
        cam.g.u8(at, v)
        if not there: cam.files.drives = ""; cam.files.map()
        calls = len(cam.files.calls)
        cam.develop()
        assert (cam.files.calls[calls:] == ["create", "write", "close"]) == bool(there) and (there or len(cam.files.calls) == calls), cam.files.calls[calls:]
        cam = new(dict(cam.files))
        cam.start()
        assert cam.frames() == there and cam.roll() >> 24 == 8
    assert n >= 3 * 8 + 3 * 4 and lost, "create, write and close of two files, and of three frames, and two ways for a close"
    return n, lost


def damaged(new, lib):
    """Records that are spoiled, and a start in Playback."""
    cam = new()
    cam.start()
    cam.menu(FILM=0, FORMAT=1, ROLL=1)
    cam.photo(); cam.photo()
    whole = dict(cam.files)
    good = newest(cam, lib)
    for f, other in (A, B), (B, A):                         # one file spoiled: the other one counts
        for bad in (b"", whole[f][:40], bytes(512), bytes([whole[f][0] ^ 1]) + whole[f][1:]):
            c = new({**whole, f: bad})
            c.start()
            assert c.roll() & 63 == 2 and c.frames() == lib.read(whole[other])[7] and c.box() == "ROLL IN CAMERA"
            c.pump(SETTLE)
            assert c.photo() and of_roll(c.taken[-1])
    for bad in (bytes(512), b"\xFF" * 512, whole[A][:79] + b"\0" * 433):
        c = new({A: bad, B: bad})
        c.start()
        assert not c.roll() and c.box() == "ROLL RECORD DAMAGED" and c.photo() and owners(c, c.taken[-1]), c.box()
        c.pump(400); assert c.photo() and c.box() == "", "said once"
        c.menu(FILM=0, FORMAT=1, ROLL=1)
        assert c.roll() and c.files[A] == c.files[B] and newest(c, lib)
    # Every bit of the record counts, for the library and for the camera.
    data = whole[A]
    for i in range(80):
        spoiled = data[:i] + bytes([data[i] ^ 0x10]) + data[i + 1:]
        assert lib.read(spoiled[:80]) is None
        if i % 8 == 3 or i > 77:
            c = new({A: spoiled, B: spoiled}); c.start()
            assert not c.roll() and c.box() == "ROLL RECORD DAMAGED", i
    # What cannot be, with a right CRC: the camera takes what the library takes. Words 4 to 10: film, format, frames, used, mode, token, one on its way.
    seen = set()
    none = {2: 1, **dict.fromkeys(range(3, 19), 0)}
    for change in ({}, none, {**none, 2: 2}, {0: good[0] ^ 1}, {1: 3}, {1: 5}, {1: 7}, {1: 5, 10: 1, 9: 3}, {1: 5, 2: 90, 7: 36, 9: 36},
                   {1: 6}, {1: 6, 17: 1, 18: 1}, {1: 6, 17: 1, 18: 2}, {1: 6, 17: 1, 18: 27}, {1: 6, 17: 1, 18: 28}, {2: 0}, {3: 0}, {3: good[2]}, {4: 1}, {4: 33}, {5: 0}, {5: 7}, {5: 2},
                   {6: 24}, {6: 25}, {6: 0}, {7: 37}, {8: 0}, {8: 4}, {8: 5}, {9: 1}, {9: good[2]}, {9: 5}, {9: 3, 10: 1}, {10: 1}, {9: 4, 10: 2},
                   {17: 1}, {18: 1}, {17: 1, 18: 1}, {17: 2, 18: 2},
                   {2: 90, 7: 36, 9: 36}, {2: 90, 7: 36, 9: 37, 10: 1}, {2: 90, 7: 37, 9: 37}, {2: 90, 7: 35, 9: 36, 10: 1}):
        words = struct.pack("<19I", *(change.get(i, v) for i, v in enumerate(good[:19])))
        words += struct.pack("<I", zlib.crc32(words))
        w = struct.unpack("<20I", words)
        phase = lib.phase(w)                                # 0 not valid, 1 no roll, 2 frames left, 3 and one that was on its way, 4 none left
        c = new({f: words.ljust(512, b"\0") for f in (A, B)}); c.start()
        assert c.box() == {0: "ROLL RECORD DAMAGED", 1: "", 4: ""}.get(phase, "ROLL IN CAMERA"), (change, phase, c.box())
        assert c.roll() >> 16 == (w[7] | w[6] << 8 if phase in (2, 3) else 0), (change, phase, hex(c.roll()))
        if phase == 3: assert c.photo() and newest(c, lib)[7:11] == [w[7] + 1, w[8], w[9] + 1, 0]
        seen.add(phase)
    assert seen == {0, 1, 2, 3, 4}, seen
    # The camera starts in Playback with a roll in it: a half press leaves it, once.
    c = new(whole)
    c.g.u8(MODE, 4)
    c.start(); c.pump(2000)
    assert c.got == [(S1, 0), (S1, UP)] and good[7] == 2, c.got


def card(new, lib):
    """A card that is late, is gone, comes back, or takes no file."""
    NO_READ, NO_CARD, BUSY, UNSAVED = "ROLL: CANNOT READ CARD 1", "ROLL: NO CARD IN SLOT 1", "CAMERA BUSY - LOAD AGAIN", "ROLL NOT SAVED ON CARD"

    def load(c):
        c.menu(FILM=8, FORMAT=1, ROLL=1)
        return c.box()

    def there(c, yes=1): c.files.drives = "A" * yes; c.files.map(); c.queue.append((0x0E, 0 if yes else UP, 0))
    cam = new()
    cam.start(); load(cam)
    for _ in range(5): assert cam.photo()
    old = dict(cam.files)
    # Switched on with a card that is there but cannot be read: every 100 ms, 150 times, then every ten seconds.
    c = new(old, fail="read")
    c.start(0)
    first, opens = c.now(), lambda: c.files.calls.count("open")                             # noqa: E731
    assert load(c) == BUSY and not c.roll()
    while opens() < 140: c.go(50)
    assert load(c) == BUSY
    while opens() < 150: c.go(10)
    took = c.now() - first
    assert 1500 <= took <= 2500 and load(c) == NO_READ, (took, c.box())
    n = opens(); c.pump(3000)
    assert opens() - n == 3 and press(c) and owners(c, c.taken[-1]), "without a roll that is known, the camera is free"
    c.develop(); c.files.fail = None; c.pump(1100)
    assert c.roll() & 63 == 25 and c.frames() == 5 and c.box() == "ROLL IN CAMERA" and c.photo() and newest(c, lib)[7] == 6
    # Readable after five seconds, whatever failed until then: stock had no handle for a file, or one of the steps.
    # A full press before that is no frame, and has the owner's settings.
    for step in None, "open", "read", "close":
        c = new(old, loader=20)
        c.files.full, c.files.fail = not step, step
        c.start(500)
        assert not c.roll() and opens() > 10 and press(c) and owners(c, c.taken[-1]), step
        c.develop(); c.files.full = False; c.files.fail = None; c.pump(100)
        assert c.roll() and c.frames() == 5 and of_roll(c.task), step
    # A photo is taken while the last file is being closed. The roll waits for it, and none is loaded instead, not even by a menu that closes just then.
    for choose_first in (True, False):
        c = new(old, loader=1 << 30)
        c.start(SETTLE)
        c.files.delay, c.loader = lambda name: None if c.files.calls.count("close") == 2 else 1, 0
        assert press(c) and c.files.pending
        c.files.delay, c.files.pending[0] = lambda name: 1, c.now()
        c.files.load(); c.pump(SETTLE)
        # LOAD is still available before reading finishes. When the saved roll
        # becomes known it takes precedence, and remains locked until restored.
        assert not c.roll() and c.g.call(c.g.sym["gfx_r64_action_available"], 1)
        if choose_first:
            c.menu(ROLL=1)
            assert c.box() == BUSY, c.box()   # command accepted just before the old roll was found
        else:
            assert load(c) == "", c.box()     # the newly found roll already disabled the row
        assert not c.roll() and not c.row(ROLL)
        assert not c.g.call(c.g.sym["gfx_r64_action_available"], 1)
        c.g.u8(MENU, 1); c.g.u8(MODE, 5); c.row(FILM, 0); c.select(ROLL, 1); c.raw(3); c.g.u8(MENU, 0); c.g.u8(MODE, 3)
        c.g.call(c.g.sym["gfx_r64_photo_saved"], JOB, 1, 1); c.free(1); c.pump(SETTLE)
        assert c.roll() & 63 == 25 and c.frames() == 5 and c.row(ROLL) == 0 and owners(c, c.taken[0]) and c.photo() and newest(c, lib)[7] == 6
    # Stock still looks at the card.
    c = new({}, drives=""); c.files.looking = 3
    c.start(); assert load(c) == BUSY and not c.files.calls
    # No card. It comes later, and has a roll on it, or none.
    for files in old, {}:
        c = new(files, drives="")
        c.start()
        assert load(c) == NO_CARD and not c.roll() and not c.files.calls
        c.pump(2000); assert load(c) == NO_CARD
        there(c); c.pump(1200)
        assert bool(c.roll()) == bool(files) and (files or load(c) == "ROLL LOADED") and c.photo()
    # A card that refuses a file: said after the third time, and once more with each frame. The roll goes on, and so do the tries.
    for step in "create", "write", "close":
        c = new(old)
        c.start(400)
        c.files.fail = step
        assert c.photo()
        while c.box() == "": c.go(10)
        assert c.box() == UNSAVED and c.frames() == 6 and c.files.calls.count("create") == 3
        c.pump(1000); assert c.box() == ""
        c.photo(); c.pump(110); assert c.box() == UNSAVED and c.frames() == 7
        n = c.files.calls.count("create"); c.pump(1000); assert 8 <= c.files.calls.count("create") - n <= 11
        c.files.fail = None; c.pump(150)
        assert newest(c, lib)[7] == 7
        n = c.writes(); c.pump(2000); assert c.writes() == n, "and it comes to rest"
    # A frame is counted while the one before it is being written. It is written after that.
    c = new(old)
    c.start(400)
    c.files.delay = lambda name: None if name == "write" else 1
    assert c.photo() and c.files.pending and c.photo() and c.frames() == 7
    c.files.delay, c.files.pending[0] = lambda name: 1, c.now()
    c.files.load(); c.pump(1200)
    assert newest(c, lib)[7] == 7 and c.writes() == 2
    # A close that fails and leaves the file in stock's list of open files. Stock has places for two: ours may never open another one.
    c = new(old)
    c.start(400)
    c.files.fail, c.files.stays = "close", True
    c.photo(); c.pump(400)
    assert c.box() == UNSAVED and c.files.calls.count("create") == 1
    n = len(c.files.calls); c.files.fail = None
    c.photo(); c.pump(3000)
    assert len(c.files.calls) == n and c.frames() == 7 and c.g.w32(c.g.sym["g_pro_card_stuck"]) == 1
    # A long exposure is no failure of the card.
    c = new(old)
    c.start(400)
    assert press(c) and press(c)
    c.files.free_at, seen = None, set()
    c.saved()
    for _ in range(180): c.go(100); seen.add(c.box())
    assert seen == {""} and c.frames() == 6 and not c.writes(), seen
    c.saved(); c.free(1); c.pump(200)
    assert c.box() == "" and newest(c, lib)[7] == 7
    # Out and in again during a roll: maybe it is another card. Both files are written, whatever was in them.
    other = new()
    other.start(); other.menu(FILM=0, FORMAT=0, ROLL=1)
    for _ in range(9): assert other.photo()
    for back in dict(cam.files), {}, dict(other.files):
        c = new(old)
        c.start(400)
        there(c, 0); c.pump(200)
        assert c.photo() and c.frames() == 6, "the roll goes on without a card"
        c.pump(400); assert c.box() == UNSAVED
        c.files.clear(); c.files.update(back)
        there(c); c.pump(300)
        assert c.files[A] == c.files[B] and newest(c, lib)[4:8] == [25, 1, 36, 6], newest(c, lib)
        c.pump(400); assert c.photo() and newest(c, lib)[7] == 7
        c = new(dict(c.files)); c.start()
        assert c.roll() & 63 == 25 and c.frames() == 7
    # A card that is put in without a roll in the camera is read as after switching on. The one before had none, or one that is finished.
    done = new(old)
    done.start(400)
    while done.roll(): assert done.photo()
    done.pump(400)
    c = new()
    # No roll is loaded without a card, nor before the new one is read: an unfinished one on it would be written over.
    for before in {}, dict(done.files):
        c = new(before)
        c.start(400); there(c, 0); c.pump(400)
        assert not c.roll() and c.box() == "" and load(c) == NO_CARD and not c.roll() and not c.row(ROLL)
        c.files.clear(); c.files.update(old); c.loader = 1 << 30; there(c); c.pump(200)
        assert load(c) == BUSY and not c.roll()
        c.loader = 0; c.pump(200)
        assert c.roll() & 63 == 25 and c.frames() == 5 and c.box() == "ROLL IN CAMERA" and c.photo() and of_roll(c.taken[-1]) and newest(c, lib)[7] == 6
    # But not over a last frame that has still to be written.
    c = new(old)
    c.start(400)
    while c.frames() < 35: assert c.photo()
    c.pump(400); there(c, 0); c.pump(200)
    assert c.photo() and not c.roll(); c.pump(1000)
    there(c); c.pump(1200)
    assert not c.roll() and newest(c, lib)[7] == 36 and lib.phase(newest(c, lib)) == 4 and press(c) and owners(c, c.taken[-1])
    # Also without a frame in between, and with a card that was never out of the camera's sight for long.
    c = new(old)
    c.start(400); n = c.writes()
    there(c, 0); c.go(1); there(c); c.pump(200)
    assert c.writes() == n + 2 and newest(c, lib)[7] == 5
    return took / 100


def menu_locked(new):
    """What a roll fixes is greyed, cannot be stored, and is the same for each frame whatever the owner had. The rest stays free."""
    # Rows of stock's IMAGE QUALITY SETTING and the lists behind them, 0x0153B4D0: size, quality, RAW, film, grain, chrome, chrome blue, skin, tone curve,
    # COLOR, CLARITY. NATURAL LIVE VIEW, in the Q menu highlights and shadows, and the button that switches RAW for one photo. Also locked in V3.22: DYNAMIC RANGE,
    # D RANGE PRIORITY, WHITE BALANCE, SHARPNESS, HIGH ISO NR. 35 mm stays separate.
    lists = {0x64: (0x435, 0x439), 0x66: (0x43A,), 0x119: (0x5E4, 0x5E5, 0x5E6), 0x24: (0x451, 0x452, 0x453), 0x11A: (0xF9, 0xFA, 0xFB, 0xFC), 0x11B: (0xFD,),
             0x11C: (0xFE,), 0x11D: (0xFF,), 0x2F: (0x47A, 0x47C, 0x47E), 4: (0x476,), 0x39: (0x3E7,), 0x142: (0x113,), 0x31: (), 0x33: (),
             0x7E: ()}
    locked = {0x28: 0x469, 0x2A: 0x473, 0x35: 0x3D7, 0x2D: 0x478, 0x37: 0x3E5}
    free = {0x1D5: 0}
    ours, blocked = (HDR, FILM, FORMAT, DATE, WIDE, DIAL), 0x7F                       # the last: "ROLL ON" in place of a value
    cam = new()
    cam.start()
    g = cam.g

    def asks(group, item):                                  # stock's question for a row or a choice: 0 free, 1 and 2 greyed, 3 hidden
        g.run(0x02170F44, STOP, (group, item), 8_000_000)
        return g.reg(66)

    def request(copy):                                      # stock makes the order for a photo from the copy of the settings
        g.put(0x8210000, copy); g.put(0x8200000, bytes(0x1000)); g.run(0x012DCA64, STOP, (0x8200000, 0x8210000, copy[RAW]), 8_000_000)
        return g.get(0x8200000, 0x1000)
    greyed = lambda: {row for row in (*lists, *locked, *free) if asks(9, row)} | {row for row in ours if asks(9, 0x300 + row)}       # noqa: E731

    def elsewhere():                                        # in Playback, its menu, and movies, which have other rows with these numbers
        out = []
        for at, v in (MODE, 4), (MODE, 6), (INPUT, 0x2C): keep = g.r8(at); g.u8(at, v); out.append(greyed()); g.u8(at, keep)
        return out
    shown = lambda group: g.call(0x021697E4, group)                                         # noqa: E731
    store = lambda group, v: g.call(g.sym["gfx_pro_hook_menu_commit"], group, v)            # noqa: E731
    # Which settings stock's own menu reads for these rows. 0 is the mode, 0x72 how a RAW is packed: a roll makes none.
    read = set()
    hook, h = MEM_HOOK(lambda _u, _t, at, size, _v, _d: read.update(range(at - INPUT, at - INPUT + size))), C.c_size_t()
    g.keep.append(hook); g.ok(g.lib.uc_hook_add(g.uc, C.byref(h), 1 << 10, hook, None, INPUT + 1, INPUT + 0x5D7))
    for group in sum(lists.values(), ()): shown(group)
    fields = sorted(read - {0x72})
    assert {SIZE, QUALITY, SHAPE, RAW, 0x79, 0xCE, GRAIN, 0x578, 0x579, DEPTH, 0x5A1, 0x51C, 0x51D, COLOR} == set(fields) - {GRAIN + 1}, [hex(f) for f in fields]
    # The V3.2 size picker replaced the former row. It must be hidden
    # (3), never just grey (1/2), even when there is no roll.
    assert asks(9, 0x300 + WIDE) == 3
    assert greyed() == {0x39, WIDE} and not store(0x476, 1), "only CLARITY, with HDR JPEG"
    others = elsewhere()
    # An idle camera and one still busy with the last save do not have
    # the same native CLARITY row. V3.22 now lets native playback decide.
    # Measure both conditions *without a roll* before testing its release.
    idle_flags = g.w32(SAVING)
    assert not (idle_flags & 8)
    g.u32(SAVING, idle_flags | 8)
    during_save = elsewhere()
    g.u32(SAVING, idle_flags)
    assert during_save == [others[0] | {0x39}, others[1] | {0x39}, others[2]]
    assert all(0x39 not in page for page in others[:2]) and elsewhere() == others
    cam.row(WIDE, 1); cam.row(DIAL, 1)
    cam.menu(FILM=5, FORMAT=2, DATE=1, ROLL=1)              # 800T, 645
    says, first = cam.state(), request(cam.task)
    assert [asks(9, 0x300 + r) for r in ours] == [1, 1, 1, 1, 3, 1]
    assert says == "CINESTILL 800T 645 0/16" and greyed() == {*lists, *locked, *ours}, [hex(x) for x in greyed() ^ {*lists, *locked, *ours}]
    for group in sum(lists.values(), ()): assert all(asks(group, v) >= 2 and store(group, v) for v in range(3)), hex(group)
    for group in locked.values(): assert all(asks(group, v) >= 2 and store(group, v) for v in range(3)), hex(group)
    assert not asks(9, 0x300 + ROLL) and shown(0x7D5 + ROLL) == 0, "KEEP and EXIT remain reachable"
    assert not asks(0x7D5 + ROLL, 2) and asks(0x7D5 + ROLL, 1), "can request exit, cannot load"
    rows = [cam.row(row) for row in ours]
    for row in ours: assert store(0x7D5 + row, 0) and store(0x7D5 + row, 1)
    assert [cam.row(row) for row in ours] == rows and [shown(0x7D5 + row) for row in ours] == [3, 5, 2, 1, blocked, blocked]
    for name in ("gfx_r64_gear", "gfx_r64_zoom100", "gfx_r64_wide"): assert not g.call(g.sym[name]), name
    assert not any(g.call(g.sym["gfx_pro_native_menus_get_val"], row) for row in (WIDE, DIAL)) and shown(0x3E7) == 5, "CLARITY 0"
    # The owner's settings behind the greyed rows, one after the other. The photo's order stays the same.
    for at in fields:
        keep = cam.own[at]
        cam.choose({at: next(v for v in (1, 2, 3) if v not in (first[0], keep, cam.task[at]))})
        assert request(cam.task) == first, hex(at)
        cam.choose({at: keep})
    # After the last frame stock's rows stay greyed until the owner's settings are in use again, but not elsewhere.
    while cam.frames() < 15: assert cam.photo()
    assert press(cam)
    cam.saved()
    assert asks(9, 0x300 + WIDE) == 3
    assert not cam.roll(), ('final roll still open', cam.roll())
    assert of_roll(cam.used()), ('early restoration', cam.used())
    post = greyed()
    assert post == (set(lists) | set(locked) | {WIDE}), ('post-roll rows', [hex(i) for i in post ^ {*lists, *locked, WIDE}], post)
    resumed = elsewhere()
    assert g.w32(SAVING) == idle_flags | 8
    assert resumed == during_save, ('post-roll playback or movie', resumed, during_save)
    prior_mode = g.r8(MODE)
    for ui in (4, 6):
        g.u8(MODE, ui)
        assert not g.call(g.sym["gfx_r64_row_locked"], 9, 0x39)
        assert not g.call(g.sym["gfx_r64_row_locked"], 0x3E7, 0)
        assert asks(9, 0x39) == 2
    g.u8(MODE, prior_mode)
    # What is stored counts, also when it was changed meanwhile to just what the roll had. Stock works these two out with setters of their own.
    for at in (QUALITY, RAW): cam.own[at] = FIXED[at]; cam._stored(at)
    cam.free(1); cam.pump(SETTLE); cam.told()
    assert elsewhere() == others, 'idle playback and movie rows must exactly recover'
    assert not of_roll(cam.task) and all(cam.task[at] == FIXED[at] for at in (QUALITY, RAW))
    assert asks(9, 0x300 + WIDE) == 3
    assert greyed() == {0x39, WIDE} and shown(0x7D5 + DIAL) == shown(0x7D5 + WIDE) == 1 and g.call(g.sym["gfx_r64_wide"])
    # The last frame is written while a menu is open, and stock works its settings out in there. On BACK it puts its copy of them from the opening back
    # (0x02153ED0), with what the roll had in it. It works all of them out anew, but not these three.
    cam = new()
    cam.start()
    cam.menu(FILM=13, FORMAT=6, ROLL=1)
    for _ in range(7): assert cam.photo()
    assert press(cam)
    copy = cam.g.get(INPUT, 0x5D8)
    cam.g.u8(MENU, 1); cam.g.u8(MODE, 5)
    cam.saved(); cam._send()
    assert not cam.roll() and of_roll(copy) and owners(cam, cam.g.get(INPUT, 0x5D8))
    cam.g.put(INPUT, copy)
    cam.free(1); cam.close(); cam.pump(SETTLE); cam.told()
    assert cam.used() == cam.should(), {hex(at): (cam.used()[at], v) for at, v in cam.should().items() if cam.used()[at] != v}
    assert press(cam) and owners(cam, cam.taken[-1])
    # JPEG QUALITY: HDR from the first frame to the last, whatever it was before and whatever the menu stores. Then the owner's again.
    for own in range(4):
        cam = new()
        g = cam.g
        cam.start()
        jpeg = lambda: g.call(g.sym["gfx_pro_native_menus_get_jpeg_hdr"])                   # noqa: E731,B023
        assert jpeg() == 3, "HDR when the camera is switched on"
        store(0x7D5 + HDR, own)
        assert jpeg() == cam.row(HDR) == own
        cam.menu(FILM=5, FORMAT=6, ROLL=1)
        for i in range(8):
            assert cam.roll() and jpeg() == 3, (own, i)
            store(0x7D5 + HDR, i % 4)
            assert jpeg() == 3 and cam.row(HDR) == own, (own, i)
            assert cam.photo()
        assert not cam.roll() and jpeg() == cam.row(HDR) == own, own
        cam.told(); assert cam.used() == cam.should() and cam.used()[CLARITY] == (0 if own == 3 else 3), "and CLARITY, but for HDR"
        store(0x7D5 + HDR, own ^ 1)
        assert jpeg() == own ^ 1
    return says, len(fields)


def notices(new):
    """Photos that came out without HDR: the reason, what to do about it, and that nobody misses it."""
    memory, state = "NOT ENOUGH MEMORY", [(5, "TRI-X 400 135 1/36")]
    advice = {3: "TURN ADAPTER CORRECTION OFF", 4: "COMPUTER CONNECTED", 6: "SURROUND VIEW CROP HAS NO HDR", 38: "NO ROOM IN THE FILE", 47: "NO ROOM IN THE FILE",
              **dict.fromkeys((19, 20, 21, 22, 23, 24, 35, 37, 39, 41, 42, 49, 50, 51), memory)}
    says = lambda why, n=1, more=0: [(10, "NOT HDR: " + (f"{n} NORMAL JPEGS" if n > 1 else "NORMAL JPEG") + f"  E{why}")] + \
        [(12, t) for t in [more or advice.get(why)] if t]   # noqa: E731
    cam = new()
    cam.start()
    v = View(cam)
    assert v.look() == []
    # Without a roll: one box for a series, as before.
    v.plain(21); assert v.look() == says(21)
    for _ in range(9): v.plain(21); assert v.look(50) in (says(21), []), v.rows
    assert v.look(400) == [] and v.look(400) == []
    for why in (*range(3, 25), *range(33, 52)):             # the others have only their number
        v.plain(why); assert v.look() == says(why), v.rows; assert v.look(400) == [] and v.look(400) == []
    crop = "35MM FORMAT MODE HAS NO HDR"
    for at, value, why, more in (RAW, 0, 14, "HDR IN A SERIES NEEDS RAW+JPEG"), (0x52C, 1, 6, crop), (0x58D, 1, 6, crop):
        keep = cam.own[at]
        cam.choose({at: value})
        v.plain(why); assert v.look() == says(why, 1, more), v.rows; assert v.look(400) == [] and v.look(400) == []
        cam.choose({at: keep})
    cam.menu(FILM=8, FORMAT=1, ROLL=1)
    assert v.look() == [(10, "ROLL LOADED")] and v.look(301) == [(5, "TRI-X 400 135 0/36")]
    # Each frame of a roll says it, for four seconds from the last one.
    cam.photo(); v.plain(20)
    assert v.look() == says(20) and v.look(200) == says(20)
    v.plain(22); assert v.look() == says(22, 2) and v.look(399) == says(22, 2) and v.look(2) == state, v.rows
    v.plain(22); assert v.look() == says(22) and v.look(401) == state, v.rows
    # More than one between two pictures of the view.
    v.plain(22, 3); assert v.look() == says(22, 3); v.plain(21); assert v.look(100) == says(21, 4) and v.look(401) == state
    v.plain(22, 120); assert v.look() == says(22, 99) and v.look(401) == state
    # Not seen yet: however long it takes after the first picture that could not show it. A menu, a stock warning, and both screens off.
    g = cam.g
    g.u8(MODE, 5); v.plain(23); assert v.look() == [] and v.look(6000) == []; g.u8(MODE, 3); assert v.look() == says(23) and v.look(400) == state
    v.open = 0; v.plain(23); assert v.look() == [] and v.look(6000) == []; v.open = 1; assert v.look() == says(23) and v.look(400) == state
    assert cam.off() == 1
    cam.pump(SETTLE)
    assert cam.used()[PANEL] == 0 and cam.used()[DARK] == 1, "both screens are off"
    v.plain(19); assert v.look() == [] and v.look(6000) == []
    cam.key(S1); cam.key(S1, UP)
    assert v.look() == says(19) and v.look(399) and v.look(2) == state
    # Stock's own dark: finder only, and no eye at it. A monitor on HDMI is dark then too.
    for monitor in (0, 1):
        cam.own.update({PANEL: 0, DARK: 1, 0xB3: monitor}); cam.renew()
        v.plain(19); assert v.look() == [] and v.look(6000) == []
        cam.own.update({PANEL: 1, DARK: 0, 0xB3: 0}); cam.renew(); assert v.look() == says(19) and v.look(401) == state
    # A box of the roll comes over this one. After it, this one has its four seconds.
    v.plain(20); assert v.look(100) == says(20)
    cam.key(PLAY); cam.key(PLAY, UP)
    assert v.look() == [(10, "FINISH THE ROLL FIRST")] and v.look(298) == [(10, "FINISH THE ROLL FIRST")]
    assert v.look(2) == says(20) and v.look(398) == says(20) and v.look(3) == state, v.rows
    # The box of the roll goes first, then this one. In the dark both wait.
    while cam.frames() < 35: assert cam.photo()
    v.look(400)
    assert press(cam)
    cam.off(); cam.pump(SETTLE)
    v.plain(21); cam.develop(); cam.pump(SETTLE)
    assert not cam.roll() and cam.used()[DARK] == 1 and v.look(6000) == []
    cam.key(BACK); cam.key(BACK, UP)
    assert v.look() == [(10, LAST)] and v.look(301) == says(21) and v.look(401) == [], v.rows
    # The last two frames, one right after the other. No roll is in the camera any more when the last one is told.
    cam.menu(FILM=5, FORMAT=6, ROLL=1); v.look(400)
    while cam.frames() < 7: assert cam.photo()
    v.plain(22); assert v.look() == says(22) and v.look(401) == [(5, "CINESTILL 800T 6X9 7/8")], v.rows
    assert press(cam); v.plain(20); cam.develop()
    assert not cam.roll() and v.look() == [(10, LAST)] and v.look(301) == says(20) and v.look(401) == [], v.rows
    v.plain(20); v.plain(20); assert v.look(400) == says(20) and v.look(401) == [], "again one box for a series"


def adapter(new):
    """Distortion correction of a mount adapter is on. The owner turns it off: the camera says so before the first photo, and only
    where that photo would really have no HDR."""
    NONE, MOUNT, DIST, ROW, FRAME, ARGS = 0x53B, 0x548, 0x549, 22, 0x8000000, 0x7FFF9000
    stock, ours = "NO HDR: DISTORTION CORRECTION", "NO HDR: ADAPTED LENSES IS ON"
    cam = new()
    cam.start()
    g, v = cam.g, View(cam)
    ask = g.sym["gfx_r64_adapter"]
    cam.files._on(0x0129D2D8, lambda *_: 0xFF)              # the calibration data of a camera, where every stage is allowed

    def profile(option, distortion, light=0):
        g.put(0x8030000, struct.pack("10b", distortion, light, *[0] * 8))
        g.call(g.sym["pro_lens_values"], 0x8030000, 1)
        cam.row(ROW, option)

    def setup(none, mount, dist):
        cam.own.update({NONE: none, MOUNT: mount, DIST: dist}); cam.renew()

    def moved():
        """Stock fills the record of the next photo from its settings, our hook runs, and stock decides on the distortion stage.
        That of a lens with contacts and without an adapter is in the job's own table, and the gain map follows it."""
        g.put(FRAME, bytes(0x8000))
        for at, x in ((0xE10, 1), (0xE94, 2), (0x944, cam.used()[NONE]), (0x5D68, cam.used()[MOUNT]), (0x5D69, cam.used()[DIST])): g.u8(FRAME + at, x)
        g.u32(ARGS - 0x2C, FRAME); g.reg(66 + 11, ARGS)
        g.run(0x022D81CC, 0x022D81D0)
        return g.call(0x022AD9C0, FRAME, 0) and g.r8(FRAME + 0x5D68)
    n = 0
    for none in (0, 1):
        for mount in range(4):
            for dist in range(7):
                for option, d, light in ((0, 0, 0), (0, 40, 2), (1, 0, 5), (1, 1, 0), (4, -100, -5)):
                    setup(none, mount, dist); profile(option, d, light)
                    says = g.call(ask)
                    assert bool(says) == bool(moved()), (none, mount, dist, option, d, says)
                    assert says == (0 if not says else 1 if mount else 2)
                    n += 1
    profile(0, 0); setup(1, 0, 0); assert v.look() == []
    # A lens without contacts and a profile. Not without HDR JPEG, and not for RAW only.
    profile(2, 12); assert v.look() == [(7, ours)] and v.look(6000) == [(7, ours)]
    keep = cam.row(HDR); cam.row(HDR, 0); assert v.look() == []; cam.row(HDR, keep)
    for raw, there in ((1, 0), (0, 1), (2, 1)):
        cam.choose({RAW: raw}); assert v.look() == ([(7, ours)] if there else []), raw
    # On loading, and as long as it is on. The shutter stays free: the photo then says what it is.
    cam.menu(FILM=8, FORMAT=1, ROLL=1)
    assert v.look() == [(10, "ROLL LOADED"), (12, ours)] and v.look(301) == [(7, ours), (5, "TRI-X 400 135 0/36")], v.rows
    assert cam.photo(); v.plain(3)
    assert v.look() == [(10, "NOT HDR: NORMAL JPEG  E3"), (12, "TURN ADAPTED LENSES OFF")], v.rows
    profile(2, 0); assert v.look() == [(10, "NOT HDR: NORMAL JPEG  E3"), (12, "TURN ADAPTER CORRECTION OFF")], v.rows
    assert v.look(401) == [(5, "TRI-X 400 135 1/36")], v.rows
    # Stock's own, which only its adapters with contacts have.
    setup(0, 1, 4); assert v.look() == [(7, stock), (5, "TRI-X 400 135 1/36")]
    v.plain(3); assert v.look() == [(10, "NOT HDR: NORMAL JPEG  E3"), (12, "TURN DISTORTION CORRECTION OFF")], v.rows
    # What the menu stores while a roll is in does not hide it: a roll is HDR.
    cam.row(HDR, 0); v.look(401); assert v.look() == [(7, stock), (5, "TRI-X 400 135 1/36")]; cam.row(HDR, keep)
    setup(0, 1, 0); assert v.look() == [(5, "TRI-X 400 135 1/36")]
    # The roll that was in the camera when it was switched off.
    cam = new(dict(cam.files), own={**OWNER, NONE: 0, MOUNT: 1, DIST: 2})
    cam.start()
    v = View(cam)
    assert v.look() == [(10, "ROLL IN CAMERA"), (12, stock)] and v.look(301) == [(7, stock), (5, "TRI-X 400 135 1/36")], v.rows
    return n


def anything(new, lib, seeds, steps=400):
    """Whatever the owner, the card and the capture task can do, in any order. What has to hold after each step, and that all is well at the end."""
    photos = rolls = 0
    for seed in seeds:
        r, cam = random.Random(seed), new()
        cam.start()
        # way: photos on their way to the card, each with its roll. good: frames of the roll in the camera that are on the card.
        g, call, finger, way, good, last, loaded, mode = cam.g, lambda name, *a: cam.g.call(cam.g.sym[name], *a), 0, [], 0, 0, 0, 0x21

        def move(to):                                       # the finger on the button, through both of its steps. Not while a touch lasts
            nonlocal finger
            while finger != to and not cam.front:
                up = to < finger
                cam.queue.append(((S1, S2)[finger - up], UP * up, 0))
                finger += -1 if up else 1

        def beside(sub):                                    # a touch, or the app of a phone, while nobody has a finger on the button
            if finger or cam.half or cam.queue or cam.held or cam.ring or cam.back or cam.front or g.r8(TOUCHED): return
            g.u8(TOUCHED, not sub); cam.front += [(S1, 0, sub), (S2, 0, sub)]; cam.go(r.randrange(9))
            if sub: cam.front += [(S2, UP, sub), (S1, UP, sub)]

        def saved(ok):                                      # the oldest photo is written, or lost
            nonlocal good
            if way and cam.half != 2: roll = bool(way.pop(0)); call("gfx_r64_photo_saved", JOB, roll, ok); good += bool(roll and ok)

        def stock(own):                                     # a change of stock's own, which it sends
            cam.own.update(own)
            if not cam.half: cam._send()

        def menu():
            # Raw writes here intentionally include a stale legacy wide bit.
            # It cannot replace a native aspect choice. The proper Image Size
            # transaction runs in replay_v32_navigation and replay_wide_view.
            if not finger and not cam.half: cam.close(HDR=r.randrange(4), FILM=r.choice((9, 13)), FORMAT=6, ROLL=r.randrange(2), WIDE=r.randrange(2), DIAL=r.randrange(2))

        def there(yes): cam.files.drives = "A" * yes; cam.files.map(); cam.queue.append((0x0E, UP * (not yes), 0))
        acts = [lambda: move(r.randrange(3)), lambda: move(2), lambda: (move(2), move(0)), lambda: move(0), lambda: beside(0), lambda: beside(0x100),
                lambda: (stock({}), move(2), move(0)),      # a short press that stock keeps
                lambda: saved(1), lambda: saved(1), lambda: saved(1), lambda: saved(0), lambda: stock({}), lambda: stock({0x00: r.choice((0x21, 0x21, 0x22))}),
                menu, lambda: (cam.row(HDR, r.randrange(4)), cam.queue.append((3, 0, 0))), cam.off, lambda: call("r64_dial_press", 4),
                lambda: [call("r64_dial_turn", r.choice((0x43, 0x44)), 1) for _ in range(3)],
                lambda: cam.queue.extend([(PLAY, 0, 0), (PLAY, UP, 0)]), lambda: cam.front.extend([(PLAY, 0, 0x110), (PLAY, UP, 0x110)]),
                lambda: setattr(cam, "refuse", r.randrange(3)), lambda: setattr(cam, "broken", r.randrange(2)), lambda: setattr(cam, "deny", r.randrange(2)),
                lambda: there(r.randrange(2)), lambda: setattr(cam.files, "fail", r.choice((None, "create", "write", "close")))]

        def step(act, wait):
            nonlocal good, last, loaded, mode
            n = len(cam.taken); act(); cam.go(wait)
            assert all(of_roll(copy) == bool(roll) for copy, roll in zip(cam.taken[n:], cam.rolls[n:])), "a photo with other settings"
            way.extend(cam.rolls[n:])
            roll = cam.roll()
            if (roll ^ last) & 0xFF00FFFF or roll < last:   # not the roll of before, or none
                assert good == last >> 24, ("a roll ends before its last frame", good, hex(last))
                good = 0
                if roll: loaded += 1; mode = g.r8(INPUT)
            last = roll
            assert not roll or ((roll >> 16 & 255) <= good and good + len(way) <= roll >> 24 and len(way) <= 4 and all(way)), (hex(roll), good, way)
            busy = bool(way) or cam.half == 2
            cam.loader = 1 << 30 if busy else 0             # the card task waits for the photos too
            if not busy and g.w32(SAVING) & 8: cam.free(1)
        for _ in range(steps): step(r.choice(acts), r.choice((0, 0, 1, 2, 5, 15, 60)))
        cam.refuse, cam.broken, cam.deny, cam.files.fail, cam.own[0x00] = 0, 0, 0, None, mode
        step(lambda: (move(0), there(1)), SETTLE)
        while way: step(lambda: saved(1), 5)
        step(lambda: stock({}), SETTLE); step(lambda: None, 1500)
        photos, rolls = photos + len(cam.taken), rolls + loaded
        cam.told()
        assert of_roll(cam.task) == bool(last) and cam.frames() == good and not cam.down(S2) and press(cam) == 1, (seed, cam.box())
        cam.develop(); cam.pump(SETTLE); cam.told()
        assert of_roll(cam.used()) if cam.roll() else cam.used() == cam.should(), seed
        if not cam.roll() and cam.own[SHAPE] != 2:
            assert not g.call(g.sym["gfx_r64_wide_used"]), seed
        if loaded: assert newest(cam, lib)[7] == (cam.frames() or 8), seed
    return photos, rolls


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("card", type=Path)
    ap.add_argument("--stock-ram", type=Path, required=True)
    ap.add_argument("--lib", required=True)
    ap.add_argument("--library", required=True)
    ap.add_argument("--slot", default="ab")
    ap.add_argument("--part", default="rolls,refusals,settings,touch,results,power,damaged,card,menu,notices,adapter,random")
    ap.add_argument("--films", default="0-13", help="places in ROLL FILM, to run parts side by side")
    a = ap.parse_args()
    first, last = map(int, a.films.split("-"))
    ram, lib, parts = a.stock_ram.read_bytes(), Library(a.library), a.part.split(",")
    with tempfile.TemporaryDirectory() as work:
        uc = library(a.lib, work)
        for slot in a.slot:
            new = lambda content=(), **k: Stock(uc, ram, a.card, slot, content, **k)       # noqa: E731,B023
            if "rolls" in parts:
                n = 0
                for film in range(first, last + 1):
                    for form in range(7):
                        whole_roll(new, lib, film, form, (film + form) & 1)
                        n += 1
                print(f"slot {slot}: {n} whole rolls of films {a.films}, every record good for the library", flush=True)
            if "refusals" in parts:
                refusals(new, lib)
                print(f"slot {slot}: full presses that take no frame, photos that count once", flush=True)
            if "settings" in parts:
                print(f"slot {slot}: unconfirmed roll blocked for %s and %s s (never ready, repeated refusals), then JPG after acceptance"
                      % settings(new), flush=True)
            if "touch" in parts:
                touch(new, lib)
                print(f"slot {slot}: {len(WAYS)} ways to a photo, two to Playback: the same rules for all", flush=True)
            if "results" in parts:
                results(new)
                print(f"slot {slot}: what became of the photos, each line for three seconds", flush=True)
            if "power" in parts:
                print(f"slot {slot}: power off at %d card calls, %d times the last frame was not noted" % power(new, lib), flush=True)
            if "damaged" in parts:
                damaged(new, lib)
                print(f"slot {slot}: damaged records, a start in Playback", flush=True)
            if "card" in parts:
                s = card(new, lib)
                print(f"slot {slot}: a card that is late, gone or refuses. Without an answer after {s} s it cannot be read", flush=True)
            if "menu" in parts:
                print(f"slot {slot}: locked rows, '%s', %d settings behind them" % menu_locked(new), flush=True)
            if "notices" in parts:
                notices(new)
                print(f"slot {slot}: what the view says about ordinary JPEGs, also after dark", flush=True)
            if "adapter" in parts:
                n = adapter(new)
                print(f"slot {slot}: {n} settings of a mount adapter. Where stock moves the picture it is said before the photo, and nowhere else", flush=True)
            if "random" in parts:
                seeds = range(40, 80) if slot == "b" else range(40)
                print(f"slot {slot}: %d photos and %d rolls in any order" % anything(new, lib, seeds), flush=True)
    print("PASS")


if __name__ == "__main__":
    main()

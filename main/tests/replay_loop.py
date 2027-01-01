"""Stock's own main loop of the user interface (0x01F74FEC) with the packaged R6.4 in it, both slots. The other tests imitate that loop.
Here it runs itself, with stock's state charts, its queues for events that have to wait, and its way from the stored settings to the capture task. So this finds
events that take another way, waits and loops without an end, and settings that come too late. The capture task, the card and the timers are models.

  python3 tests/replay_loop.py CARD_DIR --stock-ram RAM --lib LIBUNICORN [--slot a] [--part crop,roll] [--known raw,kick]

  crop     the crop of the front dial puts 0 over the owner's CLARITY and takes it off again: half and full presses before and after that
  dark     DISPLAYS OFF, and the shutter button, the other buttons and the eye sensor after it
  rows     HDR JPEG and 21:9 chosen in the menu, and a press right after that
  roll     a roll loaded in the menu, and a press right after that
  end      the last frames of a roll, and the presses after them
  touch    photos by a touch of the LCD
  refuse   the capture task refuses our settings, or never finishes with them
  clarity  what stock does when CLARITY in use is not the stored one
  start    switched on with a roll in the camera
  mix      all of it in any order
  raw, color, stuck, kick, kept, counted, give_up, line: one fault each that an older build has, see KNOWN

At the end of each case the loop rests: nothing is waited for, queued, busy or held down, and the capture task has the settings it should have. Each full
press took one photo with the right settings, or none and the screen says why. Either may come of a press that stock alone may drop too, see sure() and
let_go(). Each part stands for itself, so that they can run side by side.
SPDX-License-Identifier: GPL-2.0-only
"""
import argparse
import heapq
import itertools
import random
import struct
import sys
import tempfile
import time
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import verify  # noqa: E402
from tests.card_files import FPEXC, LOOP as CARD_LOOP, STACK_TOP, TASK, Card  # noqa: E402
from tests.isp_guest import CPSR, LR, PC, SP, STOP, Guest, library  # noqa: E402
from tests.roll_guest import (BACK, CLARITY, DARK, DONE, EV, FILM, FORMAT, HDR, INPUT, MENU, MODE, NEXT, OK, OWN, PANEL, PLAY, QUALITY, RAW, READY,  # noqa: E402
                              REFUSED, REVIEW, REVIEW_OFF, ROLL, S1, S2, SAVING, SHAPE, SIZE, STARTING, STATE, TICK, UP, WAITS, WIDE, Files)
from tests.roll_guest import ACCEPTED as TAKEN  # noqa: E402

LOOP, IDLE, UI_STACK, PARAM, DATA, JOB = 0x01F751A4, STOP + 0x200, 0x7FF80000, 0x7FF30000, 0x03362048, 0x8100000
# Faults that this test found, by the part made for each: what its failure says, and what it is. They are mended. An older build may have them: with
# --known their names, these parts have to fail in this way, and the others go around them.
KNOWN = {"raw": ("'lock': 2", "after the first frame of a roll the shutter button is dead when the owner records RAW"),
         "color": ("COLOR 2", "a roll puts 0 into SATURATION (+0x76) and leaves COLOR (+0x7B) as it is"),
         "stuck": ("'half': 3", "after a touch that takes no photo the camera stays in a half press, and takes none by a touch any more"),
         "kick": ("'half': 3", "the half press that leaves Playback at the start is never let go: its release is posted as a second press"),
         "kept": ("'half': 1", "a full press that stock kept is eaten with its release when it comes back: for stock the button stays down"),
         "counted": ("1 photos", "a press during an exposure counts as a photo on its way, and the next one is refused"),
         "give_up": ("photos []", "when the capture task never takes our settings the shutter button stays dead, each refusal begins the ten seconds again"),
         "line": ("WAIT: NEW SETTINGS", "the line for a press that has to come again is WAIT: NEW SETTINGS, but nothing goes out before the finger is off the button")}
known = set()
UI, SHOOT = 1, 0xE                                          # numbers of the two tasks
SETTINGS, HALF, HALF_OFF, PHOTO, HANDLE = 0x20B, 0x203, 0x204, 0x206, {0x20B: 1, 0x203: 2, 0x204: 0, 0x206: 4, 0x201: 3}
EXPOSED, NEXT_ONE, READY_AGAIN, TIMEOUT = 0x8058, 0x805D, 0x805C, 0x802A
USED, HALF_ON, TOUCH, TOUCHED, LOCKED = 0x01B1C61C, 0x01CC0AA6, 0x01CC2800, 0x01CC2803, 0x01CC1CF6
AGAIN, SAVES, COMPLETE = "LIFT FINGER, PRESS AGAIN", "WAIT: SAVING PHOTO", "ROLL COMPLETE - PRESS PLAY"
WHY = AGAIN, SAVES, "ROLL: ", "ROLL LOADED", "FINISH THE ROLL"      # why a press took no photo
FRONT, SMALLER, LARGER, F2, EYE, PRESSED, LIFTED = 0x2022, 0x43, 0x44, 0x203F, 0x2C, 0xB00D, 0xB00C
ROWS = dict(HDR=HDR, FILM=FILM, FORMAT=FORMAT, ROLL=ROLL, WIDE=WIDE, SCREENS=47, Q_BUTTON=53)        # SCREENS: F2, 5 = DISPLAYS OFF
STUBS = (0x02123E70, 0x021246A0, 0x0119E224, 0x021217B0, 0x01189838, 0x02121310, 0x011F7C38, 0x02120F9C, 0x021213D4, 0x0115A59C, 0x0115A540,
         0x020C23C4, 0x011F76A0)
SHOWS_LAST, COLOR, SATURATION, DEPTH = 0x57D, 0x7B, 0x76, 0x5A0
ELSEWHERE = QUALITY, RAW, REVIEW, REVIEW + 1                # 0x011926C4 does not work these out
OWN = {**OWN, COLOR: 2, SATURATION: 0}                      # +0x76 has no row, and is always 0
ROLLED = {SIZE: 0, QUALITY: 2, RAW: 0, 0x79: 0, 0xCE: 0, REVIEW: REVIEW_OFF, REVIEW + 1: 0, SHOWS_LAST: 0, COLOR: 4, 0x51C: 8, 0x51D: 8, 0x578: 0, 0x579: 0,
          DEPTH: 1, 0x5A1: 0, CLARITY: 0}
SHAPES, GRAIN = {1: 1, 2: 0, 3: 3, 4: 6, 5: 0, 6: 1}, {25: (2, 1), 14: (1, 0)}      # by format, by film: Tri-X 400 and Ektar 100


class Engine:
    """The emulator without its count of instructions, which makes it slow. What never ends is ended by the clock."""
    def __init__(self, lib):
        for name in ("uc_open", "uc_close", "uc_strerror", "uc_mem_map", "uc_mem_write", "uc_mem_read", "uc_emu_stop", "uc_reg_write", "uc_reg_read", "uc_hook_add"):
            setattr(self, name, getattr(lib, name))
        self.start = lib.uc_emu_start

    def uc_emu_start(self, uc, at, until, *_): return self.start(uc, at, until, 40_000_000, 0)


class Params:
    """Stock's stored settings by number, as a table that the guest reads and writes by itself."""
    def __init__(self, g):
        self.g = g
        # ldr r12, =PARAM; cmp r0, #0x1000; ldrlo/strlo ..; r0 = 0 for others and after a store; bx lr
        g.put(PARAM - 0x40, struct.pack("<6I", 0xE59FC00C, 0xE3500A01, 0x379C0100, 0x23A00000, 0xE12FFF1E, PARAM))
        g.put(PARAM - 0x20, struct.pack("<6I", 0xE59FC00C, 0xE3500A01, 0x378C1100, 0xE3A00000, 0xE12FFF1E, PARAM))
        for at, to in ((0x01021470, PARAM - 0x40), (0x01021450, PARAM - 0x20)): g.put(at, struct.pack("<2I", 0xE51FF004, to))

    def __getitem__(self, i): return self.g.w32(PARAM + 4 * i)
    def __setitem__(self, i, v): self.g.u32(PARAM + 4 * i, v)


class Kernel(Files):
    """The card with its task, and the queues of the other tasks. Whenever the card task waits, the others go on."""
    owner = regs = until = None

    def _on(self, address, fn):
        if address != 0x0210098C: super()._on(address, fn)      # stock's own answer, from its marks of the messages

    free = property(lambda self: not self.g.w32(SAVING) & 0x2008, lambda self, yes: None)

    def _start(self, name, *a, **k):
        if name in ("open", "create"): assert self.free, name + " while stock takes a photo"    # what is open is written and closed
        Card._start(self, name, *a, **k)

    def _send(self, queue, msg, *a): return super()._send(queue, msg, *a) if queue == TASK else self.owner.message(queue, msg)

    def _receive(self, queue, msg, wait, x):
        if queue == UI: return self.owner.receive(msg)
        if queue != TASK: return None
        if wait != 0xFFFFFFFF and self.until is None: self.until = self.now() + wait // 10
        if self.due() > self.owner.t:
            self.regs = {r: self.g.reg(r) for r in (*range(66, 79), SP, LR, CPSR)}
            return STOP, 0
        left, self.until = wait if self.until is None else 10 * max(self.until - self.now(), 0), None
        return super()._receive(queue, msg, left, x)

    def due(self):
        """When the card task goes on."""
        return 0 if self.wakes else min((10 * t for t in (self.pending and self.pending[0], self.until) if t is not None), default=float("inf"))

    def turn(self):
        g, start = self.g, 0x012B6EE8 if self.regs else CARD_LOOP
        for r, v in (self.regs or {70: 0x019FAE34, SP: STACK_TOP - 32, LR: STOP, CPSR: 0x53}).items(): g.reg(r, v)
        self.task = True
        g.reg(FPEXC, 0)
        err = g.lib.uc_emu_start(g.uc, start, STOP)
        self.check(); g.ok(err)
        assert g.reg(PC) == STOP and not g.reg(FPEXC) and not self.lost, "the card task never waits, or used the vector unit"
        g.reg(FPEXC, 1 << 30)
        self.task = False


class Capture:
    """The capture task: the settings it works with, and its answers to stock's messages."""
    def __init__(self, cam):
        self.cam, self.copy, self.half, self.sharp, self.work, self.saving, self.photos = cam, b"", 0, 0, None, 0, []
        self.focusing = self.exposing = self.shown = None
        self.last = 0                                       # when the last photo is saved. They are saved in the order they were taken in
        self.on, self.refuse, self.lose, self.slow = 1, 0, 0, 0     # it listens; settings of ours to refuse, to give up after the first answer; ms more for each
        self.fail, self.failed = None, 0                    # the next photo is "refused" or "not written". How many failed, until none is on its way

    def message(self, i, data):
        cam, g = self.cam, self.cam.g
        if i not in HANDLE: return
        w = struct.unpack(f"<{len(data) // 4}I", data)
        handle, answer = w[HANDLE[i]], lambda ms, event: cam.at(ms, lambda: cam.post(event, handle))
        assert handle >> 24 == 2, (hex(i), hex(handle))
        assert self.on, "nobody listens: stock's loop would wait for ever"
        soon = cam.ms(1, 8)
        if i == SETTINGS:
            no = cam.ours and self.refuse
            if self.work or self.half or no or (self.saving and cam.ms(1, 4) < 3):              # while a photo is saved it may take them
                self.refuse -= bool(no)
                cam.log.append((cam.t, "REFUSED", self.work, self.half))
                return answer(soon, REFUSED)
            block, self.work, lost = g.get(w[0], 0x5D8), "settings", cam.ours and self.lose
            self.lose -= bool(lost)

            def done():
                self.work = None
                if lost: return cam.post(TIMEOUT, handle)
                self.copy = block
                g.put(USED, block)
                cam.post(DONE, handle)
            answer(soon, TAKEN)
            cam.at(soon + self.slow + cam.ms(15, 200), done)
        elif i == HALF:
            assert self.work is None, f"a half press in the middle of a {self.work}"
            self.half, ms = 1, soon + cam.ms(20, 300)
            self.sharp = cam.t + ms

            def focused():                                  # or the finger went earlier
                if self.focusing == handle: self.focusing = cam.post(DONE, handle)
            self.focusing = handle
            answer(soon, TAKEN); cam.at(ms, focused)
        elif i == HALF_OFF:
            self.half = 0
            if self.focusing: self.focusing = cam.post(DONE, self.focusing)
            answer(soon, TAKEN); answer(soon + cam.ms(5, 30), DONE)
        elif i == PHOTO:
            assert self.work is None, f"a photo in the middle of {self.work}"
            fail, self.fail = self.fail, None
            if fail == "refused":
                self.failed += bool(self.saving)
                return answer(soon, REFUSED)
            self.work, shot, self.exposing, self.shown = "photo", len(self.photos), 1, w[1] & 0xFFFF != REVIEW_OFF
            self.saving += 1
            self.photos.append((cam.t, self.copy))

            def exposed(): self.exposing = cam.post(EXPOSED, handle)

            def free():                                     # the next one may come, while this one is saved
                self.work, self.half = None, 0
                cam.post(NEXT_ONE, handle)

            def saved():
                self.saving -= 1
                self.failed = self.failed + bool(fail) if self.saving else 0
                cam.saved(shot, not fail)
                cam.post(DONE, handle); cam.post(READY_AGAIN, handle)
            cam.at(soon, lambda: (cam.photo(shot, w[1] & 0xFFFF), cam.post(TAKEN, handle)))
            ms = max(soon, self.sharp - cam.t) + cam.ms(10, 250); cam.at(ms, exposed)      # it focuses first
            ms += cam.ms(5, 40); cam.at(ms, free)
            self.last = max(self.last + cam.ms(1, 40), cam.t + ms + cam.ms(150, 900))
            cam.at(self.last - cam.t, saved)


class Loop:
    """A camera whose UI task is stock's. Time is in ms."""
    last, cases = None, 0

    def __init__(self, lib, ram, card=None, slot="a", content=(), own=OWN, seed=None, even=0, touching=0, raw=0):
        if Loop.last: Loop.last.g.ok(lib.uc_close(Loop.last.g.uc))      # one camera at a time: an emulator that stays open keeps its memory
        Loop.last = None
        self.g = g = Guest(Engine(lib), ram, bytes(0x72000), card, slot)
        Loop.last = self
        if card:                                            # the build folder does not keep the menu tables
            boot = (card / "ffboot.bin").read_bytes()[verify.HYB2_OFFSET:]
            head = struct.unpack_from("<20I", boot)
            for i in range(head[5]):
                at, size, off = struct.unpack_from("<3I", boot, head[17] + 12 * i)
                if at in (0x860000, 0x89A000): g.put(at, boot[off:off + size])
        self.card, self.name = card, ""
        self.rng, self.cost = (random.Random(f"{seed} {i}") if seed is not None and i >= even else None for i in (1, 0))     # even: the UI task takes no time
        self.t, self.agenda, self.order, self.queue, self.log = 100_000, [], itertools.count(), [], []
        self.own, self.sends, self.said, self.line, self.presses, self.timers, self.frame = dict(own), [], [], (), [], {}, 0
        if "raw" in known and not raw: self.own[RAW] = 0      # no RAW as long as that fault is there, but in its own part
        self.files = f = Kernel(g, dict(content))
        f.owner, f.drives, self.param, self.task, self.ours = self, "A", Params(g), Capture(self), 0
        f.map()
        for at, fn in ((0x011926C4, self._settings), (0x01296C04, self._timer), (0x01296E74, self._untimer), (0x012B6094, lambda *_: UI),
                       (0x020BD550, self._sending), (0x02120334, self._dispatch), (0x02123D1C, self._draw)): f._on(at, fn)
        for at in STUBS: f._on(at, lambda *_: 0)
        self.old = 0                                        # 1: a photo may have the settings of before
        self.touching = touching                            # 1: a touch of the LCD takes a photo. Stock sets its mark from the stored choice, here is that
        f._on(0x0116A6E8, lambda *_: g.u8(TOUCH, self.touching) or 0)
        g.u8(INPUT + SHOWS_LAST, self.own.pop(SHOWS_LAST))   # not a stored setting: stock sets and clears it by itself
        self.own[DEPTH] = int(not self.own[RAW])            # without RAW stock always takes 1
        for at in ELSEWHERE: g.u8(INPUT + at, self.own[at])
        self.over = 1
        if card:
            f._on(g.sym["gfx_pro_msg_refresh"], lambda *_: (self.at(5, self.look), 0)[1])
            for name in ("gfx_r64_ui_event", "gfx_r64_dispatch"):       # our two hooks
                if name in g.sym: f._on(g.sym[name], self._full)
        own = self.own
        for i, v in ((0x3E7, own[CLARITY] + 6), (0xCB, own[RAW]), (0x43A, (1, 2, 5)[own[QUALITY]]), (0x0A, {0x9D: 2, REVIEW_OFF: 3}[own[REVIEW]]),
                     (0x678, own[PANEL]), (0x679, 1), (0x322, 1), (0x323, 4)): self.param[i] = v
        g.u32(0x0181B604, 0x012CACF0)                       # stock's way to post, as it sets it at the start
        for at, v in ((MODE, 3), (NEXT, 0), (MENU, 0), (READY, 1), (STARTING, 0), (WAITS, 0), (INPUT + 0x6A, 1), (0x01C65B6C, 0x0C)): g.u8(at, v)
        g.put(0x02D6A80C, struct.pack("<H", 3))
        for at, kind, n in ((0x01CBF0B8, 1, 0x26), (0x01CBF150, 2, 0x24), (0x01CBF1E0, 4, 0x32), (0x01CBF2A8, 8, 0x11), (0x01CBF2EC, 9, 9), (0x01CBF310, 10, 0x18)):
            g.put(at, struct.pack(f"<{n}I", *(kind << 24 | k << 16 for k in range(n))))     # stock's numbers for its messages
        self.call(0x01F3EC28, 2, 0, 4, 3); self.call(0x01F74960, 2)                         # the state chart of shooting
        self.regs = {70: EV, 71: 0, 72: 0x01CBEB70, 73: INPUT, 77: UI_STACK - 0x100, SP: UI_STACK - 0x100 - 0x2C, LR: 0, CPSR: 0x53}
        self.pc, self.msg = LOOP, 0
        self.call(0x01195BA0, 0)
        self.task.copy = g.get(INPUT, 0x5D8)
        g.put(USED, self.task.copy)

    # -- stock --
    def _settings(self, *_):
        """0x011926C4: from the stored settings to $INPUT. The display of a half press stays."""
        g, own, view, away = self.g, self.own, self.param[0x678], self.param[0x679]
        own[PANEL], own[DARK] = view if view < 2 else 1 - away, int(view == 3 and away)
        half = g.r8(HALF_ON)
        if (half == 1 and g.w32(0x01CC0A9C) & 0xFFFF != 0xA) or half == 0xE: own[PANEL] = g.r8(USED + PANEL)
        for at, v in own.items():
            if at not in ELSEWHERE: g.u8(INPUT + at, v)
        g.u8(TOUCH, self.touching)
        return 0

    def _draw(self, what, wait, *_):
        """Something to paint. Stock may want to know when that is done: by 0xA087, from this function of its own."""
        if wait: self.at(self.ms(5, 60), lambda: self.call(0x0211E09C))
        return 0

    def _sending(self, *_): self.ours = 0xE80000 <= self.g.reg(LR) < 0x1000000

    def _dispatch(self, *_):
        """Every event on its last step, wherever it came from. Then stock's own code goes on."""
        g = self.g
        event = (g.w32(EV), g.w32(EV + 4), g.w32(EV + 8) & 0xC00, g.r8(0x01CBEFC0))
        self.log.append((self.t, "stock gets", *map(hex, event)))
        if event[0] == S2 and not event[2] and self.card: self.at(0, lambda: setattr(self, "frame", self.ask("gfx_r64_frame")))
        if event[0] == PRESSED and self.touching:           # stock drops a touch while anything else is on its way
            self.touched = len(self.presses)
            self.presses.append((self.t, self.sure() and not (self.task.work or self.task.half or g.w32(SAVING) & 0x1C00)))
        if event[0] == S1 and event[2] == UP and self.touching and g.r8(TOUCHED):       # one that waits for focus ends with a half press by the button
            self.presses[self.touched] = self.presses[self.touched][0], False

    def _full(self, *_):
        """A full press, before we decide on it. Is there no frame for it? That a photo failed can only be known when none is on its way any more."""
        g, roll, saving = self.g, self.roll(), self.task.saving + self.task.failed
        if g.w32(EV) == S2 and not g.w32(EV + 8) & 0xC00: self.over = roll and (saving > 3 or (roll >> 16 & 255) + saving >= roll >> 24)

    def _timer(self, ms, again, cb, slot):
        i = next(self.order) + 1
        self.g.u32(slot, i)
        self.timers[i] = cb

        def due():
            if i not in self.timers: return
            if again: self.at(ms, due)
            else: del self.timers[i]
            self.call(cb, i)
        self.at(max(ms, 1), due)
        return 0

    def _untimer(self, i, *_):
        self.timers.pop(i, None)
        return 0

    # -- time, queues, tasks --
    def ms(self, low, high): return self.rng.randint(low, high) if self.rng else low
    def at(self, ms, fn): heapq.heappush(self.agenda, (self.t + ms, next(self.order), fn))
    def call(self, fn, *a):
        """Another task, while the UI task waits for a message."""
        out = self.g.call(fn, *a)
        self.files.check()
        return out

    def ask(self, name, *a): return self.call(self.g.sym[name], *a)

    def post(self, i, sub=0): self.queue.append(struct.pack("<2I", i, sub) + bytes(48))

    def message(self, queue, msg):
        i, _, _, n, at = struct.unpack("<HBBII", self.g.get(msg, 12))
        data = self.g.get(at, n) if n else b""
        if queue == UI: self.queue.append(data[:56])
        elif queue == SHOOT:
            if i == SETTINGS:
                self.sends.append((self.t, self.ours))
                assert len(self.sends) < 60 or self.sends[-60][0] < self.t - 3000, "the same settings again and again"
            self.log.append((self.t, "send", hex(i), "ours" if i == SETTINGS and self.ours else ""))
            self.task.message(i, data)
        return 0

    def receive(self, msg):
        """The UI task wants a message. Time goes by, and somebody else may have something to do."""
        if self.cost: self.t += self.cost.choice((0, 0, 0, 1, 2, 4, 9))
        self.msg = msg
        if self.queue and self.due() > self.t: return self.deliver()
        self.pc = None
        return IDLE, 0

    def deliver(self):
        g, data = self.g, self.queue.pop(0)
        g.put(DATA, data); g.put(self.msg, struct.pack("<HBBII", 0, UI, UI, 56, DATA))
        self.tick()
        state = "busy %x wait %d half %d" % (g.w32(SAVING), g.r8(WAITS), g.r8(HALF_ON))
        self.log.append((self.t, "EVENT", *map(hex, struct.unpack("<2I", data[:8])), state, self.chart()))
        return 0

    def tick(self): self.g.u32(TICK, self.t // 10)

    def ui(self):
        """The UI task until it waits for a message that is not there."""
        g, pc = self.g, self.pc
        for r, v in self.regs.items(): g.reg(r, v)
        if pc is None:
            self.deliver()
            g.reg(66, 0)
            pc = g.reg(LR)
        err = g.lib.uc_emu_start(g.uc, pc, IDLE)
        self.files.check(); g.ok(err)
        assert g.reg(PC) == IDLE, "the UI task never comes to rest: pc %#x" % g.reg(PC)
        self.regs = {r: g.reg(r) for r in (*range(70, 78), SP, LR, CPSR)}

    def due(self): return min(self.agenda[0][0] if self.agenda else float("inf"), self.files.due())

    def run(self, ms=0):
        """The camera for so many ms."""
        end = self.t + ms
        while self.queue or self.pc or self.due() <= end:
            if self.due() > self.t and (self.queue or self.pc): self.ui()
            else:
                self.t = max(self.t, self.due())
                self.tick()
                if self.files.due() <= self.t: self.files.turn()
                else: heapq.heappop(self.agenda)[2]()
        self.t = max(self.t, end)
        self.tick()

    # -- the owner --
    def case(self, *name):
        self.name = " ".join(map(str, name))
        for old in (self.sends, self.said, self.presses, self.log, self.task.photos): old.clear()
        Loop.cases += 1
        return self

    def start(self, **rows):
        """The camera is on. Then these rows are chosen in the menu, if any."""
        self.post(READY_AGAIN); self.run(200)
        if rows: self.menu(**rows)
        self.rest()
        return self

    def tap(self, key, at=0, ms=30): self.at(at, lambda: self.post(key)); self.at(at + ms, lambda: self.post(key | UP))

    def row(self, i, v=None):
        at = self.g.sym[STATE] + 20 + i
        if v is None: return self.g.r8(at)
        self.g.u8(at, v)

    def menu(self, shut=BACK, **rows):
        """Choices in the menu. The shutter button leaves it too, and goes on as a half press."""
        self.tap(OK); self.run(600)
        assert self.g.r8(MENU) == 1 and self.chart() == [42], self.chart()
        for name, v in rows.items():
            if name == "ROLL":
                # V3.0 requires an accepted command. Copying a setting alone may never arm a roll.
                assert self.ask("gfx_pro_hook_menu_commit", 0x7D5 + ROLL, v)
            elif name == "WIDE":
                # The V3.2 virtual IMAGE SIZE returns a native 16:9 row.
                # This fixture supplies the owner's storage and the camera
                # settings task runs at its usual point after menu close.
                n = self.own[SIZE]
                pick = 97 + n if v else 7 * n
                code = self.ask("gfx_pro_hook_menu_commit", 0x435, pick)
                if self.roll():
                    assert code == 1
                else:
                    assert code == (2 + 7 * n + 2 if v else 0), (n, v, code)
                    self.own[SIZE], self.own[SHAPE] = divmod(code - 2 if v else pick, 7)
            else:
                self.row(ROWS[name], v)
        self.post(shut)
        if shut == BACK: self.at(30, lambda: self.post(BACK | UP))

    def sure(self):
        """Stock takes no photo for a press during the exposure of the one before, or while a touch waits for focus, and seldom one while it shows a photo
        that it saves."""
        return not self.task.exposing and not (self.task.saving and self.task.shown) and not (self.touching and self.g.r8(TOUCHED))

    def full(self):
        self.presses.append((self.t, self.sure()))
        self.post(S2)

    def let_go(self):
        """Stock keeps a press that comes while settings of its own or the photo before are on their way, but not when it ends before they are done."""
        since, _ = self.presses[-1]
        settings = self.g.w32(SAVING) & 0x1000 and self.sends and not self.sends[-1][1] and self.sends[-1][0] <= since
        if settings or (self.task.work == "photo" and not any(t >= since for t, _ in self.task.photos)): self.presses[-1] = since, False
        self.post(S2 | UP)

    def press(self, at=0, half=100, full=50, off=20, times=1, gap=0):
        """One full press: half way, all the way after `half` ms, and back. Or some of them every `gap` ms, with the finger half way in between."""
        self.at(at, lambda: self.post(S1))
        for ms in range(at + half, at + half + max(times * gap, 1), max(gap, 1)): self.at(ms, self.full); self.at(ms + full, self.let_go)
        self.at(at + half + (times - 1) * gap + full + off, lambda: self.post(S1 | UP))

    def closing(self, shut, at, half, **rows):
        """Choices in the menu, and a full press so many ms after it closes. The shutter button that closes it is that press itself."""
        self.menu(shut, **rows)
        if shut == BACK: return self.press(at, half)
        self.at(at + half, self.full); self.at(at + half + 60, self.let_go); self.at(at + half + 80, lambda: self.post(S1 | UP))

    def touch(self, at=0, ms=80):
        """A touch of the LCD that takes a photo. Stock puts both presses on a list of its own."""
        self.at(at, lambda: self.post(PRESSED)); self.at(at + ms, lambda: self.post(LIFTED))

    # -- what can be seen --
    def text(self, name, *a):
        self.g.put(0x8020000, bytes(32))
        until = self.ask(name, 0x8020000, *a)
        return (self.g.get(0x8020000, 32).split(b"\0")[0].decode(), until) if until else ("", 0)

    def look(self):
        """Who paints the screen asks for the line, unless we have the displays off. With VIEW MODE 3 and nobody at the finder stock has: then nobody sees it."""
        if self.g.r8(INPUT + DARK) > self.own[DARK]: return
        line = self.text("gfx_r64_note", self.g.w32(TICK))
        if line[0] and line != self.line:
            self.line = line
            self.said.append((self.t, line[0]))
            self.at(10 * (line[1] - self.t // 10), self.look)       # the next one may be due then
            self.log.append((self.t, "LINE", *line))
            assert line[0] != SAVES or self.over or "counted" in known, "a press refused, and there is a frame for it"

    def chart(self):
        g = self.g
        n, at = g.w32(0x034E862C) & 0xFFFF, struct.unpack("<3I", g.get(0x03456668, 12))
        return [struct.unpack("<h", g.get(p, 2))[0] for p in at[:n]]

    def roll(self): return self.g.w32(self.g.sym["g_r64_roll"]) if self.card else 0

    def should(self):
        """The settings a photo has to have now."""
        want = {k: v for k, v in self.own.items() if k not in (PANEL, DARK)}
        roll = self.roll()
        if roll:
            film, shape = roll & 63, roll >> 6 & 7
            want.update({**ROLLED, SHAPE: SHAPES[shape], 0x522: GRAIN[film][0], 0x523: GRAIN[film][1] if shape == 1 else 0})
            if "color" in known: want.update({COLOR: self.own[COLOR], SATURATION: 0})
        elif self.card:
            if self.row(HDR) == 3 or self.ask("gfx_r64_zoom100"): want[CLARITY] = 0
            # V3.2 crop eligibility follows the native size. RAW and the aspect are never overwritten.
        return want

    def photo(self, n, review):
        """The capture task begins with a photo. It has its own copy of the settings, and IMAGE DISPLAY comes with the message."""
        g, copy, want, job = self.g, self.task.photos[n][1], self.should(), JOB + 0x1000 * (n % 4)
        bad = {} if self.old else {hex(k): (copy[k], v) for k, v in want.items() if copy[k] != v}
        self.log.append((self.t, "PHOTO", n, bad))
        assert not bad, f"photo {n} has old settings (has, should): {bad}"
        assert not self.roll() or review == REVIEW_OFF, f"photo {n} of a roll is shown on the display: {review:#x}"
        if not self.card: return
        g.put(job, bytes(0x1000)); g.u8(job + 0x8D8, copy[SIZE])
        self.ask("gfx_r64_photo", job)
        window = self.ask("gfx_r64_window", job)
        assert window == self.frame, f"photo {n} has the window {window}, not {self.frame} as at the full press"
        roll = self.roll()
        assert not roll or (self.task.saving < 5 and (roll >> 16 & 255) + self.task.saving <= roll >> 24), f"photo {n} is one too many: {self.task.saving}, {roll:#x}"

    def saved(self, n, written):
        if self.card: self.ask("gfx_r64_photo_saved", JOB + 0x1000 * (n % 4), 0, int(written))

    def left(self, at):
        """Events in one of stock's buffers for later."""
        g, out = self.g, []
        i, end = struct.unpack("<2H", g.get(at + 0x4200, 4))
        while i != end:
            i = (i + 1) % 256
            event = g.w32(at + 64 * i)
            if event & 0xFFFF != 0xFFFF: out.append(hex(event))
        return out

    def rest(self, dark=0):
        """Everything has come to rest without a finger on the button, and the capture task has what is in use."""
        g, busy = self.g, self.task
        self.run(3000)
        state = dict(wait=g.r8(WAITS), busy=g.w32(SAVING), list=g.w32(0x01CBFC50), later=self.left(0x01CB6BB0), again=self.left(0x01CBADB8), queue=len(self.queue),
                     timers=[hex(t) for t in self.timers.values() if 0xE80000 <= t < 0x1000000], work=busy.work or 0, saving=busy.saving,
                     half=(g.r8(HALF_ON) or 0) + busy.half + self.call(0x01158E40, S1) + self.call(0x01158E40, S2), lock=g.r8(LOCKED))
        assert not any(state.values()), state
        assert self.chart() == [6], self.chart()
        should = {**self.own, **self.should(), **({PANEL: 0, DARK: 1} if dark else {})}
        bad = {hex(k): (busy.copy[k], g.r8(INPUT + k), v) for k, v in should.items() if not busy.copy[k] == g.r8(INPUT + k) == v}
        assert not bad, f"settings (the capture task has, in use, should be): {bad}"
        return self

    def focus(self):
        """The finger is on the button: then there is a half press."""
        self.run(1500)
        state = (self.g.r8(HALF_ON), self.task.half, self.chart())
        assert state == (1, 1, [-3, 13]), f"a half press without focus: {state}"

    def verdict(self, most=99):
        """One photo for each full press, or none and a line that says why. No more settings of ours than changes."""
        lines = WHY + (KNOWN["line"][0],) * ("line" in known)
        why = lambda ms, line: line.startswith(lines) or (ms < 10 and line == COMPLETE)     # noqa: E731  the roll's own line replaces that of a key
        ends = [t for t, _ in self.presses[1:]] + [self.t + 1]
        eaten = [any(t <= at < min(end, t + 600) and why(at - t, line) for at, line in self.said) for (t, _), end in zip(self.presses, ends)]
        left = [sure for (_, sure), line in zip(self.presses, eaten) if not line]
        photos = [t for t, _ in self.task.photos]
        assert sum(left) <= len(photos) <= len(left), f"full presses {self.presses}, with a line {eaten}, photos {photos}, {self.said}"
        ours = [t for t, ours in self.sends if ours]
        assert len(ours) <= most, f"settings sent {len(ours)} times by us, {most} changes"
        return sum(eaten)

    def show(self, n=80):
        for line in self.log[-n:]: print(*line)
        self.log.clear()


# -- the cases --
STEPS = (-300, -30, -5, -1, 0, 1, 5, 20, 60, 99, 100, 101, 150, 200, 400)       # ms after the change
CLOSED = (0, 1, 2, 5, 14, 15, 16, 17, 18, 20, 31, 32, 33, 50, 100, 200, 400)     # ms after the menu closes


def crop(new):
    """CLARITY goes to 0 with the first step of the dial and comes back with 1.0. Nobody but us sends that."""
    def ready(**k):
        cam = new(**k).start(HDR=0)
        for _ in range(2): cam.tap(FRONT); cam.run(300)
        assert cam.ask("gfx_r64_gear")
        return cam
    turn = lambda cam: cam.post(SMALLER if cam.ask("gfx_r64_zoom100") > 100 else LARGER)                # noqa: E731
    cam = ready()
    for _ in range(4):
        cam.case("the dial alone")
        turn(cam)
        cam.rest().verdict(1)
        assert len(cam.sends) == 1, cam.sends
    for at in STEPS:
        for half in (0, 30, 150, 400):
            cam.case("full press", at, "ms after the dial, half way for", half)
            cam.at(400, lambda: turn(cam)); cam.press(400 + at, half)
            cam.rest().verdict(1)
        cam.case("half press", at, "ms after the dial")
        cam.at(400, lambda: turn(cam)); cam.at(400 + at, lambda: cam.post(S1))
        cam.focus()
        cam.post(S1 | UP)
        cam.rest().verdict(1)
    cam.task.slow = 200                                     # as long as settings are on their way stock drops a step of the dial
    for again in (30, 100, 180, 260):
        for full in (20, 400):
            cam.case("a press right after the dial,", full, "ms long, the dial again after", again)
            turn(cam); cam.press(20, 5, full); cam.at(again, lambda: turn(cam))
            cam.rest().verdict(2)
            cam.press()
            assert not cam.rest().verdict(3)
    for seed in range(12):
        cam = ready(seed=seed, own={**OWN, REVIEW: (0x9D, 0x87)[seed % 2]})
        rng = random.Random(seed)
        for i in range(8):
            cam.case("seed", seed, "round", i)
            turns = rng.randint(1, 3)
            for _ in range(turns): cam.at(rng.randint(0, 700), lambda key=rng.choice((SMALLER, LARGER)): cam.post(key))
            cam.press(rng.randint(0, 900), rng.choice((0, 3, 30, 100, 300)), rng.randint(20, 400), rng.randint(5, 300))
            cam.run(2500)
            if rng.random() < .5: cam.press(0, rng.choice((0, 50, 200)))
            cam.rest().verdict(turns)


def dark(new):
    """F2 switches both displays off. The shutter button lights them and does its work, other buttons only light them."""
    def ready(own=OWN, **k): return new(own={**own, SHOWS_LAST: 0}, **k).start(SCREENS=5)      # 1: stock shows the last photo to who leaves the finder
    def reached(cam, key): return [line for line in cam.log if line[1] == "stock gets" and line[2] == hex(key)]
    for view in range(5):
        cam = ready(own={**OWN, PANEL: view})
        for half in (None, 0, 1, 5, 20, 30, 60, 100, 200, 400):
            cam.case("view mode", view, "off, then a full press, half way for", half)
            cam.tap(F2)
            cam.rest(dark=1).verdict(1)
            if half is None:
                cam.post(S1); cam.focus(); cam.post(S1 | UP)
            else: cam.press(0, half)
            assert not cam.rest().verdict(2), "the photo from the dark is missing"
    for key in (OK, BACK, PLAY, 0x11, 0x24, 0x2B, FRONT, 0x2026, 0x2028, 0x2039, 0x2046, *range(0x3A, 0x43), 0x37, 0x38, F2):
        cam.case("off, then the key", hex(key))
        cam.tap(F2)
        cam.rest(dark=1).verdict(1)
        cam.log.clear()
        cam.tap(key)
        cam.rest()
        assert not reached(cam, key) or key in (0x37, 0x38, F2), "the key that lights the displays did more"
        cam.press()
        assert not cam.rest().verdict(2)
    for view in (2, 4):
        cam = ready(own={**OWN, PANEL: view})
        for away in (0, 1, 0, 1):
            cam.case("view mode", view, "off, then the eye", "away" if away else "at the finder")
            cam.tap(F2)
            cam.rest(dark=1)
            cam.post(EYE | UP * away)
            cam.rest(dark=1).verdict(1)
            assert cam.param[0x679] == away
            cam.press()
            assert not cam.rest().verdict(2) and cam.task.copy[PANEL] == 1 - away
    cam = ready()
    for at in STEPS:
        for half in (0, 30, 150, 400):
            cam.case("full press", at, "ms after F2, half way for", half)
            cam.tap(F2, 400); cam.press(400 + at, half)
            cam.run(3000)
            off = cam.ask("gfx_r64_dark")
            assert not off or at < 0, "dark after the shutter button"
            cam.rest(dark=off).verdict(2)
            if off: cam.tap(F2); cam.rest()
    for seed in range(12):
        cam = ready(seed=seed, own={**OWN, PANEL: seed % 5, REVIEW: (0x9D, 0x87)[seed % 2]})
        rng = random.Random(seed)
        for i in range(8):
            cam.case("seed", seed, "round", i)
            n = rng.randint(1, 4)
            for _ in range(n): cam.tap(rng.choice((F2, F2, F2, FRONT)), rng.randint(0, 1500), rng.randint(10, 90))
            for _ in range(rng.randint(0, 3)): cam.at(rng.randint(0, 1500), lambda key=EYE | UP * rng.randint(0, 1): cam.post(key))
            cam.press(rng.randint(0, 1500), rng.choice((0, 3, 30, 100, 300)), rng.randint(20, 400), rng.randint(5, 300))
            cam.run(3500)
            cam.rest(dark=cam.ask("gfx_r64_dark")).verdict(2 * n)


def rows(new):
    """HDR JPEG and 21:9 are chosen in the menu. A press at any moment after it closes has the settings for them."""
    for shut in (BACK, S1):
        cam = new().start(HDR=0)
        for at in CLOSED:
            for half in (0, 100):
                for row, v in (("HDR", 3), ("WIDE", 1), ("HDR", 0), ("WIDE", 0)):
                    cam.case(row, v, "closed by", shut, "and", at, "ms later a full press, half way for", half)
                    cam.closing(shut, at, half, **{row: v})
                    cam.rest().verdict(1)
                    if row == "WIDE":
                        assert cam.ask("gfx_r64_wide_used") == v
                        assert cam.g.r8(INPUT + SHAPE) == (2 if v else 0)


def roll(new):
    """Loaded in the menu. The first press may come at any moment after that, but the first frame has the settings of the roll."""
    def shoot(cam, n):
        for _ in range(n):
            cam.case(cam.name, "+")
            cam.press()
            cam.rest().verdict(0)
            assert len(cam.task.photos) == 1
    fixed = [(None, shut, at, half) for shut in (BACK, S1) for at in CLOSED for half in ((0, 30, 150) if shut == BACK else (0,))]
    for seed, shut, at, half in fixed + [(i, None, None, None) for i in range(30)]:
        rng = random.Random(seed)
        if seed is not None: shut, at, half = rng.choice((BACK, S1)), rng.randint(0, 600), rng.choice((0, 5, 30, 100, 250))
        cam = new(seed=seed, own={**OWN, REVIEW: (0x9D, 0x87)[(seed or 0) % 2]})
        cam.start()
        cam.case("seed", seed, "loaded, closed by", shut, "and", at, "ms later a full press, half way for", half)
        cam.closing(shut, at, half, FILM=8, FORMAT=6, ROLL=1)
        cam.rest()
        assert cam.roll() >> 24 == 8 and cam.roll() >> 16 & 255 == len(cam.task.photos), hex(cam.roll())
        assert cam.verdict(1) + len(cam.task.photos) == 1, "neither a photo nor a line"
        shoot(cam, 1)
    for at in CLOSED:
        cam = new().start()
        cam.case("loaded, and", at, "ms later a half press that stays, then all the way")
        cam.menu(FILM=8, FORMAT=6, ROLL=1); cam.at(at, lambda cam=cam: cam.post(S1))
        cam.run(at); cam.focus()
        cam.full(); cam.at(60, cam.let_go); cam.at(80, lambda cam=cam: cam.post(S1 | UP))
        assert cam.rest().verdict(1) + len(cam.task.photos) == 1, "neither a photo nor a line"
        shoot(cam, 1)


def record(used, frames=8, film=25, size=6, revision=20, serial=1):
    """A roll as it is on the card: film, size, frames, how many of them are used, mode P, no date."""
    w = struct.pack("<19I", 0x34364C52, 4, revision, serial, film, size, frames, used, 1, used, *bytes(9))
    return (w + struct.pack("<I", zlib.crc32(w))).ljust(512, b"\0")


def rolls(used):
    """Both files of the card: the newer one with so many frames used, and the one before it."""
    return {"A:\\ROLLA.R64": record(used), "A:\\ROLLB.R64": record(used - 1, revision=19)}


def end(new):
    """The camera is switched on with a roll that has some frames left. After the last one the owner's settings are back."""
    fixed = [(None, left, gap, 60) for left in (1, 2) for gap in (100, 130, 150, 160, 165, 166, 167, 168, 170, 175, 180, 183, 184, 190, 200, 230, 260, 300, 400, 700)]
    for seed, left, gap, half in fixed + [(i, None, None, None) for i in range(30)]:
        rng = random.Random(seed)
        if seed is not None: left = rng.choice((1, 2, 3, 3 if "counted" in known else 7))
        cam = new(content=rolls(8 - left), seed=seed)
        cam.start()
        cam.case("seed", seed, left, "frames left,", gap, "ms between the presses")
        assert cam.roll() >> 16 & 255 == 8 - left, hex(cam.roll())
        at = 0
        for _ in range(left + 2):
            cam.press(at, half or rng.choice((0, 5, 30, 60, 100)), 20, 5)
            at += gap or rng.randint(130, 400 if left == 7 else 1200)
        cam.run(at)
        cam.rest()
        cam.verdict(2)
        for _ in range(left - len(cam.task.photos)): cam.press(); cam.rest()        # some presses came too early
        cam.run(3000)
        assert not cam.roll() and cam.row(HDR) == 3 and COMPLETE in [s for _, s in cam.said], cam.said
        cam.press()
        cam.rest().verdict(2)
    for at in (35, 40, 100, 170, 185, 186, 187, 190, 200, 260, 286, 290, 400):
        cam = new(content=rolls(7)).start()
        cam.case("the last frame, and", at, "ms later a half press that stays, then all the way")
        cam.press(0, 5, 20, 5); cam.at(at, lambda cam=cam: cam.post(S1))
        cam.run(at); cam.focus()
        cam.full(); cam.at(60, cam.let_go); cam.at(80, lambda cam=cam: cam.post(S1 | UP))
        assert cam.rest().verdict(2) + len(cam.task.photos) == 2 and not cam.roll()       # nothing can be sent as long as a half press lasts
    for fail in ("refused", "not written"):
        for gap in (100, 150, 400, 1500):
            cam = new(content=rolls(6)).start()
            cam.case("two frames left. The first photo is", fail, "and uses none of them. The next presses come after", gap, "ms each")
            cam.task.fail, photos = fail, cam.task.photos
            for i in range(3): cam.press(i * gap, 30, 20, 5)
            cam.run(3 * gap); cam.rest()
            while cam.roll():
                n = len(photos)
                cam.press(); cam.rest()
                assert len(photos) == n + 1, cam.said
            assert len(photos) == 2 + (fail == "not written"), photos


def color(new):
    """A roll has COLOR 0, which is 4 here."""
    cam = new().start().case("COLOR of a roll")
    cam.menu(FILM=8, FORMAT=6, ROLL=1)
    assert cam.rest().task.copy[COLOR] == 4, f"COLOR {cam.task.copy[COLOR]}"


def raw(new):
    """The owner records RAW too. A roll takes JPEG only, and has to go on after its first frame."""
    for kept in (1, 2):
        cam = new(own={**OWN, RAW: kept}, raw=1).start()
        cam.case("RAW RECORDING", kept, "and a roll")
        cam.menu(FILM=8, FORMAT=6, ROLL=1)
        cam.rest()
        for _ in range(8): cam.press(); cam.run(1500)
        cam.rest()
        assert len(cam.task.photos) == 8 and not cam.roll()


def at_ease(cam, dark=0):
    """Rest after touches. While that fault is there an eaten one leaves a half press, see stuck()."""
    if "stuck" in known and cam.call(0x01158E40, S1): cam.tap(S1); cam.run(100)
    return cam.rest(dark)


def touch(new):
    """A touch of the LCD takes a photo. Stock puts its two presses on a list of its own, which goes past our first hook."""
    own = {**OWN, PANEL: 0, SHOWS_LAST: 0}

    def another(cam):
        cam.case(cam.name, "+").touch()
        cam.run(2000)
        assert not at_ease(cam).verdict(0), "the next touch takes no photo"
    cam = new(own=own, touching=1).start(HDR=0, SCREENS=5)
    for _ in range(2): cam.tap(FRONT); cam.run(300)
    for at in STEPS:
        cam.case("a touch", at, "ms after the dial")
        cam.at(400, lambda: cam.post(SMALLER if cam.ask("gfx_r64_zoom100") > 100 else LARGER)); cam.touch(400 + at)
        cam.run(2000)
        at_ease(cam).verdict(1)
        another(cam)
    cam.case("a touch with the displays off")
    cam.tap(F2); cam.rest(dark=1).verdict(1)
    cam.touch(); cam.rest(dark=1)
    assert not cam.task.photos and not cam.call(0x01158E40, S1), "a photo by a touch of the dark display"
    cam.tap(F2); cam.rest()
    for at in (0, 1, 2, 5, 15, 16, 17, 18, 20, 31, 32, 33, 50, 100, 200):
        cam = new(own=own, touching=1).start()
        cam.case("a touch", at, "ms after the menu closes with LOAD")
        cam.menu(FILM=8, FORMAT=6, ROLL=1); cam.touch(at)
        cam.run(2000)
        at_ease(cam).verdict(1)
        assert cam.roll() >> 24 == 8 and cam.roll() >> 16 & 255 == len(cam.task.photos), hex(cam.roll())
        another(cam)
    for gap in (100, 165, 187, 188, 189, 200, 203, 204, 250, 400):
        cam = new(content=rolls(7), own=own, touching=1).start()
        cam.case("the last frame by a touch, the next touch", gap, "ms later")
        cam.touch(); cam.touch(gap)
        cam.run(2000)
        at_ease(cam).verdict(2)
        assert not cam.roll()
        another(cam)


def refuse(new):
    """The capture task refuses our settings, or gives up after it took them. They go out again, one poll later, until it has them."""
    turn = lambda cam: cam.post(SMALLER if cam.ask("gfx_r64_zoom100") > 100 else LARGER)                # noqa: E731
    load = lambda cam: cam.menu(FILM=8, FORMAT=6, ROLL=1)                                               # noqa: E731
    for no, lost in ((1, 0), (2, 0), (7, 0), (0, 1), (0, 2), (2, 1)):
        for do, content, begin in ((turn, (), dict(HDR=0, SCREENS=5)), (load, (), {}), (Loop.press, rolls(7), {})):
            for at in (0, 1, 5, 16, 50, 101, 120, 210, 400):
                cam = new(own={**OWN, REVIEW: REVIEW_OFF}, content=content).start(**begin)
                if do is turn: [(cam.tap(FRONT), cam.run(300)) for _ in range(2)]
                cam.case(no, "times refused,", lost, "times given up. A press", at, "ms after", {turn: "the dial", load: "LOAD"}.get(do, "the last frame"))
                do(cam)
                if do is Loop.press: at += 330                      # that one is saved by then
                cam.task.refuse, cam.task.lose = no, lost
                cam.press(at, 5)
                cam.run(1000 + at)
                for _ in range(lost): cam.post(READY_AGAIN); cam.run(700)       # any event: an answer that never comes is noticed at the next one
                cam.rest().verdict(1 + no + lost)
                cam.press()
                cam.rest()
        cam = new().start(HDR=0)
        for _ in range(2): cam.tap(FRONT); cam.run(300)
        for at in (0, 50, 100, 101, 105, 116, 120, 210, 300, 400):
            cam.case(no, "times refused,", lost, "times given up. A half press that stays,", at, "ms after the dial")
            cam.task.refuse, cam.task.lose = no, lost
            turn(cam); cam.at(at, lambda cam=cam: cam.post(S1))
            cam.run(at + 1000)
            for _ in range(lost): cam.post(READY_AGAIN); cam.run(700)
            cam.focus()
            cam.post(S1 | UP); cam.run(700)                     # what had to wait for the finger goes out now
            for _ in range(lost): cam.post(READY_AGAIN); cam.run(700)
            cam.rest().verdict(1 + no + lost)
            cam.press()
            cam.rest().verdict(1 + no + lost)


def kept(new):
    """Stock gives a full press again that came while it was busy, up to three times. It is one press, and may be refused only as a whole."""
    cam = new(content=rolls(5)).start()
    cam.case("three frames left, the second press between the end of the exposure and the moment when the next photo may come")
    cam.press(0, 5, 3, 1); cam.press(20, 13, 40)
    assert not cam.rest().verdict(0) and len(cam.task.photos) == 2
    for left, times, photos in ((2, 3, 2), (7, 5, 5)):
        for gap in (60, 100, 150, 170, 180, 185, 190, 200, 260, 400):
            cam = new(content=rolls(8 - left)).start()
            cam.case(left, "frames left,", times, "presses every", gap, "ms with the finger half way in between")
            cam.press(0, 30, 20, 300, times, gap)
            cam.run(times * gap)
            assert cam.rest().verdict(1) == times - photos and len(cam.task.photos) == photos
    for before in (150, 60, 10, 1, 0):
        for full in (30, 400):
            cam = new(content=rolls(3), own={**OWN, PANEL: 2, SHOWS_LAST: 0, REVIEW: REVIEW_OFF})
            cam.task.slow, cam.files.drives = 200, ""
            cam.case("kept for settings of stock's, and refused, since", before, "ms later the roll in the camera is found. The press is", full, "ms long")
            cam.post(READY_AGAIN); cam.at(500, lambda cam=cam: setattr(cam.files, "drives", "A"))
            cam.at(560 - before, lambda cam=cam: cam.post(EYE)); cam.press(563 - before, 5, full)
            cam.run(3000)
            assert cam.rest().verdict(3) + len(cam.task.photos) == 1
            cam.case(cam.name, "+").press()
            assert not cam.rest().verdict(1)


def counted(new):
    """A press that stock takes no photo for, during an exposure, is no photo on its way."""
    cam = new(content=rolls(6)).start()
    cam.case("two frames left, three presses, the second one during the exposure")
    cam.press(0, 5, 3, 1); cam.press(12, 3, 5, 2); cam.press(80)
    cam.rest()
    assert len(cam.task.photos) == 2, f"{len(cam.task.photos)} photos, {cam.said}"


def give_up(new):
    """The capture task never takes our settings. After ten seconds the camera takes photos all the same."""
    cam = new(own={**OWN, REVIEW: REVIEW_OFF}).start(HDR=0)
    for _ in range(2): cam.tap(FRONT); cam.run(300)
    cam.case("refused without an end")
    cam.task.refuse, cam.old = 10 ** 6, 1
    cam.post(LARGER)
    for at in (300, 5000, 11500): cam.press(at)
    cam.run(12500)
    assert [t for t, _ in cam.task.photos] == [cam.presses[2][0]], f"presses {cam.presses}, photos {cam.task.photos}, {cam.said}"
    cam.task.refuse = cam.old = 0
    cam.rest()


def line(new):
    """Nothing is sent while the finger is half way, however long that lasts. So the line must say what helps, and that must be true."""
    cam = new(own={**OWN, REVIEW: REVIEW_OFF}).start(HDR=0)
    for _ in range(2): cam.tap(FRONT); cam.run(300)
    cam.case("the dial is turned while the finger is half way, then two full presses")
    cam.at(400, lambda: cam.post(LARGER)); cam.press(0, 800, times=2, gap=2500)
    cam.run(3360)                                           # the finger goes at 3370
    assert not cam.sends and not cam.task.photos and {said for _, said in cam.said} >= {AGAIN}, f"sent {cam.sends}, photos {cam.task.photos}, {cam.said}"
    assert cam.rest().verdict(1) == 2
    cam.case(cam.name, "+").press()
    assert not cam.rest().verdict(0)


def clarity(new):
    """The owner has a CLARITY, and HDR JPEG or the crop puts 0 over it. Stock sees that after each answer and wants to work the settings out and send them
    again (0xA0C2). Compare identical key assignments. Native Q acts on down,
    while displays-off waits for release or the hold threshold. With native Q
    the reference is stock. With displays-off the reference is this build with
    CLARITY already at zero. Neither may have additional sends or delayed shots.
    """
    keys = (BACK, SMALLER, LARGER, 0x11, 0x24, 0x2B, 0x2026, 0x2028, 0x2039, 0x37, 0x38, EYE, EYE | UP)
    for native_q, seed in itertools.product((1, 0), range(16)):
        sent = []
        reference = {"card": None, "own": 0} if native_q else {"own": 0}
        for k in (reference, {"own": 3}):
            own = {**OWN, CLARITY: k["own"], PANEL: seed % 5, REVIEW: (0x9D, REVIEW_OFF)[seed // 5 % 2], SHOWS_LAST: 0}
            cam = new(**{**k, "own": own}, seed=seed, even=1).start()
            if cam.card:
                cam.row(ROWS["Q_BUTTON"], native_q)
            cam.case("seed", seed, "native Q" if native_q else "blank on tap", "CLARITY", k["own"])
            rng, at = random.Random(seed), 0
            for _ in range(12):
                key, ms = rng.choice((S1, S2, S2, S2) + keys), rng.randint(20, 300)
                if key == S2: cam.press(at, rng.choice((0, 5, 60, 200)), ms)
                elif key in (EYE, EYE | UP): cam.at(at, lambda key=key: cam.post(key))
                else: cam.tap(key, at, ms)
                at += ms + rng.choice((250, 1300))
            for _ in range(3): cam.tap(BACK, at); at += 600         # out of what was opened
            cam.run(at)
            cam.rest()
            sent.append([line[:3] for line in cam.log if line[1] == "send"]
                        + [(i, "in use", v) for i, v in enumerate(cam.task.copy)]
                        + [(t, "photo") for t, _ in cam.task.photos])
        assert sent[0] == sent[1], next(pair for pair in itertools.zip_longest(*sent) if pair[0] != pair[1])
    print("PASS 16 seeds each with native Q and displays-off Q, exact sends, active settings and photo times")
    cam = new(own={**OWN, SHOWS_LAST: 0})
    cam.g.u32(0x0215B650, 0xE92D4830)
    cam.case("the event alone")                             # without our hook in the menu, which also ends that: the row is greyed
    cam.start()
    cam.press()
    cam.rest().verdict(0)
    assert not cam.sends, cam.sends
    cam = new(own={**OWN, SHOWS_LAST: 0}).start()
    for hdr in (0, 3, 0, 3, 0):
        cam.case("JPEG QUALITY goes to", hdr)
        cam.menu(HDR=hdr)
        cam.rest().verdict(1)
        cam.press()
        cam.rest().verdict(1)
        assert cam.task.copy[CLARITY] == (0 if hdr else OWN[CLARITY]) and len(cam.sends) <= 5, cam.sends
    for stored in (2, 0, 3):
        cam.case("the stored CLARITY is", stored)
        cam.own[CLARITY], cam.param[0x3E7], cam.old = stored, stored + 6, 1
        cam.press()                                             # stock finds it at the next answer, by itself
        cam.rest().verdict(0)
        assert len(cam.sends) <= 2, cam.sends
        cam.old = 0
        cam.press()
        cam.rest().verdict(0)


def start(new):
    """Switched on with a roll in the camera. Nothing may go out before the capture task listens: stock's loop would wait for ever."""
    begins = (0, 100), (0, 900), (500, 100), (900, 900), (1500, 400), (0, 4000)
    fixed = [(None, *begin, at) for begin in begins for at in (0, 1, 5, 20, 100, 101, 116, 400, 1500)]
    for seed, there, ready, at in fixed + [(i, None, None, None) for i in range(20)]:
        rng = random.Random(seed)
        if seed is not None: there, ready, at = rng.randint(0, 2000), rng.randint(0, 3000), rng.randint(0, 1500)
        cam = new(content=rolls(3), seed=seed)
        cam.g.u8(READY, 0); cam.g.u8(STARTING, 1)
        cam.task.on, cam.files.drives = 0, ""

        def listens(cam=cam): cam.g.u8(READY, 1); cam.g.u8(STARTING, 0); cam.task.on = 1; cam.post(READY_AGAIN)
        cam.case("seed", seed, "card after", there, "ms, ready after", ready, "a press", at, "ms later")
        cam.at(there, lambda cam=cam: setattr(cam.files, "drives", "A")); cam.at(ready, listens)
        cam.press(ready + at, 5)
        cam.run(max(there, ready) + at)
        cam.rest().verdict(1)
        begun = cam.roll() >> 16 & 255
        cam.press()
        cam.rest()
        assert cam.roll() >> 24 == 8 and begun in (3, 4) and cam.roll() >> 16 & 255 == begun + 1, hex(cam.roll())


def kick(new):
    """It starts in Playback with a roll in it. We leave that with a half press, which has to end by itself."""
    cam = new(content=rolls(3))
    cam.g.u8(MODE, 4)
    cam.case("switched on in Playback")
    cam.post(READY_AGAIN); cam.run(1000)
    assert [line for line in cam.log if line[1] == "stock gets" and line[2] == hex(S1)], "no half press"
    cam.g.u8(MODE, 3); cam.post(READY_AGAIN)
    cam.rest()
    cam.press()
    assert not cam.rest().verdict(1)


def mix(new):
    """All of it in any order."""
    for seed in range(30):
        rng, view = random.Random(seed), seed % 5
        own = {**OWN, PANEL: view, SHOWS_LAST: 0, REVIEW: rng.choice((0x9D, REVIEW_OFF))}
        cam = new(seed=seed, own=own, touching=view == 0).start(HDR=rng.choice((0, 3)), SCREENS=5)
        for _ in range(rng.randint(0, 2)): cam.tap(FRONT); cam.run(300)
        for i in range(6):
            cam.case("seed", seed, "round", i)
            at = busy = 0                                           # when the next press may begin: stock drops one that comes within ms of the release before
            if rng.random() < .3: cam.menu(HDR=rng.choice((0, 3)), WIDE=rng.randint(0, 1), FILM=rng.choice((7, 8)), FORMAT=1, ROLL=rng.randint(0, 1))
            for _ in range(rng.randint(2, 7)):
                what, ms = rng.choice(("press", "press", "half", "touch", SMALLER, LARGER, F2, F2, FRONT, EYE, EYE | UP)), rng.randint(20, 300)
                if what in ("press", "half", "touch"): at = max(at, busy)
                if what == "press":
                    half, times, gap = rng.choice((0, 5, 60, 200)), 1 if "kept" in known else rng.choice((1, 1, 2, 3)), ms + rng.randint(40, 400)
                    cam.press(at, half, ms, 20, times, gap); busy = at + half + (times - 1) * gap + ms + 100
                elif what == "half": cam.tap(S1, at, ms); busy = at + ms + 80
                elif what == "touch": cam.touch(at, ms); busy = at + ms + 80
                elif what in (EYE, EYE | UP): cam.at(at, lambda what=what: cam.post(what))
                else: cam.tap(what, at, ms)
                at += rng.choice((0, 3, 40, 300, 1300))
            cam.run(max(at, busy) + 3000)
            dark = cam.ask("gfx_r64_dark")
            at_ease(cam, dark).verdict(16)
            if dark: cam.tap(BACK); cam.rest()                      # lit again. With VIEW MODE 3 and nobody at the finder stock's own display is dark too


def stuck(new):
    """A touch whose photo is refused by us must not leave a half press behind: nobody would ever end it."""
    cam = new(own={**OWN, PANEL: 0, SHOWS_LAST: 0}, touching=1).start(FILM=8, FORMAT=6, ROLL=1)
    cam.case("a touch in a roll with DRIVE not at SINGLE")
    drive = cam.g.r8(INPUT + 4)
    cam.g.u8(INPUT + 4, 1); cam.touch()
    cam.run(2000)
    cam.g.u8(INPUT + 4, drive)
    assert cam.rest().verdict(0) == 1
    cam.touch()
    cam.rest()
    assert len(cam.task.photos) == 1


PARTS = {f.__name__: f for f in (crop, dark, rows, roll, end, touch, refuse, clarity, start, mix, raw, color, stuck, kick, kept, counted, give_up, line)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("card", type=Path)
    ap.add_argument("--stock-ram", type=Path, required=True)
    ap.add_argument("--lib", required=True)
    ap.add_argument("--slot", default="ab")
    ap.add_argument("--part", default=",".join(PARTS))
    ap.add_argument("--known", default="", help="faults that this older build still has: " + ",".join(KNOWN))
    a = ap.parse_args()
    ram = a.stock_ram.read_bytes()
    known.update(a.known.split(",") if a.known else ())
    assert known <= {*KNOWN}, known
    with tempfile.TemporaryDirectory() as work:
        lib = library(a.lib, work)
        for slot in a.slot:
            for part in a.part.split(","):
                since, Loop.cases, fault = time.time(), 0, None
                try: PARTS[part](lambda card=a.card, **k: Loop(lib, ram, card, slot, **k))              # noqa: B023
                except Exception as e:
                    fault = str(e)
                    if part not in known or not isinstance(e, AssertionError) or KNOWN[part][0] not in fault:
                        Loop.last.show()
                        print(f"slot {slot}, {part}, in the case: {Loop.last.name}", flush=True)
                        raise
                assert part not in known or fault, f"{part}: this build does not have that fault"
                print(f"slot {slot}, {part}: {Loop.cases} cases, {time.time() - since:.0f} s", f"KNOWN FAULT, {KNOWN[part][1]}: {fault}" if fault else "", flush=True)
    print("PASS" + ", but for the known faults" * bool(known))


if __name__ == "__main__":
    main()

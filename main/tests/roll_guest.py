"""The packaged UI code of R6.4 with a stand-in for stock around it: settings, dial, queue, timers, card and capture task.

Stock's own calls that only a running camera can answer are replaced by Python here. All of ours runs as packaged, and so do
stock's functions that send settings (0x020BD550), note the message without an answer (0x0211F7C8, 0x021202C4) and the keys that
are down (0x02120334). tests/replay_loop.py runs stock's main loop itself.
SPDX-License-Identifier: GPL-2.0-only
"""
import gc
import struct
import weakref
from pathlib import Path

from tests.card_files import STUB, TICK, Card
from tests.isp_guest import STOP, Guest

EV, INPUT, MODE, NEXT, MENU, SCREEN, KEYS = 0x01CB6B70, 0x01C97EB8, 0x01CBFC98, 0x01CBFC9B, 0x01B08A24, 0x01CC6424, 0x01CBF518
EXPOSING, SAVING, DRIVER = 0x01CC27BC, 0x01CBF4D8, 0x1000
READY, STARTING, WAITS, AGAIN, SENDING = 0x01CC004A, 0x01CC1408, 0x01CBADB4, 0x01CBEFC0, 0x1000
ACCEPTED, REFUSED, DONE = 0x8053, 0x8054, 0x8029
QUEUE, LIST, HELD, KEPT = 0, 0, 1, 2                        # where stock's main loop has an event from, as it notes it in AGAIN
SETTLE = 60                                                 # ticks after which everything that waits has gone out
S1, S2, OK, BACK, PLAY, UP = 7, 8, 1, 9, 0x0A, 0x800
HDR, FILM, FORMAT, DATE, ROLL, WIDE, DIAL = 2, 25, 26, 28, 29, 30, 33
STATE = "g_pro_menu_state"
WOPEN = STUB + 0x100
DRIVE, SIZE, QUALITY, SHAPE, RAW, MULTI, PANEL, DARK, CLARITY = 0x04, 0x6B, 0x6D, 0x70, 0x71, 0x80, 0xB2, 0xC9, 0x5AB
REVIEW, REVIEW_OFF, NAG = 0x9E, 0x87, 0xA0C2                # IMAGE DISPLAY; stock found another CLARITY in use than the stored one
OWN = {0x00: 0x21, DRIVE: 0, SIZE: 1, QUALITY: 1, SHAPE: 0, RAW: 2, 0x76: 5, 0x79: 3, MULTI: 0, PANEL: 1, DARK: 0, 0xCE: 1, 0x51C: 6, 0x51D: 10,
       REVIEW: 0x9D, REVIEW + 1: 0, 0x522: 2, 0x523: 1, 0x52C: 0, 0x578: 1, 0x579: 2, 0x57D: 1, 0x58D: 0, 0x5A1: 1, CLARITY: 3}


class PowerOff(Exception):
    pass


class Files(Card):
    """Writing too, and a card that keeps what is on it when the power goes."""
    def __init__(self, g, content):
        self.cleaned, self.steps, self.off_at, self.free_at = set(), 0, None, None
        super().__init__(g)
        self.update(content)
        g.u32(DRIVER + 0x64, WOPEN)
        self._on(WOPEN, self._create)
        self._on(0x012B3258, self._write)

    def _cache(self, op):
        self.cleaned.add(self.g.reg(66 + (op >> 12 & 15)) & ~63)
        super()._cache(op)

    def _receive(self, *a):
        if self.free_at is not None and self.now() >= self.free_at:     # stock has taken and saved its photo
            self.free, self.free_at = True, None
        return super()._receive(*a)

    def _start(self, name, *a, **k):
        assert self.free, name + " while stock takes or saves a photo"
        self.steps += 1
        if self.off_at == self.steps:
            raise PowerOff(name)
        super()._start(name, *a, **k)

    def _create(self, cb, path, how, _):
        path = self.g.get(path, 64).split(b"\0")[0].decode()
        assert how == 3 and path in ("A:\\ROLLA.R64", "A:\\ROLLB.R64") and self.open is None
        self.number += 1
        self.wrote = path
        if self.fail == "create":
            self._start("create", cb, 5)
            return self.number
        self[path] = b""                                    # stock empties the file first
        self.open, self.at = path, 0
        self.cleaned.clear()
        self._start("create", cb, 0, self.number)
        return self.number

    def _write(self, cb, fh, n, buf):
        self._mine(fh)
        assert n == 512 and buf % 64 == 0
        data = self.g.get(buf, n)
        self._start("write", cb, 0, n)
        if self.fail != "write":
            self[self.open] = data
        return 0


class Cam:
    def __init__(self, lib, ram, card, slot="a", content=(), own=None):
        # Each camera owns a large native emulator. Python callbacks retain
        # cycles. Collect discarded cameras between cases, never a live one.
        gc.collect()
        self.g = g = Guest(lib, ram, bytes(0x72000), Path(card), slot)
        self.release_guest = weakref.finalize(g, lib.uc_close, g.uc)
        self.files = f = Files(g, dict(content))
        f.drives = "A"
        f.map()
        self.queue, self.timers, self.own, self.last = [], {}, dict(own or OWN), {}
        self.param, self.dial, self.calls, self.refreshed, self.locked = {0x3E7: self.own[CLARITY] + 6}, [1, 1, 0], [], 0, 0
        # The capture task: the settings it works with, how often it got and refused some, how long it takes, its answers on the way.
        self.task, self.sends, self.refused, self.takes, self.refuse, self.sent, self.answers = b"", 0, 0, 12, 0, {}, []
        self.held, self.kept, self.half, self.lost, self.taken, self.stock, self.nags = [], None, 0, 0, [], 0, 0
        for a, fn in ((0x011926C4, self._settings), (0x012CB064, self._post), (0x01296C04, self._timer), (0x01296E74, lambda *_: 0),
                      (0x01021470, self._param), (0x01021450, self._store), (0x01025668, lambda i, *_: i), (0x0102572C, lambda i, *_: self.dial[i - 0x322]),
                      (0x011801A0, lambda *_: self._stored(QUALITY)), (0x01180130, lambda *_: self._stored(RAW)),
                      (0x021F66A8, self._setparam), (0x020ADE58, lambda *_: self.locked), (0x020AC5F8, lambda *_: 0), (g.sym["gfx_pro_msg_refresh"], self._refresh)):
            f._on(a, fn)
        for a, v in ((MODE, 3), (NEXT, 0), (MENU, 0), (READY, 1), (STARTING, 0), (WAITS, 0)):
            g.u8(a, v)
        g.u32(SAVING, 0)
        for at, kind, n in ((0x01CBF0B8, 1, 0x26), (0x01CBF150, 2, 0x24), (0x01CBF1E0, 4, 0x32), (0x01CBF2A8, 8, 0x11), (0x01CBF2EC, 9, 9), (0x01CBF310, 10, 0x18)):
            g.put(at, struct.pack(f"<{n}I", *(kind << 24 | k << 16 for k in range(n))))     # stock's numbers for its messages
        self.renew()

    # -- stock --
    def _settings(self, *_):
        # Re-evaluation by the native stills menu, checked independently
        # with the unmocked setter, list and settings pass in v323_meter.
        # A cancelled Q list must not bring a stale crop override back.
        choice = self.param.get(0x400, 0)
        if choice in range(4):
            self.g.u8(INPUT + 0x5C, 0 if self.param.get(0x3FA) else (0, 3, 1, 2)[choice])
        for at, v in self.own.items():
            if self.last.get(at) != v:                      # stock writes a setting only when it has changed
                self.g.u8(INPUT + at, v)
                self.last[at] = v
        return 0

    def _stored(self, at):                                  # stock's two setters that copy what the owner stored
        self.last[at] = self.own[at]
        self.g.u8(INPUT + at, self.own[at])
        return 0

    def _setparam(self, p, *_):                             # the message to the capture task. The call of it, 0x020BD550, runs as it is
        g = self.g
        at, handle = struct.unpack("<II", g.get(p, 8))
        assert at == INPUT and handle >> 16 == 0x20C, (hex(at), hex(handle))
        assert g.r8(READY) and not g.r8(STARTING), "nobody listens: stock's UI would wait for ever"
        assert not self.sent, "sent before the answer to the last one"
        if not self.stock: assert self.files.free and g.r8(MODE) == 3 and not g.r8(MENU), "not a moment to send"
        self.sends += 1
        if self.half or self.refuse:                        # a half press or a photo is going on: refused, and forgotten
            self.refuse, self.refused = max(self.refuse - 1, 0), self.refused + 1
            self.answers.append((self.now() + 1, REFUSED, handle))
        else:
            self.answers += [(self.now() + 2, ACCEPTED, handle), (self.now() + self.takes, DONE, handle)]
        self.sent[handle] = g.get(INPUT, 0x5D8)
        return 0

    def _post(self, m, *_):
        w = struct.unpack("<14I", self.g.get(m, 56))
        assert not any(w[3:])
        self.queue.append((w[0], w[2] & 0xFFFF, w[1]))
        return 0

    def _timer(self, ms, again, cb, at):
        assert not again and at not in self.timers and ms
        self.timers[at] = (self.now() + max(1, ms // 10), cb)
        self.g.u32(at, 9)
        return 0

    def _param(self, i, area, *_): return self.param.get(i, 0)

    def _store(self, i, v, *_):
        self.param[i] = v
        return 0

    def _refresh(self, *_):
        self.refreshed += 1
        return 0

    # -- the owner --
    def now(self): return self.g.w32(TICK)
    def renew(self):
        """Stock after a change of its own: work out the settings, send them, wait for the capture task."""
        self._send()
        self.pump()

    def _send(self):
        self.stock = 1
        self.g.run(0x01195BA0, STOP, (0,)); self.g.run(0x020BD550, STOP); self.files.check()
        self.stock = 0

    def should(self):
        """The settings in use without a roll: the owner's, but CLARITY is 0 with an HDR JPEG or a crop."""
        plain = self.row(HDR) == 3 or self.g.call(self.g.sym["gfx_r64_zoom100"])
        return {**self.own, CLARITY: 0 if plain and 0x20 < self.own[0] < 0x25 else self.own[CLARITY]}

    def told(self):
        """The capture task must have the settings in use. It takes photos with its own copy of them."""
        used = self.used()
        assert {at: self.task[at] for at in used} == used, {hex(at): (self.task[at], v) for at, v in used.items() if self.task[at] != v}

    def raw(self, i, mod=0, sub=0, way=QUEUE, first=1):
        """One turn of stock's main loop 0x01F74FEC. first: the event comes through the message queue, where our first hook is. A touch that
        takes a photo and what stock had to put off do not. While stock waits for a first answer, everything else is put off."""
        g = self.g
        g.u32(TICK, self.now() + 1)
        g.put(EV, struct.pack("<IIHH", i, sub, mod, 0) + bytes(52))
        g.u8(AGAIN, way)
        if first:
            g.run(g.sym["gfx_pro_shoot_ui_event"], STOP)
            self.files.check()
            # V3.22 can release a buffered Q click on a private wake.
            # The dispatcher receives the translated status and qualifier.
            if g.w32(EV) == 0x2B:
                mod, sub = g.w32(EV + 8) & 0xffff, g.w32(EV + 4)
            if g.r8(WAITS):
                if g.w32(EV) not in (ACCEPTED, REFUSED):
                    if g.w32(EV): self.held.append((g.w32(EV), mod, sub))
                    return g.w32(EV)
                g.u8(WAITS, 0)
        g.run(0x01F75108, 0x01F75110)                       # our second hook, stock's marks of the keys, and of the messages
        self.files.check()
        return self._stock(g.w32(EV), mod & 0xC00, mod, sub)

    def _stock(self, i, kind, mod, sub):
        """What stock's state charts do with it: only what matters here."""
        busy = self.g.w32(SAVING) & SENDING
        if i == S1: self.half, self.lost = not kind and not busy, self.lost + (not kind and bool(busy))       # lost: 0x020C3870
        elif i == S2 and not kind:
            if busy: self.kept = (S2, mod, sub)             # until the answer, 0x02125F50
            else: self.taken.append(self.task)
        elif sub in self.sent and i in (DONE, REFUSED):
            now = self.sent.pop(sub)
            if i == DONE:
                self.task = now
                if self.g.r8(INPUT + CLARITY) != self.own[CLARITY]: self.queue.append((NAG, 0, 0x110))        # 0x02131E80
                if self.kept:                               # with a half press of its own in front
                    e, self.kept, self.half = self.kept, None, 1
                    self.raw(*e, KEPT, 0)
        elif i == NAG:                                      # 0x02162D54: as after a change of CLARITY. Without an end if it stays another one
            self.nags += 1
            self._send()
        return i

    def start(self, wait=200):
        """The first events after the camera is switched on."""
        return self.pump() + [(3, 0, self.raw(3))] + self.pump(wait)

    def pump(self, wait=0):
        """Everything that is on its way, and what comes in the next `wait` ticks."""
        end, seen = self.now() + wait, []
        for _ in range(4000):
            if self.files.wakes and not self.files.pending:
                self.files.load()
                continue
            if self.held and not self.g.r8(WAITS):
                e = self.held.pop(0)
                seen.append((e[0], e[1], self.raw(*e, HELD, 0)))
                continue
            if self.queue:
                e = self.queue.pop(0)
                seen.append((e[0], e[1], self.raw(*e)))
                continue
            at = min(self.timers, key=lambda t: self.timers[t][0]) if self.timers else None
            if self.answers and (at is None or self.answers[0][0] <= self.timers[at][0]):   # always waited for
                when, i, sub = self.answers.pop(0)
                self.g.u32(TICK, max(when, self.now()))
                self.raw(i, 0, sub)
            elif at is not None and (self.answers or self.timers[at][0] <= end):
                when, cb = self.timers.pop(at)
                self.g.u32(TICK, max(when, self.now()))
                self.g.call(cb, 9)
            else:
                break
        else:
            raise AssertionError("never quiet")
        self.g.u32(TICK, max(end, self.now()))
        return seen

    def key(self, i, mod=0, sub=0, wait=0):
        """What stock gets of this event."""
        out = self.raw(i, mod, sub)
        self.pump(wait)
        return out

    def touch(self):
        """A touch that takes a photo: stock puts both presses on a list of its own (0x020D9A2C), and later both releases."""
        n = len(self.taken)
        for i, mod in ((S1, 0), (S2, 0), (S2, UP), (S1, UP)):
            self.raw(i, mod, 0, LIST, 0)
            self.pump()
        return len(self.taken) - n

    def row(self, i, v=None):
        at = self.g.sym[STATE] + 20 + i
        if v is None:
            return self.g.r8(at)
        self.g.u8(at, v)

    def select(self, i, v):
        # A bare row write is deliberately not a roll command. Use the
        # existing menu commit path when simulating an accepted choice.
        if i == ROLL:
            assert self.g.call(self.g.sym["gfx_pro_hook_menu_commit"], 0x7D5+i, v)
        else:
            self.row(i, v)

    def menu(self, **rows):
        """Choices in the menu, which is closed after them."""
        g = self.g
        g.u8(MENU, 1); g.u8(MODE, 5)
        for name, v in rows.items():
            self.select(globals()[name], v)
            self.key(3)
        g.u8(MENU, 0); g.u8(MODE, 3)
        g.call(g.sym["gfx_r64_menu_closing"])
        self.renew()
        self.pump(SETTLE)
        self.told()

    def free(self, yes, ticks=120):
        """Stock takes and saves a photo, or has done so. Its answer to the UI ends that."""
        self.files.free, self.files.free_at = bool(yes), None if yes else self.now() + ticks
        self.g.u32(SAVING, self.g.w32(SAVING) & ~0x2008 | (0 if yes else 0x2008))
        if yes: self.queue.append((DONE, 0, 0x020D0001))
    def used(self): return {at: self.g.r8(INPUT + at) for at in self.own}

    def text(self, name, *a):
        at = 0x8020000
        self.g.put(at, bytes(32))
        r = self.g.call(self.g.sym[name], at, *a)
        return self.g.get(at, 32).split(b"\0")[0].decode() if r else ""

    def box(self): return self.text("gfx_r64_note", self.now())
    def state(self): return self.text("gfx_r64_state")
    def roll(self): return self.g.w32(self.g.sym["g_r64_roll"])

    def photo(self, job=0x8100000, part=0, ok=1, saves=1, printed=1, cut=1):
        """A press of the shutter all the way down. 0: stock never got it. printed: the date got into the picture. cut: 21:9 was made."""
        g, n = self.g, len(self.taken)
        self.key(S1)
        self.key(S2)
        if len(self.taken) == n:
            assert self.key(S2, UP) == 0, "a release without its press"
            self.key(S1, UP)
            return 0
        assert len(self.taken) == n + 1
        self.told()
        self.free(0)
        g.put(job, bytes(0x1000))
        self.film = g.call(g.sym["gfx_r64_photo"], job)
        note = g.call(g.sym["gfx_r64_shot"], job)           # what the photo should get, then what it has got
        if note and printed: g.u8(note + 12, g.r8(note + 11))
        self.wide = note and g.r8(note + 14)
        g.u8(job + 0x8DA, self.used()[SHAPE])
        if self.wide and cut: g.u8(note + 14, 2)
        self.key(S2, UP); self.key(S1, UP)
        for _ in range(saves):
            self.saved(job, part, ok)
        self.free(1)
        self.pump()
        self.told()
        return 1

    def down(self, i): return self.g.call(0x01158E40, i) == 1       # stock's mark of a key

    def saved(self, job=0x8100000, part=0, ok=1):
        self.g.call(self.g.sym["gfx_r64_photo_saved"], job, part, ok)
        self.pump()

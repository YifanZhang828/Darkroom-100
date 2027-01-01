"""One photo of the camera around the packaged code: stock's own frame pool and window mapper run as ARM code.

Host memory stands behind each window only while its lease lives, as in arm_multiframe.c. Only OS calls are simulated.
SPDX-License-Identifier: GPL-2.0-only
"""
import ctypes as C
from contextlib import contextmanager
import os
import mmap
import struct
from pathlib import Path

import numpy as np

from tests.isp_guest import CODE_HOOK, STACK, STOP, Guest

PITCH, LINE, HEIGHT, ROWS, TOP, WIDTH = 23616, 11808, 8749, 8921, 71, 11664
PLANE, JOB, TAGS = ROWS * PITCH, 0x8100000, 0x8200000
SITE, YC, RELEASE, POOL, INPUT, TICK = 0x02304658, 0x0229C424, 0x0230471C, 0x0399FBD0, 0x01C97EB8, 0x0005C104
SAVING, LOCK, ROWS_USED, PARAMETERS = 0x01CBF4D8, 0x79, 0x039A6D3C, 0x4E08000
SIZES = ((11648, 8736), (11648, 7768), (11648, 6552), (8736, 8736), (11648, 4304), (10928, 8736), (10192, 8736))



@contextmanager
def frame_budget():
    """Share one full-frame replay at a time per checkout on POSIX.

    The 102 MP multiphase fixtures can each require several GiB of host
    memory. Cooperate using a read-only handle to this test module. There
    are no files to create or clean up. Larger machines can opt into
    concurrent gain and marks replays with GFX_PARALLEL_FULL_FRAMES=1.
    """
    if os.name != "posix" or os.environ.get("GFX_PARALLEL_FULL_FRAMES") == "1":
        yield
        return
    import fcntl
    with open(__file__, "rb") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        yield


class Camera(Guest):
    def __init__(self, lib, ram, card, slot="a", hooks=True):
        super().__init__(lib, ram, bytes(0x790000), Path(card) if card else None, slot, hooks)
        lib.uc_mem_map_ptr.argtypes = [C.c_void_p, C.c_uint64, C.c_size_t, C.c_uint32, C.c_void_p]
        lib.uc_mem_unmap.argtypes = [C.c_void_p, C.c_uint64, C.c_size_t]
        self.host, self.windows, self.seen, self.locks, self.waits, self.cleaned = {}, {}, [], 0, 0, 0
        for a in (0x12B6094, 0x12B64BC, 0x12B65AC, 0x12B6624, 0x119E224, 0x12E40F4, 0x12B7148, 0x12B712C, 0x12B720C, 0x23221C8,
                  0x12B92F0, 0x12B9054, 0x12B90D4, 0x5921C, 0x49220, 0x59234, 0x2312128, 0x59224):
            self.put(a, struct.pack("<2I", 0xE3A00000, 0xE12FFF1E))
        self.stolen, self.busy, self.late = None, 0, 0
        self.on(0x12B6834, self._take)
        self.on(0x12B6884, self._give)
        self._watch(0x012B931C, self._map)
        self._watch(0x02313520, self._unmap)
        self._watch(0x02312F18, self._open)
        self.on(0x02311548, self._stock_error)
        self.u32(TICK, 1000); self.u32(0x5B624, 0x120000)
        self.call(0x02293CF8, 0); self.call(0x022912A4, 0)
        self.shot, self.hdr, self.film = None, 3, 0
        self.on(self.sym["gfx_r64_film_now"], lambda *_: self.w32(self.sym["g_r64_roll"]) & 63 or self.film)
        self.cap, self.saving, self.none = 0, None, 0
        self.on(self.sym["gfx_pro_native_menus_get_jpeg_hdr"], lambda *_: self.hdr)
        self.on(self.sym["uhdr_stock_save"], lambda *a: self.saving(*a))        # the way back to stock's own

    # -- stock around us --
    def _watch(self, address, fn):
        cb, h = CODE_HOOK(lambda *_: fn()), C.c_size_t()
        self.keep.append(cb)
        self.ok(self.lib.uc_hook_add(self.uc, C.byref(h), 4, cb, None, address, address))

    def _stock_error(self, text, *_):
        raise AssertionError("stock error " + self.get(text, 48).split(b"\0")[0].decode("latin1"))

    def _take(self, lock, ms, *_):
        """The lock of stock's memory list. Ours never takes it twice, and never waits longer than it should."""
        lr = self.reg(10)
        if lock != LOCK or 0x2291000 <= lr < 0x2296000:
            return 0
        assert not self.locks and 0 < ms <= 1000
        if self.busy:
            self.busy -= 1; self.waits += ms
            self.u32(TICK, self.w32(TICK) + (ms + 9) // 10)
            return 0xFFFFFFCE
        if self.late:                                       # free after 30 ms
            self.late -= 1; self.u32(TICK, self.w32(TICK) + 3)
        self.locks = 1
        return 0

    def _give(self, lock, *_):
        if lock == LOCK and self.locks:
            self.locks = 0
            if self.stolen: self.stolen()
        return 0

    def memory(self, pa, size=14 << 24):
        """The bytes at a place that stock handed out."""
        if pa not in self.host:
            m = mmap.mmap(-1, size)
            self.host[pa] = (m, np.frombuffer(m, np.uint8))
        return self.host[pa][1]

    def _window(self, va, n, pa):
        assert n in (13 << 24, *(i << 24 for i in range(1,6))) and not pa & 0xFFFFFF, (hex(n), hex(pa))
        assert all(va + n <= a or a + s <= va for a, (s, _) in self.windows.items())
        self._show(va, n, pa)

    def _show(self, va, n, pa):
        self.ok(self.lib.uc_mem_map_ptr(self.uc, va, n, 3, self.memory(pa).ctypes.data))
        self.windows[va] = (n, pa)

    def _map(self):
        va, lo, hi = self.reg(66), self.reg(68), self.reg(69)
        self._window(va, self.w32(self.reg(12)), hi << 32 | lo)

    def _unmap(self):
        va = self.w32(self.reg(67))
        if va in self.windows and va >= 0x80000000:
            self.ok(self.lib.uc_mem_unmap(self.uc, va, self.windows.pop(va)[0]))

    def _open(self):
        """Low memory has no window: it is there all the time."""
        pa, size = self.reg(69) << 32 | self.reg(68), self.w32(self.reg(12)) + 4095 & ~4095
        if pa < 0x80000000 and pa not in self.windows: self._show(pa, size, pa)

    # -- the pool --
    def rows(self):
        data = np.frombuffer(self.get(POOL, 512 * 56), "<u4").reshape(512, 14)
        return data[data[:, 0] != 0]

    def take(self, tag, cls, kind, size, group):
        self.put(TAGS, struct.pack("<3I", tag, 0, 1))
        self.put(STACK, struct.pack("<3I", 1, group, 0))
        assert self.call(0x02293644, TAGS, cls, kind, size) == 1
        r = [r for r in self.rows() if r[0] == tag | cls << 16 | kind << 24]
        assert len(r) == 1
        return r[0]

    def unused(self, group):
        """16 MB blocks that stock could still give away in this group."""
        return self.call(0x0229347C, 0x2B, group, 0)

    def give(self, tag, cls, kind, size):
        self.put(TAGS, struct.pack("<3I", tag, 0, 1))
        self.call(0x0229263C, TAGS, cls, kind, size)

    def vanish(self, tag, cls, kind):
        """What give does, for a moment when other code runs: no hole is left in stock's list."""
        rows, key = [self.get(POOL + 56 * i, 56) for i in range(512)], struct.pack("<I", tag | cls << 16 | kind << 24)
        at = [i for i, r in enumerate(rows) if r[:4] == key]
        assert len(at) == 1, at
        del rows[at[0]]
        self.put(POOL, b"".join(rows) + bytes(56))
        self.u32(ROWS_USED, self.w32(ROWS_USED) - 1)

    # -- one photo --
    def expose(self, picture=None, tag=0x111, group=1, black=4096, uncorrected=False, **bytes_at):
        """Stock has read the sensor. `picture` is the whole plane, 8749 rows of 11808. In a series without RAW files stock corrects
        the plane only on its way into the JPEG. What lies there, 107 rows and 88 samples in, can belong to another photo."""
        assert self.shot is None
        r = self.take(tag, 0x1B, 1, PLANE, group)
        lo, hi = int(r[4]), int(r[5])
        self.put(STACK, struct.pack("<4I", PLANE, 1, TAGS + 16, TAGS + 20))
        assert self.call(0x02312F18, 12, 0, lo, hi) == 0
        va, self.handle = self.w32(TAGS + 16), self.w32(TAGS + 20)
        pa = (hi << 32 | lo) + TOP * PITCH
        self.raw = self.memory(hi << 32 | lo)[:PLANE].view("<u2").reshape(ROWS, LINE)
        self.raw[:] = 0x5A5A
        if picture is not None: self.raw[TOP:TOP + HEIGHT] = picture
        if uncorrected: pa += (107 - TOP) * PITCH + 88 * 2
        self.d = struct.pack("<12I", int(r[2]) & 255, va, pa & 0xFFFFFFFF, pa >> 32, lo, hi, HEIGHT * PITCH, PITCH, WIDTH * 2, HEIGHT, 0x50000001, 0)
        self.put(JOB, bytes(0x7000))
        self.put(JOB + 0x38, self.d)
        self.u32(JOB + 0x2C, tag); self.u32(JOB + 0x34, 1)
        for i in range(4): self.u32(JOB + 0xED0 + 4 * i, black << 9)
        for i in range(31): self.u32(JOB + 0x3814 + 4 * i, 65536)           # stock fills this in later, when it scales the picture
        self.u8(PARAMETERS + 0xC0, 0)
        for at, v in {0x8CC: 0x23, 0x8CE: 0x1E, 0x959: 1, 0xC87: 1, 0xE8C: 1, 0xE90: 1, 0xD45: 1, 0xE1C: 1}.items(): self.u8(JOB + at, v)
        self.put(JOB + 0x3384, b"2026:12:26 15:04:05\0"); self.put(JOB + 0x5E36, b"+00:00\0")
        self.put(JOB + 0x1B3E, struct.pack("<3H", 302, 516, 574))
        self.fields(**bytes_at)
        self.u8(0x02FECD64, 9); self.u8(INPUT + 4, 0); self.u32(SAVING, 0x2000); self.u32(0x01878010, 1)
        self.shot = (tag, r)
        return self.raw[TOP:TOP + HEIGHT]

    def fields(self, **bytes_at):
        """raw=2, shape=1 and so on, by name."""
        where = {"raw": 0x906, "shape": 0x8DA, "size": 0x8D8, "dr": 0xE1C, "dr800": 0x401D, "play": 0x935, "native35": 0x947, "adapter": 0x944, "bits": 0xE90}
        for name, v in bytes_at.items():
            if name in where: self.u8(JOB + where[name], v)
            elif name == "time": self.put(JOB + 0x3384, v.encode() + b"\0")
            elif name == "zone": self.put(JOB + 0x5E36, v.encode() + b"\0")
            elif name == "wb": self.put(JOB + 0x1B3E, struct.pack("<3H", *v))
            elif name == "lens": self.corrected(*v)
            elif name == "more": self.u32(JOB + 0x4150, v)
            elif name == "black": self.put(JOB + 0xED0, struct.pack("<4I", *(b << 9 for b in v)))
            else: raise KeyError(name)

    def corrected(self, scale, steps):
        """A lens with contacts whose distortion stock corrects. All 45 tables for its zoom positions and distances are this one."""
        table = b"".join(struct.pack("<I", v)[:3] for v in steps) + struct.pack("<4H", scale, scale, 162, 162)
        self.put(PARAMETERS + 0x760000, table * 45 + b"\1")
        self.put(PARAMETERS + 0x723CAC, b"\xFF" * 32)
        self.u8(PARAMETERS + 0xC0, 0x80); self.u8(PARAMETERS + 0x1A46, 0xFF)

    def develop(self, limit=0):
        """Stock's call that makes the JPEG, up to its first instruction, with all its arguments as they were."""
        stack = [0x111, 0x222, 0x333, 5, 0x444, 1] + [0] * 19 + [self.handle] + [0] * 6
        regs = {66: JOB, 67: JOB + 0x38, 68: 0, 69: STACK + 0x98, 70: 0x12345678, 77: STACK + 0xEC}
        self.reg(3, 0x53); self.reg(12, STACK)
        self.put(STACK, struct.pack("<32I", *stack))
        for r, v in regs.items(): self.reg(r, v)
        err = self.lib.uc_emu_start(self.uc, SITE, YC, 0, limit)
        from tests.callback_errors import raise_first
        raise_first(); self.ok(err)
        assert self.reg(11) == YC and self.reg(10) == SITE + 4 and self.reg(12) == STACK, hex(self.reg(11))
        assert all(self.reg(r) == v for r, v in regs.items())
        assert self.get(STACK, 128) == struct.pack("<32I", *stack) and self.get(JOB + 0x38, 48) == self.d
        assert not self.locks

    def release(self):
        """Stock gives its window of the RAW picture back. Ours looks at the lights first."""
        rows = self.w32(ROWS_USED)
        if self.none: self.u32(ROWS_USED, 448)              # stock's list is as good as full: no block for us
        self.reg(3, 0x53); self.reg(12, STACK)
        self.reg(66, self.handle); self.reg(67, JOB + 0x3C)
        err = self.lib.uc_emu_start(self.uc, RELEASE, RELEASE + 4, 0, 0)
        from tests.callback_errors import raise_first
        raise_first(); self.ok(err)
        if self.none: assert self.w32(ROWS_USED) == 448; self.u32(ROWS_USED, rows)
        assert self.reg(11) == RELEASE + 4 and not self.locks
        self.handle = 0

    def store(self, jpeg, part=0, cap=0, group=2):
        """The finished JPEG lies in stock's pool, and stock saves it. Returns what goes to the card, and stock's own length."""
        tag, block = self.shot[0], (len(jpeg) + 0xFFFFFF) & ~0xFFFFFF
        assert 0 < block <= 0x5000000
        r = self.take(tag, 0x2B, 0x22 - part, block, group)
        lo, hi = int(r[4]), int(r[5])
        room = self.memory(hi << 32 | lo)[:block]
        room[:] = 0x77
        room[:len(jpeg)] = np.frombuffer(jpeg, np.uint8)
        at = JOB + 0x41B0 + part * 0x270
        self.put(at, bytes(0x40)); self.put(at, struct.pack("<3I", lo, hi, len(jpeg)))
        if cap and not self.cap: self.on(0x012DCA44, lambda *_: self.cap)       # from now on every photo needs one
        self.cap = cap
        self.saved = []

        def save(job, kind, media, status):
            n = self.w32(at + 8)
            assert job == JOB and kind == part and not self.locks and not [v for v in self.windows if v >= 0x80000000], "stock saves last"
            self.saved.append(bytes(room[:n]))
            self.u8(status, 0)
            return 1
        self.saving = save
        self.u32(TAGS + 32, 0); self.u32(TAGS + 48, 0)
        assert self.run(self.sym["gfx_pro_tramp_uhdr_save"], STOP, (JOB, part, TAGS + 32, TAGS + 48), 0) == 1
        assert len(self.saved) == 1 and not self.locks
        end = max(len(jpeg),len(self.saved[0]))
        assert (room[end:] == 0x77).sum() >= block - end - 0x200000
        self.give(tag, 0x2B, 0x22 - part, 0)
        return self.saved[0]

    def finish(self):
        if self.handle:
            self.u32(TAGS + 16, self.w32(JOB + 0x3C))
            assert self.call(0x02313520, self.handle, TAGS + 16) == 0
        self.give(self.shot[0], 0x1B, 1, 0)
        self.shot = None

    # -- what R6.4 knows about it --
    def note(self, film=0, roll=0, window=0, card_raw=0, drive=0):
        """The settings at the moment of the exposure, then the hook that notes them for this photo."""
        s = self.sym
        self.u8(INPUT + 0x71, card_raw); self.u8(INPUT + 4, drive)
        self.u32(s["g_r64_roll"], roll)
        self.u32(s["s_next"], window)
        self.film = film
        return self.call(s["gfx_r64_photo"], JOB)

    def kept(self):
        """What the photo has noted: film, marks it should get, marks it has."""
        at = self.call(self.sym["gfx_r64_shot"], JOB)
        return struct.unpack("<3B", self.get(at + 10, 3)) if at else None


def roll_word(film, fmt=1, date=1, used=0, frames=36):
    return film | fmt << 6 | (1 << 9 if date else 0) | used << 16 | frames << 24

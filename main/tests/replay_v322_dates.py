#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""V3.22 roll-date integration. Simulated keys, controller, power loss and SD
files on the packaged ARM slots. No device, display, sensor or card access.
"""
import argparse
from contextlib import contextmanager
import ctypes as C
from pathlib import Path
import struct
import sys
import tempfile
import zlib

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from tests.replay_v321_roll_menu import RollUI
from tests.replay_v32_navigation import ROW, GROUP, library, mc
from tests.replay_v30 import (Stock, JOB, SETTLE, PLAY, UP, A, B, LOAD, EXIT, CONFIRM, FILM,
                              FORMAT, DATE, ROLL, menu, QUALITY, RAW, of_roll, owners)
from tests.replay_marks import record
from tests.roll_guest import PowerOff, STATE

ORDER, INFO, DST = 56, 57, 58
ROWS = (DATE, ORDER, INFO, DST)
COUNTS = (28, 30, 10, 3)
STYLE = (13, 29, 9, 2)      # Paris, MMDD, month/day + zone, force summer
CUSTOM = (12, 6, 3, 1)     # London, DD/MM/YYYY, day/month + time, standard
NONE = (0, 0, 0, 0)


class Camera(Stock):
    def row(self, i, v=None):
        # Stock.row directly inspects saved user choices, not the roll overrides.
        if ORDER <= i <= DST:
            at = self.g.sym[STATE] + 84 + i - ORDER
            if v is None:
                return self.g.r8(at)
            self.g.u8(at, v)
            return
        return super().row(i, v)


def code(style):
    city, p, info, dst = style
    return (p | info << 5 | dst << 9) if city else 0


def saved(c):
    return tuple(c.row(i) for i in ROWS)


def shown(c):
    g = c.g
    values = tuple(g.call(g.sym["gfx_pro_native_menus_get_val"], i) for i in ROWS)
    assert values == tuple(g.call(mc.ASK, GROUP+i) for i in ROWS)
    return values


def locked(c, expected):
    assert c.roll() and shown(c) == expected, (expected, shown(c))
    g = c.g
    before = saved(c)
    for row, limit, val in zip(ROWS, COUNTS, expected):
        assert g.call(mc.ROW, 9, ROW+row) == 1  # grey but visible
        for change in {0, (val+1) % limit}:
            assert g.call(mc.ROW, GROUP+row, change)
            assert g.call(g.sym["gfx_pro_hook_menu_commit"], GROUP+row, change)
    assert saved(c) == before and shown(c) == expected
    assert not c.key(PLAY) and not c.key(PLAY, UP)


def journal(c, version, style, used, process=0):
    copies = []
    for name in (A, B):
        data = c.files[name]
        assert len(data) == 512 and not any(data[80:])
        words = struct.unpack_from("<20I", data)
        assert words[19] == zlib.crc32(data[:76])
        assert words[0] == int.from_bytes(b"RL64", "little") and words[2] > words[3] > 0
        copies.append(words)
    if version in (5, 8, 10) or used in (0, 8):
        assert copies[0] == copies[1]
    w = max(copies, key=lambda words: words[2])
    assert w[1] == version and w[4:11] == (12, 6, 8, used, 1, used, 0), w
    assert w[17:19] == (int(bool(style[0])), style[0] | process << 6 | code(style) << 12), w
    return dict(c.files)


def note(c, job, style, copied=False):
    g = c.g
    ptr = g.call(g.sym["gfx_r64_shot"], job)
    assert ptr
    film, marks, done, flags, wide, zone, stamp = struct.unpack("<6BH", g.get(ptr+10, 8))
    assert zone == style[0] and stamp == code(style), (zone, stamp, style)
    assert bool(marks & 1) == bool(zone)
    if zone:
        assert film == 12 and flags & 2 and not wide
        assert (done & 1) == int(not copied)
    return ptr


def mask(c, job, label):
    """Record() gives a known December date. Verify selected label width in
    the actual ARM gain-map exclusion with a 6x9 frame and no lens warp."""
    g = c.g
    g.put(job, record(shape=1))
    out = job + 0x7000
    assert g.call(g.sym["gfx_r64_date_box"], job, out) == int(bool(label))
    if not label:
        return
    width, height = 11648, 7768
    size = (height+24)//48
    edge = size//4+2
    l = 155 * (len(label)-1) + 96 - 47 * (label.count(".")+label.count(":")) - 33 * label.count(" ")
    right, bottom = (n-n*8//100-n//2 for n in (width, height))
    expected = (right-(l*size+159)//160-edge, bottom-size-edge, right+edge, bottom+edge)
    box = struct.unpack("<4i", g.get(out, 16))
    assert box == expected, (box, expected, label)


def start(c, style, process=0):
    menu(c, (FILM, 5), (FORMAT, 6), *zip(ROWS, style), (50, process), (ROLL, LOAD))
    assert c.roll() and not c.frames() and of_roll(c.task)


def clicked(open_cam):
    with open_cam(menu_ui=True) as (c, ui):
        g = c.g
        assert shown(c) == saved(c) == NONE
        ui.begin()
        ui.pick(FILM, 5)
        ui.pick(FORMAT, 6)
        for row, dest, limit in zip(ROWS, STYLE, COUNTS):
            # Exercise the actual controller list, including its final item.
            ui.pick(row, dest, allowed=list(range(limit)))
        ui.end()
        assert saved(c) == shown(c) == STYLE and not c.roll()
        ui.begin()
        for row, val in zip(ROWS, CUSTOM):
            ui.pick(row, val, False)
            assert saved(c) == STYLE
        ui.end()
        ui.command(LOAD, False)
        assert not c.roll() and not c.files and saved(c) == STYLE
        ui.command(LOAD, True)
        locked(c, STYLE)
        journal(c, 9, STYLE, 0)
        assert c.photo(ok=0) and c.frames() == 0
        assert c.photo() and c.frames() == 1 and c.taken[-1][RAW] == 0 and c.taken[-1][QUALITY] == 2
        note(c, JOB, STYLE)
        mask(c, JOB, "1226 CEST")
        first = journal(c, 9, STYLE, 1)
        ui.command(EXIT, True)
        ui.command(CONFIRM, False)
        assert c.roll() and first == dict(c.files)
        locked(c, STYLE)
        ui.command(EXIT, True)
        ui.command(CONFIRM, True)
        assert not c.roll() and owners(c, c.task) and shown(c) == saved(c) == STYLE
        ended = journal(c, 10, STYLE, 1)
        ui.begin()
        for row, val in zip(ROWS, CUSTOM):
            ui.pick(row, val)
        ui.end()
        assert shown(c) == saved(c) == CUSTOM and not c.roll() and ended == dict(c.files)
        # Copy an old shot after the menu changes. Only the new job's
        # 'printed' flag resets. A re-used ordinary job loses the stamp.
        other = JOB+0x10000
        g.put(other, record(shape=1))
        g.call(g.sym["r64_copied"], other, JOB)
        ptr = note(c, other, STYLE, True)
        mask(c, other, "")
        g.u8(ptr+12, 1)
        mask(c, other, "1226 CEST")
        assert c.photo() and owners(c, c.taken[-1])
        note(c, JOB, NONE)
        mask(c, JOB, "")
        note(c, other, STYLE)
        print(f"PASS {ui.visits} list visits, BACK, all 4 locks, failed JPG, two-step exit, shot copy, HDR box, reuse")
    return first, ended


def recovery(open_cam):
    cases = ((4, 5, (1, 0, 0, 0), 0), (6, 5, (12, 0, 0, 0), 0),
             (7, 8, (13, 0, 0, 0), 3), (9, 10, CUSTOM, 2), (9, 10, STYLE, 0),
             (4, 5, (0, 29, 9, 2), 0))
    for version, closed, style, process in cases:
        effective = style if style[0] else NONE
        with open_cam() as c:
            start(c, style, process)
            assert saved(c) == style
            locked(c, effective)
            assert c.photo() and c.frames() == 1
            note(c, JOB, effective)
            files = journal(c, version, style, 1, process)
        with open_cam(files) as c:
            assert c.frames() == 1 and saved(c) == NONE
            locked(c, effective)
            assert c.photo() and c.frames() == 2
            note(c, JOB, effective)
            menu(c, (ROLL, EXIT))
            menu(c, (ROLL, CONFIRM))
            assert not c.roll() and owners(c, c.task)
            assert saved(c) == shown(c) == NONE
            files = journal(c, closed, style, 2, process)
        with open_cam(files) as c:
            assert not c.roll() and c.key(PLAY) == PLAY and c.key(PLAY, UP) == PLAY
            assert shown(c) == saved(c) == NONE and not c.writes()
    print("PASS schema 4..10, cold resume, suspended date settings, independent owner values and closed records")


def finish(open_cam, active, ended):
    with open_cam(active) as c:
        assert c.frames() == 1
        locked(c, STYLE)
        for at in range(2, 9):
            if at == 8:
                assert c.photo(ok=0) and c.frames() == 7
                locked(c, STYLE)
            assert c.photo() and of_roll(c.taken[-1])
            note(c, JOB, STYLE)
        assert not c.roll() and c.key(PLAY) == PLAY and c.key(PLAY, UP) == PLAY
        mask(c, JOB, "1226 CEST")
        finished = journal(c, 9, STYLE, 8)
        assert saved(c) == shown(c) == NONE and owners(c, c.task)
        menu(c, (FILM, 4))
        assert not c.roll() and finished == dict(c.files)
    for files in (ended, finished):
        for side in (A, B):
            data = bytearray(files[side])
            data[74] ^= 1
            with open_cam({**files, side: bytes(data)}) as c:
                assert not c.roll() and not c.writes() and owners(c, c.task)
    print("PASS failed final frame, automatic closure, final shot kept, no restart on film change or either backup")


def power(open_cam, active, ended):
    """Cut simulated power at every SD operation of load, frame 2 and exit.
    The most recent complete valid record decides, never a torn snapshot.
    Before either end marker is durable, the last saved roll can resume.
    """
    def act(c, action):
        if action == "load":
            start(c, CUSTOM)
        elif action == "save":
            assert c.photo()
        else:
            menu(c, (ROLL, EXIT))
            menu(c, (ROLL, CONFIRM))
        c.pump(SETTLE)

    def interrupted(files, action):
        for i in range(1, 20):
            with open_cam(files) as c:
                c.files.off_at = c.files.steps+i
                try:
                    act(c, action)
                except PowerOff as err:
                    snapshots = [dict(c.files)]
                    if str(err) == "close":
                        snapshots.append({**c.files, c.files.wrote: b""})
                else:
                    return
            yield from snapshots
        raise AssertionError("Unbounded simulated I/O")

    n = resumed = 0
    for before, action in (({}, "load"), (ended, "load"), (active, "save"), (active, "exit")):
        cuts = 0
        for files in interrupted(before, action):
            entries = [struct.unpack_from("<20I", data) for data in files.values() if len(data) == 512]
            last = max(entries, key=lambda w: w[2], default=None)
            with open_cam(files) as c:
                if last and last[1] == 9:
                    expected = CUSTOM if action == "load" else STYLE
                    assert c.roll() and c.frames() == last[7] and shown(c) == expected
                    assert c.frames() in ({"load": (0,), "save": (1, 2), "exit": (1,)})[action]
                    assert last[18] == expected[0] | code(expected) << 12
                    assert c.task[RAW] == 0 and c.task[QUALITY] == 2 and not c.key(PLAY)
                    resumed += 1
                else:
                    assert last is None or last[1] == 10
                    assert not c.roll() and shown(c) == NONE and owners(c, c.task)
            n += 1
            cuts += 1
        assert cuts >= 3
    assert 0 < resumed < n
    # Corrupt the newer copy, then both. Preserve the CRC to exercise
    # semantic validators independently of ordinary torn-write rejection.
    newer, older = sorted((A, B), key=lambda key: struct.unpack_from("<I", active[key], 8)[0], reverse=True)
    for bad in (0, 30, 10 << 5, 3 << 9, 1 << 19):
        def invalid(path):
            data = bytearray(active[path])
            struct.pack_into("<I", data, 72, STYLE[0] | bad << 12)
            struct.pack_into("<I", data, 76, zlib.crc32(data[:76]))
            return bytes(data)
        with open_cam({newer: invalid(newer), older: active[older]}) as c:
            assert c.roll() and not c.frames() and shown(c) == STYLE
        with open_cam({newer: invalid(newer), older: invalid(older)}) as c:
            assert not c.roll() and shown(c) == NONE and not c.writes()
    print(f"PASS {n} simulated SD interruptions ({resumed} resumable), 10 bad-field backup checks")


def pixels(open_cam, uc, ram, card, slot, temp):
    """Run full synthetic 102 MP planes in the existing isolated frame pool.
    Bridge only the per-shot style between simulated controller and picture
    tasks, and check every sample, including untouched rows and guard bands.
    """
    import numpy as np
    from tests.photo_guest import Camera as Plane, TOP, HEIGHT, frame_budget
    sys.path.insert(0, str(HERE.parents[1] / "tests/host64"))
    import date_styles as host

    examples = (
        (0, STYLE), (8, CUSTOM), (0, (27, 2, 0, 0)), (8, (2, 18, 5, 2)),
        (0, (18, 7, 7, 1)), (8, (6, 21, 2, 0)), (0, (13, 8, 1, 0)), (8, (24, 20, 4, 0)),
    )
    profiles = []
    for index, style in examples:
        with open_cam() as c:
            menu(c, (FILM, index), (FORMAT, 6), *zip(ROWS, style), (ROLL, LOAD))
            w = c.roll()
            assert c.photo() and c.frames() == 1
            ptr = c.g.call(c.g.sym["gfx_r64_shot"], JOB)
            film, marks, done, flags, wide, city, stamp = struct.unpack("<6BH", c.g.get(ptr+10, 8))
            assert film == (25 if index else 2) and (marks, done) == (1, 1) and not wide
            assert city == style[0] and stamp == code(style)
            profiles.append((w, film, city, stamp, style))
    h = host.build(temp)
    with frame_budget():
        g = Plane(uc, ram, card, slot)
        try:
            for i, (roll, film, city, stamp, style) in enumerate(profiles):
                t, z = host.TIMES[i % 3]
                text, box = host.check(h, t, z, city | stamp << 8, 11648, 1)
                local, letters = host.converted(t, z, host.ZONES[city-1], style[3])
                assert text.rstrip(b"\0").decode() == host.formatted(local, letters, style[1], style[2])
                (top, n), rows = host.raster(h, city | stamp << 8, film == 25, box)
                raw = g.expose(shape=1, dr=1, more=100, time=t.decode(), zone=z.decode())
                raw.fill(4096)
                g.note(roll=roll)
                ptr = g.call(g.sym["gfx_r64_shot"], JOB)
                assert g.r8(ptr+15) == city and g.kept() == (film, 1, 0)
                g.put(ptr+16, struct.pack("<H", stamp))
                g.develop()
                assert g.kept() == (film, 1, 1)
                expected = np.minimum(rows.astype(np.uint32)+4096, 65535)
                assert np.array_equal(raw[top:top+n], expected), (style, text)
                assert (raw[:top] == 4096).all() and (raw[top+n:] == 4096).all()
                assert (g.raw[:TOP] == 0x5A5A).all() and (g.raw[TOP+HEIGHT:] == 0x5A5A).all()
                g.finish()
        finally:
            g.ok(uc.uc_close(g.uc))
    print(f"PASS {len(profiles)} full synthetic mono/colour planes match the host pixel for pixel, guards intact")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("card", type=Path)
    p.add_argument("--lib", required=True)
    p.add_argument("--stock-ram", type=Path, required=True)
    p.add_argument("--slot", choices=("a", "b", "ab"), default="ab")
    p.add_argument("--part", default="clicked,recovery,finish,power")
    a = p.parse_args()
    parts = set(a.part.split(","))
    if parts - {"clicked", "finish", "recovery", "power", "pixels"}:
        p.error("Unknown --part")
    if not __debug__:
        raise SystemExit("Enable Python assertions")
    ram, regions = a.stock_ram.read_bytes(), mc.shipped_tables(a.card)
    with tempfile.TemporaryDirectory() as tmp:
        uc = library(a.lib, tmp)
        uc.uc_close.argtypes = [C.c_void_p]
        for slot in a.slot:
            print("slot", slot, flush=True)

            @contextmanager
            def open_cam(files=(), menu_ui=False):
                c = Camera(uc, ram, a.card, slot, files)
                try:
                    ui = RollUI(c, regions) if menu_ui else None
                    c.start()
                    c.pump(SETTLE)
                    yield (c, ui) if menu_ui else c
                finally:
                    c.g.ok(c.release_guest())

            if parts & {"clicked", "finish", "power"}:
                active, ended = clicked(open_cam)
            if "recovery" in parts:
                recovery(open_cam)
            if "finish" in parts:
                finish(open_cam, active, ended)
            if "power" in parts:
                power(open_cam, active, ended)
            if "pixels" in parts:
                pixels(open_cam, uc, ram, a.card, slot, tmp)


if __name__ == "__main__":
    main()

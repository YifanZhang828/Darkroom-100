"""V3.0: accepted roll commands, playback, auto exit, interrupted writes and zone locks.
Exercise packaged slots through the menu and card adapters. No camera connected.
SPDX-License-Identifier: GPL-2.0-only
"""
import argparse
from contextlib import contextmanager
import ctypes as C
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.isp_guest import library
from tests.replay_roll import (A, B, FILM, FORMAT, DATE, ROLL, PLAY, JOB, MODE, MENU,
                               QUALITY, RAW, UP, SETTLE, Stock, Library, newest, owners, of_roll, press)
from tests.card_files import TICK
from tests.film31 import REAL

GROUP = 0x7D5
ACTION = GROUP + ROLL
FS = 0x451
KEEP, LOAD, EXIT, CONFIRM = range(4)


def options(c, *active):
    allowed = {KEEP, *active}
    for choice in range(4):
        can = c.g.call(c.g.sym["gfx_r64_action_available"], choice)
        grey = c.g.call(0x02170F44, ACTION, choice)
        assert bool(can) == (choice in allowed) == (not grey), (choice, can, grey, allowed, c.box())


def select(c, row, choice):
    g = c.g
    assert not g.call(0x02170F44, GROUP + row, choice), (row, choice)
    assert g.call(g.sym['gfx_pro_hook_menu_commit'], GROUP + row, choice)
    assert c.row(row) == choice, (row, choice, c.row(row))


def menu(c, *rows):
    g = c.g
    g.u8(MENU, 1)
    g.u8(MODE, 5)
    before = c.roll()
    for row, choice in rows:
        select(c, row, choice)
        c.key(3)
        assert c.roll() == before
    c.close()
    c.pump(SETTLE)
    c.told()
    assert not c.row(ROLL)


def ordinary(c, copy, film):
    if film not in REAL:
        return owners(c, copy)
    expected = {**c.own, QUALITY:2, RAW:0, 0x5A0:1, 0x7B:4, 0x51C:8,
                0x51D:8, 0x522:0, 0x523:0, 0x578:0, 0x579:0, 0x5A1:0, 0x5AB:0}
    return all(copy[at] == v for at, v in expected.items())


def normal(c, films):
    assert not c.roll() and not c.row(ROLL)
    saved = {f: c.files.get(f) for f in (A, B)}
    g = c.g
    for film in films:
        g.u8(MENU, 1)
        g.u8(MODE, 5)
        value = 0x26 + film - 1
        assert g.call(g.sym["gfx_pro_hook_menu_commit"], FS, value) in (2, 3)
        assert g.call(g.sym["gfx_pro_native_menus_get_film_sim_pro"]) == 15 + film
        c.close()
        c.pump(SETTLE)
        assert not c.roll() and not c.row(ROLL) and c.key(PLAY) == PLAY and c.key(PLAY, UP) == PLAY
        assert ordinary(c, c.task, film)
    # Even a stale LOAD value carried in on another page has no authority.
    c.row(ROLL, LOAD)
    c.menu(FILM=9)
    assert not c.roll() and not c.row(ROLL)
    assert c.photo() and ordinary(c, c.taken[-1], film)
    # Explicitly leave ordinary single-stock mode. The next roll test
    # exercises the unmodified pre-roll preferences, including old records.
    g.u8(MENU, 1)
    g.u8(MODE, 5)
    assert not g.call(g.sym["gfx_pro_hook_menu_commit"], FS, 0)
    c.close()
    c.pump(SETTLE)
    assert owners(c, c.task) and c.photo() and owners(c, c.taken[-1])
    assert saved == {f: c.files.get(f) for f in (A, B)}


def load(c, zone=2):
    options(c, LOAD)
    menu(c, (FILM, 5), (FORMAT, 6), (DATE, zone), (ROLL, LOAD))
    assert (c.roll() & 63, c.frames(), c.roll() >> 24) == (12, 0, 8)
    assert c.box() == 'ROLL LOADED' and c.files[A] == c.files[B]
    options(c, EXIT)


def ask(c):
    menu(c, (ROLL, EXIT))
    assert c.roll() and c.box() == 'ROLL MENU: CONFIRM EXIT IN 30S', c.box()
    options(c, CONFIRM)


def stopped(c, lib, used):
    assert not c.roll() and not c.row(ROLL)
    assert c.files[A] == c.files[B], 'a fallback could revive the roll'
    w = newest(c, lib)
    assert (w[1], w[7], w[9], w[10]) == (5 if used < 8 else (6 if w[18] > 1 else 4), used, used, 0), w
    assert owners(c, c.task) and c.key(PLAY) == PLAY and c.key(PLAY, UP) == PLAY
    options(c, LOAD)


def zones(open_cam, lib):
    for z in range(28):
        with open_cam() as c:
            load(c, z)
            record = newest(c, lib)
            assert record[1] == (6 if z >= 2 else 4)
            assert record[17:19] == [int(z != 0), z]
            assert c.g.call(0x021697E4, GROUP + DATE) == z
            assert c.g.call(0x02170F44, 9, 0x300 + DATE)
            # The working film and date must remain locked across other commits.
            for row, v in ((DATE, (z + 1) % 28), (FILM, 0), (FORMAT, 2)):
                assert c.g.call(c.g.sym['gfx_pro_hook_menu_commit'], GROUP + row, v)
            assert (c.row(DATE), c.row(FILM), c.row(FORMAT)) == (z, 5, 6)
            assert c.key(PLAY) == 0 and c.key(PLAY, UP) == 0
            assert c.photo() and c.frames() == 1 and of_roll(c.taken[-1])
            assert c.taken[-1][RAW] == 0 and c.taken[-1][QUALITY] == 2
            note = c.g.call(c.g.sym['gfx_r64_shot'], JOB)
            assert note and c.g.r8(note+15) == z and c.g.r8(note+10) == 12, z
            assert newest(c, lib)[18] == z
            restart = dict(c.files)
        with open_cam(restart) as c:
            assert c.frames() == 1 and c.g.call(0x021697E4, GROUP + DATE) == z
            assert c.key(PLAY) == 0 and c.key(PLAY, UP) == 0
            assert c.photo() and c.frames() == 2 and newest(c, lib)[18] == z
            ask(c)
            menu(c, (ROLL, CONFIRM))
            stopped(c, lib, 2)
            assert newest(c, lib)[18] == z
    print("28 date choices: commit, lock, no review, shot note, restart and early exit PASS", flush=True)


def changes(open_cam, lib):
    for used in range(9):
        with open_cam() as c:
            load(c, 12)
            for i in range(used):
                if i == 7:
                    assert c.photo(ok=0) and c.frames() == 7
                    assert c.key(PLAY) == 0 and c.key(PLAY, UP) == 0
                assert c.photo()
                if i != 7: assert c.frames() == i+1
            if used < 8:
                ask(c)
                menu(c, (ROLL, CONFIRM))
                assert c.box() == 'ROLL ENDED - PHOTOS KEPT', c.box()
            else:
                assert c.box() == 'ROLL COMPLETE - PRESS PLAY', c.box()
            stopped(c, lib, used)
            restart = dict(c.files)
            normal(c, range(1, 62) if used in (0, 7, 8) else (2, 12, 25, 33, 46, 47, 61))
        # Either copy alone may supply a complete / deliberately ended roll.
        for f in (A, B):
            with open_cam({f: restart[f]}) as c:
                assert not c.roll() and c.key(PLAY) == PLAY and c.key(PLAY, UP) == PLAY
                normal(c, (1, 13))
                load(c)
                assert newest(c, lib)[3] == 2
    print("exit after 0..7, full frame 8, failed last save, both fallback copies, all 61 ordinary films PASS", flush=True)


def timing(open_cam, lib):
    with open_cam() as c:
        # A store outside an open menu cannot load a camera or start an exit.
        g = c.g
        assert g.call(g.sym["gfx_pro_hook_menu_commit"], ACTION, LOAD)
        c.raw(3)
        c.pump(SETTLE)
        assert not c.roll() and not c.row(ROLL)
        load(c, 13)
        menu(c, (ROLL, EXIT), (ROLL, KEEP))
        options(c, EXIT)
        ask(c)
        c.pump(3001)
        options(c, EXIT)
        c.menu(ROLL=CONFIRM)
        assert c.roll() and c.frames() == 0
        options(c, EXIT)
        # A single visit with a highlight followed by BACK must not arm.
        g.u8(MENU, 1)
        g.u8(MODE, 5)
        select(c, ROLL, EXIT)
        c.row(ROLL, 0)
        c.close()
        c.pump(SETTLE)
        options(c, EXIT)
        ask(c)
        assert c.photo() and c.frames() == 1
        options(c, EXIT)
        c.menu(ROLL=CONFIRM)
        assert c.frames() == 1
        ask(c)
        pending = dict(c.files)
    with open_cam(pending) as c:
        # Pending confirmations live only in the UI, never on the card.
        options(c, EXIT)
        assert c.frames() == 1
        c.menu(ROLL=CONFIRM)
        assert c.frames() == 1
        c.menu(ROLL=EXIT)
        c.menu(ROLL=CONFIRM)
        stopped(c, lib, 1)

    for used, saved in ((0,0),(3,1),(7,0),(7,1)):
        with open_cam() as c:
            load(c, 18)
            for i in range(used): assert c.photo()
            assert press(c) == 1
            c.free(0, 1000000)
            ask(c)
            menu(c, (ROLL, CONFIRM))
            assert c.roll() and c.frames() == used and c.box() == 'WAIT: SAVING PHOTO', c.box()
            assert not c.key(PLAY) and not c.key(PLAY, UP)
            options(c)
            c.develop(ok=saved)
            c.pump(SETTLE)
            stopped(c, lib, used+saved)
            if used+saved == 8:
                assert newest(c, lib)[1] == 6, 'last successful save must win'
    print("KEEP, BACK, timeout, new photo, restart, busy save, failed save and final save precedence PASS", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("card", type=Path)
    p.add_argument("--stock-ram", type=Path, required=True)
    p.add_argument("--lib", required=True)
    p.add_argument("--library", required=True)
    p.add_argument("--slot", default="ab")
    p.add_argument("--part", default="changes,zones,timing")
    a = p.parse_args()
    ram, lib = a.stock_ram.read_bytes(), Library(a.library)
    with tempfile.TemporaryDirectory() as tmp:
        uc = library(a.lib, tmp)
        uc.uc_close.argtypes = [C.c_void_p]
        for slot in a.slot:
            print('slot', slot, flush=True)
            @contextmanager
            def open_cam(files=()):
                c = Stock(uc, ram, a.card, slot, files)
                try:
                    c.start()
                    c.pump(SETTLE)
                    yield c
                finally:
                    c.g.ok(c.release_guest())

            for name in a.part.split(','):
                {'zones': zones, 'changes': changes, 'timing': timing}[name](open_cam, lib)


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""A choice that needs a file from the card, and the file is not there: what was on when the list was opened stays on.

  python3 tests/replay_card_missing.py CARD_DIR --stock-ram RAM --cfgdata CFGDATA --lib LIBUNICORN

The cursor passes the other rows on its way and stock stores each of them, so the last one passed must not stay either.
The additional photo test (--part owner) covers all quality/review combinations on both layouts."""
import argparse
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.isp_guest import library  # noqa: E402
from tests.replay_own_rows import READ, WRITE, CONVERT  # noqa: E402
from tests.roll_guest import QUALITY, RAW, REVIEW  # noqa: E402
from tests.replay_menu_cancel import FIRST, IQ, OK, Menu, differ, tables, values  # noqa: E402

NO_FILE, CUBE, FILM, MOVIE_FILM = 0x82, 0x23, 0x451, 0x454
LISTS = {FILM: 0x0153A8C8, MOVIE_FILM: 0x0153A888}
ROWS = {"CUSTOM 3D LUT": (4, (1, 2), 33), "CUSTOM RECIPES": (5, (3,), 33), "LOG": (27, (7,), 44)}


def apply_position(m, mode):
    """A dial change normally also copies the owner's quality, RAW and review.

    Menu.mode alone leaves the synthetic Live View inputs zeroed.  On the
    first pass across an emulsion in V3.22 the extension returns the three
    *stored* values.  Prime them BEFORE entering the list.  Never mask a
    discrepancy at the end, including a failed or delayed USER.CUB load.
    """
    g = m.g
    before = m.stock()
    g.call(0x011801A0, mode)                    # IMAGE QUALITY
    g.call(0x01180130, mode)                    # RAW
    row = g.call(READ, 0x0A, 0)                # IMAGE DISP.
    review = g.call(CONVERT, 0x0A, row, 1, 3) & 0xFFFF
    g.call(0x0115E2C8, review)
    after = m.stock()
    assert before[0] == after[0]
    touched = {i for i, (a, b) in enumerate(zip(before[1], after[1])) if a != b}
    assert touched <= {QUALITY, RAW, REVIEW, REVIEW + 1}, touched
    assert int.from_bytes(after[1][REVIEW:REVIEW+2], 'little') == review
    return touched


class LoadedMenu(Menu):
    def mode(self, mode, *args, **kw):
        super().mode(mode, *args, **kw)
        if mode == 33 and self.photo:
            apply_position(self, mode)
            assert not apply_position(self, mode)


def owner_cases(m, slot):
    """Native -> physical film -> missing LUT -> native. Compare the whole snapshots."""
    if not m.photo:
        return
    table = LISTS[FILM]
    m.files.clear()
    n, observed = 0, set()
    for quality in range(7):
        for review in range(4):
            m.at(IQ, OK); m.ask(FILM)
            m.store(0x43A, quality)
            m.g.call(WRITE, 0x0A, review, 0)
            apply_position(m, 33)
            m.step(table, FILM, 0, OK); m.at(IQ, OK)
            assert m.ask(FILM) == 0 and m.ask(0x43A) == quality
            assert m.g.call(READ, 0x0A, 0) == review
            saved = m.stock()
            observed.add((saved[1][QUALITY], saved[1][RAW]))
            for late in (False, True):
                m.at(IQ, OK); m.ask(FILM)
                m.at(table, OK); m.store(FILM, 0)
                for entry in (3, 42, 43, 98):
                    assert m.step(table, FILM, entry)
                active = m.stock()[1]
                assert (active[QUALITY], active[RAW]) == (2, 0)
                m.wait = late; m.step(table, FILM, CUBE)
                assert m.ask(FILM) == 0
                m.step(table, FILM, CUBE, OK); m.wait = False
                if late:
                    m.files.load()
                m.at(IQ, OK)
                assert m.ask(FILM) == 0
                assert m.stock() == saved, (quality, review, late, 'owner changed')
                assert m.ask(0x43A) == quality and m.g.call(READ, 0x0A, 0) == review
                n += 1
        print(f"slot {slot}: quality {quality}, 4 image display choices, immediate and delayed failures", flush=True)
    assert len(observed) == 7 and n == 56
    print(f"PASS {slot} 56 complete owner snapshots on unavailable LUT, all 7 qualities and 4 display choices", flush=True)


def run(m, slot):
    n = 0
    for name, (row, needs, mode) in ROWS.items():
        group = FIRST + row; table = m.own.get(group); m.mode(mode)
        have = values(m, table, group) if table else []
        for file_row in (v for v in needs if v in have):
            for start in [v for v in have if v not in needs]:
                for ready in (0, 1):
                    m.at(IQ, OK); m.ask(group); m.step(table, group, start, OK); m.at(IQ, OK); m.ask(group); before = m.ours()
                    assert before["state"][row] == start
                    files = dict(m.files); m.files.clear()
                    m.at(table, OK); m.store(group, start)                                  # stock opens the list on the row in use
                    for v in have:
                        if v not in needs: m.step(table, group, v)
                    m.wait = not ready; m.step(table, group, file_row); m.step(table, group, file_row, OK); m.wait = False
                    if not ready: assert m.ours() == before, (name, file_row, start, "while it is read", differ(before, m.ours())); m.files.load()
                    m.at(IQ, OK); said = m.ask(group)
                    assert m.ours() == before, (name, file_row, start, ready, differ(before, m.ours()))
                    assert said == NO_FILE, (name, file_row, start, hex(said))
                    if start: m.at(table, OK); assert m.ask(group) == start, (name, file_row, start, "the list opens on the choice that is on")
                    # Another row can be chosen, and the file once it is there.
                    m.files.update(files); m.step(table, group, file_row); m.at(IQ, OK); m.ask(group)
                    assert m.ours()["state"][row] == file_row, (name, "with its file")
                    m.at(IQ, OK); m.ask(group); m.step(table, group, 0, OK); m.at(IQ, OK); m.ask(group); assert m.ours()["state"][row] == 0; n += 1
    # USER .CUBE in the film lists. Stock stores each film on the way itself: its own value has to come back as well.
    for group, mode in ((FILM, 33), (MOVIE_FILM, 44)):
        m.mode(mode); m.at(IQ, OK); m.ask(group); table = LISTS[group]; have = values(m, table, group); films = [v for v in have if v != CUBE]
        assert CUBE in have and len(films) > 8, (hex(group), have)
        for start in (films[0], films[1], films[4], films[-1], films[-2]):
            for ready in (0, 1):
                m.at(IQ, OK); m.ask(group); m.step(table, group, start, OK); m.at(IQ, OK); assert m.ask(group) == start; before, was = m.ours(), m.stock()
                files = dict(m.files); m.files.clear(); m.at(table, OK); m.store(group, start)
                for v in films: m.step(table, group, v)
                m.wait = not ready; m.step(table, group, CUBE); assert m.ask(group) == start, "stepped on"
                m.step(table, group, CUBE, OK); m.wait = False
                if not ready: m.files.load()
                m.at(IQ, OK); said = m.ask(group)
                # A film of ours stands on stock film 0 or 1, and each store changes to the other one, also when stock opens the list.
                now, ours = m.ours(), start >= 0x20
                for d in (before, now) if ours else ():
                    for name in ("s_working", "s_saved", "s_shown"): d[name] = bytes(x & ~0x40 for x in d[name])
                assert said == start and now == before, (hex(group), start, ready, hex(said), differ(before, now))
                assert ours or all(x[:0x4955] == y[:0x4955] for x, y in zip(m.stock(), was)), [hex(i) for x, y in zip(m.stock(), was) for i in range(len(x)) if x[i] != y[i]][:20]
                m.files.update(files); m.step(table, group, CUBE, OK); m.at(IQ, OK, 0)     # used once the menu is closed
                m.ask(group); m.ask(group); assert m.ask(group) == CUBE, ("with its file", hex(m.ask(group))); n += 1
    print(f"slot {slot}: {n} times a file was missing: the choice from before stayed, the row said so, and the file worked later", flush=True)
    assert n


if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("card", type=Path)
    for name in ("--stock-ram", "--cfgdata", "--lib"): p.add_argument(name, type=Path, required=True)
    p.add_argument("--part", choices=("files", "owner", "both"), default="both")
    a = p.parse_args(); ram = a.stock_ram.read_bytes()
    with tempfile.TemporaryDirectory() as work:
        lib, regions = library(a.lib, work), tables(ram, a.card)
        for slot in "ab":
            args = lib, ram, a.cfgdata.read_bytes(), a.card, slot, regions
            if a.part in ("owner", "both"):
                owner_cases(LoadedMenu(*args), slot)
            if a.part in ("files", "both"):
                run(LoadedMenu(*args), slot)

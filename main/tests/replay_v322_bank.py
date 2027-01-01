# SPDX-License-Identifier: GPL-2.0-only
"""V3.22. Keep the in-flight still independent of C1/C2 and playback.

Uses the existing bank loader/copy fixture, the simulated card/shot queue
and the independent shooting UI loop. The dial step exercises selection
of a bank's film, not physical dial timing. No camera or card is accessed.
"""
import argparse
from contextlib import contextmanager
import ctypes as C
from pathlib import Path
import struct
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests import replay_bank_look as banks
from tests import replay_loop as loop
from tests.isp_guest import library
from tests.replay_roll import DONE, JOB, MENU, MODE, PLAY, RAW, SETTLE, Stock, UP, press
from tests.replay_v322_film import (BLOCK, EV, FIXED_MENU, FS, GROUP, HDR, OUT, call,
                                    pick, verify_copy)

C1, C2, NATIVE, CINE, DIGITAL, TRI = 5, 6, 0, 12, 15, 25
MARKS = {NATIVE: 0, CINE: 6, DIGITAL: 0, TRI: 4}  # glow + grain, or grain alone


def banks_ready(c, auto):
    """Prepare saved and working settings exactly as in replay_bank_look."""
    banks.Camera.auto(c, auto)
    for bank in range(6):
        for at in (banks.SAVED + bank*1024, banks.WORKING + bank*592):
            c.g.u8(banks.SETTINGS + at, 1)


def switch(c, method):
    if method == 'dial':
        banks.Camera.dial(c, C2)
    else:
        assert method == 'copy'
        banks.Camera.copy(c, 1, 0, 90, 0)  # C2 to the selected C1


def matrix(c):
    """Daylight input visibly differs from the tungsten print reference."""
    g = c.g
    g.put(OUT, bytes(128))
    g.put(BLOCK, bytes(0x314))
    g.put(BLOCK + 0x13C, struct.pack('<3H', 302, 539, 520))
    call(c, 'gfx_pro_natcolor_stage_ccm', OUT, BLOCK)
    return struct.unpack('<9h', g.get(OUT+2, 18))


def prepare(c, second, auto):
    c.row(HDR, 0)                      # distinguish a forced HDR JPEG from native
    c.row(5, 0)
    assert c.own[RAW] == 2
    banks_ready(c, auto)
    banks.Camera.dial(c, C2)
    pick(c, second)
    banks.Camera.dial(c, C1)
    pick(c, CINE)
    verify_copy(c, CINE, c.task)
    assert call(c, 'gfx_r322_single') == CINE
    assert not call(c, 'gfx_r322_pinned')
    baseline = matrix(c)
    assert baseline[0] not in (0, 1024) and baseline[8] > 1024, baseline
    return baseline


def begin(c, way):
    assert press(c, way) == 1, way
    assert not call(c, 'gfx_r64_quiet')
    assert call(c, 'gfx_r322_pinned') == CINE
    verify_copy(c, CINE, c.taken[-1])


def record(c):
    # Split replay_roll.Stock.develop so the bank can change before the
    # record exists, between it and refilm, or while the file is pending.
    c.g.put(JOB, bytes(4096))
    assert call(c, 'gfx_r64_photo', JOB) == 1, 'physical still lost its neutral base'
    return call(c, 'gfx_r64_shot', JOB)


def check_job(c, job, selected):
    assert call(c, 'gfx_r64_film', job) == selected, selected
    assert call(c, 'gfx_r64_marks', job) == MARKS[selected], selected
    if selected:
        assert call(c, 'gfx_r64_ev', job) == EV[selected], selected


def protected(c, selected, baseline, job=JOB):
    assert not call(c, 'gfx_r64_quiet')
    assert call(c, 'gfx_r322_single') == selected, selected
    assert call(c, 'gfx_r322_pinned') == CINE
    assert call(c, 'gfx_r64_film_now') == CINE
    assert call(c, 'gfx_pro_native_menus_get_jpeg_hdr') == 3
    assert matrix(c) == baseline, (selected, matrix(c), baseline)
    # pro_multiframe.c refreshes the job on either side of the glow step.
    for _ in range(2):
        call(c, 'gfx_r64_refilm', job)
        check_job(c, job, CINE)


def complete(c, note, success, expected, lost=None):
    c.g.u8(note+12, c.g.r8(note+11))       # simulated renderer completed the requested marks
    c.saved(JOB, ok=success)
    assert call(c, 'gfx_r322_pinned') == CINE, 'JPEG callback is not an idle signal'
    c.free(1)
    if lost:
        # Drop exactly the simulated file completion and also interrupt
        # two subsequent settings transactions. The next idle observation
        # must clear the print lock without assuming RAW is restored yet.
        assert c.queue.pop()[0] == DONE
        assert call(c, 'gfx_r322_pinned') == CINE
        c.broken = 2
        if lost == 'dispatch':
            assert not press(c, 'touch'), 'old bank reached the sensor'
        else:
            c.raw(3)
        assert not call(c, 'gfx_r322_pinned')
    c.pump(SETTLE)
    if lost:
        assert not c.broken, 'both missing settings completions must have been exercised'
    assert call(c, 'gfx_r64_quiet') and not call(c, 'gfx_r322_pinned')
    assert call(c, 'gfx_r322_single') == expected
    assert call(c, 'gfx_r64_film_now') == expected
    assert not c.roll() and not c.writes()
    c.told()
    verify_copy(c, expected, c.task)
    call(c, 'gfx_r64_refilm', JOB)          # a late callback cannot retag the old record
    check_job(c, JOB, CINE)


def next_shot(c, expected, baseline):
    assert call(c, 'gfx_pro_native_menus_get_jpeg_hdr') == (3 if expected else 0)
    assert c.task[RAW] == (0 if expected else c.own[RAW])
    assert (matrix(c) == baseline) == (expected == CINE)
    assert c.photo(job=JOB)
    verify_copy(c, expected, c.taken[-1])
    check_job(c, JOB, expected)
    assert not call(c, 'gfx_r322_pinned')
    assert not c.writes() and not c.roll()


def bank_cases(new):
    count = 0
    for method in ('dial', 'copy'):
        for auto in (0, 1):
            for target in (NATIVE, TRI):
                for success in (0, 1):
                    with new() as c:
                        baseline = prepare(c, target, auto)
                        begin(c, 'button' if success else 'touch')
                        early = (success == auto)
                        if not early:
                            note = record(c)
                            protected(c, CINE, baseline)
                        switch(c, method)
                        c.raw(3)                    # UI observes the new choice
                        if early:
                            note = record(c)
                        protected(c, target, baseline)
                        assert not press(c, 'phone'), 'second exposure before a new bank was applied'
                        protected(c, target, baseline)
                        complete(c, note, success, target)
                        next_shot(c, target, baseline)
                        count += 1
    return count


def adjacent_cases(new):
    for target in (NATIVE, TRI):
        with new() as c:
            baseline = prepare(c, target, 1)
            begin(c, 'phone')
            note = record(c)
            value = 0x25 + target if target else 0
            assert call(c, 'gfx_pro_hook_menu_commit', FS, value) == 1
            protected(c, CINE, baseline)
            complete(c, note, 1, CINE)
            pick(c, target, source='quick')
            next_shot(c, target, baseline)
    for target, lost in ((NATIVE, 'dispatch'), (TRI, 'event')):
        with new() as c:
            baseline = prepare(c, target, 1)
            begin(c, 'button')
            note = record(c)
            switch(c, 'dial')
            protected(c, target, baseline)
            complete(c, note, 0, target, lost)
            next_shot(c, target, baseline)
    # A refused shutter has no JPEG callback. No stale pin may survive.
    with new() as c:
        baseline = prepare(c, TRI, 0)
        c.deny = 1
        assert not press(c, 'button')
        c.pump(SETTLE)
        assert call(c, 'gfx_r64_quiet') and not call(c, 'gfx_r322_pinned')
        pick(c, TRI)
        next_shot(c, TRI, baseline)
    # Force an intervening playback state for the processing callback.
    # This is a boundary test, not evidence that the ordinary UI enters it.
    with new() as c:
        baseline = prepare(c, NATIVE, 1)
        begin(c, 'button')
        note = record(c)
        assert c.key(PLAY) == PLAY and c.key(PLAY, UP) == PLAY
        for current in (4, 6):
            c.g.u8(MODE, current)
            protected(c, NATIVE, baseline)
        c.g.u8(MODE, 3)
        protected(c, CINE, baseline)
        complete(c, note, 1, CINE)
        next_shot(c, CINE, baseline)
    return 6


def ordinary_banks(c, source, target, raw):
    # C1 is native or a digital look (M9). C2 is the selected destination.
    c.choose({RAW: raw})
    c.pump(SETTLE)
    c.row(HDR, 0)
    c.row(5, 0)
    banks_ready(c, 1)
    banks.Camera.dial(c, C2)
    pick(c, target)
    desired = matrix(c)
    banks.Camera.dial(c, C1)
    pick(c, source)
    assert not call(c, 'gfx_r322_single') and not call(c, 'gfx_r322_pinned')
    assert c.task[RAW] == raw and call(c, 'gfx_r64_film_now') == source
    assert not call(c, 'gfx_pro_native_menus_get_jpeg_hdr')
    current = matrix(c)
    assert current != desired
    return current, desired


def ordinary_record(c, source, raw):
    c.g.put(JOB, bytes(4096))
    c.g.u8(JOB + 0x906, raw)  # same RAW attachment flag used by replay_marks
    assert not call(c, 'gfx_r64_photo', JOB), 'ordinary photograph forced onto the film base'
    check_job(c, JOB, source)


def preferences(c):
    return {row: c.row(row) for row in FIXED_MENU}


def stale_choices(c, saved, raw, frame):
    """A stale store may arrive without asking its gate first.

    The current UI must protect C2. Rendering still sees the native/digital
    C1 job, and neither path may store temporary JPEG values as the owner's.
    """
    g = c.g
    old = g.r8(MODE), g.r8(MENU)
    g.u8(MODE, frame)
    g.u8(MENU, int(frame == 5))
    try:
        assert call(c, 'gfx_r322_single') == CINE
        for item in (0x66, 0x119, 0x7E):    # image quality, RAW format and one-shot RAW
            assert call(c, 'gfx_r64_row_locked', 9, item), (frame, item)
        for group in (0x43A, 0x5E4, 0x5E5, 0x5E6):
            assert call(c, 'gfx_r64_row_locked', group, 1)
            assert call(c, 'gfx_pro_hook_menu_commit', group, 1) == 1
        for row, was in saved.items():
            value = 3 if row == HDR else int(not was)
            g.u32(OUT, 99)
            assert call(c, 'gfx_pro_hook_menu_pred', 9, 0x300+row, OUT) == 1
            assert g.w32(OUT) == 1, ('visible fixed row', frame, row, g.w32(OUT))
            assert call(c, 'gfx_pro_hook_menu_gate', 1, GROUP+row, value, OUT) == 1
            assert g.w32(OUT) == 0, ('stale gate allowed', frame, row, value)
            assert call(c, 'gfx_pro_hook_menu_commit', GROUP+row, value) == 1
            assert preferences(c) == saved, ('owner preference changed', frame, row)
            assert call(c, 'gfx_r322_single') == CINE, ('C2 film changed', frame, row)
            assert call(c, 'gfx_pro_native_menus_get_jpeg_hdr') == saved[HDR]
        assert c.task[RAW] == c.own[RAW] == raw
    finally:
        g.u8(MODE, old[0])
        g.u8(MENU, old[1])


def reverse_cases(new):
    count = 0
    for source in (NATIVE, DIGITAL):
        for raw in (0, 2):
            for method in ('dial', 'copy'):
                with new() as c:
                    before, desired = ordinary_banks(c, source, CINE, raw)
                    c.row(48, 4)
                    c.row(50, 3)
                    saved = preferences(c)
                    assert press(c, 'touch' if raw else 'button') == 1
                    assert not call(c, 'gfx_r64_quiet')
                    verify_copy(c, source, c.taken[-1])
                    if method == 'dial':
                        ordinary_record(c, source, raw)
                    assert call(c, 'gfx_pro_hook_menu_commit', FS, 0x25+CINE) == 1
                    switch(c, method)
                    stale_choices(c, saved, raw, 3)
                    c.raw(3)
                    stale_choices(c, saved, raw, 5)
                    assert call(c, 'gfx_r322_single') == CINE
                    if method == 'copy':
                        ordinary_record(c, source, raw)
                    for _ in range(2):
                        call(c, 'gfx_r64_refilm', JOB)
                        check_job(c, JOB, source)
                        assert not call(c, 'gfx_r64_quiet')
                        assert call(c, 'gfx_r64_film_now') == source
                        assert not call(c, 'gfx_pro_native_menus_get_jpeg_hdr')
                        assert matrix(c) == before
                        assert c.task[RAW] == raw
                    c.saved(JOB, ok=int(method == 'copy'))
                    c.free(1)
                    c.pump(SETTLE)
                    assert not call(c, 'gfx_r322_pinned') and call(c, 'gfx_r64_quiet')
                    check_job(c, JOB, source)
                    assert call(c, 'gfx_r64_film_now') == CINE
                    c.told()
                    next_shot(c, CINE, desired)
                    pick(c, NATIVE, source='quick')
                    verify_copy(c, NATIVE, c.task)
                    assert preferences(c) == saved and c.task[RAW] == c.own[RAW] == raw
                    assert call(c, 'gfx_pro_native_menus_get_jpeg_hdr') == saved[HDR]
                    count += 1
            with new() as c:
                _, desired = ordinary_banks(c, source, CINE, raw)
                c.deny = 1
                assert not press(c, 'button')
                c.pump(SETTLE)
                assert call(c, 'gfx_r64_quiet') and not call(c, 'gfx_r322_pinned')
                switch(c, 'dial')
                c.raw(3)
                c.pump(SETTLE)
                assert call(c, 'gfx_r322_single') == call(c, 'gfx_r64_film_now') == CINE
                next_shot(c, CINE, desired)
                count += 1
        # Nonphysical to nonphysical follows the established late selection.
        with new() as c:
            target = DIGITAL if source == NATIVE else NATIVE
            _, desired = ordinary_banks(c, source, target, 2)
            assert press(c, 'button') == 1
            ordinary_record(c, source, 2)
            switch(c, 'dial')
            c.raw(3)
            assert not call(c, 'gfx_r64_quiet') and not call(c, 'gfx_r322_single')
            call(c, 'gfx_r64_refilm', JOB)
            check_job(c, JOB, target)
            assert matrix(c) == desired and not call(c, 'gfx_pro_native_menus_get_jpeg_hdr')
            c.saved(JOB, ok=1)
            c.free(1)
            c.pump(SETTLE)
            assert not call(c, 'gfx_r322_pinned')
            count += 1
    return count


class SingleLoop(loop.Loop):
    def should(self):
        want = super().should()
        if self.ask('gfx_r322_single'):
            for key, val in loop.ROLLED.items():
                if key not in (loop.SIZE, loop.REVIEW, loop.REVIEW+1, loop.SHOWS_LAST, 0x79, 0xCE):
                    want[key] = val
            want.update({0x522: 0, 0x523: 0})
        return want


def ui_case(lib, ram, card, slot):
    """Run PLAY through the stock shooting chart without forcing a transition."""
    c = SingleLoop(lib, ram, card, slot, own={**loop.OWN, loop.SHOWS_LAST: 0,
        loop.PANEL: 0, loop.REVIEW: loop.REVIEW_OFF, loop.REVIEW+1: 0}).start()
    try:
        c.row(HDR, 0)
        banks_ready(c, 1)
        banks.Camera.dial(c, C1)
        assert c.ask('gfx_pro_hook_menu_commit', FS, 0x25+CINE) in (2, 3)
        c.ask('gfx_r64_wake')
        c.rest()
        baseline = matrix(c)
        c.case('PLAY while saving film JPEG')
        c.press()
        c.tap(loop.PLAY, 190, 40)
        c.run(240)
        assert len(c.task.photos) == 1 and c.task.saving == 1
        assert sum(line[1:3] == ('stock gets', hex(loop.PLAY)) for line in c.log) == 2
        assert (c.g.r8(MODE), c.g.r8(loop.NEXT)) == (3, 4)
        protected(c, CINE, baseline, loop.JOB)
        c.run(350)
        assert not c.task.saving and c.ask('gfx_r64_quiet') and not c.ask('gfx_r322_pinned')
        check_job(c, loop.JOB, CINE)
    finally:
        c.g.ok(lib.uc_close(c.g.uc))
        loop.Loop.last = None


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('card', type=Path)
    p.add_argument('--stock-ram', type=Path, required=True)
    p.add_argument('--lib', required=True)
    p.add_argument('--slot', choices=('a', 'b', 'ab'), default='ab')
    p.add_argument('--part', choices=('all', 'bank', 'adjacent', 'reverse', 'loop'), default='all')
    args = p.parse_args()
    if not __debug__:
        raise SystemExit('Assertions required')
    ram = args.stock_ram.read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        lib = library(args.lib, tmp)
        lib.uc_close.argtypes = [C.c_void_p]
        for slot in args.slot:
            @contextmanager
            def new():
                c = Stock(lib, ram, args.card, slot)
                try:
                    c.start()
                    c.pump(SETTLE)
                    yield c
                finally:
                    c.g.ok(c.release_guest())
            if args.part in ('all', 'bank'):
                n = bank_cases(new)
                print('PASS', slot, n, 'dial/copy cases, C1 to native and Tri-X, successful and failed saves', flush=True)
            if args.part in ('all', 'adjacent'):
                n = adjacent_cases(new)
                print('PASS', slot, n, 'direct change, lost completions, refusal, forced playback and next shot cases', flush=True)
            if args.part in ('all', 'reverse'):
                n = reverse_cases(new)
                print('PASS', slot, n, 'reverse paths, stale UI, original settings, rejects and ordinary changes', flush=True)
            if args.part in ('all', 'loop'):
                ui_case(lib, ram, args.card, slot)
                print('PASS', slot, 'PLAY queued during saving in the shooting UI loop', flush=True)


if __name__ == '__main__':
    main()

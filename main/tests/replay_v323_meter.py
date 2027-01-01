# SPDX-License-Identifier: GPL-2.0-only
"""V3.23 photo metering. Two different, offline tests of the shipped A/B code.

The first reuses the project menu adapter, including the original list, Q,
owner store and settings builder. The second reuses the asynchronous photo
UI fixture, where acceptance, rejection and missed replies are modelled.
Neither test models light, faces, the AE algorithm, the physical selector
or the shutter hardware. An actual spot exposure requires a camera test.
"""
import argparse
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests import replay_own_rows as menus
from tests import replay_bank_look as banks
from tests import replay_controls as keys
from tests.isp_guest import Guest, STOP, library
from tests.replay_menu_cancel import tables
from tests.roll_guest import (INPUT, READY, WAITS, SETTLE, S1, S2, DONE, UP, DIAL,
                              RAW, SIZE, SHAPE, MODE, MENU)

SHOOTING, PARENT, ITEM, PHOTOMETRY, FACE = 95, 9, 0x21, 0x400, 0x3fa
ROW, WORK, AT = 2, (0, 3, 1, 2), 0x5c
PRED, REFRESH = 0x02170F44, 0x01195BA0
KEEP, TAKE, CLOSED = 0x02153E7C, 0x02153ED0, 0x0213C8C0
UP_Z, DOWN_Z = keys.LARGER, keys.SMALLER


def recalc(c, step=None):
    if step is not None:
        c.value(DIAL, 1)
        c.g.u32(c.g.sym["s_step"], step)
    c.g.call(REFRESH, 0)
    return c.g.get(INPUT, 0x5d8)


def row(c, chosen, locked, *, face=False):
    g = c.g
    used = 0 if face else ROW if locked else chosen
    assert g.call(menus.READ, PHOTOMETRY, 0) == chosen, ("stored", chosen)
    assert (c.mark(PHOTOMETRY), c.used(AT)) == (used, WORK[used]), (
        "selection", chosen, locked, face, c.mark(PHOTOMETRY), c.used(AT))
    for group, item in [(PARENT, ITEM)] + [(PHOTOMETRY, i) for i in range(4)]:
        assert g.call(PRED, group, item) == (2 if face or locked else 0), (group, item, chosen, locked, face)
        if c.ours:
            assert g.call(g.sym["gfx_r64_row_locked"], group, item) == locked


def reference(new):
    """Control and candidate. Confirm list order from the menu itself.
    Compare the entire working record with a hand selection of SPOT.
    At 1.8x and 2x both pictures already have clarity neutralised.
    """
    for side in (False, True):
        c = new(side)
        c.choose(PHOTOMETRY, 0)
        recalc(c)
        c.move(1, SHOOTING, 0, 0)
        assert c.go(0x126)  # FOCUS BKT SETTING, last row of page 1
        c.move(4, 1, 1, 0)
        if side:  # our FOCUS STACK addition is beside FOCUS BKT
            assert c.cursor() == (PARENT, 0x312), c.cursor()
            c.move(4, 1, 1, 0)
        assert c.cursor() == (PARENT, ITEM), c.cursor()
        assert c.menu(0x16, c.page(), 0x25) == [(PHOTOMETRY, 0)]
        assert [c.menu(4, c.page(), 1) for i in range(4)] == [[(PHOTOMETRY, r)] for r in (1, 2, 3, 0)]
        c.menu(0x17, c.page(), 0x22)
    c, native = new(True), new(False)
    # Native control never loads our product. Apply the same zero clarity.
    native.choose(menus.CLEAR, 5)
    native.choose(PHOTOMETRY, ROW)
    point = recalc(native)
    for chosen in range(4):
        c.choose(PHOTOMETRY, chosen)
        before = recalc(c, 8)
        row(c, chosen, False)
        assert c.g.call(menus.CONVERT, PHOTOMETRY, chosen, 0, 3) == WORK[chosen]
        assert c.g.call(menus.CONVERT, PHOTOMETRY, WORK[chosen], 3, 0) == chosen
        snapshot = c.store()
        for step in (9, 10, 12, 9):
            after = recalc(c, step)
            row(c, chosen, True)
            assert after == before[:AT] + bytes([WORK[ROW]]) + before[AT+1:], ("other fields", step)
            assert after == point, ("manual vs automatic", [(hex(i),a,b) for i,(a,b) in
                              enumerate(zip(after,point)) if a != b][:18])
            assert c.store() == snapshot
        for selection in range(4):
            c.choose(PHOTOMETRY, selection)  # direct list commit must be blocked too
            row(c, chosen, True)
            assert c.store() == snapshot
        assert recalc(c, 8) == before and c.store() == snapshot
        row(c, chosen, False)
    return "list order, four originals, complete working copy matches native spot, only metering changes"


def face_quality(new):
    c = new(True)
    count = 0
    for chosen in range(4):
        c.choose(PHOTOMETRY, chosen)
        for quality in range(7):
            c.choose(0x43A, quality)
            pre = recalc(c, 8)
            snapshot = c.store()
            high = recalc(c, 9)
            possible = c.used(RAW) != 1
            assert bool(c.g.call(c.g.sym["gfx_r323_tele"])) == possible
            row(c, chosen, possible)
            assert (high == pre) == (chosen == ROW or not possible)
            assert c.store() == snapshot
            for face in (0, 1):
                c.choose(FACE, face)
                recalc(c, 9)
                assert c.mark(FACE) == face
                row(c, chosen, possible and face == 1, face=not face)
            recalc(c, 8)
            row(c, chosen, False)
            count += 1
    return f"{count} native quality × meter choices, face/eye on then off"


def menus_and_banks(new):
    c = new(True)
    n = 0
    for step in (8, 9):
        for op in (8, 9):
            c = new(True)
            c.choose(PHOTOMETRY, 3)
            recalc(c, step)
            menus.slot_of(c, ITEM)
            snapshot = c.store()
            c.menu(1, 4, 0x25)
            c.menu(4, 4, 1)
            assert (c.cursor() == (PARENT, ITEM)) == (step == 8)
            results = c.menu(op, 4, 1)
            if step == 9:
                assert not results and c.store() == snapshot
                row(c, 3, True)
            else:
                assert results == [(PHOTOMETRY, 0 if op == 8 else 2)]
                assert c.store() != snapshot
    # A stored spot selection in a different bank must not inherit the
    # previous bank's former multi/centre/average working value.
    for auto in (0, 1):
        c = new(True)
        g = c.g
        for position in range(5, 11):
            g.u8(banks.DIAL, position)
            g.u8(banks.AUTO, auto)
            g.u8(banks.AUTO+1, auto)
            g.call(menus.WRITE, 0x508, 1, 0)
            c.choose(0x43A, 1)
            c.choose(FACE, 1)
            chosen = (position - 5) % 4
            c.choose(PHOTOMETRY, chosen)
            recalc(c, 8)
            row(c, chosen, False)
            snapshot = c.store()
            recalc(c, 9)
            row(c, chosen, True)
            g.call(KEEP)
            c.choose(PHOTOMETRY, (chosen + 1) % 4)
            assert c.store() == snapshot
            recalc(c, 8)
            g.call(TAKE)
            g.run(CLOSED, STOP, (), 90_000_000)
            row(c, chosen, False)
            assert c.store() == snapshot
            n += 1
        # Rotate while the overlay is still selected. Verify the complete
        # owner store, including the auto and non-auto copies in every bank.
        all_banks = c.store()
        for start, end in ((5,7),(7,5),(8,6),(6,9),(9,10),(10,8)):
            g.u8(banks.DIAL, start)
            recalc(c, 9)
            row(c, (start-5)%4, True)
            g.u8(banks.DIAL, end)
            recalc(c, 9)
            row(c, (end-5)%4, True)
            recalc(c, 8)
            row(c, (end-5)%4, False)
            assert c.store() == all_banks
    return f"Q dial both ways, {n} C1-C6/auto-update/Q BACK checks and {n} live bank switches"


def to_edge(c, d, chosen=1):
    # Pre-existing HDR and already-neutral CLARITY must not mask a
    # crossover between two nonzero steps.
    c.store(PHOTOMETRY, chosen)
    c.clarity(0)
    c.renew()
    for _ in range(8):
        assert d.turn(UP_Z) == 3
    c.pump(SETTLE)
    assert c.ask("gfx_r64_zoom100") == 180
    settled(c, False)


def settled(c, active, *, face=False):
    c.told()
    selected = c.param.get(PHOTOMETRY, 0)
    wanted = 0 if face else WORK[ROW if active else selected]
    state = c.state()
    assert (c.g.r8(INPUT+AT), c.task[AT]) == (wanted, wanted), (
        selected, active, wanted, c.g.r8(INPUT+AT), c.task[AT], state)
    assert bool(c.ask("gfx_r64_row_locked", PHOTOMETRY, 0)) == active, (state, active)
    assert state.endswith(" SPOT") == active and "WAIT" not in state, state
    if face and c.ask("gfx_r323_tele"):
        assert state.endswith(" FACE AE"), state
    assert len(state) < 32


def queue(ui):
    c, d = ui()
    to_edge(c, d)
    controlled = 0
    for chosen in (0, 1, 2, 3):
        for hdr in (0, 3):
            c.store(PHOTOMETRY, chosen)
            c.menu(HDR=hdr)
            for direction, active, factor in [(UP_Z, True, 200), (UP_Z, True, 206),
                                               (DOWN_Z, True, 200), (DOWN_Z, False, 180)]:
                sent = c.sent_by(d.turn, direction)
                assert sent == int(factor == 180 or factor == 200 and direction == UP_Z), (factor, sent)
                assert c.ask("gfx_r64_zoom100") == factor
                settled(c, active)
                assert c.go() == 1
                assert c.taken[-1][AT] == WORK[ROW if active else chosen]
                assert c.param[PHOTOMETRY] == chosen
                controlled += 1
    # Several turns before the next idle UI step, no need to send a transient.
    n = c.sends
    for i in range(12):
        d.turn(UP_Z); d.turn(DOWN_Z)
    c.pump(SETTLE)
    assert c.sends == n
    settled(c, False)
    # The crossing is not undone by going on to the aperture function.
    d.turn(UP_Z); c.pump(SETTLE); settled(c, True)
    assert d.press() == 0
    settled(c, True)
    assert [d.press(), d.press()] == [1, "crop"]
    for face in (1, 0):
        c.store(FACE, face)
        c.renew(); c.pump(SETTLE)
        settled(c, not face, face=bool(face))
    # Loading another owner's spot and restoring a new non-spot must
    # not use the initial owner's value, even when the byte collides.
    for chosen in (2, 0, 3, 1):
        c.store(PHOTOMETRY, chosen)
        c.renew(); c.pump(SETTLE)
        settled(c, True)
        d.turn(DOWN_Z); c.pump(SETTLE); settled(c, False)
        d.turn(UP_Z); c.pump(SETTLE); settled(c, True)
    return f"{controlled} captures with HDR on/off, coalesced turns, face priority, owner changes"


def interruptions(ui):
    c, d = ui()
    to_edge(c, d)
    g = c.g
    # Half-press active: no request until key up, no old exposure, no replay.
    for direction in (UP_Z, DOWN_Z):
        c.key(S1)
        n, frames = c.sends, len(c.taken)
        assert c.half and d.turn(direction) == 3
        c.pump(1100)
        assert c.sends == n and c.key(S2) == 0 and c.again()
        c.key(S2, UP); c.key(S1, UP); c.pump(SETTLE)
        assert len(c.taken) == frames
        settled(c, direction == UP_Z)
    # Touch can bypass the incoming event queue and beat our wake.
    for direction in (UP_Z, DOWN_Z):
        n = len(c.taken)
        d.turn(direction)
        assert c.touch() == 0 and c.again()
        c.pump(SETTLE)
        assert len(c.taken) == n
        settled(c, direction == UP_Z)
        assert c.go() == 1
    # Still unready beyond the normal settings timeout, then retry.
    for direction in (UP_Z, DOWN_Z):
        g.u8(READY, 0)
        n = len(c.taken)
        d.turn(direction); c.pump(1600)
        assert not c.go() and not c.touch() and len(c.taken) == n
        g.u8(READY, 1); c.pump(SETTLE)
        settled(c, direction == UP_Z)
    # Three declines, and a missing completion both before and after accept.
    for direction in (UP_Z, DOWN_Z):
        c.refuse, n = 3, c.refused
        sends = c.sends
        at = c.now()
        d.turn(direction)
        ticks = []
        for _ in range(60):
            count = c.sends
            if not c.step(): break
            if c.sends != count: ticks.append(c.now()-at)
        assert len(ticks) == 4 and ticks[-1] < 100, ticks
        print("retry ticks after turn", ticks, flush=True)
        assert c.sends == sends+4 and c.refused == n+3, (direction, c.sends-sends, c.refused-n, c.state())
        settled(c, direction == UP_Z)
    for accepted in (False, True):
        for direction in (UP_Z, DOWN_Z):
            d.turn(direction)
            assert c.step() and len(c.sent) == 1
            if accepted: assert c.step()
            assert g.r8(WAITS) == 1-int(accepted)
            for handle in c.sent: g.call(0x0211FCB0, handle, DONE)
            c.answers.clear(); c.sent.clear(); g.u8(WAITS, 0)
            assert not c.touch()
            c.pump(SETTLE)
            settled(c, direction == UP_Z)
    return "both directions, half-down, touch, busy timeout, declined and missing replies"

def exclusions(ui):
    c, d = ui()
    to_edge(c,d)
    d.turn(UP_Z); c.pump(SETTLE); settled(c,True)
    # C changes, including a native RAW-only owner and natively lost crop.
    for field, value in ((0x52C,1),(0x58D,1),(SIZE,3),(RAW,1),(0,0x2c)):
        previous = c.own[field]
        c.own[field] = value
        c.renew(); c.pump(SETTLE)
        settled(c,False)
        c.own[field] = previous
        c.renew(); c.pump(SETTLE)
        settled(c,True)
    c.menu(DIAL=0)
    settled(c,False)
    c.menu(DIAL=1)
    settled(c,True)
    for output in (1,2,3,0):
        c.row(31,output)
        c.menu()
        assert c.ask('gfx_r31_applied') == output
        settled(c,not output)
    # Old guide 11 is not a crop. Only 14 is eligible and only at L 4:3.
    c.own[SIZE] = 0
    c.menu(DIAL=0)
    for value in (11,12,13,14,0,14):
        c.row(keys.SURROUND,value)
        c.menu()
        settled(c,value==14)
    for field, value in ((SIZE,1),(SHAPE,1)):
        c.own[field] = value
        c.renew(); c.pump(SETTLE)
        settled(c,False)
        c.own[field] = 0
        c.renew(); c.pump(SETTLE)
        settled(c,True)
    # A real but lower-ratio front crop takes priority over the old 14.
    c.menu(DIAL=1)
    d.turn(DOWN_Z); c.pump(SETTLE); settled(c,False)
    c.row(keys.SURROUND,0)
    # GF63 -> equivalent 100. A change of aspect can drop below floor.
    c.g.put(0x0552803a,b'GF63mmF2.8 R WR\0')
    c.menu(DIAL=2)
    for _ in range(18):
        d.turn(UP_Z)
    c.pump(SETTLE)
    assert c.ask("gfx_r64_frame") == 5792, c.state()
    settled(c,True)
    c.own[SHAPE]=1
    c.renew(); c.pump(SETTLE)
    assert c.ask("gfx_r64_frame")==0
    settled(c,False)
    c.menu(DIAL=5)
    assert c.ask("gfx_r64_frame")==5792
    settled(c,True)
    c.g.put(0x0552803a,b'GF80mmF1.7 R WR\0')
    c.key(3); c.pump(SETTLE)
    settled(c,False)
    return "35 mm, output modes, movie exclusion, RAW-only, old crop vs guide, live prime floor and lens swap"


def films(ui):
    from tests.replay_roll import Stock, WAYS, press, of_roll, PLAY, JOB
    from tests.replay_v30 import menu, LOAD, EXIT, CONFIRM, FILM, FORMAT, DATE, ROLL
    from tests.replay_v322_film import pick, verify_copy, REAL

    class Photo(Stock):
        def _settings(self, *_):
            rc = super()._settings()
            self.g.u8(INPUT+AT,WORK[self.param.get(PHOTOMETRY,0)])
            return rc
        def ask(self,name,*args):
            return self.g.call(self.g.sym[name],*args)

    c = ui(Photo)
    c.param[PHOTOMETRY]=3
    c.g.u32(c.g.sym["s_step"],9)
    c.renew(); c.pump(SETTLE)
    settled(c,True)
    for i,film in enumerate(sorted(REAL)):
        pick(c,film,source="menu" if i%2 else "quick")
        settled(c,True)
        verify_copy(c,film,c.task)
        assert press(c,WAYS[i%len(WAYS)])==1
        assert c.taken[-1][AT]==WORK[ROW] and not c.taken[-1][RAW]
        c.develop()
        c.pump(SETTLE)
    assert len(REAL)==52
    pick(c,12)
    for early in (True,False):
        menu(c,(FILM,8),(FORMAT,6),(DATE,2),(ROLL,LOAD))
        assert c.roll() and c.roll()>>24==8 and not c.ask('gfx_r323_tele')
        assert not c.key(PLAY) and not c.key(PLAY,UP)
        assert not c.ask('gfx_r64_row_locked',PHOTOMETRY,0)
        assert c.task[AT]==WORK[3]
        assert c.photo(ok=0) and c.frames()==0
        for _ in range(1 if early else 8):
            assert c.photo() and of_roll(c.taken[-1],fine=True)
            assert c.taken[-1][AT]==WORK[3]
        if early:
            menu(c,(ROLL,EXIT)); menu(c,(ROLL,CONFIRM))
        c.pump(SETTLE)
        assert not c.roll() and c.ask('gfx_r322_single')==12
        assert c.key(PLAY)==PLAY and c.key(PLAY,UP)==PLAY
        verify_copy(c,12,c.task)
        settled(c,True)
    pick(c,0)
    settled(c,True)
    c.g.u32(c.g.sym["s_step"],8)
    c.key(3); c.pump(SETTLE); settled(c,False)
    return "52 physical emulsions, 7 release paths, early and full roll end, failed writes and playback"

def fallback(ui):
    """Synthetic refusals by the two stock menu services; no light model.
    The full native conversion for legal cases has a separate comparator."""
    c,d=ui()
    to_edge(c,d,3)
    block=[None]
    calls=[]
    def allow(group,item,*_):
        if (group,item)==(PARENT,ITEM):
            calls.append('availability')
            if block[0]=='availability':return 2
    def convert(group,choice,src,dst):
        if (group,choice,src,dst)==(PHOTOMETRY,ROW,0,3):
            calls.append('conversion')
            if block[0]=='conversion':return 0
    c.files._on(PRED,allow)
    c.files._on(menus.CONVERT,convert)
    for choice in (0,1,2,3):
        c.store(PHOTOMETRY,choice)
        c.renew();c.pump(SETTLE)
        for failure in ('availability','conversion'):
            calls.clear()
            block[0]=failure
            n=c.sends
            assert d.turn(UP_Z)==3
            c.pump(SETTLE)
            assert failure in calls and c.sends==n+1,(failure,calls)
            assert c.state().endswith(' STD AE'),c.state()
            settled(c,False)
            assert c.pump(1000)==[] and c.sends==n+1
            assert c.go()==1
            assert c.taken[-1][AT]==WORK[choice] and c.notes[-1][0]==5824
            block[0]=None
            c.renew(); c.pump(SETTLE)
            settled(c,True)
            assert d.turn(DOWN_Z)==3
            c.pump(SETTLE)
            settled(c,False)
            assert c.param[PHOTOMETRY]==choice
    return "eight simulated inhibition or conversion failures, STD AE preserved stock settings until refresh"


def crossings(ui):
    """Race the dial against the settings task using physical and list dispatch.
    Every accepted shot must have both the intended window AND its meter.
    Count misses separately, then require one deliberate, settled exposure.
    """
    from itertools import product
    c,d=ui()
    to_edge(c,d,3)
    counts = [0,0]
    ready_frames = 0
    def fire(kind,active,case,require=False):
        expected = (5824,WORK[ROW]) if active else (6464,WORK[c.param[PHOTOMETRY]])
        nr=len(c.taken)
        result=(c.touch if kind else c.go)()
        c.pump(SETTLE)
        assert result in (0,1) and len(c.taken) == nr+result, (case,result,len(c.taken)-nr)
        assert not require or result, ("miss after settling",case,c.state(),c.box())
        if result:
            pair = (c.notes[-1][0],c.taken[-1][AT])
            assert pair==expected, ("stale",case,pair,expected,c.state())
        settled(c,active)
        return result
    def move(active):
        assert d.turn(UP_Z if active else DOWN_Z)==3
    def advance(n):
        for j in range(n):
            if not c.step():break
    # Start each combination from a known stable view. A physical press
    # and a touch use different paths through the camera fixture.
    tele=False
    for chosen in (0,1,2,3):
        c.store(PHOTOMETRY,chosen)
        c.renew(); c.pump(SETTLE)
        for kind,reverse,stage in product((0,1),(False,True),range(4)):
            for target in (True,False):
                case=(chosen,kind,reverse,stage,target)
                if tele==target:
                    move(not tele);tele=not tele
                    c.pump(SETTLE);settled(c,tele)
                move(target)
                advance(stage)
                if reverse:
                    move(not target)
                    advance(3-stage)
                tele=target!=reverse
                counts[fire(kind,tele,case)]+=1
                ready_frames+=fire(1-kind,tele,case,True)
                assert c.param[PHOTOMETRY]==chosen
    assert sum(counts)==128 and ready_frames==128 and all(counts),counts
    return (f"{sum(counts)} crossing races, {counts[1]} aligned exposures, {counts[0]} held, "
            f"{ready_frames} deliberate subsequent exposures, no delayed full press")


def wake_spot(ui):
    """Blank the displays at both sides. Also toggle finder detection
    while metering, which can independently refresh the working copy."""
    from tests.replay_v322_q import Q
    c,d=ui()
    to_edge(c,d,3)
    cycles=0
    for owner in (0,1,2,3):
        c.store(PHOTOMETRY,owner)
        c.renew(); c.pump(SETTLE)
        for on in (True,False):
            d.turn(UP_Z if on else DOWN_Z)
            c.pump(SETTLE)
            settled(c,on)
            for eye in (0,1):
                c.look(eye)
                c.pump(SETTLE)
                settled(c,on)
                count=len(c.taken)
                assert not c.dark()
                assert c.key(Q)==0
                c.pump(10)
                c.key(Q,UP); c.pump(SETTLE)
                assert c.dark()
                c.key(S1); c.key(S1,UP); c.pump(SETTLE)
                assert not c.dark() and len(c.taken)==count
                settled(c,on)
                assert c.param[PHOTOMETRY]==owner
                assert c.go()==1 and c.taken[-1][AT]==WORK[ROW if on else owner]
                assert c.notes[-1][0]==(5824 if on else 6464)
                cycles+=1
    return f"{cycles} Q blank, eye and half-wake cycles at 1.8x/2x, meter and window agree"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("card", type=Path)
    ap.add_argument("--stock-ram", type=Path, required=True)
    ap.add_argument("--lib", required=True)
    ap.add_argument("--slot", default="ab", choices=["a", "b", "ab"])
    ap.add_argument("--part", default="reference,face_quality,menus_and_banks,queue,interruptions,exclusions,films,crossings,wake_spot,fallback")
    args = ap.parse_args()
    if not __debug__: ap.error("assertions must be enabled")
    ram = args.stock_ram.read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        lib = library(args.lib, tmp)
        for slot in args.slot:
            cams = {}
            def new(ours=True):
                if ours not in cams:
                    cams[ours] = (menus.Camera(lib, ram, args.card, slot, tables(ram, args.card))
                                  if ours else menus.Camera(lib, ram))
                    return cams[ours]
                return cams[ours].again()

            def ui(cls=keys.Camera):
                c = cls(lib, ram, args.card, slot)
                c.start()
                if cls is not keys.Camera: return c
                d = keys.Dial(c, Guest(lib, ram, bytes(0x72000), None))
                assert [d.press(), d.press()] == [1, "crop"]
                return c, d

            for name in args.part.split(","):
                fn = globals()[name]
                result = fn(new if fn in (reference, face_quality, menus_and_banks) else ui)
                print("PASS", slot, name, result, flush=True)
            cams.clear()

if __name__ == "__main__":
    main()

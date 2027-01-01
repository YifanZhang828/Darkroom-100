# SPDX-License-Identifier: GPL-2.0-only
"""Q in photo view, two independent UI models on the packaged photo slots.
Loop runs the native UI chart and reaches the Fn dispatcher on down.
Camera models the independent key-up dispatch. The native action is a spy,
not a simulation of drawing Quick Menu or lighting physical displays.
"""
import argparse
import struct
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.replay_controls import Camera, FN, PLACE, VIEW_MODE, IN_ECO, HDMI, HALF, REDRAW
from tests.replay_loop import Loop, SHOWS_LAST, OWN, PANEL
from tests.roll_guest import S1, UP, INPUT, SCREEN, MODE, MENU, KEYS, NEXT, SETTLE, BACK
from tests.isp_guest import library
from tests.card_files import TICK

Q, F2, REPEAT, QR, FR = FN[11], FN[1], 0x400, 53, 47


def full(make):
    n = 0
    for view in range(5):
        c = make(own={**OWN, SHOWS_LAST: 0, PANEL: view}).start()
        g, passed = c.g, []
        # Identical to the handoff observation in replay_controls.
        c.files._on(0x020DEBCC, lambda *_: (passed.append((g.r8(PLACE), c.t)), 1)[1])
        def events():
            return [int(r[4],16) for r in c.log if r[1:3] == ('stock gets',hex(Q))]
        def released():
            assert not c.call(0x01158E40, Q) and not c.ask('gfx_r322_q_fn',11)
        assert not c.row(QR) and not c.row(FR)
        for ms in (10, 80, 360, 490, 500, 510, 900, 1800):
            n += 1
            c.case('key',view,ms)
            passed.clear()
            start = c.t
            c.tap(Q,0,ms)
            for at in range(170,ms,170):
                c.at(at,lambda: c.post(Q|REPEAT))
            if ms >= 500:
                c.run(520)
                assert passed == [(11,start+500)], (view,ms,passed)
                c.rest()
                assert not c.sends and passed == [(11,start+500)]
                assert events() == [0,UP], (ms,events())
            else:
                c.rest(dark=1).verdict(1)
                assert len(c.sends)==1 and not passed and events()==[0,UP], (ms,c.sends,passed,events())
                assert c.ask('gfx_r64_dark')
                released()
                if ms == 10:
                    c.tap(Q)
                    c.rest()
                    assert events() == [0,UP] and not passed
                elif ms == 80:
                    c.post(S1); c.focus(); c.post(S1|UP); c.rest()
                else:
                    c.press(half=ms-350)
                    assert not c.rest().verdict(2)
            released()
            assert c.param[0x678] == view
        c.case('native Q',view); c.row(QR,1)
        passed.clear(); t=c.t; c.tap(Q); c.rest()
        assert events()==[0,UP] and passed==[(11,t)] and not c.sends
        c.row(QR,0)
        c.case('F2 follows its own assignment',view)
        passed.clear(); c.tap(F2); c.rest()
        assert [v for v,_ in passed]==[1]
        c.row(FR,5); c.tap(F2); c.rest(dark=1)
        c.tap(Q); c.rest()
        assert [v for v,_ in passed]==[1]
        released()
        n+=2
    return n


class Late(Camera):
    """Simulate the press surviving until key-up before Fn is granted."""
    failed_queue = failed_timer = False
    def _post(self,m,*a):
        if self.failed_queue and self.g.w32(m+4)==0x5155:
            return 1
        return super()._post(m,*a)
    def _timer(self,ms,again,cb,where):
        if self.failed_timer and cb==self.g.sym['q_tick']:
            return 1
        return super()._timer(ms,again,cb,where)


def late(make):
    c=make(); c.start()
    g=c.g
    cases=0
    for eye in (1,0):
        for view in range(5):
            c.view(view); c.look(eye); c.pump(SETTLE)
            for ticks in (2,20,48,49,51,99,430):
                cases+=1
                before=c.used()
                counts=(len(c.ran),len(c.drawn),c.sends)
                assert c.key(Q)==0
                c.pump(ticks)
                c.key(Q,UP); c.pump(SETTLE)
                assert not c.down(Q)
                if ticks<49:
                    assert c.dark() and len(c.ran)==counts[0]
                    assert c.drawn[counts[1]:]==REDRAW and c.sends==counts[2]+1
                    c.key(S1); c.key(S1,UP); c.pump(SETTLE)
                else:
                    assert c.ran[counts[0]:]==[11] and c.sends==counts[2]
                c.told()
                assert c.used()==before and c.param[VIEW_MODE]==view
    c.view(2);c.look(1);c.pump(SETTLE)
    def direct():
        nonlocal cases
        cases+=1
        before=len(c.ran)
        assert c.key(Q)==Q and c.key(Q,UP)==Q
        assert c.ran[before:]==[11] and not c.down(Q) and not c.dark()
    def setview(code):
        g.put(SCREEN,struct.pack('<H',code))
    for code in (0x456,0x45c,0x400,0x417,0x112,0x208):
        setview(code);direct()
    setview(0)
    for where,v in ((MODE,4),(MODE,5),(MODE,6),(MENU,1),(NEXT,4),(HALF,1),(INPUT+IN_ECO,1)):
        old=g.r8(where);g.u8(where,v);direct();g.u8(where,old)
    old=g.w32(KEYS);g.u32(KEYS,old|0x04000000);direct();g.u32(KEYS,old)
    c.row(QR,1);direct();c.row(QR,0)
    for code in (0x456,0x45c,0x208):
        assert c.key(Q)==0
        setview(code);c.pump(75);c.key(Q,UP);c.pump(30)
        assert not c.dark() and not c.down(Q)
        setview(0);cases+=1
    for key in (S1,BACK):
        sz=len(c.ran)
        c.key(Q);c.key(key);c.key(key,UP);c.key(Q,UP);c.pump(80)
        assert not c.dark() and not c.down(Q) and len(c.ran)==sz
        cases+=1
    c.failed_queue=True
    sz=len(c.ran)
    for delay in (8,59):
        c.key(Q);c.pump(delay);c.key(Q,UP);c.pump(SETTLE)
        assert not c.dark() and not c.down(Q) and len(c.ran)==sz
        cases+=1
    c.failed_queue=False;c.failed_timer=True
    c.key(Q);c.pump(120);c.key(Q,UP);c.pump(SETTLE)
    assert c.ran[sz:]==[11] and not c.dark() and not c.down(Q)
    # Unsigned 10 ms clock wraps mid-gesture. Disable the timer in this
    # lightweight model alone because it does not model timer wrap.
    for gap in (8,100):
        g.u32(TICK,0xfffffff8)
        c.raw(Q);g.u32(TICK,gap);sz=len(c.ran)
        c.key(Q,UP);c.pump(SETTLE)
        if gap<10:
            assert c.dark() and len(c.ran)==sz
            c.key(Q);c.key(Q,UP);c.pump(SETTLE)
        else:
            assert c.ran[sz:]==[11]
        assert not c.dark() and not c.down(Q)
        cases+=1
    c.failed_timer=False
    # A second gesture starts before the first timer expires.
    c.key(Q);c.key(Q,UP);c.pump(0);assert c.dark()
    c.key(Q);c.key(Q,UP);c.pump(0);assert not c.dark()
    sz=len(c.ran);c.key(Q);c.pump(80);c.key(Q,UP);c.pump(SETTLE)
    assert c.ran[sz:]==[11] and not c.down(Q) and not c.dark()
    g.u8(INPUT+HDMI,1);c.key(Q);c.key(Q,UP);c.pump(SETTLE)
    assert not c.dark() and not c.down(Q) and c.box()=='DISPLAYS OFF: NOT WITH HDMI'
    return cases+3


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('card',type=Path)
    ap.add_argument('--slot',default='ab')
    ap.add_argument('--stock-ram',type=Path,required=True)
    ap.add_argument('--lib',required=True)
    a=ap.parse_args()
    ram=a.stock_ram.read_bytes()
    with tempfile.TemporaryDirectory() as d:
        lib=library(a.lib,d)
        for slot in a.slot:
            for kind,run,cls in [('loop',full,Loop),('up',late,Late)]:
                count=run(lambda **kw: cls(lib,ram,a.card,slot,**kw))
                print('PASS',slot,kind,count,'Q/F2 cases',flush=True)
if __name__=='__main__': main()

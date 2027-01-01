#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""IANA civil time vs. actual camera date label routine and full Bayer stamp in each slot."""
import argparse
import datetime as dt
import os
from pathlib import Path
import tempfile
from zoneinfo import ZoneInfo
import numpy as np
from zone_test import ZONES, LETTERS, SHIFTS, UTC, transition, marks
from tests.isp_guest import Guest, library
from tests.photo_guest import Camera, JOB, LINE, HEIGHT, roll_word

def offsets(shift):
    return ('-' if shift < 0 else '+') + f'{abs(shift)//60:02}:{abs(shift)%60:02}'


def labels(g):
    n, codes = 0, set()
    base, out = 0x8010000, 0x8020000
    def label(raw, offset, idx):
        g.put(base+0x3384, raw.encode() + b'\0')
        g.put(base+0x5e36, offset.encode() + b'\0')
        g.put(out-2, b'!'*25)
        ok = g.call(g.sym['date_label'], base, idx, out)
        assert g.get(out-2, 2) == g.get(out+21, 2) == b'!!'
        return g.get(out, 21).rstrip(b'\0').decode() if ok else None
    for idx, name in enumerate(ZONES, 1):
        city = ZoneInfo(name)
        moments = [dt.datetime(2024,2,29,23,59,tzinfo=UTC),dt.datetime(2026,12,31,23,50,tzinfo=UTC),
                   dt.datetime(2026,1,1,0,0,tzinfo=UTC),dt.datetime(2027,7,1,18,55,tzinfo=UTC)]
        for year in (2025,2026,2027,2028,2030):
            t = dt.datetime(year, 1, 1, tzinfo=UTC)
            for _ in range(53):
                end = t + dt.timedelta(days=7)
                if t.astimezone(city).utcoffset() != end.astimezone(city).utcoffset():
                    boundary = transition(t, end, city)
                    moments += [boundary + dt.timedelta(minutes=m) for m in (-1,0,1)]
                t = end
        for instant in moments:
            d = instant.astimezone(city)
            code = LETTERS.get(name,d.tzname())
            want = d.strftime('%Y.%m.%d %H:%M ')+code
            for shift in SHIFTS:
                time = (instant+dt.timedelta(minutes=shift)).strftime('%Y:%m:%d %H:%M:%S')
                got = label(time, offsets(shift), idx)
                assert got == want, (idx,name,instant,shift,got,want)
                n += 1
                codes.add(code)
    good = '2026:01:01 00:02:00'
    for time,offset,zone in [(good,'+00:00',0),(good,'+00:00',28),(good,'+14:01',1),
                             ('2025:02:29 10:00:23','+08:00',2),(good,'?',4),('2026:12:01 24:00:00','+00:00',1)]:
        assert label(time,offset,zone) is None
    print('  PASS',n,'ARM/IANA comparisons,',len(codes),'zone names, 6 invalid inputs',flush=True)


def imprints(g,h,slot):
    # Lock a city at exposure, change the selector before processing and
    # compare every output sample. Check three- and four-letter imprints.
    cases = [(2,1,2,'2026:12:31 19:04:05','+00:00'),(25,3,12,'2026:07:26 16:33:05','+08:00'),
             (2,5,13,'2026:07:26 23:59:05','-04:00'),(25,4,18,'2026:11:01 06:02:05','+00:00'),
             (2,6,6,'2026:03:04 23:21:05','+08:00')]
    dark = np.full((HEIGHT,LINE), marks.BLACK, np.uint16)
    h.host_lens(0, (marks.C.c_uint32 * 31)())
    for film,fmt,zone,time,offset in cases:
        shape=marks.SHAPE_OF[fmt]
        roll = roll_word(film,fmt) | ((zone-1)<<10)
        win = 9552 if fmt==1 else 0
        original = bytearray(marks.record(shape))
        original[0x3384:0x3384+19] = time.encode()
        original[0x5e36:0x5e36+6] = offset.encode()
        expected = dark.copy()
        assert h.host_date(marks.ptr(expected),bytes(original),roll,win,marks.BLACK,film>=25) == 1
        raw = g.expose(dark,shape=shape,dr=1,more=100,time=time,zone=offset)
        g.note(roll=roll)
        g.u32(g.sym['g_r64_roll'],0)
        assert g.kept() == (film, marks.DATE, 0)
        g.develop()
        assert g.kept() == (film, marks.DATE, marks.DATE) and not g.call(g.sym['gfx_r64_unmarked'], JOB)
        assert (g.raw[:71] == 0x5a5a).all() and (g.raw[71+HEIGHT:] == 0x5a5a).all()
        assert np.array_equal(raw,expected)
        diff=np.count_nonzero(expected!=dark)
        assert diff > 10000
        print('  PASS',slot,ZONES[zone-1],time,offset,fmt,diff,'changed samples, full plane exact',flush=True)
        g.finish()


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("card",type=Path)
    ap.add_argument("--slot",default="ab")
    ap.add_argument("--only",choices=('labels','imprints'))
    a=ap.parse_args()
    ram=Path(os.environ['GFX_STOCK_RAM']).read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        uc=library(os.environ['UNICORN_LIB'],tmp)
        h=marks.host(tmp)
        for slot in a.slot:
            print('slot',slot,flush=True)
            if a.only != 'imprints':
                g=Guest(uc,ram,b'',a.card,slot)
                labels(g)
                g.ok(uc.uc_close(g.uc))
            if a.only != 'labels':
                g=Camera(uc,ram,a.card,slot)
                imprints(g,h,slot)
                g.ok(uc.uc_close(g.uc))
    print('PASS')
if __name__=='__main__': main()

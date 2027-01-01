#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Independent IANA civil-time oracle for actual C imprint text and stroke coverage."""
import ctypes as c
import datetime as dt
from pathlib import Path
import re
import sys
import tempfile
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'main'))
from tests import replay_marks as marks

UTC = dt.timezone.utc
ZONES = ('Etc/GMT','Asia/Shanghai','Asia/Hong_Kong','Asia/Taipei','Asia/Singapore','Asia/Tokyo',
         'Asia/Seoul','Asia/Bangkok','Asia/Kolkata','Asia/Kathmandu','Asia/Dubai',
         'Europe/London','Europe/Paris','Europe/Berlin','Europe/Rome','Europe/Madrid','Europe/Athens',
         'America/New_York','America/Toronto','America/Chicago','America/Denver','America/Los_Angeles',
         'America/Phoenix','America/Anchorage','Pacific/Honolulu','Australia/Sydney','Pacific/Auckland')
# IANA abbreviates some fixed zones numerically. The imprint uses the
# explicitly requested letters, while the time still comes from ZoneInfo.
LETTERS = {'Asia/Singapore':'SGT','Asia/Bangkok':'ICT','Asia/Kathmandu':'NPT','Asia/Dubai':'GST'}
SHIFTS = [-720, -480, -210, 0, 60, 330, 345, 480, 570, 765, 840]


def transition(left,right,tz):
    start=left.astimezone(tz).utcoffset()
    assert start!=right.astimezone(tz).utcoffset()
    while (right-left).total_seconds() > 60:
        middle=left+dt.timedelta(minutes=int((right-left).total_seconds()//120))
        if start == middle.astimezone(tz).utcoffset():
            left=middle
        else:
            right=middle
    return right


def run(h):
    assert __debug__
    ztext=(ROOT/'main/payload/src/r64_zones.inc').read_text()
    assert tuple(re.findall(r'/\* ([^ ]+/[^ ]+) \*/',ztext))==ZONES
    counts=[0,0,0]
    codes=set()
    guard=(c.c_char*25)()
    p=c.cast(c.byref(guard,2), c.c_void_p)
    fn=h.host_clock
    fn.argtypes=[c.c_char_p,c.c_char_p,c.c_uint,c.c_void_p,c.c_uint]
    fn.restype=c.c_uint
    def check(time,shift):
        local=time+dt.timedelta(minutes=shift)
        t=local.strftime('%Y:%m:%d %H:%M:%S').encode()
        z=('%s%02d:%02d' % ('-' if shift<0 else '+', abs(shift)//60, abs(shift)%60)).encode()
        out=time.astimezone(tz)
        code=LETTERS.get(name, out.tzname())
        codes.add(code)
        expected=out.strftime('%Y.%m.%d %H:%M ')+code
        guard.raw=b'!'*25
        assert fn(t,z,idx,p,21)==1
        got=bytes(guard)[2:-2].rstrip(b'\0').decode()
        assert got==expected, (idx,name,t,z,got,expected)
        assert bytes(guard)[:2]==bytes(guard)[-2:]==b'!!'
        counts[0]+=1
    for idx,name in enumerate(ZONES,1):
        tz=ZoneInfo(name)
        for year in range(2010,2051):
            for month in range(1,13):
                a=dt.datetime(year,month,1,tzinfo=UTC)
                b=dt.datetime(year+(month==12),month%12+1,1,tzinfo=UTC)
                for x,offset in enumerate(SHIFTS):
                    check(a+dt.timedelta(hours=x*2,minutes=59,seconds=59),offset)
                    check(b-dt.timedelta(minutes=x+1),offset)
                if a.astimezone(tz).utcoffset()!=b.astimezone(tz).utcoffset():
                    at=transition(a,b,tz)
                    counts[1]+=1
                    for delay in (-3660,-61,-60,-1,0,1,60,3599,3600):
                        for offset in (-480,0,345,480,840):
                            check(at+dt.timedelta(seconds=delay),offset)
                            counts[2]+=1
        # Each possible minute on one leap day. Check 00:00 and 23:59.
        for i in range(1440):
            check(dt.datetime(2028,2,29,tzinfo=UTC)+dt.timedelta(minutes=i),SHIFTS[i%len(SHIFTS)])
    print(f'PASS {len(ZONES)} zones, 2010..2050, {counts[0]} labels match IANA local minutes and specified letters. '
          f'{counts[1]} clock changes, {counts[2]} edge samples.')
    for idx,cap in [(0,21),(28,21),(255,21),(1,0),(12,20),(27,20)]:
        guard.raw=b'!'*25
        assert not fn(b'2026:01:01 00:00:00',b'+00:00',idx,p,cap) and guard.raw==b'!'*25
    letters=sorted(set(''.join(codes)))
    strokes=set()
    for ch in letters:
        mask=bytes(h.host_stroke(ord(ch),x,y) <= 64 for y in range(0,160,3) for x in range(0,96,3))
        assert mask.count(1)>130 and mask not in strokes, (ch,mask.count(1))
        strokes.add(mask)
    assert all(h.host_stroke(ord(':'),24,y)==0 for y in (47,113)) and h.host_stroke(ord(':'),24,80)>64
    print('PASS invalid ID, short buffer, guard bytes, two colon dots, unique glyphs for', ''.join(letters))
    print('Imprints:', ' '.join(sorted(codes)))


if __name__=='__main__':
    if not __debug__: raise SystemExit('Python assertions required')
    with tempfile.TemporaryDirectory() as d:
        run(marks.host(d))

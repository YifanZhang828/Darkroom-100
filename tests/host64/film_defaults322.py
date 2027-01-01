#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Export V3.30 single-shot film parameters after checking the embedded tables.

Only design parameters are shown. Actual ISO, sensor response and the
perceptual colour of a particular photographic print cannot be inferred.
"""
import argparse
import csv
import io
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'main' / 'tests'))
from film31 import BW, DELTA, EV, FILMS, REAL, SPEED  # noqa: E402

HEADER = (
    '片号', '片名', '类型', 'EI 参考', '白平衡参照 K', 'HDR 余量 EV', '中段斜率',
    '精细颗粒幅度（模型）', '半径 μm（模型）', '染料噪声 %', '颗粒活动量 Q10',
    '亮部红晕系数', '135 可选张数', '120 可用', '记录', '冲洗', '附加滤镜', 'ISO',
)


def rows(src=ROOT / 'main' / 'payload' / 'src'):
    def read(name):
        return (src / name).read_text(encoding='utf-8')

    stocks = json.loads((Path(__file__).parent / 'profiles.json').read_text(encoding='utf-8'))['profiles']
    names = re.findall(r'^"([^"]+)",$', read('r64_film_names.inc'), flags=re.M)
    assert len(names) == len(stocks) == 61
    assert {p['id'] for p in stocks if p.get('model')} == REAL
    assert [p['name'] for p in stocks] == names
    # Slot zero has no film profile. The test fixture reserves it for
    # the normal 3 EV fallback. Film IDs run from 1 through 61.
    assert tuple(map(int, read('r64_ev.inc').splitlines()[1].split(','))) == (0, *EV[1:])
    entries = read('r31_develop.c') + '\n' + read('r31_extra_develop.inc')
    ratings = re.findall(r'^\s*\[(\d+)\]\s*=\s*\{\s*(\d+),', entries, flags=re.M)
    assert len(ratings) == 52
    assert {int(i): int(v) for i, v in ratings} == {i: SPEED[i] for i in REAL}
    intensity = re.findall(r'film\s*==\s*(\d+)u\s*\?\s*(\d+)u', read('r64.h'))
    halo = {int(i): int(v) for i, v in intensity}
    assert halo == {46: 129, 47: 181, 12: 218}
    assert 'film == 12u || film - 18u < 7u' in read('r322_balance.h')
    mask = dict(FILMS)
    assert set(mask) == REAL.difference({5, *range(17, 25)})
    grains = read('r31_texture.inc').splitlines()[1:]
    colour = read('r31_cine_grain.inc').splitlines()[1:]
    roll = read('r64_stock.inc').splitlines()[1:]
    assert len(grains) == 52 and len(colour) == 9 and len(roll) == 43
    result = []
    for film in sorted(REAL):
        p = stocks[film - 1]
        assert film == p['id'] and p['ev100'] == EV[film] and 100 <= EV[film] <= 300
        assert p['format135'] == [n for b, n in ((1, 24), (2, 36)) if mask.get(film, 0) & b]
        assert p['format120'] == bool(mask.get(film, 0) & 4)
        strength, radius, dye = (p[k] for k in ('code_x100', 'radius_um_x100', 'chroma_pct'))
        triplet = f'{strength},{radius},{dye}'
        assert (dye == 0) == (film in BW)
        if film in mask:
            assert ('{%d,%d,0x%08xu,%s,%d,%d},' %
                    (film, mask[film], p['model'], triplet, EV[film], p['contrast_ppm'])) in roll
        else:
            assert ('{%s,1,0,0}, /* %s */' % (triplet, p['name'])) in colour
        assert ('[%d]={%d,%d}, /* %s */' %
                (film, p['radius_delta'], p['activity_q10'], p['tag'])) in grains
        assert p.get('halation', 0) == halo.get(film, 0)
        wb = 3200 if film in {12, *range(18, 25)} else 5500
        assert p['light_k'] == (0 if film in BW else wb)
        assert p['name'][0].isalpha()
        result.append((
            film, p['name'], '黑白' if film in BW else '彩色', SPEED[film], wb,
            f'{EV[film]/100:.2f}', f"{p['contrast_ppm']/1e6:.6f}",
            f'{strength/100:.2f}', f'{radius/100:.2f}', dye, p['activity_q10'],
            halo.get(film, 0), ' 或 '.join(map(str, p['format135'])) or '无',
            '是' if p['format120'] else '否', '仅 JPG（与整卷同档）', '标准', '关闭', '可调',
        ))
    assert sum(r[4] == 3200 for r in result) == 8
    assert len({r[1] for r in result}) == len(result) == 52
    assert len({(r[5], r[7], r[8], r[9], r[10]) for r in result}) == 52
    assert all(len(r) == len(HEADER) for r in result)
    return result


ROLL_HEADER = (
    '片号', '片名', '类型', '画幅', '每卷张数', '标准 EI', '减 1 EI', '增 1 EI', '增 2 EI',
    '标准 HDR EV', '减 1 HDR EV', '增 1 HDR EV', '增 2 HDR EV', '附加黑白滤镜', '记录',
)


def roll_rows(data, src=ROOT / 'main' / 'payload' / 'src'):
    # Independent menu masks and exposure-index fixture from film31.py.
    # Keep the order of choices on the actual ROLL FORMAT menu.
    formats = [(24, 1, '135'), (36, 2, '135'), (16, 4, '645'), (12, 4, '6X6'),
               (10, 4, '6X7'), (9, 4, '6X8'), (8, 4, '6X9'), (6, 4, '6X12'), (4, 4, '6X17')]
    source = (src / 'r64_roll.c').read_text(encoding='utf-8')
    fmt = re.findall(r'\{ R(?:31|64)_\d+, (\d+), (\d), \d, "([0-9X]+)" \}', source)
    assert [(int(n), int(m), f) for n, m, f in fmt] == formats
    entries = '\n'.join((src / n).read_text(encoding='utf-8')
                        for n in ('r31_develop.c', 'r31_extra_develop.inc'))
    deltas = re.findall(r'^\s*\[(\d+)\]\s*=\s*\{\s*\d+,\s*\d+,\s*(\d+),', entries, flags=re.M)
    assert {int(i):int(d) for i,d in deltas} == {i:DELTA[i] for i in REAL}
    stocks = {r[0]: r for r in data}
    output = []
    for i, mask in FILMS:
        iso, d = SPEED[i], DELTA[i]
        ei = (iso, iso//2, iso*2, iso*4)
        head = [max(100, min(300, EV[i]+diff)) for diff in (0, d, -d, -(7*d//4))]
        for n, flag, name in formats:
            if not (mask & flag):
                continue
            gate = name if flag < 4 else '120 ' + name.replace('X', '×')
            output.append((*stocks[i][:3], gate, n, *ei,
                           *(f'{value/100:.2f}' for value in head), '可选' if i in BW else '不适用', '仅 JPG'))
    assert len(output) == len({(r[0], r[3], r[4]) for r in output}) == 308
    assert len({r[0] for r in output}) == 43 and sum(r[4] for r in output) == 4303
    assert all(len(r)==len(ROLL_HEADER) for r in output)
    return output


def serialise(header, data):
    output = io.StringIO(newline='')
    writer = csv.writer(output)
    writer.writerow(header)
    writer.writerows(data)
    raw = output.getvalue().encode('utf-8-sig')
    parsed = list(csv.reader(io.StringIO(raw.decode('utf-8-sig'), newline='')))
    assert parsed == [list(map(str, row)) for row in [header, *data]]
    return raw


def main():
    if not __debug__:
        raise RuntimeError('Run this export with assertions enabled.')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, help='optional UTF-8 CSV')
    parser.add_argument('--roll-out', type=Path, help='optional UTF-8 CSV of roll formats, EI and HDR by process')
    args = parser.parse_args()
    data = rows()
    stocks = serialise(HEADER, data)
    rolls = serialise(ROLL_HEADER, roll_rows(data))
    paths = [p for p in (args.out, args.roll_out) if p]
    if len({p.resolve() for p in paths}) != len(paths) or any(p.suffix.lower() != '.csv' for p in paths):
        parser.error('Use different .csv files for --out and --roll-out')
    for path, raw in ((args.out, stocks), (args.roll_out, rolls)):
        if path:
            path.write_bytes(raw)
            assert path.read_bytes() == raw
    print('PASS 308 film/format choices, 4303 total frames for one of each, four development options')
    print('PASS 52 stocks, 33 colour, 19 mono, 8 tungsten, 3 halation profiles, 43 roll stocks')
    print('PASS embedded tables for EI, names, grain, emulsion and HDR. Model values only.')


if __name__ == '__main__':
    main()

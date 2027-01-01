#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Decode complete synthetic JPEGs from replay_files or replay_v31_files (including controls)."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verifyhdr64 import check

# id, development in stops, headroom x100 (zero means plain JPEG), size,
# width of embedded gain image, monochrome filter, emulsion tag.
L, H, M = (11648, 8736), (5824, 4368), (8256, 6192)
X, Y = (11648, 5824), (11648, 3880)
FRAMES = {
    # Ordinary film presets lock at box speed, with fine grain and no filter.
    # RAW conflicts manually supplied to the saver must never alter the plane.
    '25-busy': (2, 0, 204, L, 1456, None, True),
    '25-hdr': (2, 0, 204, H, 1456, None, True),
    '25-large': (2, 0, 204, H, 1456, None, True),
    '25-pair': (3, 0, 192, H, 1456, None, False),
    '25-sdr': (25, 0, 0, H, 0, None, True),
    '25-vanish': (2, 0, 204, L, 1456, None, True),
    '50-hq': (3, 0, 192, M, 1456, None, True),
    '50-m': (3, 0, 192, M, 2912, None, True),
    '50-mono': (25, 0, 0, M, 0, None, True),
    '50-timeout': (2, 0, 204, L, 1456, None, True),
    '6x12': (12, 1, 165, X, 2912, None, False),
    '6x17': (25, 2, 100, Y, 2912, None, False),
    'prime-50': (13, 0, 122, L, 2912, None, True),
    'emulsion-SDR': (61, 0, 0, L, 0, None, True),
    'emulsion-HDR': (49, 0, 143, L, 2912, None, True),
    '400D-612': (47, 1, 189, X, 2912, None, True),
    '50D-617': (46, -1, 204, Y, 2912, None, False),
    'RPX-617': (61, 2, 100, Y, 2912, 'B', True),
    'TMax-rawpair': (51, 0, 230, L, 2912, None, False),
    'TMax-single': (51, 0, 230, L, 2912, None, True),
    'Portra-25': (33, 0, 217, H, 1456, None, True),
    'digital-25': (26, 0, 0, H, 0, 'R', False),
    'digital-50-pair': (30, 0, 192, M, 1456, 'G', False),
    'digital-colour-pair': (8, 0, 190, H, 1456, None, False),
    **{'25-'+mode: (2, 0, 0, L, 0, None, True)
       for mode in ('lock', 'pieces', 'tethered', 'timeout', 'unsupported')}
}
STOPS = {'PULL -1': -1, None: 0, 'PUSH +1': 1, 'PUSH +2': 2}


def run():
    ap = argparse.ArgumentParser()
    ap.add_argument('photos', type=Path)
    ap.add_argument('--decoder', type=Path, required=True, help='decode64 linked to libultrahdr')
    ap.add_argument('--pair', type=Path, help='second slot, must match file by file')
    ap.add_argument('--series', choices=('v31', 'original'), default='original')
    cli = ap.parse_args()
    modern = cli.series == 'v31'
    paths = sorted(cli.photos.glob('*.JPG'))
    names = {x.name for x in paths}
    if modern:
        assert names == {'V31-'+key+'.JPG' for key in FRAMES} and len(names) == 29, names
    else:
        assert len(names) == 6 and all(s.startswith('R64-') for s in names)
    if cli.pair:
        assert names == {x.name for x in cli.pair.glob('*.JPG')}
    seen = []
    for path in paths:
        row = check(path, True)
        assert row['extension_version'] == '3.30' and row['film_name'], row
        if modern:
            profile = (row['film'], STOPS[row['development']], round(row.get('headroom_ev', 0)*100),
                       tuple(row['size']), row.get('map', [0])[0], row['bw_filter'], row['fine_grain'])
            assert profile == FRAMES[path.stem[4:]], (path.name, profile, FRAMES[path.stem[4:]])
        else:
            index = int(path.name.split('-')[1])
            assert row['film'] == (12,25,2,14,13,2)[index - 1]
            assert row['fine_grain'] == (index >= 4) and not row['development'] and not row['bw_filter']
        if cli.pair:
            assert hashlib.sha256((cli.pair/path.name).read_bytes()).hexdigest() == row['sha256']
        if row['hdr']:
            assert row['profile_verified'] and .999 < row['headroom_ev'] <= 3.001
            decode = subprocess.check_output([cli.decoder, path, '8'], text=True)
            info = json.loads(decode)
            assert (info['width'], info['height']) == tuple(row['size'])
            assert (info['gm_w'], info['gm_h']) == tuple(row['map'])
            assert info['pixels'] == math.prod(row['size'])
            for key in ('capacity_max', 'metadata_max'):
                assert abs(math.log2(info[key]) - row['headroom_ev']) < 0.0001
            assert info['peak'] > 1 and info['above_sdr'] > 0
            row['libultrahdr'] = info
        else:
            assert modern or 'ordinary' in path.name
            result = subprocess.run([cli.decoder, path, 'probe'], capture_output=True)
            assert result.returncode == 1, 'plain control misidentified as an Ultra HDR photo'
        seen.append(row)
        print(json.dumps(row, ensure_ascii=False),flush=True)
    assert len({round(r['headroom_ev'], 2) for r in seen if r['hdr']}) >= (10 if modern else 5)
    assert sum(not r['hdr'] for r in seen) == (9 if modern else 1)
    if not modern:
        assert (11648, 4992) in [tuple(r['size']) for r in seen]

if __name__ == '__main__':
    run()

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Show or change the four build-time film priorities, using stable film IDs."""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ORDER = ROOT / 'main/payload/src/r33_order.inc'
PROFILES = ROOT / 'tests/host64/profiles.json'

def arrange(ids):
    if len(ids) != 4 or any(type(i) is not int or not 1 <= i <= 61 for i in ids) or len(set(ids)) != 4:
        raise ValueError('Choose four distinct film IDs between 1 and 61.')
    return list(ids) + [i for i in range(1,62) if i not in ids]

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ids', type=int, nargs='*')
    parser.add_argument('--apply', action='store_true', help='Update source for your next local build')
    args = parser.parse_args()
    if args.apply and not args.ids:
        parser.error('Supply all four IDs to change the order.')
    try:
        seq = arrange(args.ids) if args.ids else list(map(int,ORDER.read_text().split(',')))
    except ValueError as exc:
        parser.error(str(exc))
    if sorted(seq) != list(range(1,62)):
        parser.error('Invalid picker order.')
    names = {e['id']:e['name'] for e in json.loads(PROFILES.read_text())['profiles']}
    for j,i in enumerate(seq):
        print('*' if j < 4 else ' ', f'{i:02}', names[i])
    if args.apply:
        data = ', '.join(map(str,seq))+'\n'
        target = ORDER.with_suffix('.tmp')
        target.write_text(data)
        target.replace(ORDER)
        print('Updated local source only. Rebuild and validate separately. Official ZIP hashes apply only to the original build.')

if __name__ == '__main__':
    main()

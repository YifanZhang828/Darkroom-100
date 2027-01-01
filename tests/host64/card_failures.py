#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Prove that the release check detects missing, corrupt and misplaced files.

Uses only copies of the locally built photo add-on in a temporary directory.
No official firmware files, real photos or external devices are accessed.
"""
import argparse
import contextlib
import io
from pathlib import Path
import tempfile
import warnings
from zipfile import ZipFile
import release_card as rc


def flipped(data):
    return data[:len(data)//2] + bytes([data[len(data)//2] ^ 1]) + data[len(data)//2+1:]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('build', type=Path)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--models', default=rc.ROOT / 'build/MODELS', type=Path)
    args = parser.parse_args()
    data = rc.items(args.build, args.models)
    rc.check(args.archive, data)
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / 'test.zip'
        count = 0

        def rejected(entries, label, why):
            nonlocal count
            # Negative trials do not use the production ZIP writer.
            with ZipFile(path, 'w') as bad, warnings.catch_warnings():
                warnings.filterwarnings('ignore', message='Duplicate name')
                for k, v in entries:
                    bad.writestr(k, v)
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    rc.check(path, data)
            except ValueError as e:
                rc.require(why in str(e), f'{label} unexpected rejection: {e}')
                print('REJECT', label)
                count += 1
            else:
                raise AssertionError('Unexpected acceptance: ' + label)

        for key, payload in data.items():
            for label, test, why in [('same size', flipped(payload), 'Content mismatch'),
                                     ('short', payload[:-1], 'entry size')]:
                rejected({**data, key: test}.items(), label + ' ' + key, why)
            rejected(((k, v) for k, v in data.items() if k != key), 'missing ' + key, 'entries')
        rejected(list(data.items()) + [('ffinit.bin', data['ffinit.bin'])], 'duplicate', 'entries')
        rejected((('Card/' + k, v) for k, v in data.items()), 'wrapper directory', 'entries')
        rejected({**data, 'extra.txt': b'not part of the release'}.items(), 'extra item', 'entries')
        rc.require(count == 36, 'Missing negative tests')
        print('PASS 36 independent package rejection trials')
    rc.check(args.archive, data)


if __name__ == '__main__':
    main()

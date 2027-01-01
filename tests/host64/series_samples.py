#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Deterministic, artificial file series for the optional capture replay.

These are test containers, NOT sample photographs. Only the header fields used
by the project's own replay and the uncompressed signal are modelled. Keep the
files off camera cards. The full set requires about 5.6 GB of temporary space.
"""
import argparse
import hashlib
from pathlib import Path
import shutil
import struct
import sys
import numpy as np

MAIN = Path(__file__).resolve().parents[2] / 'main'
sys.path.insert(0, str(MAIN))
from tests.replay_stack_series import CFA, W, H, PITCH, header  # noqa: E402


def spec(n):
    # One fixed scene at three exposures, then two groups at constant settings.
    if n < 1066:
        return 14, 8000, (120, 60, 30)[n - 1063]
    if n < 1074:
        return 14, 8000, 90
    return 16, 1600, 30


def prefix(bits, iso, speed):
    data = bytearray(header(iso=iso, seconds=speed, black=1 << (bits - 4)))
    key = struct.pack('<HHII', 0xF003, 4, 1, 16)
    pos = data.index(key, CFA)
    struct.pack_into('<I', data, pos + 8, bits)
    msg = b'SYNTHETIC V3.0 TEST ONLY - NO CAMERA'
    data[0x1000:0x1000 + len(msg)] = msg
    return data


def scene(n, bits, speed):
    # Repeat an asymmetric tile with modest sensor noise and a bright point.
    # A different offset per exposure makes means and maxima distinguishable.
    y, x = np.ogrid[0:320, 0:W]
    x, y = x.astype(np.int32), y.astype(np.int32)
    signal = 172 + ((x // 47 * 63 + y // 29 * 101 + x // 359 * 95) % 6550)
    signal += 210 * (x & 1) + 81 * (y & 1)
    signal[:16, :44] = 13500
    if n < 1066:
        signal *= 120 // speed
    elif n >= 1074:
        signal *= 7
        start = 112 * (n - 1074)
        signal[120:124, 300 + start:306 + start] = 64000
    perturbation = (((y * 31 + x * 47 + n * 23) ^ (x // 6 + n * 9)) % 17 - 8)
    amplitude = signal + (1 << (bits - 4)) + perturbation
    return np.clip(amplitude, 0, (1 << bits) - 1).astype('<u2')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('directory', type=Path, help='New, empty scratch path. No originals needed.')
    a = p.parse_args()
    a.directory.mkdir(parents=True, exist_ok=False)
    if shutil.disk_usage(a.directory).free < 27 * (CFA + 2048 + PITCH * H):
        raise SystemExit('Insufficient temporary storage')
    for sub in ['bracket', 'series']:
        (a.directory / sub).mkdir()
    for n in range(1063, 1090):
        bits, iso, speed = spec(n)
        path = a.directory / ('bracket' if n < 1066 else 'series') / f'DSCF{n:04d}.RAF'
        h = hashlib.sha256()
        tile = scene(n, bits, speed)
        with path.open('xb') as out:
            head = prefix(bits, iso, speed)
            out.write(head)
            h.update(head)
            for start in range(0, H, len(tile)):
                part = memoryview(tile[:min(len(tile), H - start)]).cast('B')
                out.write(part)
                h.update(part)
        assert path.stat().st_size == CFA + 2048 + PITCH * H
        print(path.name, bits, iso, speed, h.hexdigest(), flush=True)
    print('PASS created 27 synthetic 11808 x 8754 signals, 14/16-bit')


if __name__ == '__main__':
    main()

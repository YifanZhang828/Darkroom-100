#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Known, deterministic 16-bit synthetic Bayer plane for the offline multiframe regression."""
from pathlib import Path
import sys
import numpy as np

def plane(path):
    x = np.arange(11808, dtype=np.int32)
    with path.open("xb") as out:
        for i in range(0, 8754, 128):
            y = np.arange(i, min(i+128, 8754), dtype=np.int32)[:, None]
            ramp = (x*32000//11664 + y*20000//8754)
            steps = 1024*((x//170 ^ y//146) % 4)
            cfa = (x & 1)*2500 + (y & 1)*1300
            v = 4096 + ramp + steps + cfa
            v = np.where((x < 12) | (x >= 11664) | (y < 1) | (y > 8749), 4096, v)
            v = np.where((x-7870)**2 + (y-1710)**2 < 180**2, 65535, v)
            v.astype('<u2').tofile(out)
    assert path.stat().st_size == 8754*11808*2

if __name__ == '__main__':
    plane(Path(sys.argv[1]))

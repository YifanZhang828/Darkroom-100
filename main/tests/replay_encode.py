"""Stock's own set-up of the JPEG encoder, as ARM code with the packaged patches in place, for every picture size there is.

  python3 tests/replay_encode.py CARD_DIR --stock-ram RAM --lib LIBUNICORN [--slot a]

Stock looks the rate of a JPEG up by width and height. For a size that is not in its list it stops in an endless loop, and the
largest file that the encoder may write follows from the entry it finds. 21:9 is a 16:9 photo for stock (r64_wide.c), so for L, M
and S, all shapes and three qualities, with 21:9 on and off: 0x0229CCAC gets as far as the start of the encoder; the largest file and
what stands before it fit in the block that stock takes and in the window that it maps; and all numbers are those without R6.4.
The rate bytes come from the factory settings, here as in the flash image of the emulator. A camera could hold others.
SPDX-License-Identifier: GPL-2.0-only
"""
import argparse
import hashlib
import struct
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.isp_guest import PC, SP, STACK, STOP, library  # noqa: E402
from tests.photo_guest import JOB, Camera  # noqa: E402

RATES, FRONT = 0x04E08000 + 0x12600, 0xFFC0 + 0x3000 + 0xF000 + 0x100                  # EXIF, XMP and the pictures before the main one
CTX, KIND, FROM, OUT, SAYS, MADE = (0x8300000 + 0x100 * i for i in range(6))
START, CTL, SIZE = 0x0229D0A8, 0x035220A0, 0x02A1D5D8
SHAPES = ["4:3", "3:2", "16:9", "1:1", "65:24", "5:4", "7:6"]
BPP = {0: 20, 1: 32, 2: 48}                                                             # tenths of a bit for each pixel, by quality


class Encoder(Camera):
    def __init__(self, uc, a, patched=True):
        super().__init__(uc, a.stock_ram.read_bytes(), a.card, a.slot, hooks=patched)
        self.patched = patched
        self.put(RATES, bytes((0, 0x1F, 48, 0, 0x50, 32, 0, 0xC8, 20)) * 42)
        self.put(0x012C8910, struct.pack("<2I", 0xE3A00000, 0xE12FFF1E))
        self.jump(START, lambda *_: (STOP, 1))

    def photo(self, size, shape, quality, part=1, raw=0, kind=0, wide=0):
        """From stock's tables to the start of the encoder. Returns what it was told."""
        if self.patched: self.u32(self.sym["s_wide"], wide); self.call(self.sym["gfx_r64_wide_use"], wide)
        self.put(JOB, bytes(0x7000))
        for at, v in {0x8CC: 0x23, 0x8D8: size, 0xD46: size, 0x8DA: shape, 0x8E1: quality, 0x906: 2 if raw else 0, 0x959: 1}.items(): self.u8(JOB + at, v)
        w, h = self.call(0x012DAED4, size, shape), self.call(0x012DB044, size, shape)
        self.u32(CTX, JOB)
        self.reg(SP, STACK)
        block = self.call(0x022F2AD0, CTX, 0x2B, 0x22 - part, 0)
        window = self.call(0x012DCA44, size, quality, shape)
        self.put(KIND, struct.pack("<2B2xI", kind, part, 0))
        self.put(FROM, struct.pack("<16I", 0, 0, 0x40000000, 0, 0x40000000, 0, 0, 23744, w * 2, h, 0x50000002, 0, 0, 0, 0, 0))
        self.put(OUT, struct.pack("<16I", 0, 0x90000000, 0x60000000, 0, 0x60000000, 0, window, window, window, 1, 0x50000001, 0, 0, 0, 0, 0))
        self.put(SAYS, bytes(16)); self.put(MADE, bytes(0x40))
        ends = self.run(0x0229CCAC, STOP, (JOB, KIND, FROM, OUT, SAYS, MADE), 3_000_000)
        assert ends == 1 and self.reg(PC) == STOP, f"stock hangs at {self.reg(PC):#x} for {w} x {h}"
        assert (self.w32(SIZE + 8), self.w32(SIZE + 16)) == (w, h), "the encoder gets the picture's own size"
        base = self.w32(self.w32(SIZE + 0x50) + 0x10)
        return w, h, block, window, base, (base + (base >> 2) + 7) & ~7


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("card", type=Path)
    a.add_argument("--stock-ram", type=Path, required=True)
    a.add_argument("--lib", required=True)
    a.add_argument("--slot", default="a")
    a = a.parse_args()
    assert hashlib.sha256(a.stock_ram.read_bytes()).hexdigest() == "126cddb9e752e3c59fe5cf28435f3b89c4b0913d3006f90e4ba9b778f119fd5b", "RAM image of 2.13"
    with tempfile.TemporaryDirectory() as tmp:
        uc = library(a.lib, tmp)
        stock, ours = Encoder(uc, a, False), Encoder(uc, a)
        told = {}
        for raw in (0, 1):
            for shape, wide in ((2, 1), *((s, 0) for s in range(7)), (2, 1)):
                for size in range(3):
                    for quality in range(3):
                        for part in (1, 0):
                            w, h, block, window, base, most = got = ours.photo(size, shape, quality, part, raw, wide=wide)
                            assert got == stock.photo(size, shape, quality, part, raw), (SHAPES[shape], got)
                            assert base == w * h * BPP[quality] // 80
                            assert told.setdefault((shape, size, quality), got) == got, "the same every time"
                            assert most + FRONT <= min(block, window), (SHAPES[shape], got)
                            assert window <= block, "stock maps no more than it has"
        for (shape, size, quality), (w, h, block, window, base, most) in told.items():
            if shape == 2: print(f"  16:9 {'LMS'[size]} quality {quality}: {w} x {h}, block {block >> 20} MB, window {window >> 20} MB, at most {most} bytes")
    print(f"PASS slot {a.slot}: {len(told)} sizes and qualities, JPEG alone and with a RAW file")


if __name__ == "__main__":
    main()

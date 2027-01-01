# SPDX-License-Identifier: GPL-2.0-only
"""Offline V3.22 per-film WB test, with production host CCMs and an integer oracle.

From main: python3 tests/check_wb322.py [--cc clang] [--sanitize]
Needs only Python 3, a host C11 compiler and the checked-in source + fixtures.
No ARM image, camera, account, network, third-party Python package or photograph.
The residual bound assumes linear, unclipped RGB and valid effective gains.
"""
import argparse
from collections import Counter
import csv
from fractions import Fraction
from hashlib import sha256
import io
import os
from pathlib import Path
import random
import re
import shlex
import struct
import subprocess
import tempfile

TESTS = Path(__file__).resolve().parent
SRC = TESTS.parent / "payload" / "src"
FIX = TESTS / "fixtures"
SAMPLE_SHA = "8c14ee9cbf3dba6a68600e6398d833420bf4b89f86a6d6bfc15bc9eb8ebbdd5c"
TUNGSTEN = {12, 18, 19, 20, 21, 22, 23, 24}
DAY = (302, 539, 520)
LAMP = (302, 357, 806)
HOST = ((302, 516, 574), (400, 490, 1180), (420, 980, 570), (312, 384, 660), (350, 672, 522))
MAT = struct.Struct("<BB9h")
CFG = 0x144
HEAD = struct.Struct("<IB")
REQUEST = HEAD.size + MAT.size + CFG
REPLY = 1 + MAT.size
PROBE = (114, -19, 73, -123, 202, 85, -52, 7, -77)
GOOD = (302, 511, 565)
OTHER = (400, 490, 1180)


def require(cond, why):
    if not cond:
        raise AssertionError(why)


def samples():
    raw = (FIX / "wb322_samples.csv").read_bytes().replace(b"\r\n", b"\n")
    require(sha256(raw).hexdigest() == SAMPLE_SHA, "unexpected WB fixtures")
    seen = {}
    for row in csv.DictReader(io.StringIO(raw.decode("ascii"))):
        key = (row["series"], row["key"], row["label"])
        grb = tuple(int(row[c]) for c in ("green", "red", "blue"))
        require(key not in seen and grb[0] == 302, key)
        seen[key] = grb
    require(Counter(k[0] for k in seen) == {"F00E": 74, "WBCT": 217, "PRESET": 7}, "evidence counts")
    groups = Counter(k[1] for k in seen if k[0] == "WBCT")
    require(len(groups) == 7 and set(groups.values()) == {31}, "unequal temperature tables")
    require(seen["F00E", "gc843", "2.13"] == (302, 592, 533), "2.13 as-shot")
    require(seen["WBCT", "gc843", "3200"] == LAMP, "3200 K table entry")
    require(("WBCT", "gc843", "5500") not in seen, "5500 K is an estimate")
    low, high = (seen["WBCT", "gc843", k] for k in ("5300", "5600"))
    w = (Fraction(1, 5300) - Fraction(1, 5500)) / (Fraction(1, 5300) - Fraction(1, 5600))
    require(tuple(round(a + (b-a)*w) for a, b in zip(low, high)) == DAY, "mired interpolation")
    for i in range(3):
        key = "lr463-" + str(i)
        require(seen["F00E", key, "1.31"] == seen["WBCT", "lr463-0", "5000"], "5000 K controls")
    for key in ("4493", "4494", "4495", "4496", "4497", "4503"):
        require(seen["F00E", key, "1.00"] == seen["PRESET", "darktable", "Daylight"], "daylight controls")
    for i, grb in enumerate(HOST):
        seen["HOST", str(i), "synthetic"] = grb
    return [(key[0], v) for key, v in seen.items()]


def build(tmp, args):
    exe = tmp / ("wb322.exe" if os.name == "nt" else "wb322")
    cc = [args.cc] if Path(args.cc).is_file() else shlex.split(args.cc)
    opts = ["-std=c11", "-Wall", "-Wextra", "-Wno-unknown-pragmas",
            "-ffp-contract=off", "-DR5_CALIBRATE", "-I", str(SRC)]
    if args.sanitize:
        opts += ["-O1", "-g", "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                 "-fno-omit-frame-pointer"]
    else:
        opts.append("-O2")
    subprocess.run(cc + opts + [str(FIX / "wb322_host.c"), str(SRC / "r5_films.c"),
                                 "-o", str(exe)], cwd=tmp, check=True)
    return str(exe)


def profiles(exe):
    # Independent physical-film gate. The helper itself accepts numerical IDs 1..61.
    speed = "".join((SRC / p).read_text(encoding="utf-8") for p in ("r31_develop.c", "r31_extra_develop.inc"))
    film_ids = {int(i) for i, ei in re.findall(r"\[(\d+)\]\s*=\s*\{\s*(\d+),", speed) if int(ei)}
    require(set(range(1, 62)) - film_ids == {1, 8, 9, 10, 11, 15, 16, 26, 30}, "film index changed")
    tags = re.findall(r'"([A-Z0-9]{2})"', (SRC / "r5_tags.inc").read_text(encoding="utf-8"))
    require(len(tags) == 61 and {tags[i-1] for i in TUNGSTEN} ==
            {"8T", "2T", "5T", "47", "EX", "LT", "F5", "FV"}, "tungsten indices")
    encoded = subprocess.check_output([exe, "--profiles"])
    require(len(encoded) == MAT.size*61*6, "film table size")
    found = []
    for i in sorted(film_ids):
        mono = 25 <= i <= 32 or 49 <= i <= 61
        for flt in range(6 if mono else 1):
            enabled, _, *m = MAT.unpack_from(encoded, ((i-1)*6 + flt)*MAT.size)
            require(enabled == 1 and all(sum(m[n:n+3]) == 1024 for n in (0, 3, 6)),
                    ("invalid neutral matrix", i, flt))
            found.append((i, tuple(m)))
    require(len(found) == 147, "33 colour + 19 monochrome x 6 filters")
    return found


def nearest(n, d):
    # Quotient/remainder comparison instead of adding the half-divisor of the production code.
    q, rem = divmod(abs(n), d)
    q += int(rem >= d-rem)
    return -q if n < 0 else q


def oracle(film, m, grb):
    g, r, b = grb
    if not (1 <= film <= 61 and 64 <= g <= 4096 and g//2 <= min(r, b) and max(r, b) <= 8*g):
        return None
    if min(m) < -4096 or max(m) > 4095:
        return None
    target = LAMP if film in TUNGSTEN else DAY
    scales = [nearest(nearest(g*65536, x)*t, target[0]) for x, t in
              ((r, target[1]), (g, target[0]), (b, target[2]))]
    q = tuple(nearest(c*f, 65536) for c, f in zip(m, scales*3))
    return q if min(q) >= -4096 and max(q) <= 4095 else None


def block(live, photo, mark=0, fill=0x53):
    cfg = bytearray([fill])*CFG
    g, r, b = live
    struct.pack_into("<3H", cfg, 0xA8, r, g, b)
    struct.pack_into("<3H", cfg, 0x13C, *photo)
    cfg[0x142] = mark
    return cfg


class Run:
    def __init__(self, stream):
        self.stream = stream
        self.answers = bytearray()
        self.counts = Counter()
        self.reject = 0
        self.low, self.high = 4096, -4097
        self.max_neutral = self.max_coeff = 0.0

    def add(self, kind, film, m, cfg, expected, enabled=1, flags=None):
        n = len(self.answers)//REPLY
        # Test natural alignment, odd byte alignment and exact-size buffers.
        if flags is None:
            flags = (0, 4, 8)[n % 3]
        prefix = (enabled, (n*19+71) % 256)
        self.stream.write(HEAD.pack(film, flags) + MAT.pack(*prefix, *m) + cfg)
        self.answers.append(int(expected is not None))
        self.answers.extend(MAT.pack(*prefix, *(m if expected is None else expected)))
        self.counts[kind] += 1
        self.reject += int(expected is None)

    def routes(self, kind, film, m, grb, expected):
        # A genuine Live View must win against a different but valid photo.
        # Both non-G channels in the inactive Live View block can be stale.
        self.add(kind, film, m, block(grb, OTHER if grb != OTHER else GOOD), expected)
        self.add(kind, film, m, block((0, 65535, 1), grb, fill=0xB2), expected)

    def catalog(self, records, matrices):
        for film, m in matrices:
            tg, tr, tb = LAMP if film in TUNGSTEN else DAY
            for series, grb in records:
                g, r, b = grb
                q = oracle(film, m, grb)
                require(q is not None, ("unexpected rejection", series, film, m, grb))
                self.routes(series, film, m, grb, q)
                self.low = min(self.low, min(q))
                self.high = max(self.high, max(q))
                # Compare to exact real-valued column scaling independently of Q16.
                # The desired neutral condition is M'*(actual/target)=1024.
                for j in (0, 3, 6):
                    y = q[j]*r*tg/(g*tr) + q[j+1] + q[j+2]*b*tg/(g*tb)
                    self.max_neutral = max(self.max_neutral, abs(y/1024-1))
                    self.max_coeff = max(self.max_coeff,
                                         abs(q[j] - m[j]*g*tr/(r*tg)),
                                         abs(q[j+2] - m[j+2]*g*tb/(b*tg)))
        require(self.max_neutral < 0.0015 and self.max_coeff < 0.54,
                ("linear residual", self.max_neutral, self.max_coeff))
        require(self.counts["F00E"] == 74 * 147 * 2 and self.counts["WBCT"] == 7 * 31 * 147 * 2,
                "incomplete public fixture sweep")

    def check(self, exe):
        self.stream.seek(0)
        proc = subprocess.run([exe], stdin=self.stream, stdout=subprocess.PIPE)
        if proc.returncode or proc.stdout != self.answers:
            index = next((i for i, (a, b) in enumerate(zip(proc.stdout, self.answers)) if a != b),
                         min(len(proc.stdout), len(self.answers)))//REPLY
            self.stream.seek(index*REQUEST)
            request = self.stream.read(REQUEST)
            msg = ["WB mismatch row %d (exit %d)" % (index+1, proc.returncode)]
            if len(request) == REQUEST:
                cfg = request[HEAD.size + MAT.size:]
                msg += [f"film/flags={HEAD.unpack_from(request)}",
                        f"out={MAT.unpack_from(request, HEAD.size)}",
                        f"liveRGB={struct.unpack_from('<3H', cfg, 0xA8)}",
                        f"photoGRB={struct.unpack_from('<3H', cfg, 0x13C)} mark={cfg[0x142]}"]
            for name, data in (("expected", self.answers), ("received", proc.stdout)):
                row = data[index*REPLY:(index+1)*REPLY]
                if len(row) == REPLY:
                    msg.append(f"{name}={(row[0], MAT.unpack_from(row, 1))}")
            raise AssertionError(" ".join(msg))
        print(f"PASS wb322: {sum(self.counts.values())} host calls, {self.reject} atomic refusals, "
              f"{sum(self.counts.values())-self.reject} successes")
        print(" ".join(f"{k}={v}" for k, v in self.counts.items()))
        print(f"147 production profiles, measured and synthetic gains, both routes: "
              f"coefficients {self.low}..{self.high}, worst error {self.max_coeff:.6f} Q10 units, "
              f"unclipped linear neutral error {self.max_neutral:.6%}. No device validation.")


def negatives(run):
    cfg = block(GOOD, OTHER)
    for flags in (1, 2, 3, 9, 10, 11):
        run.add("guard", 2, PROBE, cfg, None, flags=flags)
    for f in (0, 62, 63, 255, 256, 65535, 65536, 0x80000000, 0xffffffff):
        run.add("guard", f, PROBE, cfg, None)
    for m in range(1, 256):
        run.add("guard", 2, PROBE, block(GOOD, OTHER, mark=m), None)
        run.add("guard", 12, PROBE, block((0, 0, 0), GOOD, mark=m), None)
        run.add("guard", 2, PROBE, cfg, None, enabled=m-1 if m == 1 else m)
    for f in range(1, 62):
        # The numeric helper does not decide whether this is a real stock.
        run.routes("numeric_id", f, PROBE, GOOD, oracle(f, PROBE, GOOD))
    for g in (0, 1, 32, 63, 4097, 32768, 65535):
        v = (g, g, g)
        if g:
            run.add("bad_gain", 2, PROBE, block(v, GOOD), None)
        run.add("bad_gain", 2, PROBE, block((0, 0, 0), v), None)
    for v in ((302, 0, 302), (302, 302, 0), (302, 65535, 302), (302, 302, 65535)):
        run.routes("bad_gain", 12, PROBE, v, None)
    for i in range(9):
        for k in (-32768, -4097, 4096, 32767):
            m = list(PROBE)
            m[i] = k
            # Shrinking an illegal input still must not make it eligible.
            run.routes("bad_matrix", 12, m, (302, 2400, 2400), None)
        for k in (-4096, 4095):
            m = list(PROBE)
            m[i] = k
            run.routes("s13_edge", 12, m, LAMP, tuple(m))
            run.routes("s13_edge", 61, m, DAY, tuple(m))
            if i % 3 != 1:
                # The last entry must trigger rollback just as the first one does.
                run.routes("rollback", 12, m, (65, 32, 32), None)


def edges(run):
    # Signed32 upper bounds include odd g and the tie-rounding increment.
    peak = max(nearest(g*65536, g//2) for g in range(64, 4097))
    scale = nearest(peak * LAMP[2], 302)
    require(peak == 133120 and scale == 355281 and 4096*scale + 32768 < 2**31, "Q16 range")
    for g in range(64, 4097):
        lo, hi = g//2, g*8
        film = 12 if g % 2 else 61
        for r, b in ((lo, hi), (hi, lo), (lo, lo), (hi, hi)):
            grb = (g, r, b)
            expected = oracle(film, PROBE, grb)
            require(expected is not None, ("boundary refused", grb))
            run.routes("edge", film, PROBE, grb, expected)
        for r, b in ((lo-1, g), (g, lo-1), (hi+1, g), (g, hi+1)):
            run.routes("edge", film, PROBE, (g, r, b), None)
    # Positive and negative exact half ties after both Q16 stages.
    for f, ch, grb, a, want in ((12, 0, (64, 144, 64), 256, 135),
                               (12, 2, (65, 65, 393), 128, 57),
                               (2, 0, (64, 233, 64), 256, 126),
                               (2, 2, (64, 64, 434), 128, 33)):
        m = list(PROBE)
        m[ch], m[ch+3] = a, -a
        q = oracle(f, m, grb)
        require(q[ch] == want and q[ch+3] == -want, ("tie", f, ch, grb))
        run.routes("half", f, m, grb, q)
    # Exactly +4096 must fail. Exactly -4096 is representable.
    for raw in (2048, -2048):
        for col in (0, 2):
            m = list(PROBE)
            m[6+col] = raw
            # Double both red and blue. Q16 gain here is within one LSB of 2.
            grb = (604, DAY[1], DAY[2])
            q = oracle(2, m, grb)
            require((q is None if raw > 0 else q[6+col] == -4096), "signed boundary")
            run.routes("last_column", 2, m, grb, q)


def pressure(run):
    rng = random.Random(322)
    for n in range(10000):
        f = rng.randint(1, 61)
        g = rng.randint(64, 4096)
        grb = (g, rng.randint(g//2, 8*g), rng.randint(g//2, 8*g))
        limit = 4096 if n % 2 else 900
        m = tuple(rng.randrange(-limit, limit) for _ in range(9))
        run.routes("random", f, m, grb, oracle(f, m, grb))
    for _ in range(50):
        for film, grb in ((12, GOOD), (2, OTHER), (61, LAMP), (12, GOOD)):
            run.routes("repeat", film, PROBE, grb, oracle(film, PROBE, grb))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cc", default=os.environ.get("HOST_CC") or os.environ.get("CC") or "cc",
                        help="native host C compiler (defaults to HOST_CC, CC or cc)")
    parser.add_argument("--sanitize", action="store_true", help="enable AddressSanitizer and UBSan")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="wb322-") as t, tempfile.TemporaryFile() as stream:
        exe = build(Path(t), args)
        run = Run(stream)
        run.catalog(samples(), profiles(exe))
        negatives(run)
        edges(run)
        pressure(run)
        run.check(exe)


if __name__ == "__main__":
    main()

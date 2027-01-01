# SPDX-License-Identifier: GPL-2.0-only
"""Stress the display projection under residual WB gains applied to linear neutrals.
Supplied project model, no camera or film stock measurement. Run:
python3 -B tests/host64/gray31.py --csv output.csv
"""

import argparse
import csv
import tempfile
import hashlib
import json
from pathlib import Path
import numpy as np
import print_chain as pc
from print_chain import styles, TRIM
from calibrate31 import lab

if not __debug__:
    raise SystemExit("Assertions required")
host = Path(__file__).resolve().parent
root = host.parents[1]
# One reference plus two strengths of amber, blue, green and magenta.
# Keep luminance constant in linear RGB before clipping, then use an
# sRGB encoding for the projection. This is independent of the 7990
# code-domain test patches used by print_chain.py in its own process.
steps = np.arange(0.0, 201) / 200
names = "中性 暖 暖强 冷 冷强 绿 绿强 品红 品红强".split()
delta = np.array(
    [[0.12, 0, -0.12], [-0.12, 0, 0.12], [-0.06, 0.06, -0.06], [0.06, -0.06, 0.06]]
)
mult = 1.0 + np.vstack(
    [np.zeros(3), np.repeat(delta, 2, axis=0) * np.tile([[1], [2]], (4, 1))]
)
yweight = np.array([0.2126, 0.7152, 0.0722])
mult = mult / (mult @ yweight)[:, None]
linear = np.minimum(steps[None, :, None] * mult[:, None, :], 1.0)
rgb = np.where(linear < 0.0031308, 12.92 * linear, 1.055 * linear ** (1 / 2.4) - 0.055)
assert np.allclose(linear[:, :141] @ yweight, steps[None, :141]) and np.all(
    linear[:, :141] < 1
)
assert steps[36] == 0.18 and rgb.shape == (9, 201, 3)


def interp(cube, m):
    # Direct eight-corner interpolation, checked against SciPy.
    points = np.clip(pc.SAMPLES @ (m.T / 1024.0), 0.0, 1.0) * 15
    b = np.minimum(points.astype(int), 14)
    f = points - b
    final = np.zeros_like(points)
    for r, g, h in np.ndindex((2, 2, 2)):
        amt = np.prod(np.where([r, g, h], f, 1 - f), axis=1)
        final += amt[:, None] * cube[b[:, 2] + h, b[:, 1] + g, b[:, 0] + r, :3]
    final = final / 4095
    assert np.allclose(final, pc.transform(cube, m), rtol=0, atol=3e-14)
    return final


def chroma(q):
    return 0 if q.is_bw else q.chroma()[0] / 1109


def project(ink, knots, sat, mono):
    a = pc.render(ink, knots, sat).reshape(rgb.shape)
    assert np.isfinite(a).all() and a.min() >= 0 and a.max() <= 1
    if mono:
        assert np.all(np.ptp(a, axis=2) == 0)
    b = lab(a)
    if mono:
        assert np.abs(b[:, :, 1:]).max() < 0.0001
        b[:, :, 1:] = (
            0.0  # eliminate the sub-0.0001 residual of rounded D65 coefficients
        )
    return b


def num(x):
    return round(float(x), 6) + 0.0


def check(lib):
    dataset = []
    passed = 0
    tested = 0
    active = 0
    bw = 0
    profile = json.loads((host / "profiles.json").read_text())["profiles"]
    lutsha = hashlib.sha256()
    knots = hashlib.sha256()
    for i, (b, q) in enumerate(zip(styles.UNTRIMMED, styles.LOOKS, strict=True), 1):
        actual = q.code in TRIM
        p = profile[i - 1]
        assert p["id"] == i and p["tag"] == q.code == b.code
        old, k0 = pc.code_tables(b, True)
        new, k1 = pc.code_tables(q, False)
        raw = np.full((3, 31), 65535, "<u2")
        lib.r5_tone(i - 1, pc.PTR(raw.ctypes.data))
        assert np.array_equal(k1, raw)
        knots.update(raw.tobytes())
        cell = []
        for f in range(6 if q.is_bw else 1):
            A, cm0 = pc.filtered(b, old, f)
            B, cm1 = pc.c_tables(lib, i, f)
            if not f:
                lutsha.update(B.tobytes())
            ink0 = interp(A, cm0)
            ink1 = interp(B, cm1)
            for d in range(4 if actual else 1):
                ref = project(ink0, pc.c_tone(lib, i, d, k0), chroma(b), b.is_bw)
                now = project(ink1, pc.c_tone(lib, i, d, k1), chroma(q), q.is_bw)
                assert np.min(np.diff(now[0, :, 0])) > 0
                # Avoid interpreting channel clipping above 70% as a WB error.
                slope = np.diff(now[:, :141, 0], axis=1)
                assert slope.min() > 0, (i, f, d, slope.min())
                if not actual:
                    # The old table is the unquantised Python reconstruction for
                    # optional mono filters, which can differ by 1 of 4095.
                    if not f:
                        assert np.array_equal(now, ref)
                    passed += 1
                    continue
                active += 1
                if q.is_bw:
                    bw += 1
                tested += len(pc.SAMPLES)
                cell.append((f, d, ref, now))
        if not actual:
            continue
        ref, now = [np.stack([t[z] for t in cell]) for z in (2, 3)]
        dl = np.abs(now[:, :, :, 0] - ref[:, :, :, 0])
        ab = np.linalg.norm((now - ref)[:, :, :, 1:], axis=-1)
        diff = np.hypot(dl, ab)
        assert np.allclose(
            diff, np.linalg.norm(now - ref, axis=-1), rtol=1e-14, atol=1e-14
        )
        assert diff.max() < 1.0 and diff[0, :, 36].max() < 0.5, (i, q.code, diff.max())
        assert (not q.is_bw or ab.max() == 0) and (
            not q.is_bw or TRIM[q.code].illuminant == 0
        )
        for j, n in enumerate(names):
            k, g = np.unravel_index(int(diff[:, j, :].argmax()), diff[:, j, :].shape)
            f, d = cell[k][:2]
            p0 = ref[0, j, 36]
            p1 = now[0, j, 36]
            row = [
                i,
                p["name"],
                q.code,
                TRIM[q.code].illuminant or "",
                n,
                *map(num, mult[j]),
                *map(num, p0),
                *map(num, p1),
                num(diff[0, j, 36]),
                num(dl[:, j, :].max()),
                num(ab[:, j, :].max()),
                num(diff[:, j, :].max()),
                num(np.percentile(diff[:, j, :], 95)),
                ("无", "黄", "橙", "红", "绿", "蓝")[f],
                ("标准", "减一", "增一", "增二")[d],
                num(steps[g]),
                len(cell),
            ]
            dataset.append(row)
    manifest = json.loads((root / "CHECKSUMS.json").read_text())["generated"]
    assert (
        manifest["expected_luts.bin"] == lutsha.hexdigest()
        and manifest["expected_knots.bin"] == knots.hexdigest()
    )
    assert (
        len(dataset) == 52 * 9
        and active == 588
        and passed == 19
        and bw == 456
        and tested == 588 * 9 * 201
    )
    print(
        "PASS",
        active,
        "film paths",
        bw,
        "neutral mono paths",
        passed,
        "digital controls",
        tested,
        "paired samples; actual LUTs and knots match manifests.",
    )
    return dataset


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--csv",
        type=Path,
        help="write a new file with nine neutral-scale comparisons per film",
    )
    args = parser.parse_args()
    previous = pc.SAMPLES
    try:
        pc.SAMPLES = rgb.reshape(-1, 3)
        with tempfile.TemporaryDirectory() as tmp:
            rows = check(pc.build(tmp))
    finally:
        pc.SAMPLES = previous
    for k in (14, 15, 16, 17, 18):
        r = max(rows, key=lambda a: a[k])
        print("Peak", k, r[1], r[4], r[k], r[-4:-1])
    if not args.csv:
        return
    with args.csv.open("x", newline="", encoding="utf-8-sig") as stream:
        w = csv.writer(stream)
        w.writerow(
            "编号 胶片 代号 设计光源K 合成残余偏色 线性R倍率 线性G倍率 线性B倍率 原18%灰L* 原18%灰a* 原18%灰b* 现18%灰L* 现18%灰a* 现18%灰b* 标准18%灰ΔE76 最大亮度差ΔL* 最大色度平面距离Δab 最大ΔE76 P95ΔE76 最大ΔE对应滤镜 最大ΔE对应冲洗 最大ΔE对应输入灰度 组合数".split()
        )
        w.writerows(rows)


if __name__ == "__main__":
    run()

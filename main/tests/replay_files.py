"""Whole photos, as files: a drawn RAW picture goes through the packaged code, and what it saves is opened by other programs.

  python3 tests/replay_files.py CARD_DIR --stock-ram RAM --lib LIBUNICORN --out FOLDER [--slot a] [--only 1,2,...]

Ours run as ARM code: the note at the exposure, date and glow in the RAW picture, the gain map, the name of the film, the headers.
Modelled: stock's development. Here it is a plain one, in the size and with the crop that stock would use and without the colours of
the film, so these files say nothing about what a film looks like. Everything in the files is drawn, down to the time of day.
SPDX-License-Identifier: GPL-2.0-only
"""
import argparse
import hashlib
import io
import struct
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.isp_guest import library  # noqa: E402
from tests.photo_guest import HEIGHT, INPUT, JOB, LINE, Camera, roll_word  # noqa: E402
from tests.replay_gain import EV, SIZES, WIDE, XMP, gain_part, photo_file  # noqa: E402
from tests.replay_wide import cut, down, head, lines  # noqa: E402

Image.MAX_IMAGE_PIXELS = None
WB, WHITE, BLACK = (516 / 302, 1.0, 574 / 516 * 1.7), 12288.0, 4096
GREY = {25, 26, 27, 28, 29, 30, 31, 32}


def street(seed):
    """Linear light, 1.0 = white of the ordinary picture, one value for every four by four samples: an evening street with lamps."""
    r = np.random.default_rng(seed)
    w, h = LINE // 4, HEIGHT // 4 + 1
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    sky = np.clip(1 - y / (h * 0.62), 0, 1)
    pic = np.stack([0.030 + 0.16 * sky ** 2, 0.034 + 0.13 * sky ** 2, 0.050 + 0.30 * sky ** 1.6], -1)
    draw = Image.new("RGB", (w, h)); d = ImageDraw.Draw(draw); at = 0
    while at < w:                                                               # houses with windows
        wide, tall = int(r.integers(190, 420)), int(r.integers(h * 0.30, h * 0.66)); top = int(h * 0.80) - tall
        c = r.integers(16, 52, 3); d.rectangle((at, top, at + wide - 6, h * 0.80), fill=tuple(int(v) for v in c))
        for wy in range(top + 40, int(h * 0.74), 92):
            for wx in range(at + 28, at + wide - 62, 74):
                lit = r.random() < 0.42; k = r.uniform(0.6, 1)
                d.rectangle((wx, wy, wx + 38, wy + 56), fill=tuple(int(v * k) for v in ((255, 176, 92) if lit else (20, 24, 34))))
        at += wide
    d.rectangle((0, h * 0.80, w, h), fill=(30, 30, 33))
    houses = np.asarray(draw, np.float32) / 255
    seen = houses.any(-1); pic[seen] = houses[seen] ** 2.2 * 1.9
    for i, c in enumerate(((115, 82, 68), (194, 150, 130), (98, 122, 157), (87, 108, 67), (56, 61, 150), (70, 148, 73), (175, 54, 60), (231, 199, 31), (243, 243, 242), (160, 160, 160),
                           (85, 85, 85), (52, 52, 52))):                         # a colour chart in the street
        cx, cy = int(w * 0.40) + i % 6 * 96, int(h * 0.835) + i // 6 * 96
        pic[cy:cy + 84, cx:cx + 84] = (np.array(c, np.float32) / 255) ** 2.2
    across = (x / w - 0.20) / 0.60
    pic[(across > 0) & (across < 1) & (np.abs(y - h * (0.235 + 0.30 * across * (1 - across))) < 1.5)] = 0.012
    lamps, places = [], [(w * (0.06 + 0.11 * i) + r.uniform(-20, 20), h * (0.50 + 0.035 * (i % 3)), r.uniform(9, 24)) for i in range(9)]    # street lamps
    places += [(w * (0.20 + 0.60 * t), h * (0.235 + 0.30 * t * (1 - t)), r.uniform(8, 12)) for t in (np.arange(14) + 0.5) / 14]            # and a string of small ones across
    for i, (cx, cy, rad) in enumerate(places):                                  # up to a little over what the sensor holds
        far = np.hypot(x - cx, y - cy)
        if pic[far < 2.6 * rad].max() < 0.3: lamps.append((4 * cx + 1.5, 4 * cy + 1.5, 6 * rad))        # nothing bright around: middle and radius in samples
        colour = np.array(((1, 0.82, 0.56), (1, 0.95, 0.86), (0.75, 0.88, 1))[i % 3], np.float32)
        pic += (colour * r.uniform(3.4, 7.5)) * np.clip(1.5 - far / rad, 0, 1)[..., None] + colour * 0.055 * np.exp(-far / (rad * 5))[..., None]
        if i < 9: pic[(np.abs(x - cx) < 3) & (y > cy + rad * 1.5) & (y < h * 0.83)] = 0.012
    return pic, lamps


def raw_of(pic, seed=1):
    """The mosaic: G B in even rows, R G in odd ones."""
    r = np.random.default_rng(seed)
    out = np.zeros((HEIGHT + 3, LINE), np.uint16)
    for oy, ox, c in ((0, 0, 1), (0, 1, 2), (1, 0, 0), (1, 1, 1)):
        v = np.asarray(Image.fromarray(pic[..., c]).resize((LINE // 2, (HEIGHT + 3) // 2), Image.Resampling.BILINEAR)) * (WHITE / WB[c])
        v += r.standard_normal(v.shape, np.float32) * (6 + 1.3 * np.sqrt(np.maximum(v, 0)))
        out[oy::2, ox::2] = np.clip(v + BLACK, 0, 65535)
    return out[:HEIGHT]


def developed(plane, size, shape, wide, window, grey):
    """Stock's part, only roughly: crop, scale, white balance and a plain curve."""
    w, h = SIZES[size][shape]
    k = (window or 11648) / WIDE[size] / 2                                      # pairs of samples for each pixel
    p = plane[6:6 + 8736, 8:8 + 11648].astype(np.float32) - BLACK
    three = [p[1::2, 0::2], (p[0::2, 0::2] + p[1::2, 1::2]) / 2, p[0::2, 1::2]]
    box = (2912 - w * k / 2, 2184 - h * k / 2, 2912 + w * k / 2, 2184 + h * k / 2)
    if grey: three = [three[0] * WB[0] * 0.3 + three[1] * 0.59 + three[2] * WB[2] * 0.11]
    out = []
    for c, v in enumerate(three):
        v = np.clip(v * ((1 if grey else WB[c]) / WHITE), 0, 1)
        v = np.where(v < 0.0031308, 12.92 * v, 1.055 * np.maximum(v, 1e-6) ** (1 / 2.4) - 0.055)
        out.append(Image.fromarray(np.uint8(v * 255 + 0.5)).resize((w, h), Image.Resampling.BICUBIC, box=box))
    pic = Image.merge("RGB", out * 3 if grey else out)
    body = io.BytesIO(); pic.save(body, "JPEG", quality=84, subsampling=1, restart_marker_blocks=4)      # both as the camera has them
    body = body.getvalue(); front = head(w, h) + XMP if wide else photo_file(w, h)
    return (front if wide else front[:front.index(b"\xff\xdb")]) + body[body.index(b"\xff\xdb"):], (w, h)


def lies_on(photo, gain, lamps, window, below=0):
    """Where the lamps are in the picture, in its map and in the scene. Returns how many were measured and the largest distances:
    map to picture and map to scene, in cells of the map."""
    light, m = np.asarray(photo.convert("L"), np.float32), np.asarray(gain, np.float32)
    (w, h), cell = photo.size, photo.size[0] / gain.size[0]
    k = (window or 11648) / WIDE[0]                                             # samples for each pixel. Narrower shapes are cut out, not scaled
    def middle(a, share, cx, cy, r):
        x0, x1, y0, y1 = (int(round(v)) for v in (cx - r, cx + r + 1, cy - r, cy + r + 1))
        if x0 < 0 or y0 < 0 or x1 > a.shape[1] or y1 > a.shape[0]: return None
        part = a[y0:y1, x0:x1]; part = np.clip(part - share * part.max(), 0, None)
        return np.array(((part.sum(0) * np.arange(x0, x1)).sum(), (part.sum(1) * np.arange(y0, y1)).sum())) / part.sum()
    apart = []
    for sx, sy, r in lamps:
        x, y, r = (sx - 8 - 5824 + 0.5) / k + w / 2 - 0.5, (sy - 6 - 4368 + 0.5) / k + h / 2 - 0.5 - below, r / k + 2 * cell
        at = np.array(((x + 0.5) / cell - 0.5, (y + 0.5) / cell - 0.5))         # the scene, in cells
        seen, mapped = middle(light, 0.9, x, y, r), middle(m, 0.5, *at, r / cell)
        if seen is not None and mapped is not None:
            apart.append((np.abs(mapped - ((seen + 0.5) / cell - 0.5)).max(), np.abs(mapped - at).max()))
    assert len(apart) >= 3, "too few lamps in this picture"
    far = np.max(apart, 0)
    assert far.max() < 0.35, f"the map lies {far} cells off"
    return len(apart), *far


# name, scene, stock's settings, ours
CASES = [("R64-01-135-CineStill-800T", 1, dict(shape=1), dict(roll=roll_word(12, 1, date=1), window=9552)),
         ("R64-02-6x7-Tri-X-400", 2, dict(shape=6), dict(roll=roll_word(25, 4, date=1))),
         ("R64-03-645-Portra-400-smaller-map", 3, dict(shape=0, none=1), dict(roll=roll_word(2, 2, date=1))),
         ("R64-04-21x9-Ektar-100", 4, dict(shape=2, wide=1), dict(film=14)),
         ("R64-05-Crop-1.5x-Kodak-Gold-200", 1, dict(shape=0), dict(film=13, window=7760)),
         ("R64-06-ordinary-JPEG", 2, dict(shape=0, plain=1), dict(film=2))]


def select_still(g, film, roll=0):
    """Keep the mocked film lookup and the real menu bank in sync for a still."""
    g.u8(INPUT, 0x21)
    g.u8(INPUT + 0x80, 0)
    g.call(g.sym["gfx_pro_native_menus_get_val"], 0)
    g.u8(g.sym["g_pro_menu_state"] + 77, 0 if roll or not film else 0x26 + film - 1)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("card", type=Path)
    a.add_argument("--stock-ram", type=Path, required=True)
    a.add_argument("--lib", required=True)
    a.add_argument("--out", type=Path, required=True)
    a.add_argument("--slot", default="a")
    a.add_argument("--only", default="")
    a = a.parse_args()
    assert hashlib.sha256(a.stock_ram.read_bytes()).hexdigest() == "126cddb9e752e3c59fe5cf28435f3b89c4b0913d3006f90e4ba9b778f119fd5b", "RAM image of 2.13"
    which = [int(v) for v in a.only.split(",")] if a.only else range(1, len(CASES) + 1)
    a.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        g = Camera(library(a.lib, tmp), a.stock_ram.read_bytes(), a.card, a.slot)
        for i in which:
            name, seed, camera, ours = CASES[i - 1]
            camera = dict(camera); none, plain, wide = (camera.pop(k, 0) for k in ("none", "plain", "wide"))
            scene, lamps = street(seed)
            plane = raw_of(scene, seed)
            raw = g.expose(plane, time=f"2026:12:26 18:{10 + i}:00", **camera)
            film = ours.get("roll", 0) & 63 or ours["film"]
            g.call(g.sym["gfx_r64_wide_use"], wide); g.none = none
            if plain: g.u8(JOB + 0x958, 1)                                      # sent to a computer: no gain map
            # The three legacy roll words carry a date but no fine grain.
            # An ordinary physical preset now always requests fine grain.
            roll = ours.get("roll", 0)
            select_still(g, film, roll)
            g.note(**ours)
            expect = (1 | (2 if film == 12 else 0)) if roll else 4
            assert g.call(g.sym["gfx_r322_single"]) == (0 if roll else film)
            assert g.kept() == (film, expect, 0), g.kept()
            g.develop()
            assert g.kept() == (film, expect, expect), g.kept()
            changed = int((raw != plane).sum())
            g.release()
            old, size = developed(raw, 0, camera["shape"], wide, ours.get("window", 0), film in GREY)
            assert len(old) < 13 << 20, len(old)
            new = g.store(old); g.finish(); g.none = 0
            if wide: old, size = cut(old, 0), (size[0], lines(0))
            (a.out / (name + ".JPG")).write_bytes(new)
            photo = Image.open(io.BytesIO(new)); photo.load()
            assert photo.size == size and b"GFX100S V3.23 / Film %02d / " % film in new[:4000]
            assert (b" / FINE" in new[:4000]) == (not roll)
            assert changed > (0 if roll else raw.size // 4)
            if plain:
                # Tethered transfer omits the map without stripping the film treatment.
                assert len(new) == len(old) and new[new.index(b"\xff\xdb"):] == old[old.index(b"\xff\xdb"):]
                print(f"  {name}: {size[0]} x {size[1]}, fine grain, tethered, no gain map", flush=True); continue
            gain, says = gain_part(old, new)
            gain = Image.open(io.BytesIO(gain)); gain.load()
            assert gain.mode == "L" and abs(says["GainMapMax"] - EV[film] / 100) < 0.0001 and np.asarray(gain).max() > 100
            fit = lies_on(photo, gain, lamps, ours.get("window", 0), down(0) if wide else 0)
            print(f"  {name}: {size[0]} x {size[1]}, {len(new)} bytes, map {gain.size[0]} x {gain.size[1]} with {says['length']}, up to +{EV[film] / 100} EV, "
                  f"{changed} samples with a date, glow or grain, {fit[0]} lamps: map to picture {fit[1]:.2f} and to scene {fit[2]:.2f} cells at most", flush=True)
    print("PASS slot", a.slot, "files")


if __name__ == "__main__":
    main()

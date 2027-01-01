# SPDX-License-Identifier: GPL-2.0-only
"""Read only extension source text. No imports/execution from the project."""
import ast
import hashlib
import json
import re
from pathlib import Path


def require(test, detail):
    if not test:
        raise ValueError(detail)


def extract(main):
    base = Path(main)
    digests = {}

    def read(rel):
        buf = (base / rel).read_bytes()
        text = buf.decode("utf-8")
        digests[rel] = hashlib.sha256(buf).hexdigest()
        return text

    def value(text, name):
        # Only resolved literal assignments in project tests.
        node = next(n for n in ast.parse(text).body if isinstance(n, ast.Assign) and
                    any(isinstance(t, ast.Name) and t.id == name for t in n.targets))
        return ast.literal_eval(node.value)

    def find(text, pat):
        m = re.search(pat, text, re.M | re.S)
        require(m, "Missing source table: " + pat)
        return m.group(1)

    def body(text, name):
        data = find(text, r'\b'+name+r'\s*(?:\[[0-9A-Z_]*\]\s*)+=\s*\{(.*?)\}\s*;')
        return re.sub(r'/\*.*?\*/', '', data, flags=re.S)

    def nums(data):
        return [int(i) for i in re.findall(r'\b(\d+)u?\b', data)]

    def rows(data):
        return [nums(row) for row in re.findall(r'\{([^{}]+)\}', data)]

    crop = read("payload/src/r64_crop.c")
    prime = read("payload/src/r31_prime.inc")
    wide = read("payload/src/r64_wide.c")
    roll = read("payload/src/r64_roll.c")
    old = read("payload/src/r5_framing.h")
    enum = read("payload/src/r64.h")
    controls = read("tests/replay_controls.py")
    v31 = read("tests/replay_v31.py")
    wview = read("tests/replay_wide_view.py")
    gain = value(read("tests/replay_gain.py"), "SIZES")
    formats = value(read("tests/replay_roll.py"), "FORMATS")
    formats += ast.literal_eval(find(v31, r'^FORMS *= *FORMATS *\+ *(\[.*?\])'))
    for rel in ("payload/src/r5_framing.c", "payload/src/pro_live_assist.c", "payload/src/pro_message.c",
                "payload/src/pro_picture.c", "payload/src/pro_stock_3a_pdaf_neon.h",
                "payload/src/pro_stock_3a_pdaf_neon.c", "tests/replay_picture.py", "features.py",
                "docs/ISP.md", "docs/LIVE_ASSIST.md"):
        read(rel)

    steps = rows(body(crop, "k_step"))
    zooms, widths, most = (value(controls, key) for key in ("ZOOMS", "WIDTHS", "MOST"))
    require(steps == [list(i) for i in zip(zooms, [0]+widths[1:])], "dial mismatch")
    require(widths[0] == int(find(crop, r'\bFULL\s*=\s*(\d+)')), "full field")
    limit = [zooms.index(z) for z in most]
    require(limit == [len(steps)-3+i for i in range(3)], "size bounds")
    gates, targets, floors = rows(body(prime, "gate")), nums(body(prime, "k_mm")), nums(body(prime, "floor"))
    require(targets == list(value(v31, "PRIMARY")) and floors == list(value(v31, "MINS")), "prime")
    require(gates[:-1] == [list(x) for x in gain[0]], "aspect gates")
    focal = nums(find(v31, r'for focal in \(([\d, ]+)\)'))
    cuts = rows(body(wide, "k_cut"))
    photo, cinema = value(wview, "PHOTO"), value(wview, "CINEMA")
    for i, (w,h,top,n) in enumerate(cuts):
        require(cinema[w,8*n] == (w,h), "panoramic reference")
        if i < 3:
            require(photo[i] == (h,8*top,8*(top+n)) and gain[i][2] == (w,h), "21:9")
    require(gates[-1] == [cuts[0][0],8*cuts[0][3]], "wide nominal gate")
    legacy = nums(find(old, r'return v==R5_GUIDE(.*?);'))
    legacy = [n for n in legacy if n > 1]
    require(legacy == [int(w) for w in re.findall(r'\(1[234], (\d+)\)', controls)], "legacy")
    fmt_ids = re.findall(r'R(?:64|31)_\d+', find(enum, r'enum\s*\{\s*(R64_135.*?R31_617)\s*\}'))
    raw_formats = re.findall(r'\{\s*(R\w+),\s*(\d+),\s*(\d+),\s*(\d+),\s*"(\w+)"\s*\}', body(roll, "k_format"))
    records = [[fmt_ids.index(code)+1,int(n),int(needs),int(shape),name] for code,n,needs,shape,name in raw_formats]
    require([tuple(row[:4]) for row in records] == formats, "roll formats")
    t = dict(zooms=zooms, widths=widths, limits=limit, targets=targets, floors=floors,
             focal=focal, gates=gates, sizes=[gain[i] for i in range(3)], cuts=cuts,
             legacy=legacy, film135=int(find(crop, r'FILM_135\s*=\s*(\d+)')), rolls=records,
             sha256=digests)
    return json.loads(json.dumps(t))


if __name__ == "__main__":
    import sys
    print(json.dumps(extract(sys.argv[1]), ensure_ascii=False, indent=1))

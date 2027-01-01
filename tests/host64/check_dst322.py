#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check V3.23 guide imprints offline against local IANA time-zone data.

Python 3.9+ with zoneinfo data and Node.js 18+ are required. From a source
tree, run python3 -B tests/host64/check_dst322.py or pass --guide FILE.
The results apply to the guide's default full date/time format and the
installed tzdata snapshot. Laws and future offsets can change. This does
not exercise camera metadata, physical controls, the card or sensor.
"""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import TZPATH, ZoneInfo

GUIDE = "GFX100S-V3.23-Guide.html"
YEARS = range(2008, 2100)
MINUTES = (-61, -60, -1, 0, 1, 59, 60)
MODES = ("DST BY CITY", "STANDARD TIME", "SUMMER TIME")
# Independent mapping in the order of the 27 enabled V3.23 menu values.
ZONES = (
    "Etc/GMT", "Asia/Shanghai", "Asia/Hong_Kong", "Asia/Taipei", "Asia/Singapore",
    "Asia/Tokyo", "Asia/Seoul", "Asia/Bangkok", "Asia/Kolkata", "Asia/Kathmandu",
    "Asia/Dubai", "Europe/London", "Europe/Paris", "Europe/Berlin", "Europe/Rome",
    "Europe/Madrid", "Europe/Athens", "America/New_York", "America/Toronto",
    "America/Chicago", "America/Denver", "America/Los_Angeles", "America/Phoenix",
    "America/Anchorage", "Pacific/Honolulu", "Australia/Sydney", "Pacific/Auckland",
)
SEASONAL = {12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 24, 26, 27}
CITIES = (
    "OFF", "GMT ALL YEAR", "BEIJING CST", "HONG KONG HKT", "TAIPEI CST", "SINGAPORE SGT",
    "TOKYO JST", "SEOUL KST", "BANGKOK ICT", "NEW DELHI IST", "KATHMANDU NPT", "DUBAI GST",
    "LONDON GMT / BST", "PARIS CET / CEST", "BERLIN CET / CEST", "ROME CET / CEST",
    "MADRID CET / CEST", "ATHENS EET / EEST", "NEW YORK EST / EDT", "TORONTO EST / EDT",
    "CHICAGO CST / CDT", "DENVER MST / MDT", "LOS ANGELES PST / PDT", "PHOENIX MST",
    "ANCHORAGE AKST / AKDT", "HONOLULU HST", "SYDNEY AEST / AEDT", "AUCKLAND NZST / NZDT",
)
# The camera uses letters where IANA uses numeric abbreviations.
LETTERS = {"Asia/Singapore": "SGT", "Asia/Bangkok": "ICT", "Asia/Kathmandu": "NPT",
           "Asia/Dubai": "GST"}
# Compare the wrapper first. Only run this known wrapper and the import-free
# WASM in Node. Never execute the rest of an HTML page or its external scripts.
STAMP = r"""function stamp(id,time){
 if(!engine||time.length!==16)return ''
 const encoded=time.replaceAll('-',':').replace('T',' ')+':00\0+00:00\0'
 const heap=new Uint8Array(engine.memory.buffer)
 heap.set(new TextEncoder().encode(encoded),engine.date_in())
 const ptr=engine.label(id)
 return String.fromCharCode(...heap.subarray(ptr,ptr+21)).replaceAll('\0','')
}"""
RUNNER = STAMP + r"""
const data=JSON.parse(require("fs").readFileSync(0,"utf8"))
const mod=new WebAssembly.Module(Buffer.from(data.module,"base64"))
if(WebAssembly.Module.imports(mod).length) throw Error("Unexpected WASM imports")
const engine=new WebAssembly.Instance(mod).exports
const results=data.cases.map(([id,time])=>stamp(id,time))
process.stdout.write(JSON.stringify(results))
"""


def require(ok, message):
    if not ok:
        raise ValueError(message)


def default_path():
    for root in (Path(__file__).resolve().parent.parent.parent, Path.cwd()):
        candidate = root / "release" / GUIDE
        if candidate.is_file():
            return candidate
    raise ValueError("No release/" + GUIDE + " found. Use --guide FILE.")


def load_guide(path):
    raw = path.read_bytes()
    html = raw.decode("utf-8").replace("\r\n", "\n")
    modules = re.findall(r"""const\s+clockBytes\s*=\s*['"]([A-Za-z0-9+/=]+)['"]""", html)
    require(len(modules) == 1, "Expected one embedded calendar WASM module")
    binary = base64.b64decode(modules[0], validate=True)
    print("Guide SHA256", hashlib.sha256(raw).hexdigest())
    print("WASM  SHA256", hashlib.sha256(binary).hexdigest())
    require(html.count(STAMP) == 1, "Guide stamp wrapper changed. Review the test adapter.")
    require("const id=zone|(choices[56]<<8)|(choices[57]<<13)|(daylight<<17)" in html,
            "Guide selection bits changed")
    moments = re.findall(r'<input\b[^>]*\bid="moment"[^>]*>', html)
    require(len(moments) == 1 and 'min="2008-01-01"' in moments[0]
            and 'max="2099-12-31"' in moments[0], "Guide date range changed")
    require(html.count("const guideData=") == 1, "Expected one menu table")
    opt = json.JSONDecoder().raw_decode(html.split("const guideData=", 1)[1].lstrip())[0]["opt"]
    require(tuple(x[1] for x in opt["28"][1]) == CITIES, "City names or order changed")
    require(tuple(x[1] for x in opt["58"][1]) == MODES, "Daylight options changed")
    require(opt["56"][1][0][1] == "YYYY.MM.DD" and opt["57"][1][0][1] == "DATE TIME ZONE",
            "Default date or content changed")
    return modules[0]


def tz_version():
    for folder in TZPATH:
        path = Path(folder)
        if (path / "Etc/GMT").is_file():
            if (path / "tzdata.zi").is_file():
                with (path / "tzdata.zi").open(encoding="utf-8") as f:
                    return f.readline().strip()
            return "system zoneinfo, version unknown"
    try:
        import tzdata
        return tzdata.IANA_VERSION
    except (ImportError, AttributeError):
        return "unknown"


def transitions(start, end, zone):
    # These 27 zones have at most one offset change per UTC day in this
    # period. Check every day and locate a change to its first UTC minute.
    day = timedelta(days=1)
    minute = timedelta(minutes=1)
    at = start
    offset = at.astimezone(zone).utcoffset()
    while at < end:
        nxt = at + day
        nxt_offset = nxt.astimezone(zone).utcoffset()
        if offset != nxt_offset:
            lo, hi = at, nxt
            while hi - lo > minute:
                mid = lo + minute * ((hi - lo) // minute // 2)
                if mid.astimezone(zone).utcoffset() == offset:
                    lo = mid
                else:
                    hi = mid
            require(hi < end, "Unexpected change on a UTC year boundary")
            yield hi
        at, offset = nxt, nxt_offset


def vectors():
    cases = {}
    changes = 0
    require(len(set(ZONES)) == len(ZONES) == 27, "Expected 27 distinct time zones")
    for index, name in enumerate(ZONES, 1):
        z = ZoneInfo(name)
        for year in YEARS:
            start = datetime(year, 1, 1, tzinfo=timezone.utc)
            end = start.replace(year=year+1)
            events = list(transitions(start, end, z))
            count = 2 if index in SEASONAL else 0
            require(len(events) == count, f"{name} {year} has {len(events)} changes, expected "
                    f"{count}. Review tzdata and the current legal rules.")
            changes += len(events)
            # January and July span standard/summer for these cities,
            # including the Southern Hemisphere. Fixed cities stay fixed.
            samples = [start.replace(month=m).astimezone(z) for m in (1, 7)]
            samples.sort(key=lambda d: d.utcoffset())
            spread = samples[1].utcoffset() - samples[0].utcoffset()
            require(spread == timedelta(hours=int(index in SEASONAL)),
                    f"Unexpected standard/summer offsets for {name} {year}")
            targets = [z] + [timezone(d.utcoffset(), d.tzname()) for d in samples]
            dates = [start, end - timedelta(minutes=1)]
            dates.extend(t + timedelta(minutes=m) for t in events for m in MINUTES)
            before = len(cases)
            for t in dates:
                for mode, target in enumerate(targets):
                    local = t.astimezone(target)
                    text = local.strftime("%Y.%m.%d %H:%M ") + LETTERS.get(name, local.tzname())
                    key = (index | (mode << 17), t.strftime("%Y-%m-%dT%H:%M"))
                    cases[key] = text
            require(len(cases)-before == (2 + 7*count)*3, f"Coverage gap for {name} {year}")
    require(changes == 2576 and len(cases) == 69000, "Incomplete V3.23 coverage")
    print(f"2008..2099 | 27 zones | {changes} clock changes | "
          f"{changes * 7 * 3} transition labels | {len(cases)-changes * 7 * 3} year-edge labels")
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--guide", type=Path, help="Path to the standalone V3.23 HTML guide")
    parser.add_argument("--node", default=os.environ.get("NODE", "node"), help="Node.js executable")
    args = parser.parse_args()
    module = load_guide(args.guide or default_path())
    print("Local tzdata", tz_version(), "| Future legal rules may change.")
    cases = vectors()
    run = subprocess.run([args.node, "-e", RUNNER], text=True, capture_output=True, timeout=120,
                         input=json.dumps({"module": module, "cases": list(cases)}))
    require(run.returncode == 0, "Node failed. " + run.stderr[-1000:])
    results = json.loads(run.stdout)
    require(isinstance(results, list) and len(results) == len(cases), "Incomplete WASM output")
    errors = 0
    for ((key, utc), expected), actual in zip(cases.items(), results):
        if expected != actual:
            if errors < 6:
                print(ZONES[(key & 255)-1], utc + "Z", MODES[key >> 17],
                      "expected", repr(expected), "got", repr(actual), file=sys.stderr)
            errors += 1
    require(not errors, f"{errors} mismatched labels out of {len(cases)}")
    print("PASS 69000 distinct WASM cases | 23000 each auto / standard / summer | 0 mismatches")
    print("Scope: guide software only. No camera, EXIF acquisition or physical print tested.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, IndexError, TypeError, subprocess.TimeoutExpired) as exc:
        sys.exit("FAIL " + str(exc))

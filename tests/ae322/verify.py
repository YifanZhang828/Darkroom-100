# SPDX-License-Identifier: GPL-2.0-only
"""Independent checks against V3.21 test arithmetic and explicit boundary cases."""
import argparse
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import known_sites
from extract import extract, require
from vectors import T,W,H,case,iter_static,iter_sequences,iter_lens_domain,iter_probes


def compare_source(root, baseline=False):
    observed = extract(root)
    if baseline:
        require(observed == T, "V3.21 source or test tables have changed")
        return "exact"
    hashes = observed.pop("sha256")
    require(observed == {k:v for k,v in T.items() if k != "sha256"},
            "Framing tables changed since V3.21")
    require(hashes.keys() == T["sha256"].keys(), "Source file list changed")
    return dict(geometry="match", files=len(hashes),
                changedSince321=sorted(k for k,v in hashes.items() if v!=T["sha256"][k]))


def verify():
    ids, widths, groups = set(),set(),defaultdict(list)
    roles, policy = Counter(),Counter()
    for row in iter_static():
        data,e = row["input"],row["expected"]
        require(row["id"] not in ids and row==case(**data),row)
        ids.add(row["id"])
        roles[e["role"]]+=1
        policy[e["policy"]]+=1
        w = e["window"] or W
        src = e["source"]
        x,y,u,v = e["view"]
        require(0<=src[0]<=x<u<=src[2]<=W and 0<=src[1]<=y<v<=src[3]<=H, row)
        require(w%16==0 and src[2]-src[0]==w and (src[3]-src[1])*4==3*w, row)
        require(x+u==W and (e["cut"] is not None or y+v==H), row)
        if e["policy"]=="crop_candidate":
            widths.add(w)
        if data["mode"]>=2:
            key = data["size"],7 if data["wide"] else data["shape"],data["mode"],data["focal"]
            groups[key].append(e["frame"])
        elif e["role"]=="dial":
            require(w == T["widths"][data["step"]], row)
        elif e["role"]=="legacy":
            require(e["size"]==e["shape"]==0 and w == T["legacy"][data["surround"]-12],row)
        elif e["role"]=="roll":
            fmt = T["rolls"][data["roll"]-1][0]
            require(e["frame"]==(9552 if fmt==1 else 0) and not e["output"], row)
        else:
            require(w==W, row)
    require(len(groups)==3*8*4*len(T["focal"]), "prime coverage")
    for (size,gate,mode,focal),reported in groups.items():
        a,b=T["gates"][gate]
        candidates = ([int(W*focal*.79/mm/16+.5000000001)*16 for mm in T["targets"]]
                      if focal else T["widths"][1:])
        expected = [0]+[w for w in candidates if T["widths"][12+size]<=w<=W-116 and
                         a*w//W * (b*w//W) >= 1_000_000*T["floors"][mode-2]]
        require(reported==expected, (size,gate,mode,focal,expected,reported))

    domain = {r["expected"]["window"] for r in iter_lens_domain()}
    require(domain==set(range(4000,11521,16)), "prime width gap")
    seqs = {s["id"]:[r["expected"] for r in s["steps"]] for s in iter_sequences()}
    for name,windows in dict(ordinary=[8960,8320,7760,0,10592,10592],
            size_memory=[2912,4656,3888,2912,4656,5184,5184],
            prime_swap=[0,10352,8288,0,10000,0,8960], prime_ineligible=[6368,0,6368,0,6368],
            legacy_vs_guide=[0,0,5664,0,5664,0,8960,5664,0],
            stock_modes=[8960,0,0,8960,0,8960], output_priority=[8960,0,8960,0,8960,0,8960],
            roll_priority=[8960,9552,9552,8960,0,8960],wide=[8960,8960,8960,8960,8960,0,8960],
            pending_job=[8960,8960,8320,8320],lock_policy=[8960]*9).items():
        require([s["window"] for s in seqs[name]]==windows,name)
    require((seqs["pending_job"][-1]["jobA"],seqs["pending_job"][-1]["jobB"])==(8960,8320),"jobs")
    require([s["guard"] for s in seqs["lock_policy"]].count("hold")==2, "AE lock")
    for size,(full,drift) in enumerate([(11648,-12),(8256,20),(4000,-12)]):
        _,y,_,b=case(size=size,shape=2,wide=True)["expected"]["view"]
        require(math.isclose((y+b-H)*full/(2*W),drift,abs_tol=1e-8),size)

    seen = set()
    for p in iter_probes():
        rect = tuple(p["target"])
        require(rect not in seen and p["id"] in ids, p)
        seen.add(rect)
        require(p["match"]==dict(outer=0,inner=-2) and p["whole"]["outer"]<0, p)
        left,top,right,bottom = rect
        coverage = (right-left)*(bottom-top)/(W*H)
        require(math.isclose(2**(-p["whole"]["outer"]),coverage+4*(1-coverage)),p)
        require(math.isclose(2**(-p["whole"]["inner"]),4*coverage+1-coverage),p)
        require((p["widthOnly"]["outer"]==0)==(list(rect)==p["source"]),p)
    require(len(ids)==11619 and len(widths)==78 and len(seen)==689, "coverage change")
    return dict(static=len(ids),roles=roles,policy=policy,primeSeries=len(groups),
                distinctWidths=len(widths),notMultipleOf32=sum(w%32!=0 for w in widths),
                sequences=len(seqs),events=sum(map(len,seqs.values())),probeRects=len(seen),
                parserOnlyWidths=len(domain),parserOnlyNotMultipleOf32=sum(w%32!=0 for w in domain))


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--main", type=Path, default=(HERE / "../../main").resolve(),
                       help="extension main directory, defaults to ../../main")
    group.add_argument("--offline", action="store_true",
                       help="check packaged vectors without a current extension tree")
    parser.add_argument("--baseline321", type=Path, help="add exact original V3.21 main comparison")
    parser.add_argument("--stock-ram", type=Path, help="optional authorized stock RAM, five sites only")
    parser.add_argument("--expect-incompatible", action="store_true",
                        help="require the known 2.13 negative result (0/4)")
    args = parser.parse_args()
    if args.expect_incompatible and args.stock_ram is None:
        parser.error("--expect-incompatible requires --stock-ram")
    known_sites.self_check()
    report = dict(geometry=verify(), source="skipped", baseline321="skipped",
                  stockCompatibility="skipped", safeToActivate=False)
    require(report["geometry"] == json.loads((HERE/"summary.json").read_text(encoding="utf-8")),
            "Static or dynamic geometry changed")
    if not args.offline:
        report["source"] = compare_source(args.main)
    if args.baseline321:
        report["baseline321"] = compare_source(args.baseline321, baseline=True)
    if args.stock_ram:
        report["stockCompatibility"] = known_sites.check(args.stock_ram)
    print(json.dumps(report, sort_keys=True, indent=2))
    if args.stock_ram and (not args.expect_incompatible or report["stockCompatibility"]["matches"] != 0):
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        sys.exit("Verification failed: " + str(error))

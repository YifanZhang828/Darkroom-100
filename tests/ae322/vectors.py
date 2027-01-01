# SPDX-License-Identifier: GPL-2.0-only
"""V3.21 still framing reference. No camera access. See README.md for eligibility."""
import json
from fractions import Fraction
from math import log2
from pathlib import Path

T = json.loads(Path(__file__).with_name("tables.json").read_text(encoding="utf-8"))
W, H = T["gates"][0]


def prime_width(mode, size, gate, focal, step):
    if not step:
        return 0
    if focal:
        width = 16 * round_up(Fraction(W * focal * 79, 1600 * T["targets"][step-1]))
    else:
        width = T["widths"][step]
    if not T["widths"][T["limits"][size]] <= width <= W - W//100:
        return 0
    a,b = T["gates"][gate]
    pixels = (a*width//W) * (b*width//W)
    return width if pixels >= 1_000_000*T["floors"][mode-2] else 0


def round_up(x):
    return int(x + Fraction(1,2))  # nearest, with ties to the larger width


def projection(width, shape, cut):
    """Return [left,top,right,bottom] in full-field units, before display quantisation."""
    if cut is None:
        a,b = T["gates"][shape]
        x,y = Fraction(width*a,2*W), Fraction(width*b,2*W)
        return W//2-x,H//2-y,W//2+x,H//2+y
    a,b,start,rows = T["cuts"][cut]
    top = H//2 + Fraction((8*start-b//2)*width,a)
    return (W-width)//2,top,(W+width)//2,top+Fraction(8*rows*width,a)


def case(*, size=0, shape=0, wide=False, mode=0, step=0, focal=0,
         surround=0, roll=0, output=0, stock35=0, raw=False, drive=False,
         multi=False, still=True):
    inputs = dict(locals())
    numeric = (size,shape,mode,step,focal,surround,roll,output,stock35)
    cap = len(T["targets"]) if mode>=2 and focal else len(T["widths"])-1
    if (any(type(n) is not int for n in numeric) or
            any(type(v) is not bool for v in (wide,raw,drive,multi,still)) or
            size not in range(3) or shape not in range(7) or not 0 <= mode <= 5 or
            not 0 <= step <= cap or (focal and not 10 <= focal <= 1000) or
            not 0 <= surround <= 14 or not 0 <= roll <= len(T["rolls"]) or
            not 0 <= output <= 3 or not 0 <= stock35 <= 2):
        raise ValueError(inputs)
    if roll and (not still or stock35 or multi or drive):
        raise ValueError("invalid roll context")
    key = ".".join(str(int(v)) for v in inputs.values())
    use_wide = still and not (stock35 or raw or roll or output) and wide and shape==2
    applied = output if still and not (roll or raw or stock35 or drive or multi) else 0
    cut = size if use_wide else None
    frame = legacy = 0
    role, policy = "plain", "stock"
    if roll:
        fmt, _, _, shape, _ = T["rolls"][roll-1]
        size = 0
        frame = T["film135"] if fmt == 1 else 0
        cut = fmt-4 if fmt >= 7 else None
        role,policy = "roll","roll_locked"
    elif not still or stock35:
        # The stock field is not modelled, even if an old on-screen guide is drawn.
        role = "excluded"
    elif applied:
        role = "output"
        size,shape = int(applied==1),0
    else:
        if mode == 1 and step:
            frame = T["widths"][min(step,T["limits"][size])]
        if mode >= 2:
            frame = prime_width(mode,size,7 if use_wide else shape,focal,step)
        if frame:
            role = "dial" if mode==1 else "prime"
        elif surround >= 12 and mode < 2 and size == shape == 0:
            role = "legacy"
            legacy = T["legacy"][surround-12]
        elif 1 <= surround <= 11:
            role = "guide"
        elif surround >= 12 and mode < 2:
            role = "legacy_ineligible"
        if frame or legacy:
            policy = "raw_review" if raw else "crop_candidate"
        elif use_wide:
            policy = "wide_only"
    window = frame or legacy
    source = view = None
    if role != "excluded":
        width = window or W
        source = [(W-width)//2,(H-width*3//4)//2,(W+width)//2,(H+width*3//4)//2]
        view = [int(i) if i==int(i) else float(i) for i in projection(width,shape,cut)]
        if raw and not roll:
            # Framing is active but the original RAF is not cut by the JPEG task.
            window, source = 0, None
    exp = dict(frame=frame, window=window, source=source, view=view, role=role, policy=policy,
               size=size, shape=shape, cut=cut, output=applied)
    return dict(id=key, input=inputs, expected=exp)


def iter_static():
    for size,limit in enumerate(T["limits"]):
        for gate in range(8):
            base = dict(size=size, shape=2 if gate==7 else gate, wide=gate==7)
            for surround in range(15):
                yield case(**base,surround=surround)
                for step in range(limit+1):
                    yield case(**base,mode=1,step=step,surround=surround)
            for mode in range(2,6):
                for focal in T["focal"]:
                    end = len(T["targets"]) if focal else len(T["widths"])-1
                    for step in range(end+1):
                        if step == 0 or prime_width(mode,size,gate,focal,step):
                            yield case(**base,mode=mode,step=step,focal=focal)
    for roll in range(1,len(T["rolls"])+1):
        yield case(roll=roll,mode=1,step=7,surround=12,wide=True,output=2)
    for output in range(1,4):
        yield case(output=output,shape=2,wide=True,mode=1,step=7,surround=12)


def iter_sequences():
    # Chronological states. Fields are owner settings after each event, not inferred register state.
    def seq(name, start, *events):
        state,steps = dict(start),[]
        for action,changes in (("start",{}), *events):
            state.update(changes)
            row = case(**state)
            if name == "pending_job":
                if action == "latch_A":
                    job_a = row["expected"]["window"]
                if action != "start":
                    row["expected"]["jobA"] = job_a
                if action == "latch_B":
                    row["expected"]["jobB"] = row["expected"]["window"]
            if name == "lock_policy":
                row["expected"]["guard"] = ("hold" if action in {"S1_AE_locked","AEL_on"} else
                    "defer" if action in {"sleep","menu_open"} else "recheck")
            steps.append(dict(action=action, **row))
        return dict(id=name,steps=steps)
    dial = dict(mode=1,step=4)
    yield seq("ordinary",dial,("nonzero_to_nonzero",dict(step=5)),("larger",dict(step=6)),
              ("restore",dict(step=0)),("again",dict(step=1)),("dial_other_gear",{}))
    yield seq("size_memory",dict(mode=1,step=14,size=2),
              *((f"size_{s}",dict(size=s)) for s in [0,1,2,0]),("turn_back",dict(step=11)),("S",dict(size=2)))
    yield seq("prime_swap",dict(mode=2,focal=45,surround=12),("40mm",dict(step=7)),
              ("50mm",dict(step=8)),("swap_63_no_step",dict(focal=63,step=0)),
              ("58mm",dict(step=9)),("native_prime",dict(step=0)),("legacy",dict(mode=1)))
    yield seq("prime_ineligible",dict(mode=2,focal=45,step=10),("higher_floor",dict(mode=4)),
              ("restore_floor",dict(mode=2)),("wide_gate",dict(shape=2,wide=True)),("restore_gate",dict(shape=0)))
    yield seq("legacy_vs_guide",dict(surround=9),("guide",dict(surround=11)),("jpeg",dict(surround=14)),
              ("M",dict(size=1)),("back_L",dict(size=0)),("shape",dict(shape=1)),
              ("dial",dict(mode=1,step=4)),("back_L43",dict(shape=0,step=0)),("prime_zero",dict(mode=2)))
    yield seq("stock_modes",dial,("stock35_a",dict(stock35=1)),("stock35_b",dict(stock35=2)),
              ("back",dict(stock35=0)),("not_still",dict(still=False)),("back",dict(still=True)))
    yield seq("wide",dict(dial,shape=2,wide=True),("M",dict(size=1)),("S",dict(size=2)),
              ("native_169",dict(wide=False)),("preset_gate",dict(shape=1,wide=True)),
              ("raw_only",dict(shape=2,raw=True)),("back",dict(raw=False)))
    yield seq("output_priority",dict(dial,shape=2,wide=True),("output",dict(output=2)),
              ("burst",dict(drive=True)),("single",dict(drive=False)),("multi",dict(multi=True)),
              ("back",dict(multi=False)),("wide_restored",dict(output=0)))
    yield seq("roll_priority",dict(dial,surround=12),("load135",dict(roll=1)),
              ("roll_locked",{}),("roll_done",dict(roll=0)),("load617",dict(roll=9)),
              ("roll_done",dict(roll=0)))
    yield seq("pending_job",dial,("latch_A",{}),("dial_during_save",dict(step=5)),("latch_B",{}))
    yield seq("lock_policy",dial,("S1_AE_locked",{}),("release",{}),("AEL_on",{}),("AEL_off",{}),
              ("sleep",{}),("wake",{}),("menu_open",{}),("menu_close",{}))


def iter_lens_domain():
    """All accepted focal integers as *parser inputs*, not a catalogue of physical lenses.

    One record per distinct admitted width, using the least restrictive 4:3, 12 MP, S.
    All narrower filters in the regular sweep only remove widths.
    """
    seen = set()
    for focal in range(10,1001):
        for step in range(1,len(T["targets"])+1):
            width = prime_width(5,2,0,focal,step)
            if width and width not in seen:
                seen.add(width)
                yield case(size=2,mode=5,step=step,focal=focal)


def response(scene, sample):
    """Synthetic exposure adjustment in EV for two light patterns relative to uniform."""
    l,t,r,b = scene
    x,y,u,v = sample
    fraction = max(0,min(r,u)-max(l,x)) * max(0,min(b,v)-max(t,y)) / ((u-x)*(v-y))
    fraction = min(1.0,max(0.0,fraction))
    return dict(outer=-log2(4-3*fraction),inner=-log2(1+3*fraction))


def iter_probes():
    """The subject boundary separates two linear-brightness levels. No real AE emulation."""
    full = [0,0,W,H]
    seen = set()
    for row in iter_static():
        e = row["expected"]
        if e["policy"] != "crop_candidate" or tuple(e["view"]) in seen:
            continue
        seen.add(tuple(e["view"]))
        yield dict(id=row["id"], input=row["input"], target=e["view"], source=e["source"],
                   match=response(e["view"],e["view"]), whole=response(e["view"],full),
                   widthOnly=response(e["view"],e["source"]))


if __name__ == "__main__":
    import sys
    groups = dict(static=iter_static,dynamic=iter_sequences,domain=iter_lens_domain,probes=iter_probes)
    if len(sys.argv) != 2 or sys.argv[1] not in groups:
        raise SystemExit("python3 vectors.py static|dynamic|domain|probes")
    for record in groups[sys.argv[1]]():
        print(json.dumps(record, separators=(",",":"), allow_nan=False))

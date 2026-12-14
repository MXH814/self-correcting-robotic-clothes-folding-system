"""Offline calculators only. Do not infer blind labels, eligibility or signatures."""
import argparse
import json
import math
from itertools import combinations
from pathlib import Path


def finite(x):
    return type(x) in (int,float) and math.isfinite(x)


def check(ok):
    if not ok:
        raise ValueError("missing, malformed or unaligned evidence")


def window(times, seconds):
    check(len(times) >= 10*seconds+1 and all(map(finite,times)))
    check(times[-1]-times[0] >= seconds-1e-8)
    check(all(0 < b-a <= .1+1e-8 for a,b in zip(times,times[1:])))


def points(row):
    check(len(row)==8 and all(len(x)==3 and all(map(finite,x)) for x in row))
    return row


def quality(data):
    """L01..08 in metres. Targets and the observed window share one frame."""
    try:
        widths = [data["shoulder_m"],data["hem_m"]]
        check(all(finite(w) and w>0 for w in widths))
        w0 = sum(widths)/2
        check(finite(w0) and w0>0)
        target = points(data["targets_m"])
        check(type(data["physical_anomaly"]) is bool)
        order = data["required_stages"]
        check(isinstance(order,list) and order and all(isinstance(x,str) and x for x in order))
        check(isinstance(data["completed_stages"],list))
        times = [s["sim_s"] for s in data["samples"]]
        window(times,2)
        check(finite(data["rest_sim_s"]) and times[0]>=data["rest_sim_s"])
        samples = [points(s["positions_m"]) for s in data["samples"]]
        errors = [[math.dist(a,b)/w0 for a,b in zip(row,target)] for row in samples]
        maxima = dict(mean=max(sum(r)/8 for r in errors),peak=max(map(max,errors)),
                      sleeve=max(max(r[6:]) for r in errors),
                      step=max(math.dist(a,b)/w0 for series in zip(*samples)
                               for a,b in zip(series,series[1:])),
                      span=max(math.dist(a,b)/w0 for series in zip(*samples)
                               for a,b in combinations(series,2)))
        check(all(map(finite,maxima.values())))
        limits = dict(mean=.08,peak=.16,sleeve=.08,step=.01,span=.02)
        reasons = [k for k,v in maxima.items() if v>limits[k]+1e-12]
        if order!=data["completed_stages"]:
            reasons.append("order")
        if data["physical_anomaly"]:
            reasons.append("physics")
        return dict(quality="FAIL" if reasons else "PASS",reasons=reasons,w0_m=w0,worst=maxima)
    except (KeyError, TypeError, ValueError, OverflowError, IndexError) as exc:
        return dict(quality="NOT_ASSESSED",reason=str(exc))


def detection(clips):
    """Consume frozen human labels and stable method reports with time relative to t0."""
    counts = {name:dict(n=0,miss=0,wrong_type=0,false_alarm=0,unknown_only=0,late=0)
              for name in ("normal","offset","slip")}
    seen, ambiguous, legal = set(), [], 0
    for clip in clips:
        tid = clip["trial_id"]
        check(isinstance(tid,str) and tid.strip() and tid not in seen)
        seen.add(tid)
        if clip["primary"]=="ambiguous":
            check(clip["reason"])
            ambiguous.append(tid)
            continue
        label = clip["primary"]
        check(label in counts and clip["held_out"] is True)
        check(type(clip["legal_release"]) is bool)
        if clip["legal_release"]:
            check(label=="normal")
            legal += 1
        rows = clip["reports"]
        times = [x[0] for x in rows]
        window(times,3)
        check(abs(times[0]+1)<1e-8 and abs(times[-1]-2)<1e-8)
        check(all(v in ("normal","offset","slip","unknown") for t,v in rows))
        c = counts[label]
        c["n"] += 1
        alarm = [(t,v) for t,v in rows if v in ("offset","slip")]
        if label=="normal":
            c["false_alarm"] += bool(alarm)
            c["unknown_only"] += not alarm and any(v=="unknown" for t,v in rows)
        else:
            early = [v for t,v in alarm if 0<=t<=1]
            if not early:
                c["miss"] += 1
                c["late"] += any(t>1 for t,v in alarm)
            elif early[0]!=label:
                c["wrong_type"] += 1
    for name,c in counts.items():
        nums = ([c["false_alarm"]+c["unknown_only"]] if name=="normal"
                else [c["miss"],c["wrong_type"]])
        c["rates"] = [n/c["n"] if c["n"] else None for n in nums]
        c["within_limit"] = all(10*n<=c["n"] for n in nums) if c["n"]>=20 else None
    return dict(classes=counts,ambiguous=ambiguous,legal_releases=legal,
                enough_counts=legal>0 and all(v["n"]>=20 for v in counts.values()))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=["quality","detection"])
    parser.add_argument("path",type=Path)
    args = parser.parse_args()
    evidence = json.loads(args.path.read_text(encoding="utf-8-sig"))
    result = (quality if args.mode=="quality" else detection)(evidence)
    print(json.dumps(result,allow_nan=False,indent=2))

"""Audit the delivered evidence. Optional --batch rechecks immutable local originals."""
import argparse
from collections import Counter
from pathlib import Path
from .analyze import ROOT, MA, read, replay, inspect_trial, sha, save, timing

E = ROOT/"docs/assignment-3/evidence/zhang"


def require(value, message):
    if not value:
        raise ValueError(message)


def verify(batch=None,cpu=None):
    a = read(E/"combined-trials.json")
    require(len({r["trial_id"] for r in a})==len(a)==15, "TRIAL_ID")
    require(all(t["quality"]=="NOT_ASSESSED" and t["eligible"] is False for t in a), "QUALITY")
    require(replay()==read(E/"p3-replay.json"), "HISTORY")
    plan = read(MA/"p4-pilot-draft.json")
    p = [r for r in a if r["block_id"].startswith("P")]
    expected = [(b["block_id"],b["seed"],b["condition"],m) for b in plan["blocks"] for m in b["order"]]
    require([(r["block_id"],r["seed"],r["condition"],r["method"]) for r in
             sorted(p,key=lambda x:x["start_wall_s"])]==expected, "ORDER")
    require(a[2]["block_id"]=="C" and a[2]["after_check"]==0,"C")
    require(all(t["after_check"]==0 for t in p if t["decision"]=="HELP"),"AFTER_HELP")
    windows = [w for t in a for w in t["windows"] if w["reference"]!="EXCLUDED"]
    ids = [i for t in a for w in t["windows"] for i in w["ids"]]
    require(len(ids)==len(set(ids))==536, "OBSERVATIONS")
    require(len(windows)==45 and all(w["missing"]=="UNKNOWN" for w in windows), "P3")
    require(all(not r["confirmed"] for f in ("cpu","combined")
                for r in read(E/(f+"-stop.json"))["runs"]),"REST")
    if cpu:
        require(timing(cpu)==read(E/"cpu-stop.json"),"CPU")
    if batch:
        import numpy as np
        require(timing(batch)==read(E/"combined-stop.json"),"GPU")
        require([inspect_trial(path.parent) for path in sorted(batch.glob("*/trial.json"))]==a, "TRIAL_DATA")
        require({x.stem for x in batch.glob("*/*.png")}==set(ids),"IMAGES")
        for b in plan["blocks"]:
            x,y = [np.load(batch/(b["block_id"]+"-"+m)/"settled.npy") for m in b["order"]]
            d = np.linalg.norm(x-y,axis=1)
            print(b["block_id"],"settled mesh RMS/max (mm)",round(float(np.sqrt(np.mean(d*d)))*1000,3),
                  round(float(d.max())*1000,3))
    print("Verified 15 unique trials, pilot order, 536 reads, 45 windows,",dict(Counter(
          w["observable"] for w in windows)),"and no accepted stop.")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--batch",type=Path)
    parser.add_argument("--cpu",type=Path)
    args=parser.parse_args()
    verify(args.batch,args.cpu)

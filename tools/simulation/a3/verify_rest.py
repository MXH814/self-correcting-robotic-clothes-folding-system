"""Independent trace checks for the stop-only 4.5.0 experiment. No Isaac dependency."""
import argparse
import hashlib
import json
from math import isclose, isfinite, sqrt
from pathlib import Path

from a3.core.guards import rest_error

EXPECTED = [(s,p) for s in ("left","right") for p in ("close","open")]*2


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def load(file):
    return json.loads(file.read_text(encoding="utf-8-sig"))


def speeds(a,b,names):
    elapsed = b["sim_s"]-a["sim_s"]
    check(b["step"]==a["step"]+1 and isclose(elapsed,1/60,abs_tol=1e-6),"physics step")
    values={}
    for side,joints in zip(("left","right"),names):
        check(len(b[side]["q_rad_s"])==len(joints)==30, "joints")
        values.update({side+"."+k:v for k,v in zip(joints,b[side]["q_rad_s"])})
        for i,label in enumerate(("fftip","mftip","rftip","lftip"),1):
            widths=[]
            for row in (a,b):
                tips=row[side]["tips_m"]
                check(len(tips)==5 and all(len(p)==3 for p in tips), "tip count")
                widths.append(sqrt(sum((x-y)**2 for x,y in zip(tips[0],tips[i]))))
            values[side+"."+label+"_opening"]=(widths[1]-widths[0])/elapsed
    return values


def verify_trial(data,profile):
    order=data["order"]
    caps=profile["caps"]
    updates=data["messages"]
    start=order["accepted_at"]
    check(updates[0]["message"]["event"]=="HALT_ACK" and updates[0]["stop"]=="STOPPING","ack")
    check(all(m["stop"]!="CONFIRMED" for m in updates[:-1]), "early release")
    last=updates[-1]
    msg=last["message"]
    check(msg["event"]=="REST_SAMPLES" and last["stop"]==data["stop"]=="CONFIRMED","status")
    check(start<=last["received"]<=last["accepted_end"]<=start+1,"deadline")
    check(data["proof"]==order["stop_request_id"]==data["brake"]["stop_id"],"proof id")
    for key in ("task_id","control_generation","device_session","source","schema_version"):
        check(msg[key]==order[key],key)
    check(order["device_session"]==caps["device_session"] and order["source"]=="simulation","source")
    check(rest_error(msg,order,caps,last["received"]) is None,"core contract")
    check(data["dispatches_before"]==data["dispatches_after"],"late dispatch")
    act=data["action"]
    if act:
        check(data["cancelled"]==["cancel-"+act["command_id"]],"queue was not cleared")
        check(act["command_id"]==order["last_command_id"] and act["task_id"]==order["task_id"],"command")
        check(act["generation"]+1==order["control_generation"],"revocation")
        check(act["received"]<=act["dispatch"]<=act["completed"]<=start,"order time")
        check(act["pre_halt_peak_rad_s"]>.01,"no motion at halt")
        check(all(len(data["brake"]["targets"][s])==30 for s in ("left","right")),"hold targets")
    rows=data["rows"]
    samples=msg["samples"]
    check(len(rows)>len(samples)>=6,"count")
    used=rows[-len(samples)-1:]
    check(used[0]["step"]>data["brake"]["step"] and used[0]["begin_s"]>=start,"stale")
    for row in used:
        check(row["barrier"] and not row["queue_depth"] and row["active"] is None,"queue")
        check(row["targets_match"] and row["step_fetched"] and row["last_command_id"]==order["last_command_id"],"fetch")
    joints,openings=[],[]
    gaps=[]
    for prev,row,sample in zip(used,used[1:],samples):
        gap=row["wall_s"]-prev["wall_s"]
        gaps.append(gap)
        check(0<gap<=.020000001 and row["wall_s"]==sample["wall_s"],"cadence")
        recomputed=speeds(prev,row,profile["joint_names"])
        check(len(recomputed)==68 and recomputed.keys()==sample["velocities"].keys(),"channels")
        for key,v in recomputed.items():
            check(isfinite(v) and abs(sample["velocities"][key]-v)<1e-10,"value")
            (openings if key.endswith("_opening") else joints).append(abs(v))
    span=used[-1]["wall_s"]-used[1]["wall_s"]
    check(span>=.1 and max(joints)<=.01 and max(openings)<=.005,"motion")
    peak_before = max(abs(v) for a,b in zip(rows,rows[1:]) for k,v in speeds(a,b,profile["joint_names"]).items()
                      if k.endswith("_opening"))
    if act:
        check(peak_before>.005,"no opening movement before stable window")
    return dict(pre_window_peak_m_s=peak_before,label=data["label"],elapsed_ms=round((last["accepted_end"]-start)*1000,3),
                initial_rad_s=act["pre_halt_peak_rad_s"] if act else None,n=len(samples),
                span_ms=round(span*1000,3),max_gap_ms=round(max(gaps)*1000,3),
                peak_rad_s=max(joints),peak_m_s=max(openings),proof_id=data["proof"])


def verify(path):
    frozen=load(path/"frozen.json")
    check(frozen["dof_types"]=={"left":[0]*30,"right":[0]*30},"joint type")
    check([tuple(p) for p in frozen["plan"]]==EXPECTED,"profile")
    labels=["00-boot"]+[f"{i:02}-{s}-{p}" for i,(s,p) in enumerate(EXPECTED,1)]
    results=[verify_trial(load(path/(label+".json")),frozen) for label in labels]
    check(len(set(r["proof_id"] for r in results))==9,"reuse")
    check([r["label"] for r in results]==labels,"order")
    conn=load(path/"connection.json")
    check(conn==dict(state="TERMINATED",stop="UNCONFIRMED",lost=True,allowed=[],locked=True,
                     dispatches=8,old_permit_rejected=True),"reconnect")
    journal=load(path/"events.json")
    check([e["details"]["evidence"]["stop_request_id"] for e in journal if e["event"]=="REST_CONFIRMED"]
          ==[r["proof_id"] for r in results],"journal")
    return dict(scope="isolated Isaac stop path",launch=load(path/"launch.json"),trials=results,
                connection=conn,sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted(path.glob("*.json"))})


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    parser.add_argument("--out",type=Path)
    parser.add_argument("--manifest",type=Path,help="Compare against the original sealed batch")
    args=parser.parse_args()
    result=verify(args.folder)
    if args.manifest:
        ref=load(args.manifest)
        check(ref["sha256"]==result["sha256"],"raw checksums")
        check(ref["trials"]==result["trials"],"summary mismatch")
    if args.out:
        args.out.write_text(json.dumps(result,indent=2,allow_nan=False)+"\n",encoding="utf8")
    for r in result["trials"]:
        print(r["label"],r["elapsed_ms"],"ms",r["n"],"samples",r["max_gap_ms"],"ms max gap")
    print("VERIFIED")
